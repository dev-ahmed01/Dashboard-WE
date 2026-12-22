"""Dashboard-WE API routes: users domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User
from ..security import admin
from ..deps import audit, fail, NewTeamUser, UserStatusUpdate, AdminResetPassword

router = APIRouter()


@router.get('/api/users')
def list_team(db:Session=Depends(get_db),_:User=Depends(admin)):
    return [{'id':u.id,'email':u.email,'role':u.role,'active':u.active} for u in db.scalars(select(User).order_by(User.id)).all()]


@router.post('/api/users', status_code=201)
def create_team_user(payload:NewTeamUser,db:Session=Depends(get_db),actor:User=Depends(admin)):
    from ..security import hash_password
    email=payload.email.strip().lower()
    if '@' not in email or email.startswith('@') or email.endswith('@'): fail(422,'Enter a valid email address')
    if db.scalar(select(User.id).where(User.email==email)):fail(409,'Email already exists')
    user=User(email=email,password_hash=hash_password(payload.password),role=payload.role)
    db.add(user);db.flush()
    audit(db,actor,'user_create',str(user.id),{'role':user.role})
    db.commit()
    return {'id':user.id,'email':user.email,'role':user.role,'active':True}


@router.patch('/api/users/{user_id}/status')
def change_team_status(user_id:int,payload:UserStatusUpdate,db:Session=Depends(get_db),actor:User=Depends(admin)):
    target=db.get(User,user_id)
    if not target:fail(404,'User not found')
    if target.id==actor.id and not payload.active:fail(409,'You cannot deactivate your own account')
    if target.active!=payload.active:
        target.active=payload.active;target.auth_version+=1
    audit(db,actor,'user_status',str(target.id),{'active':target.active})
    db.commit()
    return {'id':target.id,'email':target.email,'active':target.active}


@router.post('/api/users/{user_id}/reset-password')
def admin_reset_password(user_id:int,payload:AdminResetPassword,db:Session=Depends(get_db),actor:User=Depends(admin)):
    from ..security import hash_password
    target=db.get(User,user_id)
    if not target:fail(404,'User not found')
    target.password_hash=hash_password(payload.new_password)
    target.auth_version+=1
    audit(db,actor,'user_password_reset',str(user_id))
    db.commit()
    return {'ok':True,'message':'Password reset. Existing sessions revoked.'}
