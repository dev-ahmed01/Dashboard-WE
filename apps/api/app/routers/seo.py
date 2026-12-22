"""Dashboard-WE API routes: seo domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from xml.sax.saxutils import escape as xml_escape
from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import User, Page
from ..security import admin, current_user
from bs4 import BeautifulSoup
from ..deps import latest_publication

router = APIRouter()


@router.get('/api/seo/status')
def seo_status(db:Session=Depends(get_db),_:User=Depends(current_user)):
    published=0;indexable=0
    for p in db.scalars(select(Page).where(Page.status=='published',Page.archived==False,Page.deleted_at.is_(None))).all():
        pub=latest_publication(db,p.id)
        if not pub:continue
        published+=1
        if pub.seo_snapshot is not None:
            noindex=pub.seo_snapshot.get('noindex',True)
        else:
            from bs4 import BeautifulSoup
            m=BeautifulSoup(pub.html,'html.parser').find('meta',attrs={'name':'robots'})
            noindex=not m or 'noindex' in (m.get('content') or '').lower()
        if not noindex:indexable+=1
    return {'published':published,'indexable':indexable,'noindex':published-indexable}


@router.get('/sitemap.xml')
def sitemap(db:Session=Depends(get_db)):
    origin=get_settings().public_site_url.rstrip('/')
    urls=[]
    for p in db.scalars(select(Page).where(Page.status=='published',Page.archived==False,Page.deleted_at.is_(None))).all():
        pub=latest_publication(db,p.id)
        if not pub:continue
        if pub.seo_snapshot is not None:
            if pub.seo_snapshot.get('noindex',True):continue
        else:
            # Backwards compatibility for publications made before SEO snapshots existed.
            from bs4 import BeautifulSoup
            meta=BeautifulSoup(pub.html,'html.parser').find('meta',attrs={'name':'robots'})
            if not meta or 'noindex' in (meta.get('content') or '').lower():continue
        if pub:
            urls.append(f'<url><loc>{xml_escape(origin+"/"+pub.slug+"/")}</loc><lastmod>{pub.published_at.date()}</lastmod></url>')
    return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(urls)+'</urlset>',media_type='application/xml')


@router.get('/robots.txt')
def robots():
    return PlainTextResponse('User-agent: *\nDisallow: /api/\nDisallow: /admin/\nSitemap: '+get_settings().public_site_url.rstrip('/')+'/sitemap.xml\n')
