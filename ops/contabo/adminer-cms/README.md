# Workspace by Emlen — Adminer CMS navigation

Adds a **Pages by module** menu and **Master templates / Templates library** link to the existing Adminer 6.x interface. Clicking a module opens its existing page rows, not copies. Modules are Category, Solution, Property, Location, and Legal, plus All pages. When database migration 0008 is actually deployed, the plugin also lists dynamically created categories and filters pages.category_id.

## Important distinctions

- This is an **Adminer read/view layer**, not the public website or CMS editor. It does **not** create, update, delete, migrate, or publish pages.
- It works with the live workspace database shown in the screenshots (including pre-0008 deployments). It groups existing pages by their linked templates.category to match CMS moduleOfCategory() logic. The Property group does not include independent properties rows introduced in migration 0007; those remain in the normal table browser if that migration is present.
- The live schema has no reliable is_master column. The templates view therefore shows the **full active template library**, with approved/version fields. Do not treat all listed templates as canonical master templates.
- Adminer provides powerful database write operations outside these views. Require authentication, ideally MFA, and least-privilege PostgreSQL credentials; avoid Permanent login.

## Deploy on the existing Contabo VPS

### 1. Download the files

Copy this directory to `/home/deploy/adminer-secure/cms-navigation`, or download the exact files from the reviewed branch. Do not paste credentials into these files.

### 2. Create the views

Visit `https://db.workspacebyemlen.co.uk`, log into PostgreSQL server `workspace-emlen-production-db-1` with database `workspace`, choose **SQL command**, and execute `views.sql`. This only uses CREATE OR REPLACE VIEW in its own `we_cms_` namespace; no base tables, records, or migrations are changed.

Verify with:

```sql
SELECT viewname FROM pg_views
WHERE schemaname = 'public' AND viewname LIKE 'we_cms_%'
ORDER BY viewname;
```

There should be seven views. Before installing the plugin, you can still click these views in the ordinary left Adminer table list and browse their rows.

### 3. Install the menu plugin

The official Adminer Docker image loads custom plugins from `/var/www/html/plugins-enabled/` (Docker Hub's official Adminer image documentation).

```bash
# From the directory containing we-cms-navigation.php:
php -l we-cms-navigation.php
docker cp we-cms-navigation.php adminer:/var/www/html/plugins-enabled/we-cms-navigation.php
docker restart adminer
```

Reconnect to the workspace database in Adminer. The side menu displays Pages by module and Master templates. If migration 0008 exists, it also displays Content categories. Other databases on the same Adminer container retain standard navigation.

For a **permanent** deployment across container recreation, retain the plugin file on the host and add this extra bind mount to your existing Adminer service:

```text
-v /home/deploy/adminer-secure/cms-navigation/we-cms-navigation.php:/var/www/html/plugins-enabled/we-cms-navigation.php:ro
```

Do not replace your existing Caddy or Docker Compose stacks. Confirm all current Adminer mounts (including the patched 6.3.4 PHP file), networks, and restart settings before recreating it.

### 4. Check that it works

- Category pages: Pages whose templates are in the category page module.
- Solution pages: Solution and Sub-solution.
- Property, Location, Legal: Matching template categories.
- All pages: Every page row.
- Templates library: Every active template, with approval/version.
- Content categories: Appears only once migration 0008 has been deployed; no automatic schema migrations.

A page shown here is not proof it was published to the public website.

## Rollback

The plugin changes only Adminer navigation. Remove `/var/www/html/plugins-enabled/we-cms-navigation.php` (or remove its mount) and restart **only** Adminer. Leave the views in place unless you have confirmed no one depends on them; `DROP VIEW` only the exact `we_cms_` views if needed. Never drop the base pages/templates/categories tables.
