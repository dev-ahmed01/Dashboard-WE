"""Dashboard-WE API routes: media domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Form, UploadFile, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import User, Media
from ..security import current_user
from ..storage import ObjectStore
from ..deps import audit, fail, MediaAltUpdate

router = APIRouter()


@router.post('/api/media',status_code=201)
async def upload_media(file:UploadFile=File(...),alt_text:str=Form(''),db:Session=Depends(get_db),user:User=Depends(current_user)):
    permitted={'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp'}
    if file.content_type not in permitted:fail(415,'Upload a JPG, PNG or WebP image')
    raw=await file.read(get_settings().max_upload_bytes+1)
    if len(raw)>get_settings().max_upload_bytes:fail(413,'Image too large')
    signatures={'image/jpeg':raw[:3]==b'\xff\xd8\xff','image/png':raw[:8]==b'\x89PNG\r\n\x1a\n','image/webp':raw[:4]==b'RIFF' and raw[8:12]==b'WEBP'}
    if not signatures[file.content_type]:fail(422,'Invalid image data')
    key=f'media/{uuid4().hex}{permitted[file.content_type]}'
    ObjectStore().put(key,raw,file.content_type)
    m=Media(object_key=key,filename=(file.filename or 'image')[:255],alt_text=alt_text[:300],content_type=file.content_type)
    db.add(m);db.flush();audit(db,user,'media_upload',str(m.id));db.commit();db.refresh(m)
    return {'id':m.id,'url':f'/api/media/{m.id}/content','alt_text':m.alt_text}


@router.get('/api/media')
def get_media(db:Session=Depends(get_db),_:User=Depends(current_user)):
    return [{'id':m.id,'filename':m.filename,'alt_text':m.alt_text,'url':f'/api/media/{m.id}/content'} for m in db.scalars(select(Media).order_by(Media.id.desc())).all()]


@router.patch('/api/media/{media_id}')
def update_media_alt(media_id:int,payload:MediaAltUpdate,db:Session=Depends(get_db),user:User=Depends(current_user)):
    m=db.get(Media,media_id)
    if not m:fail(404,'Image not found')
    m.alt_text=payload.alt_text.strip()
    audit(db,user,'media_alt_update',str(media_id))
    db.commit()
    return {'id':m.id,'alt_text':m.alt_text}


@router.get('/api/media/{media_id}/content')
def media_content(media_id:int,db:Session=Depends(get_db)):
    m=db.get(Media,media_id)
    if not m:fail(404,'Image not found')
    return Response(content=ObjectStore().get(m.object_key),media_type=m.content_type,headers={'Cache-Control':'public, max-age=3600','X-Content-Type-Options':'nosniff'})
