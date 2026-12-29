-- =====================================================================
-- Rollback for 20261229_01_cms_views. Drops ONLY objects the UP script
-- created (all cms_* views incl. generated named views, all cms_* functions,
-- the audit table, the two indexes, and the cms_editor role). Touches NO CMS
-- content, legacy tables, publication history or URLs. Repeatable.
-- =====================================================================

-- Drop every cms_* view (numbered, content-map, and generated named views).
DO $$ DECLARE v record; BEGIN
  FOR v IN SELECT table_name FROM information_schema.views
           WHERE table_schema='public' AND table_name LIKE 'cms\_%' ESCAPE '\' LOOP
    EXECUTE format('DROP VIEW IF EXISTS %I CASCADE', v.table_name);
  END LOOP;
END $$;

-- Drop every cms_* function (triggers on the views are dropped with the views).
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT p.oid::regprocedure AS sig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
           WHERE n.nspname='public' AND p.proname LIKE 'cms\_%' ESCAPE '\' LOOP
    EXECUTE format('DROP FUNCTION IF EXISTS %s', r.sig);
  END LOOP;
END $$;

DROP TABLE IF EXISTS cms_edit_audit;
DROP INDEX IF EXISTS cms_mp_module_active;
DROP INDEX IF EXISTS cms_mp_updated;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cms_editor') THEN
    EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM cms_editor';
    EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM cms_editor';
    DROP ROLE cms_editor;
  END IF;
END $$;
