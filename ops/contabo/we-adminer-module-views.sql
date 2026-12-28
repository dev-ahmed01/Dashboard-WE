-- Workspace by Emlen: ONLY the Adminer presentation schema is changed.
-- No production pages, module values, publications, lead data or CMS schema is modified.
-- Existing we_admin presentation views are recreated atomically, WITHOUT CASCADE.
-- All 11 WE module records are shown as wide columns; saved legacy keys are
-- shown individually in the indexed field detail view. Leads sorts last.
-- Clicking an Open fields URL filters the indexed detail view for that record.
BEGIN;
DO $we_admin_guard$
BEGIN
  IF current_database() <> 'workspace_module_candidate_20261228' THEN
    RAISE EXCEPTION 'Wrong database: %', current_database();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.alembic_version WHERE version_num='0012') THEN
    RAISE EXCEPTION 'Module migration 0012 is required';
  END IF;
  IF (SELECT count(*) FROM public.modules WHERE name IN ('category', 'solution', 'properties', 'city', 'country', 'home', 'legal', 'enquiries', 'property_archive', 'solution_archive', 'error')) <> 11 THEN
    RAISE EXCEPTION 'Expected 11 WE definitions in public.modules';
  END IF;
END $we_admin_guard$;

CREATE SCHEMA IF NOT EXISTS we_admin;
-- Only our prior presentation VIEWS are dropped; never tables or data.
DROP VIEW IF EXISTS we_admin."00_modules",
  we_admin."01_category",
  we_admin."02_solution",
  we_admin."03_property",
  we_admin."04_city",
  we_admin."05_country",
  we_admin."06_home",
  we_admin."07_legal",
  we_admin."08_enquiries",
  we_admin."09_property_archive",
  we_admin."10_solution_archive",
  we_admin."11_error",
  we_admin."98_indexed_fields",
  we_admin."99_leads",
  we_admin."modules",
  we_admin."category",
  we_admin."solution",
  we_admin."property",
  we_admin."leads";

CREATE VIEW we_admin."00_modules" AS
SELECT m.id, m.name AS module, m.label,
  jsonb_array_length(COALESCE(m.admin_form::jsonb,'[]'::jsonb)) AS declared_fields,
  (SELECT count(*) FROM public.module_pages p WHERE p.module_name=m.name AND p.deleted_at IS NULL) AS records,
  m.updated_at
FROM public.modules m;

-- Category: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."01_category" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=category') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'benefits_eyebrow' AS "benefits_eyebrow",
  p."values"::jsonb ->> 'benefits_row' AS "benefits_row",
  p."values"::jsonb ->> 'consultation_banner' AS "consultation_banner",
  p."values"::jsonb ->> 'consultation_offer_ticket' AS "consultation_offer_ticket",
  p."values"::jsonb ->> 'enquiry_value' AS "enquiry_value",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'hero_intro' AS "hero_intro",
  p."values"::jsonb ->> 'locations' AS "locations",
  p."values"::jsonb ->> 'steps' AS "steps",
  p."values"::jsonb ->> 'testimonial' AS "testimonial"
FROM public.module_pages p
WHERE p.module_name = 'category' AND p.deleted_at IS NULL;

-- Solution: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."02_solution" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=solution') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'benefits_row' AS "benefits_row",
  p."values"::jsonb ->> 'faqs' AS "faqs",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'hero_offer_ticket' AS "hero_offer_ticket",
  p."values"::jsonb ->> 'options' AS "options",
  p."values"::jsonb ->> 'steps' AS "steps",
  p."values"::jsonb ->> 'values' AS "values",
  p."values"::jsonb ->> 'values_heading' AS "values_heading"
FROM public.module_pages p
WHERE p.module_name = 'solution' AND p.deleted_at IS NULL;

-- Properties: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."03_property" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=properties') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'about_body' AS "about_body",
  p."values"::jsonb ->> 'about_heading' AS "about_heading",
  p."values"::jsonb ->> 'amenity' AS "amenity",
  p."values"::jsonb ->> 'hero_address' AS "hero_address",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'highlight' AS "highlight",
  p."values"::jsonb ->> 'map_embed' AS "map_embed",
  p."values"::jsonb ->> 'room' AS "room"
FROM public.module_pages p
WHERE p.module_name = 'properties' AND p.deleted_at IS NULL;

-- City: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."04_city" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=city') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'category' AS "category",
  p."values"::jsonb ->> 'hero_collage_image' AS "hero_collage_image",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'hero_intro' AS "hero_intro",
  p."values"::jsonb ->> 'location' AS "location",
  p."values"::jsonb ->> 'testimonial' AS "testimonial"
