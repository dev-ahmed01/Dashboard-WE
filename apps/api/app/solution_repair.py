"""Conservative repair of the 13 retired lightweight solution CMS drafts.

Rebind only pristine, unpublished, official old drafts to the existing reviewed
One-Person Office master. Every original snapshot and value set is backed up
in a private audit entry before the change. Never modify a published/edited page or
overwrite a route owned by another page; keep existing publication history.
"""
from sqlalchemy import select

from .models import AuditLog, Page, Redirect, Publication, Template, utcnow
from .official_templates import OFFICIAL_PAGES, SOLUTION_PAGE_CODES, PUBLIC_SITE
from .live_publication import TARGETS

GROUPS = {
    "private-office": "managed-office",
    "small-team-office": "managed-office",
    "large-team-office": "managed-office",
    "full-floor-office": "managed-office",
    "day-office": "managed-office",
    "enterprise-gcc": "managed-office",
    "dedicated-desk": "coworking",
    "coworking-access-plans": "coworking",
    "day-pass": "coworking",
    "meeting-rooms": "meeting-events",
    "training-rooms": "meeting-events",
    "event-space": "meeting-events",
    "virtual-office": "virtual-office",
}


def _master_template(db):
    templates=db.scalars(select(Template).where(
        Template.category=="Solution",
        Template.approved.is_(True),
        Template.is_deleted.is_(False)
    )).all()
    eligible=[t for t in templates
              if t.object_key in (
                  "templates/official-workspace-one-person-editor-v2.html",
                  "templates/official-workspace-one-person-2026.html"
              ) or t.object_key.startswith("templates/official-workspace-one-person-refresh-")]
    if not eligible:
        return None
    # A refreshed, reviewed master is preferred over a historical snapshot.
    return max(eligible, key=lambda t:(int("-refresh-" in t.object_key),t.id))


def _is_pristine_legacy(page, item):
    snapshot=page.template_snapshot or {}
    url=snapshot.get("source_url")
    key=str(snapshot.get("object_key") or "")
    return (
        not page.archived and page.status=="draft" and not page.published_version
        and not (page.values or {}) and page.edit_version==1
        and url==PUBLIC_SITE+item.path
        and (
            key in (
                f"templates/official-workspace-{item.code}-editor-v2.html",
                f"templates/official-workspace-{item.code}-2026.html"
            ) or key.startswith(f"templates/official-workspace-{item.code}-refresh-")
        )
    )


def _seed_values(master, item, legacy):
    """Use the original page's real hero copy and the approved master layout."""
    fields=master.fields or []
    first_section=(master.sections or [{}])[0].get("id")
    original_fields=(legacy.template_snapshot or {}).get("fields",[])
    old_first=(legacy.template_snapshot or {}).get("sections",[{}])[0].get("id")
    intro=next((f.get("default","") for f in original_fields
                if f.get("tag")=="p" and f.get("section_id")==old_first
                and len(str(f.get("default","")))>=25), "")
    values={}
    first_heading=False
    first_intro=False
    for field in fields:
        if field.get("mode")!="page" or field.get("kind") not in ("text","textarea"):
            continue
        key=field.get("key")
        default=field.get("default")
        if not isinstance(default,str) or not isinstance(key,str):
            continue
        replacement=(default.replace("One-Person Office",item.page_title)
                            .replace("One Person Office",item.page_title)
                            .replace("one-person office",item.page_title.lower()))
        if field.get("tag")=="h1" and not first_heading:
            replacement=item.page_title
            first_heading=True
        elif (field.get("tag")=="p" and field.get("section_id")==first_section
              and not first_intro and intro):
            replacement=intro
            first_intro=True
        if replacement!=default:
            values[key]=replacement[:3000]
    return values, intro


def repair_legacy_solutions(db, actor):
    """Run once per pristine official solution, without deleting any edits."""
    master=_master_template(db)
    if not master:
        return {"repaired":0,"archived_duplicates":0,
                "skipped":["Reviewed One-Person Office master is missing"]}
    existing=db.scalars(select(Page).order_by(Page.id.asc()).with_for_update()).all()
    repaired,archived=[],[]
    skipped=[]
    for item in OFFICIAL_PAGES:
        if item.code not in SOLUTION_PAGE_CODES:
            continue
        # A fixed WE page now exists at this exact canonical destination.
        # Its existing approved CMS template must remain route-bound; never
        # convert it into a dynamic One-Person page that would be shadowed by
        # nginx's static file and become impossible to publish correctly.
        static=TARGETS.get(item.code)
        if static and static.get("enabled") and static.get("path")==item.path:
            skipped.append(item.code+": retained matching static template")
            continue
        group=GROUPS[item.code]
        path=item.path.strip("/")
        # Never alter or intercept somebody else's existing public route.
        owner=next((p for p in existing if not p.archived and p.slug==path),None)
        if owner:
            # If the destination already belongs to a modern CMS page,
            # the old references must remain recoverable as-is.
            continue
        if db.scalar(select(Publication.id).where(Publication.slug==path).limit(1)):
            skipped.append(item.code+": published slug reserved")
            continue
        if db.scalar(select(Redirect.id).where(Redirect.from_path==path).limit(1)):
            skipped.append(item.code+": redirect reserved")
            continue
        candidates=[p for p in existing if _is_pristine_legacy(p,item)]
        if not candidates:
            continue
        # The oldest unedited seed is the canonical draft. Duplicated seed
        # drafts are archived (never deleted) only if equally pristine.
        candidates.sort(key=lambda p:(p.slug!=item.page_slug,p.id))
        page=candidates[0]
        old_snapshot=page.template_snapshot or {}
        # The entire original draft remains recoverable in an audit entry.
        # Never put backup JSON in SharedContent: that API powers the visible
        # public/global modules editor and should contain only editable copy.
        original={
            "template_id":page.template_id,"title":page.title,"slug":page.slug,
            "template_snapshot":old_snapshot,"values":page.values or {},
            "seo":page.seo or {}
        }
        values,intro=_seed_values(master,item,page)
        page.template_id=master.id
        page.template_snapshot={
            "id":master.id,"name":master.name,"category":master.category,
            "approved":master.approved,"version":master.version,
            "sections":master.sections,"fields":master.fields,
            "object_key":master.object_key,
            "created_at":master.created_at.isoformat(),
            "navigation_group":group,
            "legacy_solution_code":item.code,
            "legacy_repair_audited":True
        }
        page.slug=path
        page.title=item.page_title
        page.values=values
        page.edit_version+=1
        page.updated_at=utcnow()
        if intro:
            page.seo={**(page.seo or {}),"description":intro[:500]}
        db.add(AuditLog(actor_id=actor.id,action="solution_master_repair",
                        subject=str(page.id),details={
                            "legacy_code":item.code,"route":"/"+path+"/",
                            "previous":original,"master_template_id":master.id
                        }))
        repaired.append({"page_id":page.id,"code":item.code,"slug":page.slug})
        for duplicate in candidates[1:]:
            duplicate.archived=True
            duplicate.updated_at=utcnow()
            archived.append(duplicate.id)
            db.add(AuditLog(actor_id=actor.id,action="archive_duplicate_official_draft",
                            subject=str(duplicate.id),details={
                                "canonical_page_id":page.id,
                                "reason":"pristine duplicate; remains restorable"
                            }))
    db.commit()
    return {"repaired":len(repaired),"archived_duplicates":len(archived),
            "pages":repaired,"skipped":skipped}
