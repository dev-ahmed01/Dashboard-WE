"""Safe, generated Adminer views for WE function-defined modules.

Source rows remain in public.module_pages; this module creates only read-only
we_admin presentation views. A legacy field is projected using that *page's*
own template key, never by guessing a conversion to WE ADMIN_FORM names.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from typing import Any

from sqlalchemy import select, text
from .models import Module, ModulePage

CORE = (('category', 'category'), ('solution', 'solution'),
        ('properties', 'property'), ('city', 'city'),
        ('country', 'country'), ('legal', 'legal'))
SINGLETONS = ('home', 'enquiries', 'solution_archive', 'property_archive')
MAX_COLUMNS = 900  # PostgreSQL max is 1600; leave headroom for system fields.
# View metadata columns already exist and must never be shadowed by
# function-file field names (for example, legal.ADMIN_FORM has "title").
RESERVED_VIEW_COLUMNS = frozenset({
    'record_id', 'title', 'slug', 'status', 'updated_at',
    'raw_saved_values', 'seo', 'legacy_page_id',
})
OLD_VIEWS = (
    '00_modules', '01_category', '02_solution', '03_property', '04_city',
    '05_country', '06_home', '07_legal', '08_enquiries',
    '09_property_archive', '10_solution_archive', '11_error',
    '98_indexed_fields', '99_leads', 'modules', 'category', 'solution',
    'property', 'leads', 'city', 'country', 'home', 'legal',
    'enquiries', 'error', 'property_archive', 'solution_archive',
    'other_modules',
)


def _q(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _lit(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _slug(value: Any) -> str:
    clean = unicodedata.normalize('NFKD', str(value or ''))
    clean = clean.encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'_+', '_', re.sub(r'[^a-z0-9]+', '_', clean.lower())).strip('_') or 'field'


def _col(value: str) -> str:
    candidate = _slug(value)
    if len(candidate.encode()) > 55:
        candidate = candidate[:46].rstrip('_') + '_' + hashlib.sha256(candidate.encode()).hexdigest()[:8]
    return candidate


def _display_label(raw: Any) -> str:
    s = str(raw or '').strip()
    if ':' in s:
        prefix = s.split(':', 1)[0].strip()
        # The HTML extractor puts page-specific copy in generic labels.
        # Keep the field name stable when the actual headline changes.
        if prefix.lower() in ('h1 heading', 'h2 heading', 'h3 heading',
            'h4 heading', 'h5 heading', 'h6 heading', 'paragraph',
            'list item', 'text', 'button text', 'button link',
            'link destination', 'review quote', 'image', 'label',
            'attribution', 'icon', 'svg icon'):
            s = prefix
    return s or 'Field'


def _legacy_columns(page: ModulePage) -> dict[str, str]:
    """Descriptive column -> exact original storage key for this one page."""
    snap = page.template_snapshot or {}
    sections = {str(s.get('id')): str(s.get('name') or s.get('id') or 'Section')
                for s in (snap.get('sections') or []) if isinstance(s, dict)}
    seen: dict[str, int] = defaultdict(int)
    result: dict[str, str] = {}
    for field in (snap.get('fields') or []):
        if not isinstance(field, dict) or not isinstance(field.get('key'), str):
            continue
        key = field['key']
        section = sections.get(str(field.get('section_id')), str(field.get('section_id') or 'Page'))
        base = _col(section + '_' + _display_label(field.get('label') or key))
        seen[base] += 1
        alias = base if seen[base] == 1 else _col(base + '_' + str(seen[base]))
        if alias in result and result[alias] != key:
            alias = _col(alias + '_' + hashlib.sha256(key.encode()).hexdigest()[:6])
        result[alias] = key
    for key in sorted((page.values or {})):
        if key not in result.values():
            alias = _col('unmapped_' + key)
            if alias in result and result[alias] != key:
                alias = _col(alias + '_' + hashlib.sha256(key.encode()).hexdigest()[:6])
            result[alias] = key
    return result


def _legacy_expr(key: str) -> str:
    # Actual saved override or the template's actual displayed default.
    arr = ("CASE WHEN jsonb_typeof(p.template_snapshot::jsonb->'fields')='array' "
           "THEN p.template_snapshot::jsonb->'fields' ELSE '[]'::jsonb END")
    default = ("(SELECT f.entry->>'default' FROM jsonb_array_elements(" + arr +
               ") AS f(entry) WHERE f.entry->>'key'=" + _lit(key) + " LIMIT 1)")
    return 'COALESCE(p."values"::jsonb->>' + _lit(key) + ',' + default + ')'


def _wide_view(view: str, module: Module | None, pages: list[ModulePage]) -> str:
    manifest = [x for x in ((module.admin_form or []) if module else [])
                if isinstance(x, dict) and isinstance(x.get('name'), str)]
    columns: dict[str, dict[int, str]] = {}
    # View column alias -> exact WE function-file storage key.
    # Renaming a column must not change which JSON key is read.
    defined: dict[str, str] = {}
    for field in manifest:
        key = field['name']
        ident = _col(key)
        if ident in RESERVED_VIEW_COLUMNS:
            ident = _col('field_' + ident)
        if ident in columns or ident in RESERVED_VIEW_COLUMNS:
            raise ValueError('Duplicate WE module field alias: ' + ident)
        columns[ident] = {}
        defined[ident] = key
    for page in pages:
        for alias, key in _legacy_columns(page).items():
            if alias in RESERVED_VIEW_COLUMNS or alias in columns and alias in defined:
                alias = _col('legacy_' + alias)
            if alias in RESERVED_VIEW_COLUMNS:
                raise ValueError('Legacy field shadows metadata: ' + alias)
            columns.setdefault(alias, {})[page.id] = key
    if len(columns) > MAX_COLUMNS:
        raise ValueError(f'{view}: {len(columns)} columns exceed {MAX_COLUMNS}; no changes made')
    selected = ['p.id AS record_id', 'p.title', 'p.slug', 'p.status', 'p.updated_at']
    for alias, page_keys in columns.items():
        cases = [f'WHEN {page_id} THEN {_legacy_expr(key)}'
                 for page_id, key in sorted(page_keys.items())]
        default = ('p."values"::jsonb->>' + _lit(defined[alias])) if alias in defined else 'NULL'
        expr = f'CASE p.id {" ".join(cases)} ELSE {default} END' if cases else default
        selected.append(expr + ' AS ' + _q(alias))
    selected += ['p."values"::jsonb AS raw_saved_values',
                 'p.seo::jsonb AS seo', 'p.legacy_page_id']
    module_name = next(mod for mod, result_view in CORE if result_view == view)
    return (f'CREATE VIEW we_admin.{_q(view)} AS\nSELECT ' + ',\n  '.join(selected) +
            '\nFROM public.module_pages p WHERE p.module_name=' + _lit(module_name) +
            ' AND p.deleted_at IS NULL OFFSET 0')


def _other_view(modules: dict[str, Module]) -> str:
    # Exactly four static module rows; no artificial page rows are inserted.
    names: list[tuple[str, str, str]] = []
    used: set[str] = set()
    for name in SINGLETONS:
        for f in ((modules[name].admin_form or []) if name in modules else []):
            field = f.get('name') if isinstance(f, dict) else None
            if isinstance(field, str):
                alias = _col(name + '_' + field)
                if alias not in used:
                    names.append((alias, name, field))
                    used.add(alias)
    cols = ['m.name AS module', 'm.label AS page', 'p.id AS record_id',
            "COALESCE(p.status,'static') AS status", 'p.updated_at']
    for alias, owner, field in names:
        cols.append('CASE WHEN m.name=' + _lit(owner) +
                    ' THEN p."values"::jsonb->>' + _lit(field) + ' END AS ' + _q(alias))
    cols += ['p."values"::jsonb AS raw_saved_values',
             'm.admin_form::jsonb AS field_definitions']
    return ('CREATE VIEW we_admin.other_modules AS\nSELECT ' + ',\n  '.join(cols) +
            '\nFROM public.modules m LEFT JOIN LATERAL '
            '(SELECT p.* FROM public.module_pages p WHERE p.module_name=m.name '
            'AND p.deleted_at IS NULL ORDER BY p.id LIMIT 1) p ON TRUE '
            'WHERE m.name IN (' + ','.join(map(_lit, SINGLETONS)) + ')')


def refresh(db) -> dict[str, int]:
    """Refresh only presentation views in one DB transaction, if PostgreSQL."""
    if db.get_bind().dialect.name != 'postgresql':
        return {}
    database = db.execute(text('SELECT current_database()')).scalar_one()
    if database != 'workspace_module_candidate_20261228':
        return {}  # Never alter the original workspace schema.
    db.execute(text('SELECT pg_advisory_xact_lock(20261228, 8138)'))
    mods = {m.name: m for m in db.scalars(select(Module)).all()}
    if not all(name in mods for name in [*(m for m, _ in CORE), *SINGLETONS]):
        return {}  # Don't rebuild from an incomplete manifest.
    pages: dict[str, list[ModulePage]] = defaultdict(list)
    for page in db.scalars(select(ModulePage).where(ModulePage.deleted_at.is_(None))):
        pages[page.module_name].append(page)
    for name in SINGLETONS:
        if len(pages[name]) > 1:
            raise ValueError(f'{name}: several static records exist; cannot silently hide one')
    statements = [_wide_view(view, mods.get(mod), pages[mod]) for mod, view in CORE]
    statements.append(_other_view(mods))
    statements.append('CREATE VIEW we_admin.leads AS SELECT id, created_at, status, '
                      'form_key, source_path, name, email, phone, message, '
                      'fields::jsonb AS additional_fields FROM public.lead_submissions OFFSET 0')
    db.execute(text('CREATE SCHEMA IF NOT EXISTS we_admin'))
    for name in OLD_VIEWS:
        db.execute(text('DROP VIEW IF EXISTS we_admin.' + _q(name)))
    for statement in statements:
        db.execute(text(statement))
    return {mod: len(pages[mod]) for mod, _ in CORE}


def main() -> None:
    """Operator command. --preview never runs DDL or commits data."""
    import argparse
    from .db import SessionLocal
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    options = parser.parse_args()
    if options.preview:
        with SessionLocal() as db:
            database = db.execute(text('SELECT current_database()')).scalar_one()
            if database != 'workspace_module_candidate_20261228':
                raise SystemExit('STOP: wrong database')
            mods = {m.name: m for m in db.scalars(select(Module)).all()}
            pages: dict[str, list[ModulePage]] = defaultdict(list)
            for p in db.scalars(select(ModulePage).where(ModulePage.deleted_at.is_(None))):
                pages[p.module_name].append(p)
            for module_name, view in CORE:
                sql = _wide_view(view, mods.get(module_name), pages[module_name])
                cols = sql.count(' AS "')
                print(f'{view}: {len(pages[module_name])} rows, {cols} named columns')
            print('other_modules:', len(SINGLETONS), 'static definition rows')
            print('NO CHANGES MADE')
        return
    from sqlalchemy.exc import SQLAlchemyError
    try:
        with SessionLocal() as db:
            result = refresh(db)
            if not result:
                raise SystemExit('No views changed: wrong database or incomplete module registry')
            db.commit()
    except SQLAlchemyError as exc:
        # SQLAlchemy normally includes the entire generated CREATE VIEW statement
        # in tracebacks. That can be enormous and may include page field labels.
        # Keep errors short; the uncommitted DDL is automatically rolled back.
        reason = getattr(exc, 'orig', None)
        message = str(reason if reason is not None else exc).splitlines()[0]
        raise SystemExit('ADMINER VIEW REFRESH FAILED (transaction rolled back): ' + message[:500]) from None
    print('ADMINER VIEWS REFRESHED:', ', '.join(f'{k}={v}' for k, v in result.items()))
    print('Six core views + four-row other_modules + leads; originals unchanged')


if __name__ == '__main__':
    main()
