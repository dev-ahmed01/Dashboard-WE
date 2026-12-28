"""Presentation views must be lossless, read-only and function-driven."""
from types import SimpleNamespace

import pytest

from app.adminer_views import (
    CORE, SINGLETONS, OLD_VIEWS, _col, _display_label, _legacy_columns,
    _wide_view, _other_view, _lit,
)
from app.models import ModulePage


def _page():
    return ModulePage(
        id=32, module_name='category', title='Managed Office',
        slug='managed-office', status='draft',
        values={'section_1_field_2': 'Updated real headline',
                '__design': {'wide': True}},
        template_snapshot={
            'sections': [{'id': 'section_1', 'name': 'Hero'}],
            'fields': [
                {'key': 'section_1_field_2', 'section_id': 'section_1',
                 'label': 'Main headline', 'kind': 'text',
                 'default': 'Original approved headline', 'mode': 'page'},
                {'key': 'section_1_field_3', 'section_id': 'section_1',
                 'label': 'H1 heading: Original copy', 'kind': 'text',
                 'default': 'Original copy', 'mode': 'static'},
            ],
        },
    )


def test_legacy_fields_project_by_actual_page_key_and_section():
    page = _page()
    cols = _legacy_columns(page)
    assert cols['hero_main_headline'] == 'section_1_field_2'
    assert cols['hero_h1_heading'] == 'section_1_field_3'
    assert cols['unmapped_design'] == '__design'

    definition = SimpleNamespace(admin_form=[
        {'name': 'hero_heading', 'label': 'Hero heading', 'type': 'text'}])
    sql = _wide_view('category', definition, [page])
    assert 'CREATE VIEW we_admin."category"' in sql
    assert 'p.updated_at' in sql
    assert 'section_1_field_2' in sql
    assert 'hero_main_headline' in sql
    assert 'Original approved headline' not in sql  # values come from saved DB
    assert 'p."values"::jsonb AS raw_saved_values' in sql
    assert sql.index('p.updated_at') < sql.index('hero_main_headline')


def test_function_field_names_are_first_class_columns_even_without_pages():
    module = SimpleNamespace(admin_form=[
        {'name': 'new_we_field', 'label': 'New WE field'}])
    sql = _wide_view('category', module, [])
    assert 'new_we_field' in sql
    assert "p.\"values\"::jsonb->>'new_we_field'" in sql


def test_modules_are_fixed_and_error_is_hidden_not_deleted():
    assert dict(CORE)['category'] == 'category'
    assert SINGLETONS == ('home', 'enquiries', 'solution_archive', 'property_archive')
    assert '98_indexed_fields' in OLD_VIEWS and '99_leads' in OLD_VIEWS
    fake = {name: SimpleNamespace(admin_form=[
        {'name': 'hero_heading', 'label': 'Hero'}]) for name in SINGLETONS}
    sql = _other_view(fake)
    assert 'CREATE VIEW we_admin.other_modules' in sql
    assert sql.count('home_hero_heading') == 1
    assert "WHERE m.name IN (" in sql
    assert "error" not in sql.lower()
    assert 'FROM public.modules m' in sql
    assert 'p."values"' in sql


def test_long_identifiers_are_stable_and_sql_literals_are_escaped():
    title = 'Hero ' + ('very long section label ' * 9)
    col = _col(title)
    assert len(col.encode()) <= 55
    assert col == _col(title)
    assert _lit("value'); DROP TABLE pages; --") == "'value''); DROP TABLE pages; --'"
    assert _display_label('H1 heading: Original very long page headline') == 'H1 heading'


def test_manifest_fields_cannot_shadow_metadata_columns():
    """Legal uses a field named 'title'; it must not duplicate p.title."""
    module = SimpleNamespace(admin_form=[
        {'name': 'title', 'label': 'Document title', 'type': 'text'},
        {'name': 'status', 'label': 'Status', 'type': 'text'},
        {'name': 'updated_at', 'label': 'Custom updated at', 'type': 'text'},
        {'name': 'seo', 'label': 'SEO', 'type': 'text'},
        {'name': 'raw_saved_values', 'label': 'Raw values', 'type': 'text'},
        {'name': 'link', 'label': 'Link', 'type': 'text'},
    ])
    sql = _wide_view('legal', module, [])
    assert 'p.title,' in sql
    assert ' AS "field_title"' in sql
    assert ' AS "field_status"' in sql
    assert ' AS "field_updated_at"' in sql
    assert ' AS "field_seo"' in sql
    assert ' AS "field_raw_saved_values"' in sql
    assert ' AS "link"' in sql
    assert ' AS "title"' not in sql
    assert """p."values"::jsonb->>'title' AS "field_title" """ .strip() in sql
    assert """p."values"::jsonb->>'status' AS "field_status" """ .strip() in sql
