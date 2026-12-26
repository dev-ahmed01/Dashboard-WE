<?php
/**
 * Workspace by Emlen: module navigation for Adminer 6.x.
 * Load via /var/www/html/plugins-enabled/we-cms-navigation.php.
 * Menu items point to read-only SQL views; no connection secrets are stored.
 */
class WeCmsNavigation extends Adminer\Plugin
{
    public function navigation($missing)
    {
        if ($missing || Adminer\JUSH !== 'pgsql'
            || ($_GET['db'] ?? '') !== 'workspace'
            || ($_GET['pgsql'] ?? '') !== 'workspace-emlen-production-db-1') {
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
        echo '<div class="we-cms-menu"><h3>Pages by module</h3><ul>';
        foreach ($menu as $label => $view) {
            $href = Adminer\ME . 'select=' . Adminer\url_escape($view);
            echo '<li><a href="' . Adminer\h($href) . '">' . Adminer\h($label) . '</a></li>';
        }
        echo '</ul><h3>Master templates</h3><ul>';
        $url = Adminer\ME . 'select=we_cms_99_template_library';
        echo '<li><a href="' . Adminer\h($url) . '">Templates library</a></li>';
        echo '</ul>';

        // From schema revision 0008 onward, dynamically-created categories
        // automatically appear and filter the original pages table.
        if (Adminer\get_val("SELECT to_regclass('public.categories')::text")) {
            $rows = Adminer\get_rows("SELECT id, name FROM public.categories "
                . "WHERE deleted_at IS NULL AND status = 'active' "
                . "ORDER BY position, name LIMIT 500");
            if ($rows) {
                echo '<h3>Content categories</h3><ul>';
                foreach ($rows as $row) {
                    $href = Adminer\ME . 'select=pages'
                        . Adminer\where_link(0, 'category_id', (string) $row['id']);
                    echo '<li><a href="' . Adminer\h($href) . '">'
                        . Adminer\h($row['name']) . '</a></li>';
                }
                echo '</ul>';
            }
        }
        echo '</div>';
    }
}

return new WeCmsNavigation();
