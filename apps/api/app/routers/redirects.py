"""Dashboard-WE API routes: redirects domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Page, Publication, Redirect
from ..security import admin, current_user
from ..seo import safe_slug
from ..deps import audit, fail, RedirectInput

router = APIRouter()


@router.get('/api/redirects')
def redirects(db:Session=Depends(get_db),_:User=Depends(current_user)):
    return [{'id':x.id,'from_path':x.from_path,'to_path':x.to_path} for x in db.scalars(select(Redirect)).all()]


@router.post('/api/redirects',status_code=201)
def add_redirect(payload:RedirectInput,db:Session=Depends(get_db),user:User=Depends(admin)):
    try:a,b=safe_slug(payload.from_path),safe_slug(payload.to_path)
    except ValueError as e:fail(422,str(e))
    if a==b:fail(422,'Cannot redirect to same URL')
    if db.scalar(select(Redirect).where(Redirect.from_path==a)):fail(409,'Redirect source already exists')
    if db.scalar(select(Publication.id).where(Publication.slug==a)):
        fail(409,'A published URL cannot be used as a redirect source')
    if db.scalar(select(Page.id).where(Page.slug==a)):
        fail(409,'An existing page URL cannot be used as a redirect source')
    graph={r.from_path:r.to_path for r in db.scalars(select(Redirect))}
    cur=b
    for _ in range(100):
        if cur==a:fail(422,'Redirect loop detected')
        if cur not in graph:break
        cur=graph[cur]
    db.add(Redirect(from_path=a,to_path=b));audit(db,user,'redirect_create',a)
    db.commit();return {'from_path':a,'to_path':b}
