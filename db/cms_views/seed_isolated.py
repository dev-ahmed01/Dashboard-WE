"""Seed an ISOLATED Postgres DB with representative CMS data for exercising the\nAdminer CMS views. Dev/test only -- never run against production.\nDSN via CMS_SEED_URL (SQLAlchemy URL).\n"""
import os, datetime as dt
os.environ['DATABASE_URL'] = os.environ.get('CMS_SEED_URL', 'postgresql+psycopg://postgres@/we_iso?host=/tmp&port=5433')
os.environ.setdefault('JWT_SECRET','x'*40); os.environ.setdefault('ADMIN_EMAIL','a@b.test')
os.environ.setdefault('ADMIN_PASSWORD','pw_local_only_123456'); os.environ.setdefault('APP_ENVIRONMENT','development')
from sqlalchemy import text
from app.db import Base, engine, SessionLocal
from app import _legacy_models  # noqa
from app.models import Module, ModulePage, ModulePublication, LeadSubmission
Base.metadata.create_all(engine)
now = dt.datetime.now(dt.timezone.utc)

def snap(fields): return {'name':'tpl','version':1,'object_key':'templates/x.html','sections':[{'id':'hero','name':'Hero'},{'id':'body','name':'Body'}],'fields':fields}
CAT = snap([
  {'key':'hero_heading','label':'Hero heading','kind':'text','mode':'page','section_id':'hero','default':'Default hero'},
  {'key':'hero_description','label':'Hero description','kind':'textarea','mode':'page','section_id':'hero','default':'Default desc'},
  {'key':'benefits','label':'Benefits','kind':'repeater','mode':'page','section_id':'body'},
  {'key':'footer_note','label':'Footer','kind':'text','mode':'global','section_id':'body','global_key':'footer_note'},
])
SOL = snap([
  {'key':'hero_heading','label':'Hero heading','kind':'text','mode':'page','section_id':'hero','default':'Sol hero'},
  {'key':'about_body','label':'About','kind':'html','mode':'page','section_id':'body'},
  {'key':'brand_logo','label':'Logo','kind':'image','global_key':'logo','section_id':'hero'},
])
LEG = snap([{'key':'legal_body','label':'Legal body','kind':'html','mode':'page','section_id':'body','default':'...'}])
PROP = snap([{'key':'address','label':'Address','kind':'text','mode':'page','section_id':'body','default':'TBD'}])

with SessionLocal() as db:
    for n,l in [('category','Category'),('solution','Solution'),('properties','Properties'),('legal','Legal')]:
        db.add(Module(name=n,label=l,table_name=n+'_pages',admin_form=[],columns=[],sections=[]))
    db.execute(text("INSERT INTO shared_content (key, value, updated_at) VALUES ('footer_note','© Workspace by Emlen',:n),('logo','logo.svg',:n)"), {'n':now})
    # active category page WITH saved values + a legacy-only key to test preservation
    db.add(ModulePage(module_name='category',title='Managed Office',slug='category/managed-office',
        values={'hero_heading':'Managed offices in Bengaluru','benefits':[{'t':'24x7'},{'t':'Reception'}],'legacy_only':{'x':[1,2]}},
        status='draft',legacy_page_id=None,seo={'title':'Managed'},template_snapshot=CAT,updated_at=now,created_at=now))
    # category page with NO saved values (parity-unknown / defaults only)
    db.add(ModulePage(module_name='category',title='Coworking',slug='category/coworking',
        values={},status='draft',seo={},template_snapshot=CAT,updated_at=now,created_at=now))
    # solution page saved
    db.add(ModulePage(module_name='solution',title='Virtual Office',slug='managed-office/virtual-office',
        values={'hero_heading':'Virtual office','about_body':'<p>Great</p>'},status='published',
        legacy_page_id=None,seo={'title':'VO'},template_snapshot=SOL,updated_at=now,created_at=now))
    # legal + property
    db.add(ModulePage(module_name='legal',title='Privacy',slug='legal/privacy',values={'legal_body':'<h1>Privacy</h1>'},status='published',template_snapshot=LEG,updated_at=now,created_at=now))
    db.add(ModulePage(module_name='properties',title='JP Nagar',slug='properties/jp-nagar',values={},status='draft',template_snapshot=PROP,updated_at=now,created_at=now))
    db.flush()
    # archived solution page backed by a soft-deleted legacy pages row
    db.execute(text('INSERT INTO templates (id, name, category, object_key, fields, sections, version, approved, is_deleted, created_at) VALUES (1,:n,:c,:k,CAST(:f AS json),CAST(:se AS json),1,true,false,:now)'),
        {'n':'Solution tpl','c':'Solution','k':'templates/x.html','f':'[]','se':'[]','now':now})
    db.execute(text('INSERT INTO pages (id, template_id, title, slug, template_snapshot, "values", seo, status, published_version, edit_version, published_edit_version, archived, deleted_at, created_at, updated_at) VALUES (81,1,:t,:s,CAST(:snap AS json),CAST(:v AS json),CAST(:seo AS json),:st,1,1,1,true,:del,:n,:n)'),
        {'t':'2 Person Office','s':'managed-office/2-person-office','snap':'{}','v':'{}','seo':'{}','st':'archived','del':now,'n':now})
    db.add(ModulePage(module_name='solution',title='2 Person Office',slug='managed-office/2-person-office',
        values={'hero_heading':'two'},status='published',legacy_page_id=81,seo={},template_snapshot=SOL,updated_at=now,created_at=now))
    # publication snapshot (html must NOT be loaded by listing views)
    db.add(ModulePublication(module_name='solution',page_id=3,slug='managed-office/virtual-office',version=2,html='<html>'+('x'*5000)+'</html>',published_at=now))
    # leads
    db.add(LeadSubmission(form_key='contact',source_path='/category/managed-office/',name='Asha',email='asha@x.test',phone='+91',message='Need a quote',status='new',created_at=now))
    db.commit()
    print('module_pages:', db.execute(text('SELECT count(*) FROM module_pages')).scalar())
    print('values col type:', db.execute(text("SELECT data_type FROM information_schema.columns WHERE table_name='module_pages' AND column_name='values'")).scalar())
