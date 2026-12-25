"""Shared helpers used across the app/routers/*.py modules.

Extracted from the former monolithic app/main.py (Stage 4 modularization).
Logic is unchanged byte-for-byte from main.py's original helper functions
and Login model; only location moved. See
docs/architecture/MAIN_ROUTER_SPLIT.md for the full rationale and the
verification performed before this split was committed.
"""
import logging

from fastapi import HTTPException
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field

from .models import Template, Page, Publication, SharedContent, AuditLog, LeadSubmission, TemplateRevision


logger = logging.getLogger(__name__)


def snapshot_template_revision(db, t: Template, action: str):
    """Record the immutable history row for a Template version. Call this
    right after bumping t.version (and any other field changes) and before
    db.commit() -- see TemplateRevision's docstring in models.py. Uses
    merge-on-conflict semantics implicitly via the unique (template_id,
    version) constraint: if a revision for this exact version already
    exists (shouldn't happen since version always increases), this is a
    silent no-op rather than a crash, so a retried request can't 500."""
    exists = db.scalar(select(TemplateRevision.id).where(
        TemplateRevision.template_id == t.id, TemplateRevision.version == t.version))
    if exists:
        return
    db.add(TemplateRevision(
        template_id=t.id, version=t.version, action=action, object_key=t.object_key,
        sections=t.sections, fields=t.fields, approved=t.approved,
    ))


def audit(db, user, action, subject, details=None):
    db.add(AuditLog(actor_id=user.id, action=action, subject=subject, details=details or {}))


def fail(code, message):
    raise HTTPException(code, message)


def template_json(t: Template):
    return {'id': t.id, 'name': t.name, 'category': t.category, 'approved': t.approved, 'version': t.version, 'sections': t.sections, 'fields': t.fields, 'created_at': t.created_at.isoformat()}


def page_json(p: Page):
    return {'id': p.id, 'template_id': p.template_id, 'template_name': (p.template_snapshot or {}).get('name', ''), 'template_category': (p.template_snapshot or {}).get('category', 'Solution Category'), 'title': p.title, 'slug': p.slug, 'values': p.values, 'seo': p.seo, 'status': p.status, 'published_version': p.published_version, 'updated_at': p.updated_at.isoformat(),
            'edit_version': p.edit_version, 'archived': p.archived,
            'has_unpublished_changes': bool(p.published_version and p.edit_version > p.published_edit_version),
            'navigation_group': (p.template_snapshot or {}).get('navigation_group'),
            'source_url': (p.template_snapshot or {}).get('source_url'),
            'category_id': p.category_id}


def globals_dict(db):
    return {x.key: x.value for x in db.scalars(select(SharedContent)).all()}


def get_page(db, id):
    p = db.get(Page, id)
    if not p or p.deleted_at is not None:
        fail(404, 'Page not found')
    return p


def get_template(db, id):
    t = db.get(Template, id)
    if not t:
        fail(404, 'Template not found')
    return t


def latest_publication(db, page_id):
    return db.scalar(select(Publication).where(Publication.page_id == page_id).order_by(Publication.version.desc()).limit(1))


class Login(BaseModel):
    identifier: str | None = None
    email: str | None = None  # Backward-compatible with existing API clients
    password: str


class NewTeamUser(BaseModel):
    email: str = Field(min_length=5,max_length=255)
    password: str = Field(min_length=12,max_length=256)
    role: str = Field(pattern='^(admin|editor)$')

class ChangePassword(BaseModel):
    old_password:str
    new_password:str = Field(min_length=12,max_length=256)

class UserStatusUpdate(BaseModel):
    active:bool

class AdminResetPassword(BaseModel):
    new_password:str=Field(min_length=12,max_length=256)

class DeleteTemplatesRequest(BaseModel):
    confirm: bool = False

class ConfirmRequest(BaseModel):
    confirm: bool = False

class FieldConfig(BaseModel):
    key:str
    mode:str=Field(pattern='^(static|page|global)$')
    label:str=Field(min_length=1,max_length=120)
    global_key:str|None=None
    heading_tag:str|None=None
    default:str|None=None

class TemplateMapping(BaseModel):
    fields:list[FieldConfig]
    sections:list[dict]|None=None
    approved:bool=False

class SectionEdit(BaseModel):
    operation: str = Field(pattern='^(delete|import|reorder)$')
    section_id: str = ''
    ordered_section_ids: list[str] | None = None
    source_template_id: int | None = None
    version: int

class NewPage(BaseModel):
    name:str=Field(min_length=1,max_length=200)
    template_id:int
    slug:str|None=None
    navigation_group:str|None=None

class PageUpdate(BaseModel):
    edit_version:int = Field(ge=1, description="Current revision returned by the page API, required to prevent lost edits")
    title:str|None=None
    slug:str|None=None
    values:dict|None=None
    seo:dict|None=None

class PushLiveRequest(BaseModel):
    target: str = Field(min_length=3, max_length=80)
    edit_version: int = Field(ge=1)

class UnpublishRequest(BaseModel):
    target: str = Field(min_length=3, max_length=80)

class SharedUpdate(BaseModel):
    items:dict[str,str]

class MediaAltUpdate(BaseModel):
    alt_text:str=Field(max_length=300)

class RedirectInput(BaseModel):
    from_path:str
    to_path:str

class LeadSubmissionInput(BaseModel):
    """Contract the public WE site's forms submit against. See
    docs/architecture/LEAD_FORMS_DATABASE.md for the WE-side forms this
    corresponds to (the shared enquiry form and the per-page lead-magnet
    banners).

    WE's client-side delivery helper (source/runtime/site.js::EmlenLead)
    always sends `page`, `message` and `submittedAt`, plus whichever raw
    form fields that particular form collected (name, phone, email, and
    a per-form mix of teamSize/workspaceType/requirements/interest/etc.,
    sometimes including a `source` key identifying the form). It does
    NOT send `form_key`/`source_path`/`fields` by those names, and never
    will for every form in one pass — so this model accepts any extra
    keys instead of rejecting the request, and submit_lead() below maps
    them onto the stored columns."""
    model_config=ConfigDict(extra='allow')
    form_key:str=Field(default='',max_length=80)
    source_path:str=Field(default='',max_length=255)
    name:str=Field(default='',max_length=200)
    email:str=Field(default='',max_length=255)
    phone:str=Field(default='',max_length=50)
    message:str=Field(default='',max_length=4000)
    fields:dict=Field(default_factory=dict)

class LeadStatusUpdate(BaseModel):
    status:str=Field(pattern='^(new|contacted|qualified|closed|spam)$')

def lead_json(lead: LeadSubmission):
    return {'id': lead.id, 'form_key': lead.form_key, 'source_path': lead.source_path,
            'name': lead.name, 'email': lead.email, 'phone': lead.phone,
            'message': lead.message, 'fields': lead.fields, 'status': lead.status,
            'created_at': lead.created_at.isoformat()}
