-- Read-only production audit for Workspace by Emlen.
-- Run in Adminer "SQL command" on the workspace database.
-- No DDL, data edits, secrets, or migrations.
SELECT version_num AS applied_alembic_revision
FROM public.alembic_version;

SELECT current_database() AS database_name,
       current_user AS role_name,
       current_setting('server_version') AS pg_version,
       pg_size_pretty(pg_database_size(current_database())) AS db_size,
       current_setting('max_connections') AS max_connections,
       current_setting('wal_level') AS wal_level;

SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls
FROM pg_roles WHERE rolname IN ('workspace', 'we_cms_viewer')
ORDER BY rolname;

SELECT expected.table_name, to_regclass('public.' || expected.table_name) IS NOT NULL AS exists_in_live_db
FROM (VALUES
 ('categories'), ('properties'), ('pages'), ('templates'),
 ('template_revisions'), ('publications'), ('lead_submissions'),
 ('shared_content'), ('audit_log')
) AS expected(table_name)
ORDER BY expected.table_name;

SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'pages'
  AND column_name IN ('category_id', 'template_id', 'deleted_at', 'status')
ORDER BY column_name;

SELECT indexname, tablename
FROM pg_indexes WHERE schemaname = 'public'
  AND (indexname IN ('ix_pages_template_id', 'ix_publications_page_id',
                    'ix_audit_log_actor_id', 'ix_pages_category_id')
       OR tablename IN ('categories', 'properties'))
ORDER BY tablename, indexname;

SELECT relname AS table_name,
       n_live_tup AS estimated_live_rows,
       n_dead_tup AS estimated_dead_rows,
       last_autovacuum, last_autoanalyze
FROM pg_stat_user_tables
WHERE schemaname = 'public'
ORDER BY n_dead_tup DESC, relname;

SELECT COUNT(*) AS total_connections,
       COUNT(*) FILTER (WHERE state = 'active') AS active_connections,
       COUNT(*) FILTER (WHERE state = 'idle in transaction') AS idle_in_txn_connections
FROM pg_stat_activity WHERE datname = current_database();
