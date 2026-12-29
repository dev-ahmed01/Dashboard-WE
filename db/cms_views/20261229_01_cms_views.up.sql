-- =====================================================================
-- Workspace by Emlen — Adminer-friendly CMS views (migration UP)
-- Version: 20261229_01
--
-- Exposes existing CMS content (module_pages.values + template_snapshot,
-- shared_content, lead_submissions) as readable, editable rows/columns in
-- Adminer. No new content tables, no duplicated page content: edits flow back
-- into module_pages.values through INSTEAD OF UPDATE triggers that enforce the
-- application editor's safety rules. Run against an ISOLATED restore first.
-- Idempotent.
-- =====================================================================

-- ---- helper functions (pure metadata logic) ------------------------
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

CREATE OR REPLACE FUNCTION cms_field_def(p_page_id integer, p_key text) RETURNS jsonb
  LANGUAGE sql STABLE AS $$
  SELECT f FROM module_pages mp
  CROSS JOIN LATERAL jsonb_array_elements(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) AS f
  WHERE mp.id = p_page_id AND f->>'key' = p_key
  LIMIT 1 $$;

-- SECURITY DEFINER: this helper reads base tables and is referenced in view
-- WHERE clauses, where PostgreSQL would otherwise run it as the invoker (who
-- has no base-table privileges). Definer + fixed search_path lets the editing
-- role evaluate the views without any base-table grant.
CREATE OR REPLACE FUNCTION cms_is_archived(p_page_id integer) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT EXISTS (
    SELECT 1 FROM module_pages mp LEFT JOIN pages lp ON lp.id = mp.legacy_page_id
    WHERE mp.id = p_page_id AND (mp.deleted_at IS NOT NULL OR lp.deleted_at IS NOT NULL)) $$;

-- ---- audit table: records the real DB LOGIN identity (session_user), never
--      the SECURITY DEFINER function owner, and never a CMS user. ----------
CREATE TABLE IF NOT EXISTS cms_edit_audit (
  id          bigserial PRIMARY KEY,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  db_role     text        NOT NULL DEFAULT session_user,
  via_view    text        NOT NULL,
  page_id     integer     NOT NULL,
  field_key   text,
  old_value   jsonb,
  new_value   jsonb
);

CREATE INDEX IF NOT EXISTS cms_mp_module_active ON module_pages (module_name) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS cms_mp_updated ON module_pages (updated_at);

-- =====================================================================
-- 1. cms_01_modules (read-only)
-- =====================================================================
CREATE OR REPLACE VIEW cms_01_modules AS
SELECT m.name AS module_name, m.label,
       (SELECT count(*) FROM module_pages mp WHERE mp.module_name = m.name AND mp.deleted_at IS NULL) AS active_pages,
       m.updated_at
FROM modules m ORDER BY m.name;

-- =====================================================================
-- 8. cms_08_page_fields — universal, one row per (page, field). EDITABLE
--    (only saved_value). Row/field identity + metadata are read-only.
-- =====================================================================
CREATE OR REPLACE VIEW cms_08_page_fields AS
SELECT mp.id AS page_id, mp.module_name, mp.title AS page_title,
       coalesce(f->>'section_id','') AS section_name,
       f->>'key' AS field_key, f->>'label' AS field_label,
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

