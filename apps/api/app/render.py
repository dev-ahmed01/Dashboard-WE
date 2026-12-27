"""Render a module page to static HTML.

A module page is a module definition (sections + admin_form, sourced live from WE
main) plus the page's stored field values. Publishing freezes the rendered HTML
in `module_publications`; the public page then serves that static file, and
editing the values + re-publishing regenerates it over the same slug.

This produces clean, valid, self-contained static HTML from the manifest's
abstract section/field structure. It is deliberately presentation-light: the WE
site's real design CSS lives in the WE build (do-not-touch/source), so the final
deploy step styles these pages with that CSS. Here we guarantee correct
structure, escaping, and the publish loop.
"""
import html as _html

CHROME_SECTIONS = {"header", "footer", "nav", "navigation"}


def _fields_by_name(admin_form):
    out = {}
    for f in admin_form or []:
        name = f.get("name")
        if name:
            out[name] = f
    return out


def _render_value(field, value):
    """Render one field's stored value as an HTML fragment, by its declared type."""
    ftype = (field.get("type") or "text").lower()
    label = field.get("label") or field.get("name") or ""
    if value in (None, "", [], {}):
        return ""
    if ftype in ("textarea", "richtext", "longtext"):
        paras = [p for p in str(value).split("\n") if p.strip()]
        body = "".join("<p>%s</p>" % _html.escape(p) for p in paras)
        return '<div class="field field--%s">%s</div>' % (_html.escape(field.get("name", "")), body)
    if ftype in ("repeater", "list", "json") and isinstance(value, list):
        items = "".join("<li>%s</li>" % _html.escape(str(v)) for v in value if str(v).strip())
        if not items:
            return ""
        return '<ul class="field field--%s" aria-label="%s">%s</ul>' % (
            _html.escape(field.get("name", "")), _html.escape(label), items)
    if ftype in ("heading", "title"):
        return '<h2 class="field field--%s">%s</h2>' % (
            _html.escape(field.get("name", "")), _html.escape(str(value)))
    # default: text / url / number / anything scalar
    return '<p class="field field--%s">%s</p>' % (
        _html.escape(field.get("name", "")), _html.escape(str(value)))


def render_page_html(spec: dict, title: str, slug: str, values: dict) -> str:
    """Return a complete static HTML document for one module page."""
    fields = _fields_by_name(spec.get("admin_form"))
    values = values or {}
    module = spec.get("name", "")
    body_parts = []

    for section in spec.get("sections") or []:
        name = section.get("section", "")
        if name in CHROME_SECTIONS:
            chrome = section.get("chrome", name.upper())
            body_parts.append(
                '<!-- %s chrome: %s (shared WE %s applied at deploy) -->'
                % (name, _html.escape(str(chrome)), name))
            continue
        inner = []
        for key in section.get("content") or []:
            field = fields.get(key, {"name": key, "type": "text", "label": key})
            frag = _render_value(field, values.get(key))
            if frag:
                inner.append(frag)
        if inner:
            body_parts.append(
                '<section class="section section--%s">\n%s\n</section>'
                % (_html.escape(name), "\n".join(inner)))

    heading = _html.escape(title or module.replace("_", " ").title())
    body = "\n".join(body_parts) or "<!-- no published content yet -->"
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>%s</title>\n"
        '<meta name="generator" content="workspace-by-emlen module publish">\n'
        '<meta name="x-we-module" content="%s">\n'
        '<meta name="x-we-slug" content="%s">\n'
        "</head>\n"
        '<body class="module module--%s" data-slug="%s">\n'
        "<main>\n<h1>%s</h1>\n%s\n</main>\n"
        "</body>\n</html>\n"
    ) % (heading, _html.escape(module), _html.escape(slug),
         _html.escape(module), _html.escape(slug), heading, body)
