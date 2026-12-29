"""Fail-safe preview renderer for legacy pages.

Renders an authenticated DRAFT preview from a page's ORIGINAL template HTML
(stored in object storage at template_snapshot.object_key) by substituting each
field's marker with its resolved value. It never generates a generic layout:
if the template HTML or a marker is unavailable, it fails safe (returns no HTML
and a reason) rather than inventing markup. It is preview-only and is NOT the
publishing path.

The marker contract is intentionally conservative and must be validated against
the real templates on the server (ops/contabo/pr66-final-release-gate.sh):
each field's `marker` string is the literal token replaced in the template; a
field with no marker falls back to ``{{key}}``. Text values are HTML-escaped;
html/richtext values are sanitized (script/iframe/handlers/js: URLs stripped);
structured (repeater/list) values are not injected (reported as a warning).
"""
import html as _html
import re

from .legacy_editor import is_shared

ALLOWED_PREFIXES = ('templates/',)
_TRAVERSAL = re.compile(r'(^/)|(\.\.)|(\\)|(\x00)|(^[a-zA-Z]:)')


def safe_object_key(object_key):
    """Return a normalized, in-bounds object key, or None if unsafe/invalid.
    Guards against path traversal and keys outside the templates/ prefix."""
    if not object_key or not isinstance(object_key, str):
        return None
    k = object_key.strip()
    if not k or _TRAVERSAL.search(k):
        return None
    if not k.startswith(ALLOWED_PREFIXES) or not k.endswith('.html'):
        return None
    return k


_SCRIPTISH = re.compile(r'<\s*(script|iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>', re.I | re.S)
_VOIDISH = re.compile(r'<\s*(script|iframe|object|embed|meta|link)\b[^>]*>', re.I)
_ON_ATTR = re.compile(r'\son\w+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', re.I)
_JS_URL = re.compile(r'(href|src)\s*=\s*("|\')\s*javascript:[^"\']*\2', re.I)


def sanitize_html(s: str) -> str:
    """Strip executable/injection vectors from stored HTML before preview."""
    if not isinstance(s, str):
        return ''
    s = _SCRIPTISH.sub('', s)
    s = _VOIDISH.sub('', s)
    s = _ON_ATTR.sub('', s)
    s = _JS_URL.sub('', s)
    return s


def _render_value(kind: str, value) -> str:
    k = (kind or 'text').lower()
    if value is None:
        return ''
    if k in ('html', 'richtext'):
        return sanitize_html(value if isinstance(value, str) else '')
    if isinstance(value, (dict, list)):
        return ''  # structured data is never injected as raw HTML
    if isinstance(value, bool):
        return 'true' if value else 'false'
    return _html.escape(str(value))


def _resolve(field: dict, values: dict, shared: dict | None):
    """Return (value, used_default). Page fields read saved values; shared/global
    fields read the shared map; both fall back to the template default."""
    key = field.get('key')
    if is_shared(field):
        gk = field.get('global_key') or key
        if shared and gk in shared:
            return shared[gk], False
    elif key in (values or {}):
        return values[key], False
    return field.get('default'), True


