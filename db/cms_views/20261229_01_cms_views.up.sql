-- =====================================================================
-- Workspace by Emlen — Adminer-friendly CMS views (migration UP)
-- Version: 20261229_01
--
-- Exposes the existing CMS content (module_pages.values + template_snapshot,
-- shared_content, lead_submissions) as readable, editable rows/columns inside
-- Adminer. No new content tables, no duplicated page content: edits flow back
-- into module_pages.values through INSTEAD OF UPDATE triggers that enforce the
-- same safety rules as the application editor. Run against an ISOLATED restore
-- first. Idempotent (CREATE OR REPLACE / IF NOT EXISTS).
-- =====================================================================

-- ---- helper functions (immutable; pure metadata logic) ---------------
CREATE OR REPLACE FUNCTION cms_is_supported_kind(kind text) RETURNS boolean
  LANGUAGE sql IMMUTABLE AS $$
  SELECT lower(coalesce(kind,'text')) = ANY (ARRAY[
    'text','string','textarea','longtext','richtext','html',
    'link','url','image','media','number','boolean','checkbox','repeater','list']) $$;

CREATE OR REPLACE FUNCTION cms_is_shared(field jsonb) RETURNS boolean
  LANGUAGE sql IMMUTABLE AS $$
  SELECT (field ? 'global_key' AND coalesce(field->>'global_key','') <> '')
      OR lower(coalesce(field->>'mode','page')) IN ('static','global','shared') $$;

CREATE OR REPLACE FUNCTION cms_is_editable(field jsonb) RETURNS boolean
  LANGUAGE sql IMMUTABLE AS $$
  SELECT cms_is_supported_kind(field->>'kind')
     AND NOT cms_is_shared(field)
     AND lower(coalesce(field->>'mode','page')) IN ('','page','content') $$;

-- Does a jsonb value match the field kind's expected JSON type?
CREATE OR REPLACE FUNCTION cms_valid_type(kind text, val jsonb) RETURNS boolean
  LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE
    WHEN val IS NULL OR jsonb_typeof(val) = 'null' THEN true
    WHEN lower(kind) = 'number' THEN jsonb_typeof(val) = 'number'
    WHEN lower(kind) IN ('boolean','checkbox') THEN jsonb_typeof(val) = 'boolean'
    WHEN lower(kind) IN ('repeater','list') THEN jsonb_typeof(val) IN ('array','object')
    WHEN lower(kind) IN ('text','string','textarea','longtext','html','richtext','link','url','image','media')
      THEN jsonb_typeof(val) = 'string'
    ELSE true END $$;

-- Resolve a field def from a page's template snapshot by key.
CREATE OR REPLACE FUNCTION cms_field_def(p_page_id integer, p_key text) RETURNS jsonb
  LANGUAGE sql STABLE AS $$
  SELECT f FROM module_pages mp
  CROSS JOIN LATERAL jsonb_array_elements(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) AS f
  WHERE mp.id = p_page_id AND f->>'key' = p_key
  LIMIT 1 $$;

CREATE OR REPLACE FUNCTION cms_is_archived(p_page_id integer) RETURNS boolean
  LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM module_pages mp LEFT JOIN pages lp ON lp.id = mp.legacy_page_id
    WHERE mp.id = p_page_id AND (mp.deleted_at IS NOT NULL OR lp.deleted_at IS NOT NULL)) $$;

