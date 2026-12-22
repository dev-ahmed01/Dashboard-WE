"""Dashboard-WE API routes: lead/forms domain (Stage 5).

Stores submissions from the public WE site's enquiry form and per-page
lead-magnet banners. The create endpoint is deliberately unauthenticated
(it's a public form a visitor submits) but validated and length-capped;
every other endpoint is staff-only. See
docs/architecture/LEAD_FORMS_DATABASE.md for the submission contract and
docs/architecture/CONTENT_ONLY_SCALING_PATTERNS.md for how this plugs
into the rest of the restructuring.
"""
import re

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User, LeadSubmission
from ..security import current_user
from ..deps import audit, fail, LeadSubmissionInput, LeadStatusUpdate, lead_json

router = APIRouter()

MAX_PAGE_SIZE = 100
VALID_STATUSES = {'new', 'contacted', 'qualified', 'closed', 'spam'}


def _clean(value: str) -> str:
    return value.strip()


_FORM_KEY_SLUG = re.compile(r'[^a-z0-9]+')


def _slug_from_path(path: str) -> str:
    """Best-effort form_key when neither form_key nor source identifies the
    form (older/edge-case callers): turn a page path into a short slug
    rather than leaving every such lead lumped under one generic key."""
    slug = _FORM_KEY_SLUG.sub('-', path.strip('/').lower()).strip('-')
    return slug[:80] or 'enquiry'


@router.post('/api/leads', status_code=201)
def submit_lead(payload: LeadSubmissionInput, db: Session = Depends(get_db)):
    """Public, unauthenticated: a visitor submitting the enquiry or a
    lead-magnet form. No admin session exists at this point.

    WE's EmlenLead.deliver() always sends `page` (the path the form was
    on) and `message` (the already-formatted summary used for the
    WhatsApp fallback), plus a form-specific mix of other fields at the
    top level - not nested under `fields`, and only sometimes including
    a `source` key naming the form. See LeadSubmissionInput's docstring.
    """
    extra = dict(payload.model_extra or {})
    name, email, phone, message = (_clean(payload.name), _clean(payload.email),
                                    _clean(payload.phone), _clean(payload.message))
    if not email and not phone:
        fail(422, 'Provide at least an email or a phone number')
    source_path = _clean(payload.source_path) or _clean(str(extra.pop('page', '') or ''))
    form_key = (_clean(payload.form_key) or _clean(str(extra.pop('source', '') or ''))
                or (_slug_from_path(source_path) if source_path else 'enquiry'))
    merged_fields = {**extra, **(payload.fields or {})}
    merged_fields.pop('submittedAt', None)  # already captured as created_at
    lead = LeadSubmission(
        form_key=form_key[:80],
        source_path=source_path[:255],
        name=name, email=email, phone=phone, message=message,
        fields=merged_fields,
    )
    db.add(lead)
    db.flush()
    db.commit()
    return {'id': lead.id, 'status': 'received'}


@router.get('/api/leads')
def list_leads(
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
    status: str | None = Query(default=None),
    form_key: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
):
    if status is not None and status not in VALID_STATUSES:
        fail(422, 'Unknown status filter')
    q = select(LeadSubmission)
    count_q = select(func.count()).select_from(LeadSubmission)
    if status:
        q = q.where(LeadSubmission.status == status)
        count_q = count_q.where(LeadSubmission.status == status)
    if form_key:
        q = q.where(LeadSubmission.form_key == form_key)
        count_q = count_q.where(LeadSubmission.form_key == form_key)
    total = db.scalar(count_q) or 0
    rows = db.scalars(
        q.order_by(LeadSubmission.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {'items': [lead_json(x) for x in rows], 'total': total, 'page': page, 'page_size': page_size}


@router.patch('/api/leads/{lead_id}')
def update_lead_status(lead_id: int, payload: LeadStatusUpdate, db: Session = Depends(get_db),
                        user: User = Depends(current_user)):
    lead = db.get(LeadSubmission, lead_id)
    if not lead:
        fail(404, 'Lead not found')
    lead.status = payload.status
    audit(db, user, 'lead_status_update', str(lead_id), {'status': payload.status})
    db.commit()
    db.refresh(lead)
    return lead_json(lead)