CREATE OR REPLACE FUNCTION cms_tf_page_fields_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE fdef jsonb; cur jsonb; curr_updated timestamptz; newv jsonb;
BEGIN
  -- row + field identity and all derived/metadata columns are read-only
  IF NEW.page_id IS DISTINCT FROM OLD.page_id OR NEW.field_key IS DISTINCT FROM OLD.field_key THEN
    RAISE EXCEPTION 'cms: row/field identity cannot be changed'; END IF;
  IF NEW.module_name IS DISTINCT FROM OLD.module_name OR NEW.page_title IS DISTINCT FROM OLD.page_title
     OR NEW.section_name IS DISTINCT FROM OLD.section_name OR NEW.field_label IS DISTINCT FROM OLD.field_label
     OR NEW.field_kind IS DISTINCT FROM OLD.field_kind OR NEW.field_mode IS DISTINCT FROM OLD.field_mode
     OR NEW.default_value IS DISTINCT FROM OLD.default_value OR NEW.value_source IS DISTINCT FROM OLD.value_source
     OR NEW.editable IS DISTINCT FROM OLD.editable OR NEW.archived IS DISTINCT FROM OLD.archived THEN
    RAISE EXCEPTION 'cms: only saved_value is editable on this view'; END IF;
  IF NEW.saved_value IS NOT DISTINCT FROM OLD.saved_value THEN RETURN NEW; END IF;  -- nothing changed
  SELECT mp.values::jsonb, mp.updated_at INTO cur, curr_updated
  FROM module_pages mp WHERE mp.id = NEW.page_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'cms: page % not found', NEW.page_id; END IF;
  IF cms_is_archived(NEW.page_id) THEN RAISE EXCEPTION 'cms: page % is archived and is read-only', NEW.page_id; END IF;
  IF OLD.updated_at IS DISTINCT FROM curr_updated THEN
    RAISE EXCEPTION 'cms: page % changed since you loaded it (reload)', NEW.page_id; END IF;
  fdef := cms_field_def(NEW.page_id, NEW.field_key);
  IF fdef IS NULL THEN RAISE EXCEPTION 'cms: unknown field % on page %', NEW.field_key, NEW.page_id; END IF;
  IF NOT cms_is_editable(fdef) THEN RAISE EXCEPTION 'cms: field % is shared/static/unsupported and cannot be edited', NEW.field_key; END IF;
  newv := NEW.saved_value;
  IF NOT cms_valid_type(fdef->>'kind', newv) THEN RAISE EXCEPTION 'cms: field % expects a % value', NEW.field_key, fdef->>'kind'; END IF;
  IF newv IS NULL OR jsonb_typeof(newv) = 'null' THEN
    UPDATE module_pages SET values = (cur - NEW.field_key)::json, updated_at = now() WHERE id = NEW.page_id;
  ELSE
    UPDATE module_pages SET values = jsonb_set(cur, ARRAY[NEW.field_key], newv, true)::json, updated_at = now() WHERE id = NEW.page_id;
  END IF;
  INSERT INTO cms_edit_audit(db_role, via_view, page_id, field_key, old_value, new_value)
    VALUES (session_user, 'cms_08_page_fields', NEW.page_id, NEW.field_key, cur -> NEW.field_key, newv);
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS cms_trg_page_fields ON cms_08_page_fields;
CREATE TRIGGER cms_trg_page_fields INSTEAD OF UPDATE ON cms_08_page_fields
  FOR EACH ROW EXECUTE FUNCTION cms_tf_page_fields_update();

