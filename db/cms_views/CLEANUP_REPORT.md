# Old data / schema cleanup — inspection procedure (NO deletions)

Run these on the **isolated restore** to produce an exact candidate list with
dependencies. This inventories; it does **not** delete. Deletion requires a
synchronized encrypted backup, a verified offsite copy, a rollback rehearsal and
explicit approval, and must never touch the nine preserved legacy tables,
archived pages, or publication history. Never use `DROP SCHEMA ... CASCADE`.

```sql
-- 1. Legacy admin schema + its objects
SELECT n.nspname AS schema, c.relkind, c.relname
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'we_admin' ORDER BY c.relkind, c.relname;

-- 2. Old/stray views (anything not in the new cms_* set)
SELECT table_schema, table_name FROM information_schema.views
WHERE table_name NOT LIKE 'cms_%' ORDER BY 1,2;

-- 3. Dependencies of a candidate object (run before considering any drop)
SELECT dependent_ns.nspname, dependent.relname
FROM pg_depend d
JOIN pg_rewrite r ON r.oid = d.objid
JOIN pg_class dependent ON dependent.oid = r.ev_class
JOIN pg_namespace dependent_ns ON dependent_ns.oid = dependent.relnamespace
JOIN pg_class src ON src.oid = d.refobjid
WHERE src.relname = :candidate_name;

-- 4. Test/demo pages (review only — DO NOT auto-delete)
SELECT id, module_name, title, slug, status, updated_at
FROM module_pages
WHERE slug ~* '(test|demo|sample|dummy|lorem|placeholder)'
   OR title ~* '(test|demo|sample|dummy)'
ORDER BY module_name, id;

-- 5. Duplicate slugs (should be none; investigate any rows)
SELECT slug, count(*) FROM module_pages GROUP BY slug HAVING count(*) > 1;

-- 6. Orphan publications (page no longer present)
SELECT p.id, p.page_id, p.slug, p.version FROM module_publications p
LEFT JOIN module_pages mp ON mp.id = p.page_id WHERE mp.id IS NULL;
```

Output a report per candidate: object, type, size/row-count, dependents (query
3), and a recommendation (keep / review / propose-drop). **Protected, never a
candidate:** the nine legacy tables (`pages`, `templates`, `publications`,
`template_revisions`, `categories`, `shared_content`, `redirects`, `media`,
`properties`), any archived page (e.g. legacy id 81, *2 Person Office*), and all
publication history.
