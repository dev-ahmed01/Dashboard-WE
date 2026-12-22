"""Additive installation of the three reviewed CMS master references.

Login/bootstrap must never archive editor-created drafts or delete templates.
The thirteen other approved solution pages are handled independently by the
official bootstrap catalogue.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session
from .deps import snapshot_template_revision
from .models import AuditLog, Page, Publication, Redirect, Template
from .official_templates import OFFICIAL_PAGES, fetch_official, make_template
from .storage import ObjectStore

REVISION = "20261220-v3"
DISPLAY = {
    "managed": ("Category Page", "Managed Offices — South Bangalore", "managed-offices-reference"),
    "one-person": ("Solution Page", "One Person Office", "one-person-office-reference"),
    "property": ("Property Page", "WE 1001 — Jayanagar", "we-1001-jayanagar-reference"),
}
MIN_SECTIONS = {"managed": 7, "one-person": 9, "property": 10, "legal": 2}


def _slug(db: Session, base: str) -> str:
    slug, number = base, 2
    while (db.scalar(select(Page.id).where(Page.slug == slug)) or
           db.scalar(select(Publication.id).where(Publication.slug == slug)) or
           db.scalar(select(Redirect.id).where(Redirect.from_path == slug))):
        slug = f"{base}-{number}"
        number += 1
    return slug


def sync_current_officials(db: Session, actor, dry_run: bool = False) -> dict:
    """Seed only the three master references and preserve every other draft.

    Never retire or hide user-created pages and templates during admin login.

    dry_run=True runs every validation and read-only lookup (fetching and
    checking each approved source, and resolving the slug each new page
    would get) without writing to object storage or the database -- no
    store.put, no Template/Page rows, no commit. It exists so an operator
    can see exactly what a real run would create before it runs for real,
    the same "call with no body, then ?apply=true" shape already used by
    consolidate_solution_templates below it in this module's call site
    (routers/official.py). See docs/architecture/STAGE4_REMAINING.md.
    """
    definitions = [
        (item, f"templates/official-workspace-{item.code}-refresh-{REVISION}.html")
        for item in OFFICIAL_PAGES if item.code in DISPLAY
    ]
    templates_query = select(Template).where(Template.is_deleted.is_(False))
    if not dry_run:
        templates_query = templates_query.with_for_update()
    templates = db.scalars(templates_query).all()
    by_key = {t.object_key: t for t in templates}
    if all(key in by_key for _, key in definitions):
        return {"already_current": True, "templates_created": 0,
                "drafts_created": 0, "drafts_archived": 0,
                "published_preserved": 0}

    prepared = []
    # Validate every reviewed source before touching the database or storage.
    for item, key in definitions:
        if key in by_key:
            continue
        source, sections, fields = make_template(item, fetch_official(item))
        if len(sections) < MIN_SECTIONS[item.code]:
            raise ValueError(f"{item.code}: approved source is missing sections")
        if item.code in ("managed", "one-person") and len(sections) != MIN_SECTIONS[item.code]:
            raise ValueError(f"{item.code}: section structure changed; review first")
        if not any(f.get("mode") == "page" for f in fields):
            raise ValueError(f"{item.code}: no editable fields")
        if item.code == "property" and "Jayanagar" not in source:
            raise ValueError("Property source is not the Jayanagar reference")
        prepared.append((item, key, source, sections, fields))

    if dry_run:
        preview = []
        for item, key, source, sections, fields in prepared:
            name, title, slug_base = DISPLAY[item.code]
            preview.append({
                "code": item.code, "template_name": name, "page_title": title,
                "slug": _slug(db, slug_base), "section_count": len(sections),
                "field_count": len(fields), "object_key": key,
            })
        return {"already_current": False, "dry_run": True,
                "templates_to_create": len(prepared), "pages_to_create": preview}

    store = ObjectStore()
    for _, key, source, _, _ in prepared:
        payload = source.encode("utf-8")
        store.put(key, payload, "text/html")
        if store.get(key) != payload:
            raise RuntimeError("Approved source failed object-store verification")

    pages = db.scalars(select(Page).where(Page.archived.is_(False),Page.deleted_at.is_(None)).with_for_update()).all()
    current_ids = {by_key[key].id for _, key in definitions if key in by_key}
    created_ids = []
    for item, key, source, sections, fields in prepared:
        name, title, slug_base = DISPLAY[item.code]
        template = Template(
            name=name, category=item.category, object_key=key,
            sections=sections, fields=fields, approved=True, version=1
        )
        db.add(template)
        db.flush()
        snapshot_template_revision(db, template, 'official_library_current_sync')
        snapshot = {
            "id": template.id, "name": template.name,
            "category": template.category, "approved": True,
            "version": template.version, "sections": sections, "fields": fields,
            "object_key": key, "created_at": template.created_at.isoformat(),
            "source_url": "https://workspacebyemlen.co.uk" + item.path,
        }
        page = Page(
            template_id=template.id, title=title,
            slug=_slug(db, slug_base), values={},
            template_snapshot=snapshot,
            seo={"seo_title": "", "description": "", "noindex": True,
                 "nofollow": True, "noarchive": False, "noimageindex": False,
                 "nosnippet": False, "canonical_override": ""},
            status="draft", archived=False
        )
        db.add(page)
        db.flush()
        current_ids.add(template.id)
        created_ids.append(page.id)

    # Additive sync: never archive editors' drafts or mark unrelated
    # templates deleted. The original destructive cleanup was especially
    # unsafe after the 13 additional official pages were registered.
    archived_ids = []
    retired_ids = []
    published = [p.id for p in pages if p.status == "published" or p.published_version]
    db.add(AuditLog(
        actor_id=actor.id, action="official_library_current_sync",
        subject="templates",
        details={"revision": REVISION, "created_pages": created_ids,
                 "archived_drafts": archived_ids, "hidden_templates": retired_ids,
                 "preserved_publications": published}
    ))
    db.commit()
    return {"already_current": False, "templates_created": len(prepared),
            "drafts_created": len(created_ids), "drafts_archived": len(archived_ids),
            "published_preserved": len(published)}
