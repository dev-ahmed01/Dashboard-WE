-- =====================================================================
-- Rollback for 20261229_01_cms_views. Drops ONLY the objects the UP script
-- created (views, trigger functions, helper functions, audit table, indexes,
-- role grants + role). Touches NO CMS content, legacy tables, publication
-- history or URLs. Safe to run repeatedly.
-- =====================================================================
DROP TRIGGER IF EXISTS cms_trg_page_fields ON cms_08_page_fields;
DROP TRIGGER IF EXISTS cms_trg_cat ON cms_02_category_pages;
DROP TRIGGER IF EXISTS cms_trg_sol ON cms_03_solution_pages;
DROP TRIGGER IF EXISTS cms_trg_prop ON cms_04_property_pages;
DROP TRIGGER IF EXISTS cms_trg_loc ON cms_05_location_pages;
DROP TRIGGER IF EXISTS cms_trg_legal ON cms_06_legal_pages;
DROP TRIGGER IF EXISTS cms_trg_leads ON cms_09_leads;

DROP VIEW IF EXISTS cms_01_modules, cms_02_category_pages, cms_03_solution_pages,
  cms_04_property_pages, cms_05_location_pages, cms_06_legal_pages,
  cms_07_all_pages, cms_08_page_fields, cms_09_leads;

DROP FUNCTION IF EXISTS cms_generate_named_view(text, text);
DROP FUNCTION IF EXISTS cms_tf_page_fields_update();
DROP FUNCTION IF EXISTS cms_tf_content_update();
DROP FUNCTION IF EXISTS cms_tf_leads_update();
DROP FUNCTION IF EXISTS cms_page_content(json, json);
DROP FUNCTION IF EXISTS cms_field_def(integer, text);
DROP FUNCTION IF EXISTS cms_is_archived(integer);
DROP FUNCTION IF EXISTS cms_is_editable(jsonb);
DROP FUNCTION IF EXISTS cms_is_shared(jsonb);
DROP FUNCTION IF EXISTS cms_is_supported_kind(text);
DROP FUNCTION IF EXISTS cms_valid_type(text, jsonb);

-- audit table is new (no CMS data); drop on rollback
DROP TABLE IF EXISTS cms_edit_audit;

DROP INDEX IF EXISTS cms_mp_module_active;
DROP INDEX IF EXISTS cms_mp_updated;

-- role: revoke all grants, then drop (only if it exists and owns nothing else)
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cms_editor') THEN
    EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM cms_editor';
    EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM cms_editor';
    DROP ROLE cms_editor;
  END IF;
END $$;
