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


def public_ready_html(html: str, kind: str | None = None) -> str:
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
    for src, deferred in trusted_master_scripts(kind or ""):
        script = soup.new_tag("script", src=src)
        if deferred:
            script["defer"] = ""
        # Do not insert duplicate scripts into updated snapshots.
        if not soup.find("script", src=src):
            (soup.head or soup.body).append(script)
    return str(soup)