FROM public.module_pages p
WHERE p.module_name = 'city' AND p.deleted_at IS NULL;

-- Country: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."05_country" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=country') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'benefits' AS "benefits",
  p."values"::jsonb ->> 'benefits_heading' AS "benefits_heading",
  p."values"::jsonb ->> 'city' AS "city",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading"
FROM public.module_pages p
WHERE p.module_name = 'country' AND p.deleted_at IS NULL;

-- Home: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."06_home" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=home') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'amenity' AS "amenity",
  p."values"::jsonb ->> 'clientele_logo' AS "clientele_logo",
  p."values"::jsonb ->> 'findfit' AS "findfit",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'hero_heading_accent' AS "hero_heading_accent",
  p."values"::jsonb ->> 'hero_subtitle' AS "hero_subtitle",
  p."values"::jsonb ->> 'hero_wordmask' AS "hero_wordmask",
  p."values"::jsonb ->> 'section_heading' AS "section_heading",
  p."values"::jsonb ->> 'stories_quote' AS "stories_quote"
FROM public.module_pages p
WHERE p.module_name = 'home' AND p.deleted_at IS NULL;

-- Legal: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."07_legal" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=legal') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'link' AS "link",
  p."values"::jsonb ->> 'list' AS "list",
  p."values"::jsonb ->> 'paragraph' AS "paragraph",
  p."values"::jsonb ->> 'section_heading' AS "section_heading",
  p."values"::jsonb ->> 'subheading' AS "subheading",
  p."values"::jsonb ->> 'title' AS "field_title",
  p."values"::jsonb ->> 'updated_line' AS "updated_line"
FROM public.module_pages p
WHERE p.module_name = 'legal' AND p.deleted_at IS NULL;

-- Enquiries: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."08_enquiries" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=enquiries') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'about_block' AS "about_block",
  p."values"::jsonb ->> 'clientele_logo' AS "clientele_logo",
  p."values"::jsonb ->> 'faqs' AS "faqs",
  p."values"::jsonb ->> 'form_consent_checkbox' AS "form_consent_checkbox",
  p."values"::jsonb ->> 'form_field' AS "form_field",
  p."values"::jsonb ->> 'form_heading' AS "form_heading",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading"
FROM public.module_pages p
WHERE p.module_name = 'enquiries' AND p.deleted_at IS NULL;

-- Property Archive: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."09_property_archive" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=property_archive') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'callback_field' AS "callback_field",
  p."values"::jsonb ->> 'country_group_heading' AS "country_group_heading",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'hero_intro' AS "hero_intro",
  p."values"::jsonb ->> 'listing' AS "listing"
FROM public.module_pages p
WHERE p.module_name = 'property_archive' AND p.deleted_at IS NULL;

-- Solution Archive: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."10_solution_archive" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=solution_archive') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'catalogue' AS "catalogue",
  p."values"::jsonb ->> 'cta_heading' AS "cta_heading",
  p."values"::jsonb ->> 'hero_heading' AS "hero_heading",
  p."values"::jsonb ->> 'hero_subcopy' AS "hero_subcopy"
FROM public.module_pages p
WHERE p.module_name = 'solution_archive' AND p.deleted_at IS NULL;

-- Error: one row per saved record; selected fields become named columns.
CREATE VIEW we_admin."11_error" AS
SELECT p.id AS record_id, p.title, p.slug, p.status,
  ('https://db.workspacebyemlen.co.uk/?pgsql=workspace-emlen-production-db-1&username=workspace&db=workspace_module_candidate_20261228&ns=we_admin&select=98_indexed_fields&where[0][col]=record_id&where[0][val]=' || p.id::text || '&where[1][col]=module&where[1][val]=error') AS open_fields,
  p.legacy_page_id, p."values"::jsonb AS saved_fields,
  p.seo::jsonb AS seo,
  p.updated_at,
  p."values"::jsonb ->> 'heading' AS "heading",
  p."values"::jsonb ->> 'message' AS "message"
FROM public.module_pages p
WHERE p.module_name = 'error' AND p.deleted_at IS NULL;

