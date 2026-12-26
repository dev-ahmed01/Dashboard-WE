<?php
/**
 * Workspace by Emlen Adminer 6.x navigation.
 *
 * Module views are read-only only when accessed by a SELECT-only PostgreSQL
 * role. This plugin changes presentation, NOT database permissions.
 */
class WeCmsNavigation extends Adminer\Plugin
{
    private function isWorkspace(): bool
    {
        return Adminer\JUSH === 'pgsql'
            && ($_GET['db'] ?? '') === 'workspace'
            && ($_GET['pgsql'] ?? '') === 'workspace-emlen-production-db-1';
    }

    public function navigation($missing)
    {
        if ($missing || !$this->isWorkspace()) {
            return;
        }

        $menu = [
            'Category pages' => 'we_cms_01_category_pages',
            'Solution pages' => 'we_cms_02_solution_pages',
            'Property pages' => 'we_cms_03_property_pages',
            'Location pages' => 'we_cms_04_location_pages',
            'Legal pages' => 'we_cms_05_legal_pages',
            'All pages' => 'we_cms_90_all_pages',
        ];

        echo '<nav aria-label="CMS modules" class="we-cms-menu">';
        echo '<h3>Pages by module</h3><ul>';
        foreach ($menu as $label => $view) {
            $url = Adminer\ME . 'select=' . Adminer\url_escape($view);
            echo '<li><a href="' . Adminer\h($url) . '">' . Adminer\h($label) . '</a></li>';
        }
        echo '</ul><h3>Templates</h3><ul>';
        $url = Adminer\ME . 'select=we_cms_99_template_library';
        echo '<li><a href="' . Adminer\h($url) . '">Template library</a></li></ul>';

        // Content categories are only available after migration 0008.
        if (Adminer\get_val("SELECT to_regclass('public.categories')::text")) {
            $rows = Adminer\get_rows(
                "SELECT id, name FROM public.categories "
                . "WHERE deleted_at IS NULL AND status = 'active' "
                . "ORDER BY position, name LIMIT 500"
            );
            if ($rows) {
                echo '<h3>Content categories</h3><ul>';
                foreach ($rows as $row) {
                    $url = Adminer\ME . 'select=pages'
                        . Adminer\where_link(0, 'category_id', (string) $row['id']);
                    echo '<li><a href="' . Adminer\h($url) . '">'
                        . Adminer\h($row['name']) . '</a></li>';
                }
                echo '</ul>';
            }
        }
        echo '</nav>';
    }

    /**
     * Only collapse the normal table listing on the Workspace connection.
     * It remains available to DB administrators under <details>.
     * No authorisation policy is derived from this visual change.
     */
    public function tablesPrint($tables)
    {
        if (!$this->isWorkspace()) {
            return null; // Keep stock Adminer navigation for other databases.
        }
        echo '<details class="we-db-advanced"><summary>Advanced database objects</summary>';
        echo '<ul id="tables">';
        foreach ($tables as $key => $table) {
            $name = is_string($key) ? $key : ($table['Name'] ?? '');
            if ($name === '') {
                continue;
            }
            $url = Adminer\ME . 'select=' . Adminer\url_escape($name);
            echo '<li><a href="' . Adminer\h($url) . '">'
                . Adminer\h($name) . '</a></li>';
        }
        echo '</ul></details>';
        return true;
    }
}
return new WeCmsNavigation();
