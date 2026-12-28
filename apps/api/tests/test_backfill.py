"""Backfill existing pages/templates content into the new module tables."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'sqlite:///' + str(Path(tempfile.gettempdir()) / 'emlen_backfill_test.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_backfill_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from sqlalchemy.orm import Session
from app.db import Base, engine
from app.models import ModulePage, ModulePublication, Page, Publication, Template
from app.backfill_modules import backfill, module_for_category


def _reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def test_category_mapping():
    assert module_for_category('Property') == 'properties'
    assert module_for_category('Legal') == 'legal'
    assert module_for_category('Solution') == 'solution'
    assert module_for_category('Sub-solution') == 'solution'
    assert module_for_category('Location') == 'city'
    assert module_for_category('Solution Category') == 'category'
    assert module_for_category('') == 'category'


def _seed(db):
    sol = Template(name='Solution', category='Solution', object_key='k1')
    prop = Template(name='Property', category='Property', object_key='k2')
    db.add_all([sol, prop])
    db.flush()
    p1 = Page(template_id=sol.id, title='Coworking', slug='coworking',
              values={'section_1_field_2': 'Coworking spaces'}, status='published',
              seo={'seo_title': 'Coworking | WE', 'noindex': False},
              template_snapshot={'category': 'Solution', 'fields': [
                  {'key': 'section_1_field_2', 'label': 'Main heading'}]})
    p2 = Page(template_id=prop.id, title='Jayanagar', slug='jayanagar',
              values={'address': 'JP Nagar'}, status='draft')
    db.add_all([p1, p2])
    db.flush()
    db.add(Publication(page_id=p1.id, version=3, slug='coworking', html='<h1>Coworking</h1>'))
    db.commit()


def test_backfill_additive_and_idempotent():
    _reset()
    with Session(engine) as db:
        _seed(db)

        # dry run changes nothing
        dry = backfill(db, dry_run=True)
        assert dry['created'] == 2
        assert db.query(ModulePage).count() == 0

        s = backfill(db)
        assert s['created'] == 2
        assert s['by_module'] == {'solution': 1, 'properties': 1}
        assert s['publications_copied'] == 1

        by_slug = {m.slug: m for m in db.query(ModulePage).all()}
        assert by_slug['coworking'].module_name == 'solution'
        assert by_slug['coworking'].values == {'section_1_field_2': 'Coworking spaces'}
        assert by_slug['coworking'].legacy_page_id is not None
        assert by_slug['coworking'].seo == {'seo_title': 'Coworking | WE', 'noindex': False}
        assert by_slug['coworking'].template_snapshot['fields'][0]['label'] == 'Main heading'
        assert by_slug['coworking'].status == 'published'
        assert by_slug['jayanagar'].module_name == 'properties'

        # the published page's frozen HTML carried over under the new system
        pub = db.query(ModulePublication).filter_by(slug='coworking').one()
        assert pub.version == 3 and '<h1>Coworking</h1>' in pub.html

        # the existing tables are untouched
        assert db.query(Page).count() == 2
        assert db.query(Publication).count() == 1

        # re-running skips everything already there (idempotent)
        again = backfill(db)
        assert again['created'] == 0 and again['skipped_existing'] == 2
        assert db.query(ModulePage).count() == 2


def test_explicit_metadata_hydration_requires_matching_unmodified_rows():
    _reset()
    with Session(engine) as db:
        _seed(db)
        old_pages = db.query(Page).order_by(Page.id).all()
        for page in old_pages:
            db.add(ModulePage(
                module_name='solution' if page.title == 'Coworking' else 'properties',
                title=page.title, slug=page.slug,
                values=page.values or {}, status=page.status or 'draft'))
        db.commit()

        trial = backfill(db, dry_run=True, hydrate_existing=True)
        assert trial['created'] == 0
        assert trial['metadata_hydrated'] == 2
        assert db.query(ModulePage).filter(ModulePage.legacy_page_id.isnot(None)).count() == 0

        actual = backfill(db, hydrate_existing=True)
        assert actual['metadata_hydrated'] == 2
        assert actual['metadata_conflicts'] == 0
        assert db.query(ModulePage).filter(ModulePage.legacy_page_id.isnot(None)).count() == 2

        again = backfill(db, hydrate_existing=True)
        assert again['metadata_hydrated'] == 0
        assert again['metadata_conflicts'] == 0

        # An independently edited newer module page must not be overwritten.
        m = db.query(ModulePage).filter_by(slug='coworking').one()
        m.legacy_page_id = None
        m.seo = None
        m.template_snapshot = None
        m.values = {'hero_heading': 'An independently edited new value'}
        db.commit()
        guarded = backfill(db, hydrate_existing=True)
        assert guarded['metadata_conflicts'] == 1
        assert m.values == {'hero_heading': 'An independently edited new value'}
