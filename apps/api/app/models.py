from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(20), default='editor')
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    auth_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class LeadSubmission(Base):
    """A lead-magnet / enquiry form submission from the public WE site.

    Public-facing (unauthenticated) create path; staff-only read/update.
    See docs/architecture/LEAD_FORMS_DATABASE.md for the contract the WE
    site's forms submit against.
    """
    __tablename__ = 'lead_submissions'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    form_key: Mapped[str] = mapped_column(String(80), index=True)
    source_path: Mapped[str] = mapped_column(String(255), default='')
    name: Mapped[str] = mapped_column(String(200), default='')
    email: Mapped[str] = mapped_column(String(255), default='')
    phone: Mapped[str] = mapped_column(String(50), default='')
    message: Mapped[str] = mapped_column(Text, default='')
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default='new', index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Module(Base):
    """A page module definition. Served live from the WE repo's
    modules.manifest.json (WE main is the only source); this model is retained
    only as a lightweight type and is not used as a definition store.
    """
    __tablename__ = 'modules'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(160), default='', nullable=False)
    table_name: Mapped[str] = mapped_column(String(120), default='', nullable=False)
    admin_form: Mapped[list] = mapped_column(JSON, default=list)
    columns: Mapped[list] = mapped_column(JSON, default=list)
    sections: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModulePage(Base):
    """A page created under a module. Its field values -- keyed by the module's
    ADMIN_FORM field names -- are stored here in Postgres (values JSON). This is
    the module -> page -> fields flow: pick a module, add a page, enter the
    fields, they persist here; opening the page returns these values.
    """
    __tablename__ = 'module_pages'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    module_name: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    values: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default='draft', nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Compatibility with preserved legacy CMS content (migration 0012). When
    # legacy_page_id is set, this module page is backed by a legacy pages row and
    # is locked against edit/delete/republish until a lossless conversion exists.
    # No index is declared: production's deployed 0012 created none, so the ORM
    # must not assume one exists on the running database.
    legacy_page_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seo: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    template_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ModulePublication(Base):
    """A frozen static HTML snapshot of a module page.

    Publishing a module page renders its template sections + stored values into
    static HTML and freezes it here (one row per version). The live/public page
    serves this static HTML; editing the module_page values and re-publishing
    writes a new version. This is the 'published = static, edit row -> republish'
    loop, kept inside Postgres (writing the file into WE's public/ folder is the
    deploy-time step).
    """
    __tablename__ = 'module_publications'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    module_name: Mapped[str] = mapped_column(String(80), index=True)
    page_id: Mapped[int] = mapped_column(Integer, index=True)
    slug: Mapped[str] = mapped_column(String(255), index=True)
    version: Mapped[int] = mapped_column(Integer)
    html: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
