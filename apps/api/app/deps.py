"""Shared helpers used across the kept routers (auth, users, leads, modules).

The legacy page-CMS helpers (templates, pages, publications, shared content,
redirects, media) were removed with that system; only the audit/fail helpers,
the auth/user input models and the lead contract remain.
"""
import logging

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .models import AuditLog, LeadSubmission

logger = logging.getLogger(__name__)


def audit(db, user, action, subject, details=None):
    db.add(AuditLog(actor_id=user.id, action=action, subject=subject, details=details or {}))


def fail(code, message):
    raise HTTPException(code, message)


class Login(BaseModel):
    identifier: str | None = None
    email: str | None = None  # Backward-compatible with existing API clients
    password: str


class NewTeamUser(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern='^(admin|editor)$')


class ChangePassword(BaseModel):
    old_password: str
    new_password: str = Field(min_length=12, max_length=256)


class UserStatusUpdate(BaseModel):
    active: bool


class AdminResetPassword(BaseModel):
    new_password: str = Field(min_length=12, max_length=256)


class LeadSubmissionInput(BaseModel):
    """Contract the public WE site's forms submit against. See
    docs/architecture/LEAD_FORMS_DATABASE.md for the WE-side forms this
    corresponds to (the shared enquiry form and the per-page lead-magnet
    banners).

    WE's client-side delivery helper always sends `page`, `message` and
    `submittedAt`, plus whichever raw form fields that particular form collected.
    It does NOT send `form_key`/`source_path`/`fields` by those names, so this
    model accepts any extra keys and submit_lead() maps them onto the stored
    columns."""
    model_config = ConfigDict(extra='allow')
    form_key: str = Field(default='', max_length=80)
    source_path: str = Field(default='', max_length=255)
    name: str = Field(default='', max_length=200)
    email: str = Field(default='', max_length=255)
    phone: str = Field(default='', max_length=50)
    message: str = Field(default='', max_length=4000)
    fields: dict = Field(default_factory=dict)


class LeadStatusUpdate(BaseModel):
    status: str = Field(pattern='^(new|contacted|qualified|closed|spam)$')


def lead_json(lead: LeadSubmission):
    return {'id': lead.id, 'form_key': lead.form_key, 'source_path': lead.source_path,
            'name': lead.name, 'email': lead.email, 'phone': lead.phone,
            'message': lead.message, 'fields': lead.fields, 'status': lead.status,
            'created_at': lead.created_at.isoformat()}
