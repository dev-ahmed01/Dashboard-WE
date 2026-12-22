"""Safe, explicit CMS publication for *new* website routes.

The existing static-route content-patch catalogue remains independent.
A new URL is served only after an admin activates a publication that was
created from the Managed Office or One-Person Office master template.
"""
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from sqlalchemy import select

from .models import Page, Template, Publication, SharedContent, Redirect, utcnow
from .official_templates import official_key, legacy_official_key
from .seo import safe_slug
from .live_publication import TARGETS

DYNAMIC_ROUTES_KEY = "cms_site_dynamic_routes"
NAV_GROUPS = {
    "managed-office": ("Managed Office Solutions", "managed-office"),
    "coworking": ("Coworking Solutions", "coworking"),
    "meeting-events": ("Meeting & Event Spaces", "meeting-rooms"),
    "virtual-office": ("Virtual Office Solutions", "virtual-office"),
    "on-demand": ("On Demand Workspace Access", "on-demand"),
    "enterprise": ("Enterprises & GCC Solutions", "enterprise"),
    # Deliberately NOT "properties" or "locations": those roots are owned by
    # WE's static site generator (packages/site_builder/pipeline.py reads
    # templates/MT-P/content/locations.json and derives each location's
    # address/photo live from its homepage card -- see
    # docs/architecture/CONTENT_ONLY_SCALING_PATTERNS.md on the WE side).
    # A Dashboard-WE-published page here is a different, CMS-authored page
    # type served via live_publication's /site/{slug}, not a replacement
    # for that pipeline, so it gets its own, non-colliding root.
    "locations": ("Other Locations", "spaces"),
}
# Protect the public site's existing top-level sections and service endpoints.
RESERVED_ROOTS = {
    "api", "site", "assets", "_we_live", "_we_media", "admin",
    "legal", "emlen-legal", "locations", "workspaces", "solutions",
    "properties", "enquiry", "search", "contact", "404.html", "robots.txt",
    "sitemap.xml", "favicon.ico", ".well-known",
}
MAX_DYNAMIC_PAGES = 500


def approved_master(page: Page, template: Template) -> bool:
    """Only the reviewed page families may generate new public routes."""
    snapshot = page.template_snapshot or {}
    kind = snapshot.get("category", template.category)
    code = {"Solution Category": "managed", "Solution": "one-person", "Property": "property"}.get(kind)
    if not code or not snapshot.get("approved") or not template.approved or template.is_deleted:
        return False
    key = snapshot.get("object_key") or template.object_key
    if key != template.object_key:
        return False
    return (
        key in (official_key(code), legacy_official_key(code))
        or key.startswith(f"templates/official-workspace-{code}-refresh-")
    )


def safe_dynamic_slug(slug: str) -> str:
    candidate = safe_slug(slug)
    if len(candidate) > 180 or len(candidate.split("/")) > 5:
        raise ValueError("The public URL is too long")
    first = candidate.split("/")[0]
    if first in RESERVED_ROOTS or candidate == "managed-office":
        raise ValueError("This website URL belongs to an existing section")
    if "/" + candidate + "/" in {t["path"] for t in TARGETS.values()}:
        raise ValueError("This website URL is already an official static page")
    return candidate


def map_snapshot(db) -> dict:
    record = db.get(SharedContent, DYNAMIC_ROUTES_KEY)
    if not record:
        return {}
    try:
        data = json.loads(record.value)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def publish_dynamic_route(db, page: Page, publication: Publication) -> None:
    """Activate exactly one version and URL; remove older URLs for this page."""
    record = db.scalar(
        select(SharedContent).where(SharedContent.key == DYNAMIC_ROUTES_KEY).with_for_update()
    )
    routes = map_snapshot(db)
    routes = {slug: entry for slug, entry in routes.items()
              if isinstance(entry, dict) and entry.get("page_id") != page.id}
    if len(routes) >= MAX_DYNAMIC_PAGES:
        raise ValueError("Maximum number of CMS live pages reached")
    routes[page.slug] = {
        "page_id": page.id,
        "version": publication.version,
        "group": (page.template_snapshot or {}).get("navigation_group"),
    }
    encoded = json.dumps(routes, separators=(",", ":"))
    if record:
        record.value = encoded
        record.updated_at = utcnow()
    else:
        db.add(SharedContent(key=DYNAMIC_ROUTES_KEY, value=encoded))


