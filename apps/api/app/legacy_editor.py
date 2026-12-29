"""Legacy-compatible editor engine.

Builds an editable schema from a module page's preserved `template_snapshot`
(the original CMS template's sections + field definitions) and merges edits into
the stored `values` JSON losslessly. It never forces legacy content into the new
module manifest, never drops unknown keys, and never retypes unrelated values.

A page is editable through the legacy compatibility path only when it has a
usable snapshot (fields present) and is not archived; everything else stays
protected (423) -- see routers/modules.py.
"""
from copy import deepcopy

# Field kinds the dynamic editor renders with a real control. Anything else is
# preserved and shown read-only (never silently dropped).
SUPPORTED_KINDS = {
    'text', 'string', 'textarea', 'longtext', 'richtext', 'html',
    'link', 'url', 'image', 'media', 'number', 'boolean', 'checkbox', 'repeater', 'list',
}


# Field `mode` governs WHERE the content lives. Only page-level content is
# editable per-page; static and global/shared content is rendered the same on
# many pages, so editing it here would change other pages -- keep it read-only.
PAGE_MODES = {'', 'page', 'content'}
SHARED_MODES = {'static', 'global', 'shared'}


def _kind(field: dict) -> str:
    return str(field.get('kind') or field.get('type') or 'text').strip().lower()


def _mode(field: dict) -> str:
    return str(field.get('mode') or 'page').strip().lower()


def is_shared(field: dict) -> bool:
    """True when the field's content is static or global/shared (not per-page)."""
    return bool(field.get('global_key')) or _mode(field) in SHARED_MODES


def is_editable(field: dict) -> bool:
    """A field is writable per-page only when its kind is supported, it is
    page-level, and it is not shared/global. Unknown modes fail closed."""
    return (_kind(field) in SUPPORTED_KINDS
            and not is_shared(field)
            and _mode(field) in PAGE_MODES)


def has_editable_snapshot(snapshot) -> bool:
    return bool(isinstance(snapshot, dict) and snapshot.get('fields'))


def supported_keys(snapshot) -> set:
    """Keys the compatibility save is allowed to write: supported kind, page
    mode, not shared/global. Static/shared and unknown-mode fields are excluded
    so a page edit can never alter content shown on other pages."""
    out = set()
    for f in (snapshot or {}).get('fields') or []:
        key = f.get('key')
        if key and is_editable(f):
            out.add(key)
    return out


# Server-side type contract per field kind. A submitted value must match, so a
# rich-text/list/nested value can never be silently coerced to the wrong type.
def valid_type(kind: str, value) -> bool:
    k = (kind or '').lower()
    if value is None:
        return True  # clearing a field is allowed
    if k == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if k in ('boolean', 'checkbox'):
        return isinstance(value, bool)
    if k in ('repeater', 'list'):
        return isinstance(value, (list, dict))
    if k in ('text', 'string', 'textarea', 'longtext', 'html', 'richtext', 'link', 'url', 'image', 'media'):
        return isinstance(value, str)
    return True


def field_map(snapshot) -> dict:
    """key -> field definition, for validation/lookup."""
    return {f['key']: f for f in (snapshot or {}).get('fields') or [] if f.get('key')}


def build_schema(snapshot, values) -> dict:
    """Editor schema from template_snapshot.{sections,fields} + the stored values.

    - Preserves exact field keys, section order, labels and metadata.
    - Distinguishes an explicitly saved value (has_saved) from the template
      default; the default is for display only and is never written back.
    - Stored keys not described by any field are returned as `unknown_fields`
      (preserved, read-only) -- never dropped.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    fields = snapshot.get('fields') or []
    values = values if isinstance(values, dict) else {}

    sections_meta = snapshot.get('sections') or []
    sections = []
    by_id = {}
    for i, s in enumerate(sections_meta):
        sid = s.get('id') or s.get('section_id') or s.get('name') or 'section-%d' % i
        node = {'id': sid, 'name': s.get('name') or sid, 'order': i, 'fields': []}
        sections.append(node)
        by_id[sid] = node
    ungrouped = {'id': '__ungrouped__', 'name': 'Other fields', 'order': len(sections), 'fields': []}

    known = set()
    for f in fields:
        key = f.get('key')
        if not key:
            continue
        known.add(key)
        kind = _kind(f)
        saved = key in values
        entry = {
            'key': key,
            'label': f.get('label') or key,
            'kind': kind,
            'supported': kind in SUPPORTED_KINDS,
            'editable': is_editable(f),          # writable per-page (kind ok, page mode, not shared)
            'shared': is_shared(f),              # static/global/shared -> read-only here
            'mode': f.get('mode'),               # static / page / global
            'global_key': f.get('global_key'),   # shared/global content reference
            'section_id': f.get('section_id'),
            'tag': f.get('tag'),
            'attr': f.get('attr'),
            'marker': f.get('marker'),
            'default': f.get('default'),
            'has_saved': saved,
            'value': deepcopy(values.get(key)) if saved else None,
        }
        (by_id.get(f.get('section_id')) or ungrouped)['fields'].append(entry)

    if ungrouped['fields']:
        sections.append(ungrouped)

    # Stored values with no matching field definition: keep + show read-only.
    unknown = [{'key': k, 'value': deepcopy(v)} for k, v in values.items() if k not in known]

    return {
        'name': snapshot.get('name'),
        'version': snapshot.get('version'),
        'object_key': snapshot.get('object_key'),  # original template HTML in object storage
        'sections': sections,
        'unknown_fields': unknown,
        'field_count': len(fields),
        'saved_count': sum(1 for f in fields if f.get('key') in values),
    }


def merge_values(existing, edits, allowed) -> dict:
    """Return a copy of `existing` with only the allowed, edited keys overridden.

    Unrelated keys keep their exact JSON values and types (no whole-object
    replacement, no retyping). Raises KeyError for a key outside `allowed`.
    """
    out = deepcopy(existing) if isinstance(existing, dict) else {}
    for k, v in (edits or {}).items():
        if k not in allowed:
            raise KeyError(k)
        out[k] = v
    return out
