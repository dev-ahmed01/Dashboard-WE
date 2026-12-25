"""Dashboard-WE API: property pages stored in PostgreSQL (DB-driven model).

Proof of the WordPress-like architecture the team is moving to:
  admin form  ->  INSERT a row in `properties`  ->  property-template renders
  the row's fields (including the new `pincode`)  ->  live /properties/<slug>/.

Create/update/delete are staff-only; reading a published page is public.
Adding a field is one column (see models.Property) + one input here, no
per-page file edits.
"""
import html
import re

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Property, User, utcnow
from ..security import admin

router = APIRouter()

MAX = 200


class PropertyInput(BaseModel):
    property_code: str = Field(min_length=1, max_length=50)
    slug: str = Field(min_length=1, max_length=255, pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
    address: str = Field('', max_length=2000)
    pincode: str = Field('', max_length=16)              # the new field
    hero_image: str = Field('', max_length=500)
    about_heading: str = Field('', max_length=200)
    about_body: str = Field('', max_length=20000)
    amenities: list[str] = Field(default_factory=list)
    highlight_cards: list[dict] = Field(default_factory=list)
    room_cards: list[dict] = Field(default_factory=list)
    map_embed: str = Field('', max_length=1000)
    seo: dict = Field(default_factory=dict)
    status: str = Field('draft', pattern=r'^(draft|published)$')


def _as_dict(p: Property) -> dict:
    return {k: getattr(p, k) for k in (
        'id', 'property_code', 'slug', 'address', 'pincode', 'hero_image',
        'about_heading', 'about_body', 'amenities', 'highlight_cards',
        'room_cards', 'map_embed', 'seo', 'status')}


# ---------------------------------------------------------------------------
# tiny {{placeholder}} renderer — mirrors property-template.docx
# ---------------------------------------------------------------------------
_SECTION = re.compile(r'\{\{#(\w+)\}\}(.*?)\{\{/\1\}\}', re.S)
_RAW = re.compile(r'\{\{\{(\w+)\}\}\}')
_VAR = re.compile(r'\{\{\s*(\.|\w+)\s*\}\}')


def _scalars(text: str, ctx) -> str:
    text = _RAW.sub(lambda m: str(ctx.get(m.group(1), '')) if isinstance(ctx, dict) else '', text)

    def sub(m):
        key = m.group(1)
        if key == '.':
            return html.escape('' if isinstance(ctx, (dict, list)) else str(ctx))
        return html.escape(str(ctx.get(key, ''))) if isinstance(ctx, dict) else ''
    return _VAR.sub(sub, text)


def render(data: dict, template: str = None) -> str:
    template = template or PROPERTY_TEMPLATE

    def section(m):
        items = data.get(m.group(1), [])
        items = items if isinstance(items, list) else []
        return ''.join(_scalars(m.group(2), it) for it in items)
    return _scalars(_SECTION.sub(section, template), data)


PROPERTY_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{{property_code}} — Workspace by Emlen</title></head>
<body>
  <header><a href="/">Workspace by Emlen</a></header>
  <section class="hero">
    <h1>{{property_code}}</h1>
    <p class="address">{{address}} · {{pincode}}</p>
    <a class="btn-red" href="/enquiry/">Enquire now</a>
  </section>
  <section class="about">
    <h2>{{about_heading}}</h2>
    <div>{{{about_body}}}</div>
  </section>
  <section class="amenities"><ul>{{#amenities}}<li>{{.}}</li>{{/amenities}}</ul></section>
  <section class="highlights">{{#highlight_cards}}<div class="card"><h3>{{title}}</h3><p>{{body}}</p></div>{{/highlight_cards}}</section>
  <section class="rooms">{{#room_cards}}<div class="room"><h3>{{name}}</h3><p>{{price}} · {{seats}} seats</p></div>{{/room_cards}}</section>
  <footer>© Workspace by Emlen</footer>
</body></html>"""


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
@router.post('/api/properties', status_code=201)
def create_property(body: PropertyInput, db: Session = Depends(get_db), user: User = Depends(admin)):
    if db.scalar(select(Property.id).where(Property.slug == body.slug)):
        raise HTTPException(409, 'A property with that slug already exists')
    p = Property(**body.model_dump())
    db.add(p)
    db.commit()
    db.refresh(p)
    return {'id': p.id, 'slug': p.slug, 'url': f'/properties/{p.slug}/'}


@router.get('/api/properties')
def list_properties(db: Session = Depends(get_db), user: User = Depends(admin)):
    rows = db.scalars(
        select(Property).where(Property.deleted_at.is_(None)).order_by(Property.property_code).limit(MAX)
    ).all()
    return [{'id': r.id, 'property_code': r.property_code, 'slug': r.slug,
             'pincode': r.pincode, 'status': r.status} for r in rows]


@router.patch('/api/properties/{slug}')
def update_property(slug: str, body: PropertyInput, db: Session = Depends(get_db), user: User = Depends(admin)):
    p = db.scalar(select(Property).where(Property.slug == slug, Property.deleted_at.is_(None)))
    if not p:
        raise HTTPException(404, 'Property not found')
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    p.updated_at = utcnow()
    db.commit()
    return {'id': p.id, 'slug': p.slug}


@router.get('/api/properties/{slug}')
def get_property(slug: str, db: Session = Depends(get_db)):
    p = db.scalar(select(Property).where(Property.slug == slug, Property.deleted_at.is_(None)))
    if not p:
        raise HTTPException(404, 'Property not found')
    return _as_dict(p)


@router.get('/properties/{slug}')
def render_property(slug: str, db: Session = Depends(get_db)):
    """The page itself — rendered from the PostgreSQL row via the template."""
    p = db.scalar(select(Property).where(
        Property.slug == slug, Property.deleted_at.is_(None), Property.status == 'published'))
    if not p:
        raise HTTPException(404, 'Property not found')
    return Response(render(_as_dict(p)), media_type='text/html')
