-- Read-only Adminer workspace, independent of the live CMS tables.
-- Choose schema "we_admin" in Adminer to see only Modules, Category,
-- Solution, Property and Leads. Adminer orders entries alphabetically.
-- These views DO NOT create extra content, copy records or change permissions.
-- Schema 0012 remains unchanged. Re-runnable without dropping any tables.
BEGIN;
DO $we_admin_guard$
BEGIN
  IF current_database() <> 'workspace_module_candidate_20261228' THEN
    RAISE EXCEPTION 'Refusing to modify the wrong database: %', current_database();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.alembic_version WHERE version_num = '0012') THEN
    RAISE EXCEPTION 'Module schema 0012 not present';
  END IF;
END $we_admin_guard$;

CREATE SCHEMA IF NOT EXISTS we_admin;

CREATE OR REPLACE VIEW we_admin.modules AS
SELECT m.id, m.name AS module, m.label,
       'public.module_pages'::text AS content_storage,
       jsonb_array_length(COALESCE(m.admin_form::jsonb, '[]'::jsonb)) AS defined_fields,
       (SELECT COUNT(*) FROM public.module_pages p
        WHERE p.module_name = m.name AND p.deleted_at IS NULL) AS saved_records,
       m.updated_at
FROM public.modules m;

-- category: each named WE field is shown as a separate *view column*.
-- Source of truth remains module_pages.values; legacy field keys are preserved
-- in saved_fields and are editable through the original approved page editor.
CREATE OR REPLACE VIEW we_admin.category AS
SELECT p.id, p.title, p.slug, p.status, p.legacy_page_id,
       p."values"::jsonb AS saved_fields,
       p.seo::jsonb AS seo,
       p."values"::jsonb ->> 'benefits_eyebrow' AS benefits_eyebrow,
       p."values"::jsonb ->> 'benefits_row' AS benefits_row,
       p."values"::jsonb ->> 'consultation_banner' AS consultation_banner,
       p."values"::jsonb ->> 'consultation_offer_ticket' AS consultation_offer_ticket,
       p."values"::jsonb ->> 'hero_heading' AS hero_heading,
       p."values"::jsonb ->> 'hero_intro' AS hero_intro,
       p."values"::jsonb -> 'enquiry_value' AS enquiry_value,
       p."values"::jsonb -> 'locations' AS locations,
       p."values"::jsonb -> 'steps' AS steps,
       p."values"::jsonb -> 'testimonial' AS testimonial,
       p.updated_at
FROM public.module_pages p
WHERE p.module_name = 'category' AND p.deleted_at IS NULL;

-- solution: each named WE field is shown as a separate *view column*.
-- Source of truth remains module_pages.values; legacy field keys are preserved
-- in saved_fields and are editable through the original approved page editor.
CREATE OR REPLACE VIEW we_admin.solution AS
SELECT p.id, p.title, p.slug, p.status, p.legacy_page_id,
       p."values"::jsonb AS saved_fields,
       p.seo::jsonb AS seo,
       p."values"::jsonb ->> 'benefits_row' AS benefits_row,
       p."values"::jsonb ->> 'hero_heading' AS hero_heading,
       p."values"::jsonb ->> 'hero_offer_ticket' AS hero_offer_ticket,
       p."values"::jsonb ->> 'values_heading' AS values_heading,
       p."values"::jsonb -> 'faqs' AS faqs,
       p."values"::jsonb -> 'options' AS options,
       p."values"::jsonb -> 'steps' AS steps,
       p."values"::jsonb -> 'values' AS values_section,
       p.updated_at
FROM public.module_pages p
WHERE p.module_name = 'solution' AND p.deleted_at IS NULL;

-- property: each named WE field is shown as a separate *view column*.
-- Source of truth remains module_pages.values; legacy field keys are preserved
-- in saved_fields and are editable through the original approved page editor.
CREATE OR REPLACE VIEW we_admin.property AS
SELECT p.id, p.title, p.slug, p.status, p.legacy_page_id,
       p."values"::jsonb AS saved_fields,
       p.seo::jsonb AS seo,
       p."values"::jsonb ->> 'about_body' AS about_body,
       p."values"::jsonb ->> 'about_heading' AS about_heading,
       p."values"::jsonb ->> 'hero_address' AS hero_address,
       p."values"::jsonb ->> 'hero_heading' AS hero_heading,
       p."values"::jsonb ->> 'map_embed' AS map_embed,
       p."values"::jsonb -> 'amenity' AS amenity,
       p."values"::jsonb -> 'highlight' AS highlight,
       p."values"::jsonb -> 'room' AS room,
       p.updated_at
FROM public.module_pages p
WHERE p.module_name = 'properties' AND p.deleted_at IS NULL;

-- Leads are stored once in the existing real lead_submissions table.
-- This view does not expose them publicly; Adminer access requires DB login.
CREATE OR REPLACE VIEW we_admin.leads AS
SELECT id, created_at, status, form_key, source_path,
       name, email, phone, message, fields::jsonb AS additional_fields
FROM public.lead_submissions;

COMMIT;

-- Quick non-destructive cross-checks for the Adminer workspace.
SELECT 'modules' AS name, count(*) AS rows FROM we_admin.modules
UNION ALL SELECT 'category', count(*) FROM we_admin.category
UNION ALL SELECT 'solution', count(*) FROM we_admin.solution
UNION ALL SELECT 'property', count(*) FROM we_admin.property
UNION ALL SELECT 'leads', count(*) FROM we_admin.leads
ORDER BY name;