def unpublish_dynamic_route(db, page: Page) -> str | None:
    """Deactivate this page's public route, if any; return the slug removed.

    The inverse of publish_dynamic_route: removes only the route-activation
    entry (resolve_dynamic_publication and dynamic_navigation then stop
    surfacing it). The page row and every immutable Publication snapshot are
    left untouched, so the route can be pushed live again later and nothing
    is deleted -- matching the engagement rule that publishing/unpublishing
    must never remove production data or rollback capability.
    """
    record = db.scalar(
        select(SharedContent).where(SharedContent.key == DYNAMIC_ROUTES_KEY).with_for_update()
    )
    routes = map_snapshot(db)
    removed_slug = next((slug for slug, entry in routes.items()
                         if isinstance(entry, dict) and entry.get("page_id") == page.id), None)
    if removed_slug is None:
        return None
    routes = {slug: entry for slug, entry in routes.items() if slug != removed_slug}
    if record:
        record.value = json.dumps(routes, separators=(",", ":"))
        record.updated_at = utcnow()
    return removed_slug


def page_is_live(db, page: Page) -> bool:
    """True if this page is currently activated on any real public route.

    Checks both activation mechanisms: a CMS-created page's own dynamic
    route (cms_site_dynamic_routes), and an existing static WE page whose
    live content-patch snapshot (cms_site_live_<target>) currently points
    at this page. `Page.published_version`/`status` alone do not mean
    "live" -- a page can be published to the local-preview-only snapshot
    (POST /api/pages/{id}/publish) without ever being pushed to a real
    public route, so callers that need to know whether archiving a page
    would take a live page down must check this instead.
    """
    if any(isinstance(entry, dict) and entry.get("page_id") == page.id
           for entry in map_snapshot(db).values()):
        return True
    for info in TARGETS.values():
        record = db.get(SharedContent, "cms_site_live_" + info["key"])
        if not record:
            continue
        try:
            data = json.loads(record.value)
        except (TypeError, ValueError):
            continue
        if data.get("page_id") == page.id:
            return True
    return False


def resolve_dynamic_publication(db, raw_slug: str):
    """Return only an explicitly activated immutable published snapshot."""
    try:
        slug = safe_dynamic_slug(raw_slug)
    except ValueError:
        return None
    entry = map_snapshot(db).get(slug)
    if not isinstance(entry, dict):
        return None
    page_id, version = entry.get("page_id"), entry.get("version")
    if type(page_id) is not int or type(version) is not int:
        return None
    page = db.get(Page, page_id)
    if not page or page.archived or page.status != "published":
        return None
    return db.scalar(select(Publication).where(
        Publication.page_id == page_id,
        Publication.version == version,
        Publication.slug == slug
    ).limit(1))


def dynamic_navigation(db) -> list[dict]:
    """Public data contains only links to active, published CMS pages."""
    links = []
    for slug, entry in map_snapshot(db).items():
        if not isinstance(entry, dict) or entry.get("group") not in NAV_GROUPS:
            continue
        pub = resolve_dynamic_publication(db, slug)
        if not pub:
            continue
        page = db.get(Page, entry["page_id"])
        if not page or (page.template_snapshot or {}).get("category") not in ("Solution", "Solution Category", "Property"):
            continue
        links.append({"group": entry["group"], "name": page.title[:200],
                      "kind": (page.template_snapshot or {}).get("category"),
                      "path": "/" + slug + "/"})
    return sorted(links, key=lambda item: (item["group"], item["name"].casefold()))


