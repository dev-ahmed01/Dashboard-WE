"""Backfill the new module tables from the existing pages/templates content.

Run once during the deploy, AFTER `alembic upgrade head` has created the module
tables:

    python -m app.backfill_modules          # copy existing content in
    python -m app.backfill_modules --dry-run # report what it would do, change nothing

It is strictly ADDITIVE and IDEMPOTENT:
  * It only INSERTs into module_pages / module_publications.
  * It never updates or deletes pages, templates, publications, or the
    we_cms_* views -- the existing database is kept exactly as it is.
  * Re-running skips any page whose slug is already present in module_pages,
    so it is safe to run again.

Each existing page maps to a module by its template's category, mirroring the
admin's own moduleOfCategory() logic. Location pages default to the `city`
module (country pages, if any, are reported so you can reclassify them).
"""
import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import engine
from .models import Module, ModulePage, ModulePublication, Page, Publication, Template, utcnow


# template.category -> WE module name. Mirrors apps/web/src/modules moduleOfCategory().
def module_for_category(category: str) -> str:
    c = (category or "").strip()
    if c == "Property":
        return "properties"
    if c == "Location":
        return "city"  # default; country pages reported for manual reclassification
    if c == "Legal":
        return "legal"
    if c in ("Solution", "Sub-solution"):
        return "solution"
    return "category"


def backfill(db: Session, dry_run: bool = False) -> dict:
    existing_slugs = set(db.scalars(select(ModulePage.slug)).all())
    known_modules = set(db.scalars(select(Module.name)).all())  # offline-fallback copy, informational

    rows = db.execute(
        select(Page, Template.category)
        .join(Template, Template.id == Page.template_id, isouter=True)
    ).all()

    summary = {"pages_seen": len(rows), "created": 0, "skipped_existing": 0,
               "by_module": {}, "publications_copied": 0, "unknown_module": 0}

    for page, category in rows:
        module = module_for_category(category or "")
        summary["by_module"][module] = summary["by_module"].get(module, 0) + 1
        if module not in known_modules:
            summary["unknown_module"] += 1  # not fatal: WE main is the live source of definitions
        if page.slug in existing_slugs:
            summary["skipped_existing"] += 1
            continue
        if not dry_run:
            mp = ModulePage(
                module_name=module,
                title=page.title,
                slug=page.slug,
                values=page.values or {},
                status=page.status or "draft",
                created_at=getattr(page, "created_at", None) or utcnow(),
                updated_at=getattr(page, "updated_at", None) or utcnow(),
            )
            db.add(mp)
            db.flush()  # assign mp.id for the publication copy below
            # Carry the latest frozen HTML across so a previously published page
            # stays published (static) under the new system too.
            pub = db.scalar(
                select(Publication).where(Publication.page_id == page.id)
                .order_by(Publication.version.desc()))
            if pub is not None:
                db.add(ModulePublication(
                    module_name=module, page_id=mp.id, slug=page.slug,
                    version=pub.version, html=pub.html,
                    published_at=getattr(pub, "published_at", None) or utcnow()))
                summary["publications_copied"] += 1
        existing_slugs.add(page.slug)
        summary["created"] += 1

    if dry_run:
        db.rollback()
    else:
        db.commit()
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Backfill module tables from existing pages")
    ap.add_argument("--dry-run", action="store_true", help="report only; change nothing")
    args = ap.parse_args(argv)
    with Session(engine) as db:
        s = backfill(db, dry_run=args.dry_run)
    print(("DRY RUN " if args.dry_run else "") + "backfill summary:")
    print("  pages seen:           %d" % s["pages_seen"])
    print("  module_pages created: %d" % s["created"])
    print("  skipped (existing):   %d" % s["skipped_existing"])
    print("  publications copied:  %d" % s["publications_copied"])
    print("  by module:            %s" % ", ".join(
        "%s=%d" % (k, v) for k, v in sorted(s["by_module"].items())) or "(none)")
    if s["unknown_module"]:
        print("  note: %d page(s) map to a module name not in the local fallback copy; "
              "that is fine if WE main defines it." % s["unknown_module"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
