"""Dashboard-WE API: content categories (DB-driven page grouping).

A category is a selectable item in the admin menu; pages belong to a category
via Page.category_id and are listed as rows under it. Reading categories and
their pages needs a signed-in user; creating/updating/deleting a category and
(un)assigning pages are staff-only.

Adding a category is one row; grouping a page under it is one column
(Page.category_id) -- no per-page file edits, matching the DB-driven model.
"""
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, func, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Category, Page, User, utcnow
from ..security import admin, current_user
from ..deps import audit, fail, page_json

router = APIRouter()

MAX = 500
SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')


class CategoryInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field('', max_length=160)
    description: str = Field('', max_length=500)
    position: int = Field(0, ge=0, le=10000)
    status: str = Field('active', pattern=r'^(active|hidden)$')


class CategoryPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=500)
    position: int | None = Field(None, ge=0, le=10000)
    status: str | None = Field(None, pattern=r'^(active|hidden)$')


def _slugify(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def _as_dict(c: Category, page_count: int = 0) -> dict:
    return {'id': c.id, 'name': c.name, 'slug': c.slug, 'description': c.description,
            'position': c.position, 'status': c.status, 'page_count': page_count,
            'updated_at': c.updated_at.isoformat()}


def _get(db: Session, slug: str) -> Category:
    c = db.scalar(select(Category).where(Category.slug == slug, Category.deleted_at.is_(None)))
    if not c:
        fail(404, 'Category not found')
    return c


@router.get('/api/categories')
def list_categories(db: Session = Depends(get_db), _: User = Depends(current_user)):
    cats = db.scalars(
        select(Category).where(Category.deleted_at.is_(None))
        .order_by(Category.position, Category.name)).all()
    counts = dict(db.execute(
        select(Page.category_id, func.count(Page.id))
        .where(Page.deleted_at.is_(None), Page.category_id.is_not(None))
        .group_by(Page.category_id)).all())
    return [_as_dict(c, counts.get(c.id, 0)) for c in cats]


@router.post('/api/categories', status_code=201)
def create_category(payload: CategoryInput, db: Session = Depends(get_db),
                    user: User = Depends(admin)):
    if db.scalar(select(func.count(Category.id)).where(Category.deleted_at.is_(None))) >= MAX:
        fail(409, 'Category limit reached')
    slug = _slugify(payload.slug or payload.name)
    if not slug or not SLUG_RE.match(slug):
        fail(422, 'Invalid category slug')
    if db.scalar(select(Category.id).where(Category.slug == slug, Category.deleted_at.is_(None))):
        fail(409, 'A category with this slug already exists')
    c = Category(name=payload.name.strip(), slug=slug,
                 description=payload.description.strip(),
                 position=payload.position, status=payload.status)
    db.add(c)
    db.flush()
    audit(db, user, 'category_create', str(c.id), {'slug': slug})
    db.commit()
    db.refresh(c)
    return _as_dict(c)


@router.patch('/api/categories/{slug}')
def update_category(slug: str, payload: CategoryPatch, db: Session = Depends(get_db),
                    user: User = Depends(admin)):
    c = _get(db, slug)
    data = payload.model_dump(exclude_unset=True)
    for key in ('name', 'description'):
        if data.get(key) is not None:
            setattr(c, key, data[key].strip())
    for key in ('position', 'status'):
        if data.get(key) is not None:
            setattr(c, key, data[key])
    c.updated_at = utcnow()
    audit(db, user, 'category_update', str(c.id), data)
    db.commit()
    db.refresh(c)
    return _as_dict(c)


@router.delete('/api/categories/{slug}')
def delete_category(slug: str, db: Session = Depends(get_db), user: User = Depends(admin)):
    c = _get(db, slug)
    # Pages become uncategorised (archive-don't-delete: the pages are untouched
    # otherwise); the category itself is soft-deleted.
    db.execute(update(Page).where(Page.category_id == c.id).values(category_id=None))
    c.deleted_at = utcnow()
    audit(db, user, 'category_delete', str(c.id), {'slug': slug})
    db.commit()
    return {'ok': True}


@router.get('/api/categories/{slug}/pages')
def category_pages(slug: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    c = _get(db, slug)
    pages = db.scalars(
        select(Page).where(Page.category_id == c.id, Page.deleted_at.is_(None))
        .order_by(Page.updated_at.desc())).all()
    return {'category': _as_dict(c, len(pages)), 'pages': [page_json(p) for p in pages]}


@router.post('/api/categories/{slug}/pages/{page_id}')
def assign_page(slug: str, page_id: int, db: Session = Depends(get_db),
                user: User = Depends(admin)):
    c = _get(db, slug)
    p = db.get(Page, page_id)
    if not p or p.deleted_at is not None:
        fail(404, 'Page not found')
    p.category_id = c.id
    audit(db, user, 'category_assign_page', str(c.id), {'page_id': page_id})
    db.commit()
    return page_json(p)


@router.delete('/api/categories/{slug}/pages/{page_id}')
def unassign_page(slug: str, page_id: int, db: Session = Depends(get_db),
                  user: User = Depends(admin)):
    c = _get(db, slug)
    p = db.get(Page, page_id)
    if not p or p.category_id != c.id:
        fail(404, 'Page not in this category')
    p.category_id = None
    audit(db, user, 'category_unassign_page', str(c.id), {'page_id': page_id})
    db.commit()
    return {'ok': True}