def render_preview(template_html, snapshot, values, shared=None):
    """Preview saved values using the ORIGINAL CMS field binding contract.

    Imported Workspace templates annotate DOM elements with each field's
    `marker` attribute (`data-we-field` or `data-we-link-field`) equal to
    its `key`. This is documented and implemented by the historical CMS
    `template_engine.render` (Git history: 86dcd3e), not literal token
    substitution. The original engine also applies repeater and design
    overrides, preserving button icons, HTML structure and safe links.

    A limited literal-token fallback exists for older/synthetic templates
    without annotated DOM bindings, but it is NEVER assumed to establish
    visual HTML parity. The coverage report is field placement only.
    """
    warnings = []
    empty_coverage = {'saved_fields': 0, 'placed': 0,
                      'unresolved': [], 'parity': 'unknown'}
    if not template_html or not isinstance(template_html, str):
        return None, {'warnings': ['template_unavailable'],
                      'coverage': empty_coverage,
                      'binding': 'unavailable'}
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('fields'), list):
        return None, {'warnings': ['template_schema_unavailable'],
                      'coverage': empty_coverage,
                      'binding': 'unavailable'}

    values = values if isinstance(values, dict) else {}
    fields = snapshot['fields']
    saved = placed = 0
    unresolved = []

    # Inspect actual annotated attributes. A field's marker is an ATTRIBUTE
    # NAME, not a placeholder string to replace in the HTML.
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(template_html, 'html.parser')
    bindings = {}
    for f in fields:
        key = f.get('key')
        if not key:
            continue
        marker = f.get('marker') or 'data-we-field'
        bindings[key] = soup.find(attrs={marker: key}) is not None

    if any(bindings.values()):
        supported_attrs = {'text', 'href', 'data-we-link', 'icon_src',
                           'class', 'src'}
        for f in fields:
            key = f.get('key')
            if not key or key not in values or is_shared(f):
                continue
            saved += 1
            if not bindings.get(key):
                unresolved.append({'key': key, 'reason': 'dom_field_not_found'})
                warnings.append('dom_field_not_found:%s' % key)
            elif f.get('attr') not in supported_attrs:
                unresolved.append({'key': key, 'reason': 'unsupported_dom_attr'})
                warnings.append('unsupported_dom_attr:%s' % key)
            else:
                placed += 1
        try:
            from .template_engine import render as original_cms_render
            out = original_cms_render(template_html, fields, values, shared or {})
        except Exception:
            return None, {'warnings': warnings + ['dom_render_failed'],
                          'coverage': {'saved_fields': saved, 'placed': 0,
                                       'unresolved': unresolved, 'parity': 'incomplete'},
                          'binding': 'annotated_dom'}
        parity = ('unknown' if saved == 0 else
                  'incomplete' if unresolved else 'ok')
        return out, {'warnings': warnings,
                     'coverage': {'saved_fields': saved, 'placed': placed,
                                  'unresolved': unresolved, 'parity': parity},
                     'binding': 'annotated_dom',
                     'note': 'Field-binding coverage, not visual HTML parity'}

    # Backward-compatible fallback for templates with explicit literal tokens.
    # It must not silently claim the approved layout was reproduced.
    out = template_html
    for f in fields:
        key = f.get('key')
        if not key:
            continue
        marker = f.get('marker') or ('{{%s}}' % key)
        has_saved = key in values and not is_shared(f)
        if has_saved:
            saved += 1
        if not marker or marker not in out:
            if has_saved:
                unresolved.append({'key': key, 'reason': 'literal_marker_not_found'})
                warnings.append('literal_marker_not_found:%s' % key)
            continue
        val, _used_default = _resolve(f, values, shared)
        if (f.get('kind') or '').lower() in ('repeater', 'list') and isinstance(val, (list, dict)):
            warnings.append('repeater_unrendered:%s' % key)
            if has_saved:
                unresolved.append({'key': key, 'reason': 'repeater_contract_unknown'})
            continue
        out = out.replace(marker, _render_value(f.get('kind') or 'text', val))
        if has_saved:
            placed += 1
    parity = 'unknown' if saved == 0 else ('ok' if not unresolved else 'incomplete')
    return out, {'warnings': warnings,
                 'coverage': {'saved_fields': saved, 'placed': placed,
                              'unresolved': unresolved, 'parity': parity},
                 'binding': 'literal_token',
                 'note': 'Fallback field-binding coverage, not visual HTML parity'}


def fetch_template_html(object_key):
    """Fetch the original template HTML from object storage. Returns the HTML
    string, or None on ANY problem (unsafe key, no storage, missing object,
    client error) so the caller can fail safe. Never raises."""
    key = safe_object_key(object_key)
    if not key:
        return None
    try:
        # Use the same object store as the rest of the app. object_backup._storage()
        # returns (client, bucket), not a client; treating it as one made every
        # real MinIO preview fail silently with template_html_unavailable.
        from .storage import ObjectStore
        body = ObjectStore().get(key)
        return body.decode('utf-8', 'replace')
    except Exception:
        return None
