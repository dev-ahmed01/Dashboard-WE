"""Explicit, route-scoped CMS live publishing for the static public website.

Only independently deployed public routes may be targeted. Shared catalogue
anchors are listed for UX discoverability, but cannot overwrite their parent
pages. The website retrieves approved, immutable text/asset overrides through
the same-origin read-only gateway; admin credentials never reach the site.
"""
from urllib.parse import urlsplit
import re
from bs4 import BeautifulSoup, Tag

# Keys and route bindings are fixed: user-entered URLs are never deployed.
CATALOGUE = [
    ("managed-office", "Managed Offices", "/managed-office/south-bangalore/", "Solution Category"),
    # Directory of all category families. Only Managed Office has a shipped
    # static category page today; the remaining families require a separately
    # authored, master-backed CMS page before they are publishable.
    ("category-coworking", "Coworking", None, "Solution Category"),
    ("category-meeting-events", "Meeting & Event Spaces", None, "Solution Category"),
    ("category-virtual-office", "Virtual Office", None, "Solution Category"),
    ("category-on-demand", "On Demand", None, "Solution Category"),
    ("category-enterprise", "Enterprise & GCC", None, "Solution Category"),
    ("one-person-office", "One-Person Office", "/managed-office/one-person-office/", "Solution"),
    # All thirteen reviewed solution landing routes exist as compiled WE
    # website pages. Each official CMS source maps to exactly ONE destination;
    # the fixed targets intentionally reserve these slugs from conflicting
    # user-created dynamic routes.
    ("private-office", "Private Offices", "/managed-office/private-office/", "Solution"),
    ("small-team-office", "Small Team Office", "/managed-office/small-team-office/", "Solution"),
    ("large-team-office", "Large Team Office", "/managed-office/large-team-office/", "Solution"),
    ("full-floor-office", "Full Floor Office", "/managed-office/full-floor-office/", "Solution"),
    ("day-office", "Day Office", "/managed-office/day-office/", "Solution"),
    ("enterprise-gcc", "Enterprise & GCC", "/managed-office/enterprise-gcc/", "Solution"),
    ("dedicated-desk", "Dedicated Desk", "/coworking/dedicated-desk/", "Solution"),
    ("coworking-access-plans", "Coworking Access Plans", "/coworking/access-plans/", "Solution"),
    ("day-pass", "Day Pass", "/coworking/day-pass/", "Solution"),
    ("meeting-rooms", "Meeting Rooms", "/meeting-rooms/", "Solution"),
    ("training-rooms", "Training Rooms", "/meeting-rooms/training-rooms/", "Solution"),
    ("event-space", "Event Space", "/meeting-rooms/event-space/", "Solution"),
    ("virtual-office", "Virtual Office", "/virtual-office/", "Solution"),
    ("we-1001-jayanagar", "WE 1001 — Jayanagar", "/workspaces/", "Property"),
    ("property-jp-nagar", "JP Nagar", "/properties/jp-nagar/", "Property"),
    ("property-bannerghatta-road", "Bannerghatta Road", "/properties/bannerghatta-road/", "Property"),
    ("property-arekere", "Arekere", "/properties/arekere/", "Property"),
    ("property-birmingham", "Birmingham", "/properties/birmingham/", "Property"),
    ("legal-privacy-policy", "Privacy Policy", "/legal/privacy-policy/", "Legal"),
    ("legal-terms-of-use", "Terms of Use", "/legal/terms-of-use/", "Legal"),
    ("legal-payment-policy", "Payment & Refund Policy", "/legal/payment-policy/", "Legal"),
    ("legal-house-rules", "House Rules", "/legal/house-rules/", "Legal"),
    ("legal-equal-opportunity-statement", "Equal Opportunity Statement",
     "/legal/equal-opportunity-statement/", "Legal"),
    ("legal-meeting-policy", "Meeting & Conference Room Policy", "/legal/meeting-policy/", "Legal"),
    ("legal-internet-access-tos", "Data Connection & Internet Access ToS",
     "/legal/internet-access-tos/", "Legal"),
]
TARGETS = {key: {"key": key, "label": label, "path": path, "category": category,
                 "enabled": bool(path),
                 "note": "" if path else "Currently links to a shared page section; a dedicated route is required."}
           for key, label, path, category in CATALOGUE}