-- =====================================================================
-- Per-module content-map views (2..6): one row per page, editable `content`
-- (jsonb of the page's EDITABLE field values). Metadata columns are read-only.
-- =====================================================================
CREATE OR REPLACE FUNCTION cms_page_content(p_values json, p_snapshot json) RETURNS jsonb
  LANGUAGE sql STABLE AS $$
  SELECT coalesce(jsonb_object_agg(f->>'key',
            CASE WHEN p_values::jsonb ? (f->>'key') THEN p_values::jsonb -> (f->>'key')
                 ELSE f->'default' END), '{}'::jsonb)
  FROM jsonb_array_elements(coalesce(p_snapshot::jsonb->'fields','[]'::jsonb)) AS f
  WHERE cms_is_editable(f) $$;

CREATE OR REPLACE VIEW cms_02_category_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status, cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='category' AND mp.deleted_at IS NULL AND NOT cms_is_archived(mp.id) ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_03_solution_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status, cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='solution' AND mp.deleted_at IS NULL AND NOT cms_is_archived(mp.id) ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_04_property_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status, cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='properties' AND mp.deleted_at IS NULL AND NOT cms_is_archived(mp.id) ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_05_location_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status, cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name IN ('city','country','location') AND mp.deleted_at IS NULL AND NOT cms_is_archived(mp.id) ORDER BY mp.id;
CREATE OR REPLACE VIEW cms_06_legal_pages AS
  SELECT mp.id, mp.title, mp.slug, mp.status, cms_page_content(mp.values, mp.template_snapshot) AS content,
         (mp.seo::jsonb->>'title') AS seo_title, mp.updated_at
  FROM module_pages mp WHERE mp.module_name='legal' AND mp.deleted_at IS NULL AND NOT cms_is_archived(mp.id) ORDER BY mp.id;

-- Content-map trigger: persist ONLY keys the user explicitly changed
-- (NEW.content vs OLD.content), never copy unsaved defaults; metadata read-only.
CREATE OR REPLACE FUNCTION cms_tf_content_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE cur jsonb; curr_updated timestamptz; k text; v jsonb; fdef jsonb; merged jsonb; changed int := 0;
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id THEN RAISE EXCEPTION 'cms: row identity (id) cannot change'; END IF;
  IF NEW.title IS DISTINCT FROM OLD.title OR NEW.slug IS DISTINCT FROM OLD.slug
     OR NEW.status IS DISTINCT FROM OLD.status OR NEW.seo_title IS DISTINCT FROM OLD.seo_title THEN
    RAISE EXCEPTION 'cms: title/slug/status/seo are read-only here (edit content only)'; END IF;
  IF NEW.content IS NOT DISTINCT FROM OLD.content THEN RETURN NEW; END IF;
  SELECT mp.values::jsonb, mp.updated_at INTO cur, curr_updated FROM module_pages mp WHERE mp.id = OLD.id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'cms: page % not found', OLD.id; END IF;
  IF cms_is_archived(OLD.id) THEN RAISE EXCEPTION 'cms: page % is archived and is read-only', OLD.id; END IF;
  IF OLD.updated_at IS DISTINCT FROM curr_updated THEN RAISE EXCEPTION 'cms: page % changed since you loaded it (reload)', OLD.id; END IF;
  merged := cur;
  FOR k, v IN SELECT * FROM jsonb_each(coalesce(NEW.content,'{}'::jsonb)) LOOP
    -- only persist fields whose value the user actually changed vs what was shown
    IF v IS DISTINCT FROM (OLD.content -> k) THEN
      fdef := cms_field_def(OLD.id, k);
      IF fdef IS NULL THEN RAISE EXCEPTION 'cms: unknown field % on page %', k, OLD.id; END IF;
      IF NOT cms_is_editable(fdef) THEN RAISE EXCEPTION 'cms: field % is shared/static/unsupported', k; END IF;
      IF NOT cms_valid_type(fdef->>'kind', v) THEN RAISE EXCEPTION 'cms: field % expects a % value', k, fdef->>'kind'; END IF;
      IF v IS NULL OR jsonb_typeof(v)='null' THEN merged := merged - k; ELSE merged := jsonb_set(merged, ARRAY[k], v, true); END IF;
      INSERT INTO cms_edit_audit(db_role, via_view, page_id, field_key, old_value, new_value)
        VALUES (session_user, TG_TABLE_NAME, OLD.id, k, cur -> k, v);
      changed := changed + 1;
    END IF;
  END LOOP;
  IF changed > 0 THEN UPDATE module_pages SET values = merged::json, updated_at = now() WHERE id = OLD.id; END IF;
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
-- Named-column EDITABLE views: one typed column per editable field, built
-- from the REAL template fields. Generic trigger does typed, validated,
-- partial updates; identity + metadata columns are read-only; unsaved
-- template defaults are never persisted (columns show saved value or NULL).
-- =====================================================================
CREATE OR REPLACE FUNCTION cms_tf_named_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE newj jsonb; oldj jsonb; pid int; cur jsonb; curr_updated timestamptz;
        k text; nv jsonb; ov jsonb; fdef jsonb; merged jsonb; changed int := 0;
        meta text[] := ARRAY['id','title','slug','status','updated_at'];
BEGIN
  newj := to_jsonb(NEW); oldj := to_jsonb(OLD);
  pid := (oldj->>'id')::int;
  IF (newj->>'id') IS DISTINCT FROM (oldj->>'id') THEN RAISE EXCEPTION 'cms: row identity (id) cannot change'; END IF;
  IF (newj->>'title') IS DISTINCT FROM (oldj->>'title') THEN RAISE EXCEPTION 'cms: title is read-only here'; END IF;
  IF (newj->>'slug') IS DISTINCT FROM (oldj->>'slug') THEN RAISE EXCEPTION 'cms: slug is read-only here'; END IF;
  IF (newj->>'status') IS DISTINCT FROM (oldj->>'status') THEN RAISE EXCEPTION 'cms: status is read-only here'; END IF;
  SELECT mp.values::jsonb, mp.updated_at INTO cur, curr_updated FROM module_pages mp WHERE mp.id = pid FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'cms: page % not found', pid; END IF;
  IF cms_is_archived(pid) THEN RAISE EXCEPTION 'cms: page % is archived and is read-only', pid; END IF;
  IF (oldj->>'updated_at')::timestamptz IS DISTINCT FROM curr_updated THEN
    RAISE EXCEPTION 'cms: page % changed since you loaded it (reload)', pid; END IF;
  merged := cur;
  FOR k IN SELECT jsonb_object_keys(newj) LOOP
    CONTINUE WHEN k = ANY (meta);
    nv := newj->k; ov := oldj->k;
    CONTINUE WHEN nv IS NOT DISTINCT FROM ov;   -- only columns the user changed
    fdef := cms_field_def(pid, k);
    IF fdef IS NULL THEN RAISE EXCEPTION 'cms: unknown field %', k; END IF;
    IF NOT cms_is_editable(fdef) THEN RAISE EXCEPTION 'cms: field % is shared/static/unsupported', k; END IF;
    IF NOT cms_valid_type(fdef->>'kind', nv) THEN RAISE EXCEPTION 'cms: field % expects a % value', k, fdef->>'kind'; END IF;
    IF nv IS NULL OR jsonb_typeof(nv)='null' THEN merged := merged - k; ELSE merged := jsonb_set(merged, ARRAY[k], nv, true); END IF;
    INSERT INTO cms_edit_audit(db_role, via_view, page_id, field_key, old_value, new_value)
      VALUES (session_user, TG_TABLE_NAME, pid, k, cur -> k, nv);
    changed := changed + 1;
  END LOOP;
  IF changed > 0 THEN UPDATE module_pages SET values = merged::json, updated_at = now() WHERE id = pid; END IF;
  RETURN NEW;
END $$;

-- Build (or rebuild) an editable named-column view for a module. Columns are
-- derived from the module's EDITABLE template fields, typed by kind.
CREATE OR REPLACE FUNCTION cms_build_named_view(p_module text, p_view text) RETURNS void
  LANGUAGE plpgsql AS $build$
DECLARE cols text; ddl text;
BEGIN
  SELECT string_agg(
    CASE lower(kind)
      WHEN 'number' THEN format('CASE WHEN jsonb_typeof(mp.values::jsonb->%L)=''number'' THEN (mp.values::jsonb->>%L)::numeric END AS %I', k, k, k)
      WHEN 'boolean' THEN format('CASE WHEN mp.values::jsonb->>%L IN (''true'',''false'') THEN (mp.values::jsonb->>%L)::boolean END AS %I', k, k, k)
      WHEN 'checkbox' THEN format('CASE WHEN mp.values::jsonb->>%L IN (''true'',''false'') THEN (mp.values::jsonb->>%L)::boolean END AS %I', k, k, k)
      WHEN 'repeater' THEN format('(mp.values::jsonb->%L) AS %I', k, k)
      WHEN 'list' THEN format('(mp.values::jsonb->%L) AS %I', k, k)
      ELSE format('(mp.values::jsonb->>%L) AS %I', k, k)
    END, E',\n       ' ORDER BY k)
  INTO cols
  FROM (SELECT DISTINCT f->>'key' AS k, lower(coalesce(f->>'kind','text')) AS kind
        FROM module_pages mp
        CROSS JOIN LATERAL jsonb_array_elements(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) f
        WHERE mp.module_name = p_module AND mp.deleted_at IS NULL AND cms_is_editable(f)) keys;
  IF cols IS NULL THEN RAISE EXCEPTION 'cms: module % has no editable fields', p_module; END IF;
  ddl := format('CREATE OR REPLACE VIEW %I AS
SELECT mp.id, mp.title, mp.slug, mp.status,
       %s,
       mp.updated_at
FROM module_pages mp
WHERE mp.module_name = %L AND mp.deleted_at IS NULL AND NOT cms_is_archived(mp.id)
ORDER BY mp.id;', p_view, cols, p_module);
  EXECUTE ddl;
  EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I', 'trg_' || p_view, p_view);
  EXECUTE format('CREATE TRIGGER %I INSTEAD OF UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION cms_tf_named_update()', 'trg_' || p_view, p_view);
  EXECUTE format('GRANT SELECT, UPDATE ON %I TO cms_editor', p_view);
END $build$;

-- =====================================================================
-- 7. cms_07_all_pages (read-only)  9. cms_09_leads (status-only)
-- =====================================================================
CREATE OR REPLACE VIEW cms_07_all_pages AS
SELECT mp.id AS page_id, mp.module_name, mp.title, mp.slug, mp.status,
       cms_is_archived(mp.id) AS archived, (mp.legacy_page_id IS NOT NULL) AS legacy_backed,
       jsonb_array_length(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) AS field_count,
       mp.updated_at
FROM module_pages mp WHERE mp.deleted_at IS NULL ORDER BY mp.module_name, mp.id;

CREATE OR REPLACE VIEW cms_09_leads AS
SELECT l.id, l.name, l.email, l.phone, l.form_key AS form_source, l.source_path AS source_page,
       l.message, l.status, l.created_at
FROM lead_submissions l ORDER BY l.created_at DESC;

CREATE OR REPLACE FUNCTION cms_tf_leads_update() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
  -- every lead column except status is immutable (preserve the enquiry)
  IF NEW.id IS DISTINCT FROM OLD.id OR NEW.name IS DISTINCT FROM OLD.name OR NEW.email IS DISTINCT FROM OLD.email
     OR NEW.phone IS DISTINCT FROM OLD.phone OR NEW.form_source IS DISTINCT FROM OLD.form_source
     OR NEW.source_page IS DISTINCT FROM OLD.source_page OR NEW.message IS DISTINCT FROM OLD.message
     OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'cms: only lead status may be changed'; END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NEW.status NOT IN ('new','contacted','qualified','closed','spam') THEN
      RAISE EXCEPTION 'cms: invalid lead status %', NEW.status; END IF;
    UPDATE lead_submissions SET status = NEW.status WHERE id = OLD.id;
    INSERT INTO cms_edit_audit(db_role, via_view, page_id, field_key, old_value, new_value)
      VALUES (session_user, 'cms_09_leads', OLD.id, 'status', to_jsonb(OLD.status), to_jsonb(NEW.status));
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS cms_trg_leads ON cms_09_leads;
CREATE TRIGGER cms_trg_leads INSTEAD OF UPDATE ON cms_09_leads FOR EACH ROW EXECUTE FUNCTION cms_tf_leads_update();

-- =====================================================================
-- Restricted editing role + security hardening
-- =====================================================================
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cms_editor') THEN CREATE ROLE cms_editor NOLOGIN; END IF;
END $$;

-- Remove the implicit PUBLIC EXECUTE on every cms_* function (hardening).
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT p.oid::regprocedure AS sig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
           WHERE n.nspname='public' AND p.proname LIKE 'cms\_%' ESCAPE '\' LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', r.sig);
  END LOOP;
END $$;

-- Build the named-column editable views for every module that has editable fields.
DO $$ DECLARE m text; BEGIN
  FOR m IN SELECT DISTINCT mp.module_name FROM module_pages mp
           CROSS JOIN LATERAL jsonb_array_elements(coalesce(mp.template_snapshot::jsonb->'fields','[]'::jsonb)) f
           WHERE mp.deleted_at IS NULL AND cms_is_editable(f) LOOP
    PERFORM cms_build_named_view(m, 'cms_' || m || '_pages');
  END LOOP;
END $$;

GRANT SELECT ON cms_01_modules, cms_07_all_pages TO cms_editor;        -- read-only
GRANT SELECT, UPDATE ON cms_02_category_pages, cms_03_solution_pages, cms_04_property_pages,
      cms_05_location_pages, cms_06_legal_pages, cms_08_page_fields, cms_09_leads TO cms_editor;
GRANT USAGE, SELECT ON SEQUENCE cms_edit_audit_id_seq TO cms_editor;
-- Named views (cms_<module>_pages) were granted to cms_editor as they were built.
-- NO privileges on base tables (module_pages/pages/lead_submissions/publications).

-- PostgreSQL checks EXECUTE on functions used inside a view against the
-- invoker (not the view owner), so the read-helpers referenced in view
-- definitions must be executable by the editing role. Trigger functions
-- (SECURITY DEFINER, fired internally) and the admin build/generate functions
-- stay PUBLIC-revoked and are NOT granted to cms_editor.
GRANT EXECUTE ON FUNCTION cms_is_supported_kind(text), cms_is_shared(jsonb),
      cms_is_editable(jsonb), cms_is_archived(integer), cms_page_content(json, json) TO cms_editor;