@lru_cache(maxsize=2)
def trusted_master_scripts(kind: str) -> tuple[tuple[str, bool], ...]:
    """Script allowlist read only from reviewed, bundled source templates.

    Generic imported HTML is sanitised and cannot supply executable code.
    These scripts are the same immutable, versioned assets as the current
    public website's approved master pages.
    """
    filename = {"Solution Category": "managed.html",
                "Solution": "one-person.html",
                "Property": "property.html"}.get(kind)
    if filename is None:
        return ()
    source = (Path(__file__).with_name("official_pages") / filename).read_text(encoding="utf-8")
    soup = BeautifulSoup(source, "html.parser")
    scripts = []
    for tag in soup.find_all("script", src=True):
        value = str(tag.get("src") or "")
        parsed = urlsplit(value)
        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
            continue
        if not re.fullmatch(r"/assets/js/[a-zA-Z0-9_./-]+[.]js", parsed.path):
            continue
        if ".." in parsed.path.split("/"):
            continue
        # The WE build exports stable, no-cache aliases for each reviewed
        # fingerprinted JS bundle. This remains valid after future site releases.
        match = re.fullmatch(r"/assets/js/(.+)[.]([0-9a-f]{10})[.]js", parsed.path)
        current = "/assets/js/current/" + match.group(1) + ".js" if match else parsed.path
        scripts.append((current, tag.has_attr("defer")))
    return tuple(scripts)


def _stable_current_alias(path: str, kind: str) -> str | None:
    """Map a fingerprinted WE asset path to its stable 'current' alias.

    WE's build (packages/site_builder/assets.py) writes every CSS/JS asset
    twice: once under its content-hashed name (for long-lived immutable
    caching on WE's own, rebuilt-every-release pages) and once under a
    stable `assets/{css,js}/current/<stem>.{css,js}` alias that keeps
    working across future WE releases even though the hash changes. CMS
    master snapshots bundled into Dashboard-WE are only an editorial
    starting point (see CONTRIBUTING.md: "Treat existing Dashboard official_pages
    snapshots as legacy compatibility data, not masters") and can carry a
    stale hash, so published pages must always reference the stable alias
    rather than whatever hash happened to be baked into the snapshot.
    """
    match = re.fullmatch(rf"/assets/{kind}/(.+)[.]([0-9a-f]{{10}})[.]{kind}", path)
    return f"/assets/{kind}/current/{match.group(1)}.{kind}" if match else None


# Footer category heading text -> the same NAV_GROUPS key navigation.js
# matches on. Publications are immutable snapshots (see CONTRIBUTING.md): a page
# published before the data-we-footer-group hook existed in WE's footer
# markup carries whatever the footer looked like on the day it was
# compiled, and never gets re-rendered from a newer master. Matching by
# the heading text next to each list -- present in every footer revision
# this site has ever shipped -- means the fix also reaches those older,
# already-published pages, not only ones (re)published after today.
_FOOTER_HEADING_GROUPS = {
    "office spaces": "managed-office", "offices": "managed-office",
    "coworking": "coworking",
    "meeting & events": "meeting-events", "meetings & events": "meeting-events",
    "virtual office": "virtual-office",
}


def _footer_group_list(soup, group: str):
    """The <ul> for a footer category, by data attribute first, else by
    the <h5> heading text next to it (see _FOOTER_HEADING_GROUPS)."""
    tagged = soup.select_one(f'ul[data-we-footer-group="{group}"]')
    if tagged is not None:
        return tagged
    for heading, key in _FOOTER_HEADING_GROUPS.items():
        if key != group:
            continue
        h5 = soup.find("h5", string=lambda s: s and s.strip().lower() == heading)
        if h5 is not None:
            ul = h5.find_next_sibling("ul")
            if ul is not None:
                return ul
    return None


def _footer_fallback_list(soup):
    """The generic 'More' bucket: by id first, else by its heading text,
    else create one so even a footer with no fallback container at all
    (an older publication) can still carry an ungrouped category."""
    container = soup.find(id="we-footer-cms-solutions")
    if container is not None:
        return container, container.find("ul")
    h5 = soup.find("h5", string=lambda s: s and s.strip().lower() == "more")
    if h5 is not None:
        ul = h5.find_next_sibling("ul")
        if ul is not None:
            return h5.parent, ul
    solutions_nav = soup.find("nav", attrs={"aria-label": "Workspace solutions"})
    if solutions_nav is None:
        return None, None
    container = soup.new_tag("div", id="we-footer-cms-solutions")
    container["class"] = "we-footer-link-group we-footer-cms-solutions"
    container["hidden"] = ""
    heading = soup.new_tag("h5")
    heading.string = "More"
    ul = soup.new_tag("ul")
    container.append(heading)
    container.append(ul)
    solutions_nav.append(container)
    return container, ul