# Existing static routes only. The site determines the key by its own pathname.
ROUTE_TO_TARGET = {item["path"]: item["key"] for item in TARGETS.values() if item["path"]}
_SAFE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,90}\Z")
_ALLOWED_ATTRS = {"src", "href"}
_MAX_PATCHES = 200
_MAX_VALUE = 6000


def selector_for(node: Tag) -> str:
    """Stable document path anchored at the nearest id, not user-provided CSS."""
    chunks = []
    current = node
    while current is not None and isinstance(current, Tag):
        if current.name in ("html", "body"):
            chunks.insert(0, current.name)
            break
        ident = current.get("id")
        if isinstance(ident, str) and _SAFE_ID.fullmatch(ident):
            chunks.insert(0, "#" + ident)
            break
        parent = current.parent
        if not isinstance(parent, Tag):
            raise ValueError("Unanchored content field")
        siblings = [n for n in parent.find_all(current.name, recursive=False)]
        position = siblings.index(current) + 1
        chunks.insert(0, f"{current.name}:nth-of-type({position})")
        current = parent
    return " > ".join(chunks)


def valid_url(value: str, kind: str) -> bool:
    url = value.strip()
    if url.startswith("/") and not url.startswith("//"):
        # CMS media endpoints require authentication; only actual public-site
        # assets can be used as instant-published image sources.
        return kind != "src" or url.startswith("/assets/img/")
    if kind == "href" and url.startswith("#") and len(url) <= 100:
        return True
    parsed = urlsplit(url)
    if kind == "href" and parsed.scheme in ("tel", "mailto"):
        return bool(parsed.path) and not any(c.isspace() for c in url)
    return (parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username
            and parsed.hostname != "admin.workspacebyemlen.co.uk")


def build_live_patches(published_markup: str, fields: list[dict],
                       values: dict) -> list[dict]:
    """Export only explicitly edited, mapped content from a saved draft.

    Never export raw HTML, arbitrary selectors, visual-designer instructions or
    form controls. Text is assigned as textContent in the public browser.
    """
    if any(k == "__design__" or k.startswith(("__repeat__", "__variant__", "__we_design"))
           for k in values):
        raise ValueError("This page uses advanced layout/repeater changes that require a full website build.")
    soup = BeautifulSoup(published_markup, "html.parser")
    patches = []
    for field in fields:
        key = field.get("key")
        if field.get("mode") != "page" or key not in values:
            continue
        value = values[key]
        if not isinstance(value, str) or len(value) > _MAX_VALUE:
            raise ValueError("Invalid content override")
        kind = field.get("kind")
        attr = field.get("attr")
        if kind in ("text", "textarea") and attr == "text":
            mode = "text"
        elif kind == "image" and attr == "src":
            mode = "src"
        elif kind == "link" and attr == "href":
            mode = "href"
        else:
            raise ValueError("This edited field requires a full website build.")
        marker = field.get("marker") or "data-we-field"
        node = soup.find(attrs={marker: key})
        if node is None or not isinstance(node, Tag) or node.find_parent("form"):
            raise ValueError("The edited field could not be matched to the approved page.")
        # Property galleries, synthetic solution cards and testimonials are
        # CMS-only fallbacks for JavaScript-rendered public content. They do
        # not exist as matching nodes in the shipped public HTML.
        if any(node.find_parent(id=section_id) is not None
               for section_id in ("property-cms-solutions",)) or (
               node.find_parent(class_="property-cms-gallery") is not None
               or node.find_parent(class_="property-cms-reviews") is not None):
            raise ValueError("This dynamically rendered property field requires a full website build.")
        if mode == "text" and node.find(True):
            raise ValueError("Rich nested text needs a full website build to retain its formatting.")
        if mode in _ALLOWED_ATTRS and not valid_url(value, mode):
            raise ValueError("The edited asset/link has an unsupported URL.")
        if mode == "src" and node.name != "img":
            raise ValueError("Image overrides must address an actual image.")
        if mode == "href" and node.name != "a":
            raise ValueError("Link overrides must address an anchor.")
        patches.append({"selector": selector_for(node), "tag": node.name,
                        "mode": mode, "value": value})
        if len(patches) > _MAX_PATCHES:
            raise ValueError("Too many live overrides; publish through the website build.")
    return patches