-- ---- audit table (separate from the app's audit_log) ----------------
-- Records DB-role edits so an Adminer change is NEVER attributed to a CMS user.
CREATE TABLE IF NOT EXISTS cms_edit_audit (
  id          bigserial PRIMARY KEY,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  db_role     text        NOT NULL DEFAULT current_user,
  via_view    text        NOT NULL,
  page_id     integer     NOT NULL,
  field_key   text,
  old_value   jsonb,
  new_value   jsonb
);

-- ---- performance indexes (safe, additive) ---------------------------
CREATE INDEX IF NOT EXISTS cms_mp_module_active ON module_pages (module_name) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS cms_mp_updated ON module_pages (updated_at);

-- =====================================================================
-- 1. cms_01_modules  — one row per module with active page count
-- =====================================================================
CREATE OR REPLACE VIEW cms_01_modules AS
SELECT m.name AS module_name, m.label,
       (SELECT count(*) FROM module_pages mp WHERE mp.module_name = m.name AND mp.deleted_at IS NULL) AS active_pages,
       m.updated_at
FROM modules m ORDER BY m.name;

-- =====================================================================
-- 8. cms_08_page_fields — universal, one row per (page, field). EDITABLE.
--    Works even when pages have different field definitions.
-- =====================================================================
CREATE OR REPLACE VIEW cms_08_page_fields AS
SELECT mp.id AS page_id,
       mp.module_name,
       mp.title AS page_title,
       coalesce(f->>'section_id','') AS section_name,
       f->>'key'   AS field_key,
       f->>'label' AS field_label,
       lower(coalesce(f->>'kind','text')) AS field_kind,
       lower(coalesce(f->>'mode','page')) AS field_mode,
       (mp.values::jsonb -> (f->>'key'))  AS saved_value,
       (f->'default')                     AS default_value,
       CASE
         WHEN cms_is_shared(f) THEN (SELECT to_jsonb(sc.value) FROM shared_content sc
                                     WHERE sc.key = coalesce(nullif(f->>'global_key',''), f->>'key'))
         WHEN mp.values::jsonb ? (f->>'key') THEN mp.values::jsonb -> (f->>'key')
         ELSE f->'default'
       END AS effective_value,
       CASE
         WHEN cms_is_shared(f) THEN 'shared'
         WHEN mp.values::jsonb ? (f->>'key') THEN 'saved'
         WHEN f ? 'default' THEN 'default'
         ELSE 'empty'
       END AS value_source,
       cms_is_editable(f) AS editable,
       (mp.legacy_page_id IS NOT NULL AND lp.deleted_at IS NOT NULL) OR mp.deleted_at IS NOT NULL AS archived,
       mp.updated_at
FROM module_pages mp
LEFT JOIN pages lp ON lp.id = mp.legacy_page_id
CROSS JOIN LATERAL jsonb_array_elements(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) AS f
WHERE mp.deleted_at IS NULL
ORDER BY mp.id, section_name, field_key;

-- INSTEAD OF UPDATE: only `saved_value` is writable; everything validated.
CREATE OR REPLACE FUNCTION cms_tf_page_fields_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE fdef jsonb; cur jsonb; curr_updated timestamptz; newv jsonb;
BEGIN
  -- lock the page row first (serializes concurrent edits)
  SELECT mp.values::jsonb, mp.updated_at INTO cur, curr_updated
  FROM module_pages mp WHERE mp.id = NEW.page_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'cms: page % not found', NEW.page_id; END IF;
  IF cms_is_archived(NEW.page_id) THEN
    RAISE EXCEPTION 'cms: page % is archived and is read-only', NEW.page_id; END IF;
  -- optimistic concurrency: the row must not have changed since it was read
  IF OLD.updated_at IS DISTINCT FROM curr_updated THEN
    RAISE EXCEPTION 'cms: page % changed since you loaded it (reload)', NEW.page_id; END IF;
  fdef := cms_field_def(NEW.page_id, NEW.field_key);
  IF fdef IS NULL THEN RAISE EXCEPTION 'cms: unknown field % on page %', NEW.field_key, NEW.page_id; END IF;
  IF NOT cms_is_editable(fdef) THEN
    RAISE EXCEPTION 'cms: field % is shared/static/unsupported and cannot be edited', NEW.field_key; END IF;
  newv := NEW.saved_value;
  IF NOT cms_valid_type(fdef->>'kind', newv) THEN
    RAISE EXCEPTION 'cms: field % expects a % value', NEW.field_key, fdef->>'kind'; END IF;
  -- merge: set or clear the one key; preserve all other keys/types
  IF newv IS NULL OR jsonb_typeof(newv) = 'null' THEN
    UPDATE module_pages SET values = (cur - NEW.field_key)::json, updated_at = now() WHERE id = NEW.page_id;
  ELSE
    UPDATE module_pages SET values = jsonb_set(cur, ARRAY[NEW.field_key], newv, true)::json, updated_at = now()
    WHERE id = NEW.page_id;
  END IF;
  INSERT INTO cms_edit_audit(via_view, page_id, field_key, old_value, new_value)
    VALUES ('cms_08_page_fields', NEW.page_id, NEW.field_key, cur -> NEW.field_key, newv);
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS cms_trg_page_fields ON cms_08_page_fields;
CREATE TRIGGER cms_trg_page_fields INSTEAD OF UPDATE ON cms_08_page_fields
  FOR EACH ROW EXECUTE FUNCTION cms_tf_page_fields_update();

-- =====================================================================
-- Per-module page views (2..6): one row per page, editable `content` map.
-- content = jsonb of the page's EDITABLE field values (resolved). Editing it
-- in Adminer merges changed keys back into module_pages.values (validated).
-- Read-only metadata columns otherwise. No template HTML is loaded.
-- =====================================================================
CREATE OR REPLACE FUNCTION cms_page_content(p_values json, p_snapshot json) RETURNS jsonb
  LANGUAGE sql STABLE AS $$
  SELECT coalesce(jsonb_object_agg(f->>'key',
            CASE WHEN p_values::jsonb ? (f->>'key') THEN p_values::jsonb -> (f->>'key')
                 ELSE f->'default' END), '{}'::jsonb)
  FROM jsonb_array_elements(coalesce(p_snapshot::jsonb->'fields','[]'::jsonb)) AS f
  WHERE cms_is_editable(f) $$;

-- factory via a reusable view body per module (CREATE OR REPLACE VIEW per module)
CREATE OR REPLACE VIEW cms_02_category_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status,
         cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='category' AND mp.deleted_at IS NULL ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_03_solution_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status,
         cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='solution' AND mp.deleted_at IS NULL
    AND NOT cms_is_archived(mp.id) ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_04_property_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status,
         cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='properties' AND mp.deleted_at IS NULL ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_05_location_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status,
         cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name IN ('city','country','location') AND mp.deleted_at IS NULL ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_06_legal_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status,
         cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='legal' AND mp.deleted_at IS NULL ORDER BY mp.id;

-- Shared trigger for the per-module `content` editing.
CREATE OR REPLACE FUNCTION cms_tf_content_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE cur jsonb; curr_updated timestamptz; k text; v jsonb; fdef jsonb; merged jsonb; changed int := 0;
BEGIN
  SELECT mp.values::jsonb, mp.updated_at INTO cur, curr_updated FROM module_pages mp WHERE mp.id = OLD.id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'cms: page % not found', OLD.id; END IF;
  IF cms_is_archived(OLD.id) THEN RAISE EXCEPTION 'cms: page % is archived and is read-only', OLD.id; END IF;
  IF OLD.updated_at IS DISTINCT FROM curr_updated THEN
    RAISE EXCEPTION 'cms: page % changed since you loaded it (reload)', OLD.id; END IF;
  merged := cur;
  FOR k, v IN SELECT * FROM jsonb_each(coalesce(NEW.content,'{}'::jsonb)) LOOP
    -- only act on keys that actually changed vs current stored value
    IF (cur -> k) IS DISTINCT FROM v THEN
      fdef := cms_field_def(OLD.id, k);
      IF fdef IS NULL THEN RAISE EXCEPTION 'cms: unknown field % on page %', k, OLD.id; END IF;
      IF NOT cms_is_editable(fdef) THEN RAISE EXCEPTION 'cms: field % is shared/static/unsupported', k; END IF;
      IF NOT cms_valid_type(fdef->>'kind', v) THEN RAISE EXCEPTION 'cms: field % expects a % value', k, fdef->>'kind'; END IF;
      IF v IS NULL OR jsonb_typeof(v)='null' THEN merged := merged - k; ELSE merged := jsonb_set(merged, ARRAY[k], v, true); END IF;
      INSERT INTO cms_edit_audit(via_view, page_id, field_key, old_value, new_value) VALUES (TG_TABLE_NAME, OLD.id, k, cur -> k, v);
      changed := changed + 1;
    END IF;
  END LOOP;
  IF changed > 0 THEN
    UPDATE module_pages SET values = merged::json, updated_at = now(),
           title = coalesce(NEW.title, title), status = coalesce(NEW.status, status)
    WHERE id = OLD.id;
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS cms_trg_cat ON cms_02_category_pages;
CREATE TRIGGER cms_trg_cat INSTEAD OF UPDATE ON cms_02_category_pages FOR EACH ROW EXECUTE FUNCTION cms_tf_content_update();
DROP TRIGGER IF EXISTS cms_trg_sol ON cms_03_solution_pages;
CREATE TRIGGER cms_trg_sol INSTEAD OF UPDATE ON cms_03_solution_pages FOR EACH ROW EXECUTE FUNCTION cms_tf_content_update();
DROP TRIGGER IF EXISTS cms_trg_prop ON cms_04_property_pages;
CREATE TRIGGER cms_trg_prop INSTEAD OF UPDATE ON cms_04_property_pages FOR EACH ROW EXECUTE FUNCTION cms_tf_content_update();
DROP TRIGGER IF EXISTS cms_trg_loc ON cms_05_location_pages;
CREATE TRIGGER cms_trg_loc INSTEAD OF UPDATE ON cms_05_location_pages FOR EACH ROW EXECUTE FUNCTION cms_tf_content_update();
DROP TRIGGER IF EXISTS cms_trg_legal ON cms_06_legal_pages;
CREATE TRIGGER cms_trg_legal INSTEAD OF UPDATE ON cms_06_legal_pages FOR EACH ROW EXECUTE FUNCTION cms_tf_content_update();

-- =====================================================================
-- 7. cms_07_all_pages — READ-ONLY overview (one row per page)
-- =====================================================================
CREATE OR REPLACE VIEW cms_07_all_pages AS
SELECT mp.id AS page_id, mp.module_name, mp.title, mp.slug, mp.status,
       cms_is_archived(mp.id) AS archived,
       (mp.legacy_page_id IS NOT NULL) AS legacy_backed,
       jsonb_array_length(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) AS field_count,
       mp.updated_at
FROM module_pages mp WHERE mp.deleted_at IS NULL ORDER BY mp.module_name, mp.id;

-- =====================================================================
-- 9. cms_09_leads — enquiry list; only `status` is editable
-- =====================================================================
CREATE OR REPLACE VIEW cms_09_leads AS
SELECT l.id, l.name, l.email, l.phone, l.form_key AS form_source, l.source_path AS source_page,
       l.message, l.status, l.created_at
FROM lead_submissions l ORDER BY l.created_at DESC;

CREATE OR REPLACE FUNCTION cms_tf_leads_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NEW.status NOT IN ('new','contacted','qualified','won','lost','spam') THEN
      RAISE EXCEPTION 'cms: invalid lead status %', NEW.status; END IF;
    UPDATE lead_submissions SET status = NEW.status WHERE id = OLD.id;
    INSERT INTO cms_edit_audit(via_view, page_id, field_key, old_value, new_value)
      VALUES ('cms_09_leads', OLD.id, 'status', to_jsonb(OLD.status), to_jsonb(NEW.status));
  END IF;
  -- all other columns are preserved (original enquiry is immutable)
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS cms_trg_leads ON cms_09_leads;
CREATE TRIGGER cms_trg_leads INSTEAD OF UPDATE ON cms_09_leads FOR EACH ROW EXECUTE FUNCTION cms_tf_leads_update();

-- =====================================================================
-- Restricted editing role. Gets privileges on the VIEWS only; the
-- SECURITY DEFINER trigger functions perform base-table writes. No direct
-- write access to base tables is granted.
-- =====================================================================
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cms_editor') THEN
    CREATE ROLE cms_editor NOLOGIN;
  END IF;
END $$;

GRANT SELECT ON cms_01_modules, cms_07_all_pages TO cms_editor;        -- read-only
GRANT SELECT, UPDATE ON cms_02_category_pages, cms_03_solution_pages, cms_04_property_pages,
      cms_05_location_pages, cms_06_legal_pages, cms_08_page_fields, cms_09_leads TO cms_editor;
GRANT USAGE, SELECT ON SEQUENCE cms_edit_audit_id_seq TO cms_editor;
-- deliberately NO grants on module_pages / pages / lead_submissions / publications.

-- =====================================================================
-- Optional: generate a READ-ONLY named-column view for a module, with one
-- column per EDITABLE field key actually present in that module's pages.
-- Column names are DERIVED from template_snapshot (never invented). Returns
-- the DDL text; review it, then run it. Editing stays through cms_08 /
-- the per-module content views (which validate every write).
-- Example:  SELECT cms_generate_named_view('category','cms_category_named');
-- =====================================================================
CREATE OR REPLACE FUNCTION cms_generate_named_view(p_module text, p_view_name text)
  RETURNS text LANGUAGE plpgsql STABLE AS $$
DECLARE cols text; ddl text;
BEGIN
  SELECT string_agg(format('(mp.values::jsonb->>%L) AS %I', k, k), E',\n       ' ORDER BY k)
  INTO cols
  FROM (
    SELECT DISTINCT f->>'key' AS k
    FROM module_pages mp
    CROSS JOIN LATERAL jsonb_array_elements(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) f
    WHERE mp.module_name = p_module AND mp.deleted_at IS NULL AND cms_is_editable(f)
  ) keys;
  IF cols IS NULL THEN RAISE EXCEPTION 'cms: module % has no editable fields', p_module; END IF;
  ddl := format($f$CREATE OR REPLACE VIEW %I AS
SELECT mp.id, mp.title, mp.slug, mp.status,
       %s,
       mp.updated_at
FROM module_pages mp
WHERE mp.module_name = %L AND mp.deleted_at IS NULL
ORDER BY mp.id;$f$, p_view_name, cols, p_module);
  RETURN ddl;
END $$;
GRANT EXECUTE ON FUNCTION cms_generate_named_view(text, text) TO cms_editor;
