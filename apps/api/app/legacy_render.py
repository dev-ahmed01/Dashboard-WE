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
    """Return (html, report). html is None (fail safe) when the template is
    missing/empty.

    `report` carries a HONEST coverage result, not a pass/fail that can be
    faked by absence of data. For every field that HAS a saved page value we
    record whether its marker was actually found and substituted:

      coverage = {
        saved_fields,            # page fields that have a saved value
        placed,                  # of those, actually substituted into the HTML
        unresolved: [{key,reason}],   # saved values the template did NOT place
        parity: 'ok'|'incomplete'|'unknown',
      }

    parity is 'unknown' when there is nothing to place (saved_fields == 0) -- a
    page with no saved values is NOT evidence of correct rendering. It is
    'incomplete' whenever any saved value could not be placed (marker not found,
    or a repeater we cannot render without the real template contract), and only
    'ok' when every saved value was placed. Warnings are never suppressed.
    """
    warnings = []
    if not template_html or not isinstance(template_html, str):
        return None, {'warnings': ['template_unavailable'],
                      'coverage': {'saved_fields': 0, 'placed': 0, 'unresolved': [], 'parity': 'unknown'}}
    out = template_html
    values = values or {}
    saved = placed = 0
    unresolved = []
    for f in (snapshot or {}).get('fields') or []:
        key = f.get('key')
        marker = f.get('marker') or ('{{%s}}' % key)
        has_saved = (key in values) and not is_shared(f)
        if has_saved:
            saved += 1
        found = bool(marker) and marker in out
        if not found:
            if has_saved:
                unresolved.append({'key': key, 'reason': 'marker_not_found'})
                warnings.append('marker_not_found:%s' % key)
            continue
        val, _used_default = _resolve(f, values, shared)
        if (f.get('kind') or '').lower() in ('repeater', 'list') and isinstance(val, (list, dict)):
            # Cannot render a repeater faithfully without the real template's
            # repeat contract -> report it as unresolved, never a silent pass.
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
                              'unresolved': unresolved, 'parity': parity}}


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
