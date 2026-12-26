-- Workspace by Emlen / PostgreSQL 16 — RESTRICTED Adminer viewer.
-- Run manually, once, as a DBA in database "workspace", AFTER views.sql.
-- Does not change the running app user, tables, API, or migrations.
-- Role starts NOLOGIN; set its password interactively with psql before LOGIN.
-- It can SELECT ONLY the seven metadata-oriented we_cms_* views.
-- The original "workspace" account remains unchanged for the current app.
BEGIN;
DO $role$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'we_cms_viewer') THEN
        RAISE EXCEPTION 'Role we_cms_viewer exists: inspect privileges before changing it';
    END IF;
    CREATE ROLE we_cms_viewer
        NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION
        NOBYPASSRLS NOINHERIT CONNECTION LIMIT 5;
END
$role$;

GRANT CONNECT ON DATABASE workspace TO we_cms_viewer;
GRANT USAGE ON SCHEMA public TO we_cms_viewer;
GRANT SELECT ON
    public.we_cms_01_category_pages,
    public.we_cms_02_solution_pages,
    public.we_cms_03_property_pages,
    public.we_cms_04_location_pages,
    public.we_cms_05_legal_pages,
    public.we_cms_90_all_pages,
    public.we_cms_99_template_library
TO we_cms_viewer;

ALTER ROLE we_cms_viewer SET default_transaction_read_only = on;
ALTER ROLE we_cms_viewer SET statement_timeout = '15s';
ALTER ROLE we_cms_viewer SET idle_in_transaction_session_timeout = '60s';
COMMIT;

-- Then use the VPS terminal (interactive; password not printed or logged):
-- docker exec -it workspace-emlen-production-db-1 psql -U workspace -d workspace
-- Inside psql: \password we_cms_viewer
-- After setting the password: ALTER ROLE we_cms_viewer LOGIN;
-- Finally: \q
--
-- Test with the new username in Adminer. Attempting to update a page or
-- SELECT from public.users should fail with permission denied.
-- NEVER use this login for app DATABASE_URL or Alembic migrations.
