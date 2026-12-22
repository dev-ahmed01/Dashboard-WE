"""Dashboard-WE API routes: auth domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import User
from ..security import admin, current_user, issue_token, verify_password
from ..deps import audit, fail, Login, ChangePassword

router = APIRouter()


@router.post('/api/auth/login')
def login(payload:Login,db:Session=Depends(get_db)):
    identifier=(payload.identifier or payload.email or '').strip().lower()
    if not identifier: fail(422,'Enter your username or email')
    settings=get_settings()
    # Keep all existing accounts email-based. Only the configured administrator
    # can additionally sign in with an explicit, opt-in username alias.
    alias=settings.admin_username.strip().lower()
    using_admin_alias=bool(alias and identifier==alias)
    email=settings.admin_email.strip().lower() if using_admin_alias else identifier
    u=db.scalar(select(User).where(User.email==email,User.active==True))
    if not u or (using_admin_alias and u.role!='admin') or not verify_password(payload.password,u.password_hash):
        fail(401,'Invalid credentials')
    return {'access_token':issue_token(u),'user':{'email':u.email,'role':u.role}}


@router.get('/api/auth/me')
def me(user:User=Depends(current_user)):
    return {'email':user.email,'role':user.role}



@router.post('/api/auth/change-password')
def change_password(payload:ChangePassword,db:Session=Depends(get_db),user:User=Depends(current_user)):
    from ..security import hash_password,verify_password
    if not verify_password(payload.old_password,user.password_hash):fail(403,'Current password is incorrect')
    user.password_hash=hash_password(payload.new_password)
    user.auth_version += 1  # Invalidates every previously issued bearer token.
    audit(db,user,'password_changed',str(user.id))
    db.commit()
    return {'ok':True,'message':'Password changed. Please sign in again; previous sessions have expired.'}