def _footer_properties_list(soup):
    """The Workspaces <ul>: by id first, else by its heading text."""
    tagged = soup.find(id="we-footer-properties-list")
    if tagged is not None:
        return tagged
    h4 = soup.find("h4", string=lambda s: s and s.strip() == "Workspaces")
    return h4.find_next_sibling("ul") if h4 is not None else None


def apply_footer_registry(soup, db, exclude_path: str | None = None) -> None:
    """Fill in the footer's category lists from the same registry nav uses.

    WE's static pages pick up newly published pages via directory.js, a
    client-side fetch of this exact data (see dynamic_navigation below,
    served at GET /api/public-pages / /_we_live/pages). That script only
    reaches CMS-published pages if whichever external JS bundle it happens
    to be merged into is both present in Dashboard-WE's bundled official
    master snapshot for this page's kind (trusted_master_scripts) *and*
    actually executes in the visitor's browser -- two extra links in a
    chain that has nothing to do with whether the page itself is correct.
    Rendering the same registry data straight into the HTML here removes
    that chain entirely for CMS pages: correctness no longer depends on
    which JS bundle a script landed in on a given WE build.
    """
    try:
        links = dynamic_navigation(db)
    except Exception:
        return  # Footer still works without CMS links; never fail the page over this.
    solutions_more, solutions_more_ul = _footer_fallback_list(soup)
    properties_ul = _footer_properties_list(soup)
    added_more = False
    for item in links:
        path = item.get("path")
        if not path or path == exclude_path:
            continue  # never link a page to itself in its own footer
        is_solution = item.get("kind") in ("Solution", "Solution Category")
        if is_solution:
            target = _footer_group_list(soup, item.get("group") or "") or solutions_more_ul
        elif item.get("kind") == "Property":
            target = properties_ul
        else:
            target = None
        if target is None:
            continue
        if any(a.get("href") == path for a in target.find_all("a", href=True)):
            continue  # already linked (hand-authored or a previous entry)
        li = soup.new_tag("li")
        a = soup.new_tag("a", href=path)
        a.string = item.get("name", "")[:200]
        li.append(a)
        target.append(li)
        if target is solutions_more_ul:
            added_more = True
    if added_more and solutions_more and solutions_more.has_attr("hidden"):
        del solutions_more["hidden"]


def public_ready_html(html: str, kind: str | None = None, db=None, exclude_path: str | None = None) -> str:
    """Render safe public HTML with only reviewed master JS and public media.

    No draft/user-provided <script> survives importer sanitisation. Script
    sources are exclusively obtained from trusted bundled master snapshots.
    """
    soup = BeautifulSoup(html, "html.parser")
    for img in soup.find_all("img", src=True):
        src = img.get("src", "")
        match = re.fullmatch(r"/api/media/([1-9][0-9]*)/content", src)
        if match:
            img["src"] = "/_we_media/" + match.group(1) + "/content"
    for link in soup.find_all("link", rel="stylesheet", href=True):
        href = str(link.get("href") or "")
        parsed = urlsplit(href)
        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
            continue
        if ".." in parsed.path.split("/"):
            continue
        alias = _stable_current_alias(parsed.path, "css")
        if alias:
            link["href"] = alias
    for src, deferred in trusted_master_scripts(kind or ""):
        script = soup.new_tag("script", src=src)
        if deferred:
            script["defer"] = ""
        # Do not insert duplicate scripts into updated snapshots.
        if not soup.find("script", src=src):
            (soup.head or soup.body).append(script)
    if db is not None:
        apply_footer_registry(soup, db, exclude_path)
    return str(soup)
