"""Dashboard-WE API routes: overview domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from fastapi import APIRouter, Depends, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Template, Page
from ..security import current_user

router = APIRouter()


@router.get('/api/overview')
def overview(db:Session=Depends(get_db),_:User=Depends(current_user)):
    not_deleted=Page.deleted_at.is_(None)
    return {'templates':db.scalar(select(func.count()).select_from(Template)),
      'drafts':db.scalar(select(func.count()).select_from(Page).where(Page.status=='draft',not_deleted)),
      'published':db.scalar(select(func.count()).select_from(Page).where(Page.status=='published',not_deleted)),
      'pages':db.scalar(select(func.count()).select_from(Page).where(not_deleted))}
