"""Private operator bridge for CMS draft automation over restricted SSH.

No HTTP route, no authentication bypass on public endpoints, no publishing,
permanent deletion, shared content or account access. A narrowly scoped review cleanup
can archive explicitly identified never-published drafts. Requests enter via stdin only.
Uses the same validator, preview renderer and snapshot model as the editor.
"""
import json
import re
import sys
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from .db import SessionLocal
from .models import Page, Template, Publication, Redirect, AuditLog, utcnow
from .deps import PageUpdate, template_json
from .routers.pages import validated_page_changes, page_template_with_repeaters, compiled
from .seo import safe_slug
from .solution_mapping import solution_mapping
from .storage import ObjectStore

MAX_REQUEST = 512 * 1024
MAX_RESPONSE = 8 * 1024 * 1024
ALLOWED_SEO = {"seo_title", "description", "og_title", "og_description", "noindex", "nofollow"}
CATEGORIES = {"Property", "Solution Category", "Solution", "Legal"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def public_fields(template, values=None):
    # Only editorial fields; never emit object store credentials or raw HTML.
    values = values or {}
    result = []
    for f in template["fields"]:
        entry = {k: f.get(k) for k in ("key", "section_id", "label", "kind", "tag", "mode")}
        value = values.get(f["key"], f.get("default", ""))
        if isinstance(value, str) and len(value) <= 3000 and not value.startswith("data:"):
            entry["value"] = value
        else:
            entry["value_omitted"] = True
        result.append(entry)
    return result


def draft_summary(p):
    return {"id": p.id, "title": p.title, "slug": p.slug,
            "template_id": p.template_id, "edit_version": p.edit_version,
            "status": p.status, "seo": p.seo}


def draft_filter():
    return (Page.archived == False, Page.status == "draft", Page.published_version == 0,
            Page.deleted_at.is_(None))


def get_draft(db, request, lock=False):
    pid = request.get("page_id")
    require(type(pid) is int and pid > 0, "A positive page_id is required")
    query = select(Page).where(Page.id == pid, *draft_filter())
    if lock:
        query = query.with_for_update()
    p = db.scalar(query)
    require(p is not None, "Only existing, never-published active drafts are accessible")
    require((p.template_snapshot or {}).get("category") in CATEGORIES, "Unsupported page category")
    require(not db.scalar(select(Publication.id).where(Publication.page_id == p.id).limit(1)),
            "Published history is not accessible")
    return p


def get_active_template(db, tid):
    require(type(tid) is int and tid > 0, "A positive template_id is required")
    t = db.get(Template, tid)
    require(t is not None and t.approved and not t.is_deleted and t.category in CATEGORIES,
            "An active approved template is required")
    return t


def image_allowed(value):
    if re.fullmatch(r"/api/media/[1-9][0-9]*/content", value):
        return True
    url = urlsplit(value)
    return (url.scheme == "https" and url.netloc == "workspacebyemlen.co.uk"
            and url.path.startswith("/assets/") and not url.query and not url.fragment)


def validate_patch(request, template):
    values = request.get("values", {})
    seo = request.get("seo", {})
    require(isinstance(values, dict) and isinstance(seo, dict), "values and seo must be objects")
    require(set(seo).issubset(ALLOWED_SEO), "Unsupported automation SEO field")
    require(seo.get("noindex", True) is True and seo.get("nofollow", True) is True,
            "Automation drafts must remain noindex and nofollow")
    fields = {f["key"]: f for f in template["fields"] if f.get("mode") == "page"}
    for key, value in values.items():
        require(isinstance(key, str) and isinstance(value, str), "Field values must be strings")
        # Existing repeater/variant metadata is validated by the standard page validator.
        # New repeater image values are intentionally not accepted through this first version.
        require(key in fields, "Only mapped page fields are accepted: " + key[:100])
        if fields[key]["kind"] == "image":
            require(image_allowed(value), "Use an existing Workspace asset or CMS media URL")
        require(fields[key]["kind"] != "icon", "Icon overrides are not permitted")
    return values, {**seo, "noindex": True, "nofollow": True}



# Explicitly scoped, reversible cleanup requested for the three-category review.
# This is not a general archive, delete, title-change or design API.
REVIEW_ARCHIVES = {
    24: ("Category Page", 1, 10),
    25: ("Solution Page", 1, 11),
    28: ("Large Team Office", 1, 11),
    29: ("Full Floor Office", 1, 11),
    31: ("Coworking Access Plans", 1, 11),
    32: ("Day Pass", 1, 11),
    33: ("Meeting Rooms", 1, 11),
    34: ("Training Rooms", 1, 11),
    38: ("Day Office", 1, 11),
    39: ("Event Space", 1, 11),
    40: ("Enterprise & GCC", 1, 11),
}
REVIEW_KEEP = {
    "Office Space": (10, "office-space"),
    "Coworking": (10, "coworking"),
    "Virtual Office": (10, "virtual-office"),
    "One Person Office": (11, "office-space/one-person-office"),
    "Small Team Office": (11, "small-team-office"),
    "Dedicated Desk": (11, "dedicated-desk"),
    "Business Address": (11, "business-address"),
    "Register Business": (11, "register-business"),
}
REVIEW_CHILDREN = {
    "Office Space": ["One Person Office", "Small Team Office"],
    "Coworking": ["Dedicated Desk"],
    "Virtual Office": ["Business Address", "Register Business"],
}


def review_category_patch(template, existing, children, other_categories):
    from .repeaters import DESIGN_KEY, read_design
    groups = {g["id"]: g for sec in template["sections"] for g in sec.get("repeaters", [])}
    solutions = groups.get("section_2_repeat_1")
    other = groups.get("section_3_repeat_1")
    require(solutions and solutions["kind"] == "solutions" and other and other["kind"] == "other_solutions",
            "Expected category repeater mapping is missing")
    require(len(solutions["items"]) == 7 and len(other["items"]) == 10,
            "Category template changed; inspect before cleanup")
    design = read_design(existing)
    items = design.setdefault("items", {})
    groups_design = design.setdefault("groups", {})
    fields = {}
    for group, entries in [(solutions, children), (other, other_categories)]:
        for i, item in enumerate(group["items"]):
            item_design = items.setdefault(item["id"], {})
            item_design["hidden"] = i >= len(entries)
            if i < len(entries):
                label, slug = entries[i]
                keys = item["field_keys"]
                require(len(keys) >= 2, "Missing category card link")
                fields[keys[0]] = label
                fields[keys[1]] = "/" + slug + "/"
    groups_design.setdefault(solutions["id"], {})["columns"] = 2
    clean, _ = validate_patch({"values": fields}, template)
    clean[DESIGN_KEY] = json.dumps(design, ensure_ascii=True)
    return clean


def curate_review_drafts(db, request):
    from bs4 import BeautifulSoup
    require(type(request.get("dry_run")) is bool, "Explicit dry_run is required")
    dry_run = request["dry_run"]
    keep = {}
    for title, (tid, slug) in REVIEW_KEEP.items():
        pid = db.scalar(select(Page.id).where(Page.slug == slug, *draft_filter()))
        require(pid is not None, "Required review draft missing: " + title)
        page = get_draft(db, {"page_id": pid}, lock=True)
        require(page.title == title and page.template_id == tid, "Review draft identity changed: " + title)
        keep[title] = page
    archived = []
    for pid, (title, version, tid) in REVIEW_ARCHIVES.items():
        p = get_draft(db, {"page_id": pid}, lock=True)
        require(p.title == title and p.edit_version == version and p.template_id == tid,
                "Archive target changed: " + title)
        archived.append(p)
    changes = []
    for name, names in REVIEW_CHILDREN.items():
        p = keep[name]
        t = page_template_with_repeaters(db, p)
        children = [("Registration Address" if x == "Register Business" else x, keep[x].slug) for x in names]
        others = [(x, keep[x].slug) for x in REVIEW_CHILDREN if x != name]
        patch = review_category_patch(t, p.values or {}, children, others)
        update = validated_page_changes(p, PageUpdate(edit_version=p.edit_version, values=patch), db)
        candidate = SimpleNamespace(template_id=p.template_id, template_snapshot=p.template_snapshot,
                                    title=p.title, values=update["values"])
        html = compiled(db, candidate)
        soup = BeautifulSoup(html, "html.parser")
        for gid, entries in [("section_2_repeat_1", children), ("section_3_repeat_1", others)]:
            group = soup.find(attrs={"data-we-repeat-group": gid})
            require(group is not None, "Category card preview mapping missing")
            cards = group.find_all(attrs={"data-we-repeat-item": True}, recursive=False)
            visible = [node for node in cards if "display:none!important" not in node.get("style", "")]
            require(len(visible) == len(entries), "Unexpected visible category cards")
            for node, (_, slug) in zip(visible, entries):
                require(node.get("href") == "/" + slug + "/", "Category link preview mismatch")
        changes.append((p, update))
    result = {"operation": "curate_three_category_review", "dry_run": dry_run,
              "retained": [draft_summary(p) for p in keep.values()],
              "archived": [{"id": p.id, "title": p.title} for p in archived]}
    if dry_run:
        db.rollback()
        return result
    for p, update in changes:
        p.values = update["values"]
        p.edit_version += 1
        p.updated_at = utcnow()
        db.add(AuditLog(actor_id=None, action="cms_review_category_links", subject=str(p.id),
                        details={"channel": "restricted_github_ssh"}))
    for p in archived:
        p.archived = True
        p.edit_version += 1
        p.updated_at = utcnow()
        db.add(AuditLog(actor_id=None, action="cms_review_archive", subject=str(p.id),
                        details={"title": p.title, "channel": "restricted_github_ssh"}))
    db.flush()
    result["retained"] = [draft_summary(p) for p in keep.values()]
    db.commit()
    return result



# Second pass: restore the broader service catalogue without restoring any
# archived standalone landing pages. Enquiry-only services never link to an
# archived URL. Only the three named category drafts can receive this patch.
REVIEW_OTHER_SERVICES = {
    "Office Space": ["Dedicated Desk", "Coworking Access Plans", "Day Pass", "Meeting Rooms",
                     "Training Rooms", "Business Address", "Registration Address", "Day Office", "Event Space", "Enterprise & GCC"],
    "Coworking": ["One Person Office", "Small Team Office", "Large Team Office", "Full Floor Office",
                  "Day Office", "Meeting Rooms", "Training Rooms", "Business Address", "Registration Address", "Event Space"],
    "Virtual Office": ["One Person Office", "Small Team Office", "Large Team Office", "Dedicated Desk",
                       "Coworking Access Plans", "Day Pass", "Meeting Rooms", "Training Rooms", "Day Office", "Event Space"],
}


def audit_review_drafts(db, request):
    from bs4 import BeautifulSoup
    from .repeaters import DESIGN_KEY, read_design
    from .review_render import benefit_cards, benefit_heading, benefit_description, benefit_image
    require(type(request.get("dry_run")) is bool, "Explicit dry_run is required")
    dry_run = request["dry_run"]
    rows = []
    updates = []
    targets = {}
    for title, (tid, slug) in REVIEW_KEEP.items():
        pid = db.scalar(select(Page.id).where(Page.slug == slug, *draft_filter()))
        require(pid is not None, "Required review draft missing: " + title)
        p = get_draft(db, {"page_id": pid}, lock=True)
        require(p.title == title and p.template_id == tid, "Review draft identity changed: " + title)
        targets[title] = p
    for title, p in targets.items():
        t = page_template_with_repeaters(db, p)
        values = p.values or {}
        patch = {}
        before = BeautifulSoup(compiled(db, p), "html.parser")
        if title in REVIEW_OTHER_SERVICES:
            groups = {g["id"]: g for sec in t["sections"] for g in sec.get("repeaters", [])}
            group = groups.get("section_3_repeat_1")
            require(group and len(group["items"]) == 10, "Unexpected other services mapping")
            design = read_design(values)
            items = design.setdefault("items", {})
            for item, label in zip(group["items"], REVIEW_OTHER_SERVICES[title]):
                items.setdefault(item["id"], {})["hidden"] = False
                name = "Register Business" if label == "Registration Address" else label
                dest = "/" + targets[name].slug + "/" if name in targets else "#enquiry"
                a, b = item["field_keys"][:2]
                patch[a], patch[b] = label, dest
            patch["section_3_field_1"] = "Looking for another workspace solution?"
            patch, _ = validate_patch({"values": patch}, t)
            patch[DESIGN_KEY] = json.dumps(design, ensure_ascii=True)
            changes = validated_page_changes(p, PageUpdate(edit_version=p.edit_version, values=patch), db)
            values = changes["values"]
            updates.append((p, values))
        candidate = SimpleNamespace(template_id=p.template_id, template_snapshot=p.template_snapshot, title=p.title, values=values)
        soup = BeautifulSoup(compiled(db, candidate), "html.parser")
        require(soup.find(id="we-review-static-layout") is not None, "Review layout not active")
        cards = benefit_cards(soup)
        require(len(cards) == 4, f"Expected four benefit cards: {title} (found {len(cards)})")
        require(all(benefit_heading(card) and benefit_description(card) and benefit_image(card) for card in cards),
                "Benefit content missing: " + title)
        faq = soup.select(".faq-list details")
        require(len(faq) == 5 and all(x.select_one("summary") and x.select_one(".faq-answer") for x in faq),
                "Expected five usable FAQ entries: " + title)
        services = soup.select(".other-pill-grid > a")
        shown = [x for x in services if "display:none!important" not in x.get("style", "")]
        if title in REVIEW_OTHER_SERVICES:
            require(len(shown) == 10, "Expected ten related service cards: " + title)
            require(all(x.get("href") == "#enquiry" or x.get("href") in {"/"+p.slug+"/" for p in targets.values()} for x in shown),
                    "Invalid service destination")
        rows.append({"id": p.id, "title": title, "benefits": len(cards), "faq_entries": len(faq),
                     "benefit_titles": [benefit_heading(x).get_text(" ", strip=True) for x in cards],
                     "related_services_before": len([x for x in before.select(".other-pill-grid > a") if "display:none!important" not in x.get("style", "")]),
                     "related_services_after": len(shown), "solution_options": len(soup.select(".sol-grid > li")),
                     "form_options": [x.get_text(" ", strip=True) for x in soup.select("form select#officeSelect option, form select#interest option")],
                     "status": p.status})
    if dry_run:
        db.rollback()
    else:
        for p, values in updates:
            p.values = values
            p.edit_version += 1
            p.updated_at = utcnow()
            db.add(AuditLog(actor_id=None, action="cms_review_restore_other_services", subject=str(p.id),
                            details={"channel": "restricted_github_ssh", "count": 10}))
        db.commit()
    return {"operation":"audit_review_drafts","dry_run":dry_run,"pages":rows,"categories_updated":len(updates)}



def inspect_review_layout(db):
    """Read-only browser-QA export of the eight explicitly retained drafts.

    Only private runner data; workflow prints measurements, never HTML.
    No publication, credentials, shared values outside the rendered page or writes.
    """
    from bs4 import BeautifulSoup
    from .review_render import benefit_cards
    pages = []
    for title, (tid, slug) in REVIEW_KEEP.items():
        pid = db.scalar(select(Page.id).where(Page.slug == slug, *draft_filter()))
        require(pid is not None, "Required review draft missing: " + title)
        p = get_draft(db, {"page_id": pid})
        require(p.title == title and p.template_id == tid, "Review draft identity changed: " + title)
        html = compiled(db, p)
        soup = BeautifulSoup(html, "html.parser")
        require(soup.html and soup.html.get("data-we-layout-revision") == "4", "Review layout revision not active")
        require(not soup.select(".pin-spacer"), "Captured pin spacer remains: " + title)
        require(len(benefit_cards(soup)) == 4, "Missing benefit cards: " + title)
        pages.append({"id": p.id, "title": title, "status": p.status,
                      "removed_pin_spacers": int(soup.html.get("data-we-removed-pin-spacers", "0")),
                      "html": html})
    return {"operation":"inspect_review_layout","layout_revision":4,"pages":pages}


def apply_request(db, request):
    require(isinstance(request, dict), "Request must be a JSON object")
    op = request.get("operation")
    schemas = {
        "list": {"operation"},
        "curate_three_category_review": {"operation", "dry_run"},
        "audit_review_drafts": {"operation", "dry_run"},
        "inspect_review_layout": {"operation"},
        "inspect": {"operation", "page_id"},
        "inspect_template": {"operation", "template_id"},
        "update": {"operation", "page_id", "edit_version", "values", "seo", "dry_run"},
        "create": {"operation", "template_id", "title", "slug", "values", "seo", "dry_run"},
    }
    require(isinstance(op, str) and op in schemas, "Unsupported operation")
    require(set(request).issubset(schemas[op]), "Unexpected request fields")
    if op == "inspect_review_layout":
        return inspect_review_layout(db)
    if op == "audit_review_drafts":
        return audit_review_drafts(db, request)
    if op == "curate_three_category_review":
        return curate_review_drafts(db, request)
    if op == "list":
        pages = db.scalars(select(Page).where(*draft_filter()).order_by(Page.id).limit(500)).all()
        templates = db.scalars(select(Template).where(Template.is_deleted == False,
            Template.approved == True, Template.category.in_(CATEGORIES)).order_by(Template.id)).all()
        return {"drafts": [{"id": p.id, "title": p.title, "template_id": p.template_id,
                            "edit_version": p.edit_version} for p in pages
                           if (p.template_snapshot or {}).get("category") in CATEGORIES],
                "templates": [{"id": t.id, "name": t.name, "category": t.category} for t in templates]}
    if op == "inspect_template":
        t = get_active_template(db, request.get("template_id"))
        data = template_json(t)
        _, data = solution_mapping(ObjectStore().get(t.object_key).decode('utf-8'), data)
        return {"id": t.id, "name": t.name, "category": t.category,
                "sections": data["sections"], "fields": public_fields(data)}
    if op == "inspect":
        p = get_draft(db, request)
        t = page_template_with_repeaters(db, p)
        return {"page": draft_summary(p), "sections": t["sections"],
                "fields": public_fields(t, p.values)}
    require(type(request.get("dry_run", True)) is bool, "dry_run must be boolean")
    dry_run = request.get("dry_run", True)
    if op == "update":
        p = get_draft(db, request, lock=True)
        require(type(request.get("edit_version")) is int and p.edit_version == request["edit_version"],
                "Draft revision changed; inspect again before editing")
    else:
        t = get_active_template(db, request.get("template_id"))
        title = request.get("title")
        slug = request.get("slug")
        require(isinstance(title, str) and 0 < len(title.strip()) <= 200, "A title is required")
        require(isinstance(slug, str) and safe_slug(slug) == slug, "A valid explicit slug is required")
        require(not db.scalar(select(Page.id).where(Page.slug == slug)) and
                not db.scalar(select(Publication.id).where(Publication.slug == slug)) and
                not db.scalar(select(Redirect.id).where(Redirect.from_path == slug)),
                "Slug already exists; inspect/update instead of creating a duplicate")
        p = Page(template_id=t.id, title=title.strip(), slug=slug, values={},
                 template_snapshot={**template_json(t), "object_key": t.object_key},
                 seo={"noindex": True, "nofollow": True}, status="draft", archived=False)
        db.add(p)
        db.flush()
    t = page_template_with_repeaters(db, p)
    values, seo = validate_patch(request, t)
    if op == "update":
        require(bool(values or request.get("seo")), "No content changes requested")
    payload = PageUpdate(edit_version=p.edit_version, values=values, seo=seo)
    changes = validated_page_changes(p, payload, db)
    # Render exactly as the CMS does before any mutation is committed.
    candidate = SimpleNamespace(template_id=p.template_id, template_snapshot=p.template_snapshot,
                                title=p.title, values=changes.get("values", p.values or {}))
    html = compiled(db, candidate)
    require("<html" in html.lower(), "Preview failed")
    result = {"operation": op, "dry_run": dry_run, "page": draft_summary(p),
              "fields_changed": len(values), "preview_bytes": len(html.encode("utf-8"))}
    if dry_run:
        db.rollback()
        return result
    for key, value in changes.items():
        setattr(p, key, value)
    if op == "update":
        p.edit_version += 1
    p.updated_at = utcnow()
    db.add(AuditLog(actor_id=None, action="cms_automation_" + op, subject=str(p.id),
                    details={"fields": sorted(values), "channel": "restricted_github_ssh"}))
    db.flush()
    result["page"] = draft_summary(p)
    db.commit()
    return result


def main():
    try:
        data = sys.stdin.buffer.read(MAX_REQUEST + 1)
        require(len(data) <= MAX_REQUEST, "Request is too large")
        request = json.loads(data)
        with SessionLocal() as db:
            result = apply_request(db, request)
        output = json.dumps({"ok": True, "result": result}, ensure_ascii=True, default=str)
        require(len(output.encode()) <= MAX_RESPONSE, "Response is too large")
        print(output)
    except (ValueError, HTTPException, ValidationError) as exc:
        detail = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
        print(json.dumps({"ok": False, "error": detail[:500]}, ensure_ascii=True))
        sys.exit(2)
    except Exception:
        # Do not leak tracebacks, environment variables or DB credentials to CI.
        print(json.dumps({"ok": False, "error": "CMS automation failed; inspect server-side diagnostics"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
