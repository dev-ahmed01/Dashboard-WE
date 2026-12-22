"""Dashboard-WE API routes: shared domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
import re
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Page, SharedContent, utcnow
from ..security import admin, current_user
from ..deps import audit, fail, globals_dict, SharedUpdate

router = APIRouter()


@router.get('/api/shared/usage')
def shared_usage(db:Session=Depends(get_db),_:User=Depends(current_user)):
    usage={}
    for p in db.scalars(select(Page).where(Page.archived==False,Page.deleted_at.is_(None))).all():
        # A historic draft may have an incomplete template snapshot. Shared
        # Components must stay readable even when one legacy page's mapping
        # is malformed; this is usage metadata, not publishing validation.
        snapshot=p.template_snapshot if isinstance(p.template_snapshot,dict) else {}
        fields=snapshot.get('fields') or []
        if not isinstance(fields,list):
            fields=[]
        used={f.get('global_key') for f in fields
              if isinstance(f,dict) and f.get('mode')=='global'
              and isinstance(f.get('global_key'),str) and f.get('global_key')}
        for key in used:
            entry=usage.setdefault(key,{'key':key,'pages':0,'published_pages':0})
            entry['pages']+=1
            entry['published_pages']+=int(p.status=='published')
    return list(usage.values())


@router.get('/api/shared')
def get_shared(db:Session=Depends(get_db),_:User=Depends(current_user)):
    # Never show internal CMS publication registries, version stamps or
    # administrative backup records in the site-wide editorial fields UI.
    return {key:value for key,value in globals_dict(db).items()
            if not key.startswith(('cms_',))}


@router.put('/api/shared')
def update_shared(payload:SharedUpdate,db:Session=Depends(get_db),user:User=Depends(admin)):
    for key,value in payload.items.items():
        if (not re.fullmatch(r'[a-z][a-z0-9_]{1,100}',key)
                or key.startswith('cms_') or len(value)>3000):
            fail(422,'Invalid or reserved shared field')
        obj=db.get(SharedContent,key)
        if obj:obj.value=value;obj.updated_at=utcnow()
        else:db.add(SharedContent(key=key,value=value))
    audit(db,user,'shared_update','globals',{'keys':list(payload.items)})
    db.commit()
    return {key:value for key,value in globals_dict(db).items()
            if not key.startswith(('cms_',))}