-- Searchable row/column detail for EVERY saved field (legacy and modern).
-- Template-declared keys with no saved value are shown as NOT_SAVED, never fabricated.
-- Data stored outside values (e.g. static template HTML) is not represented as a saved field.
CREATE VIEW we_admin."98_indexed_fields" AS
WITH records AS (
 SELECT p.id AS record_id, p.module_name AS module, p.title,
   p.legacy_page_id, COALESCE(p."values"::jsonb, '{}'::jsonb) AS saved,
   CASE WHEN jsonb_typeof(p.template_snapshot::jsonb->'fields')='array'
     THEN p.template_snapshot::jsonb->'fields' ELSE '[]'::jsonb END AS legacy_definitions,
   CASE WHEN jsonb_typeof(m.admin_form::jsonb)='array'
     THEN m.admin_form::jsonb ELSE '[]'::jsonb END AS module_definitions
 FROM public.module_pages p LEFT JOIN public.modules m ON m.name=p.module_name
 WHERE p.deleted_at IS NULL
),
definitions AS (
 SELECT r.record_id, r.module, r.title, r.saved,
   f.ordinality::integer AS field_index,
   COALESCE(NULLIF(f.value->>'key',''), NULLIF(f.value->>'name','')) AS field_key,
   COALESCE(NULLIF(f.value->>'label',''), f.value->>'key', f.value->>'name') AS field_label,
   COALESCE(f.value->>'kind', f.value->>'type', 'text') AS field_type,
   COALESCE(f.value->>'default',f.value->>'value') AS template_hint
 FROM records r
 CROSS JOIN LATERAL jsonb_array_elements(
   CASE WHEN r.legacy_page_id IS NOT NULL AND jsonb_array_length(r.legacy_definitions)>0
     THEN r.legacy_definitions ELSE r.module_definitions END
 ) WITH ORDINALITY AS f(value,ordinality)
 WHERE COALESCE(NULLIF(f.value->>'key',''), NULLIF(f.value->>'name','')) IS NOT NULL
),
stored_extras AS (
 SELECT r.module, r.record_id, r.title,
  (100000 + row_number() OVER (PARTITION BY r.record_id ORDER BY kv.key))::integer AS field_index,
  kv.key AS field_key, kv.key AS field_label,
  'saved_extra'::text AS field_type, NULL::text AS template_hint,
  kv.value AS saved_value
 FROM records r CROSS JOIN LATERAL jsonb_each(r.saved) AS kv(key,value)
 WHERE NOT EXISTS (SELECT 1 FROM definitions d WHERE d.record_id=r.record_id AND d.field_key=kv.key)
)
SELECT d.module, d.record_id, d.title, d.field_index,
  d.field_label, d.field_key, d.field_type,
  (d.saved->d.field_key) AS saved_value,
  CASE WHEN d.saved ? d.field_key THEN 'saved' ELSE 'NOT_SAVED' END AS value_status,
  d.template_hint
FROM definitions d
UNION ALL
SELECT e.module, e.record_id, e.title, e.field_index,
  e.field_label, e.field_key, e.field_type,
  e.saved_value, 'saved'::text, e.template_hint
FROM stored_extras e;

CREATE VIEW we_admin."99_leads" AS
SELECT l.id, l.created_at, l.status, l.form_key, l.source_path,
 l.name, l.email, l.phone, l.message, l.fields::jsonb AS additional_fields
FROM public.lead_submissions l;

COMMIT;

-- Check counts. Modules 11, pages 82, leads currently 0.
SELECT 'modules' AS view_name, count(*) AS rows FROM we_admin."00_modules"
UNION ALL SELECT 'category',count(*) FROM we_admin."01_category"
UNION ALL SELECT 'solution',count(*) FROM we_admin."02_solution"
UNION ALL SELECT 'property',count(*) FROM we_admin."03_property"
UNION ALL SELECT 'city',count(*) FROM we_admin."04_city"
UNION ALL SELECT 'country',count(*) FROM we_admin."05_country"
UNION ALL SELECT 'home',count(*) FROM we_admin."06_home"
UNION ALL SELECT 'legal',count(*) FROM we_admin."07_legal"
UNION ALL SELECT 'enquiries',count(*) FROM we_admin."08_enquiries"
UNION ALL SELECT 'property_archive',count(*) FROM we_admin."09_property_archive"
UNION ALL SELECT 'solution_archive',count(*) FROM we_admin."10_solution_archive"
UNION ALL SELECT 'error',count(*) FROM we_admin."11_error"
UNION ALL SELECT 'indexed_field_rows',count(*) FROM we_admin."98_indexed_fields"
UNION ALL SELECT 'leads',count(*) FROM we_admin."99_leads"
ORDER BY view_name;
