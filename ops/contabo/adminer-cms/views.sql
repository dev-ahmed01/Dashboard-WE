-- Workspace by Emlen: read-only Adminer page/module views.
-- No base tables or page rows are changed. Designed for schema 0005+.
-- Install while connected to the workspace PostgreSQL database.
BEGIN;

CREATE OR REPLACE VIEW public.we_cms_01_category_pages AS
SELECT p.id, p.title, p.slug, p.status, t.name AS template_name,
       t.category AS template_category, p.updated_at
FROM public.pages p JOIN public.templates t ON t.id = p.template_id
WHERE t.category NOT IN ('Solution', 'Sub-solution', 'Property', 'Location', 'Legal');

CREATE OR REPLACE VIEW public.we_cms_02_solution_pages AS
SELECT p.id, p.title, p.slug, p.status, t.name AS template_name,
       t.category AS template_category, p.updated_at
FROM public.pages p JOIN public.templates t ON t.id = p.template_id
WHERE t.category IN ('Solution', 'Sub-solution');

CREATE OR REPLACE VIEW public.we_cms_03_property_pages AS
SELECT p.id, p.title, p.slug, p.status, t.name AS template_name,
       t.category AS template_category, p.updated_at
FROM public.pages p JOIN public.templates t ON t.id = p.template_id
WHERE t.category = 'Property';

CREATE OR REPLACE VIEW public.we_cms_04_location_pages AS
SELECT p.id, p.title, p.slug, p.status, t.name AS template_name,
       t.category AS template_category, p.updated_at
FROM public.pages p JOIN public.templates t ON t.id = p.template_id
WHERE t.category = 'Location';

CREATE OR REPLACE VIEW public.we_cms_05_legal_pages AS
SELECT p.id, p.title, p.slug, p.status, t.name AS template_name,
       t.category AS template_category, p.updated_at
FROM public.pages p JOIN public.templates t ON t.id = p.template_id
WHERE t.category = 'Legal';

CREATE OR REPLACE VIEW public.we_cms_90_all_pages AS
SELECT p.id, p.title, p.slug, p.status, t.name AS template_name,
       t.category AS template_category, p.updated_at
FROM public.pages p JOIN public.templates t ON t.id = p.template_id;

-- No is_master flag exists. This is the full active template library.
CREATE OR REPLACE VIEW public.we_cms_99_template_library AS
SELECT id, name, category, approved, version, created_at
FROM public.templates
WHERE COALESCE(is_deleted, FALSE) = FALSE;

COMMIT;
