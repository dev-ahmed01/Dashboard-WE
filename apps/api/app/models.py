from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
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


class Template(Base):
    __tablename__ = 'templates'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80), default='Solution Category')
    object_key: Mapped[str] = mapped_column(String(400))
    fields: Mapped[list] = mapped_column(JSON, default=list)
    sections: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SharedContent(Base):
    __tablename__ = 'shared_content'
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Page(Base):
    __tablename__ = 'pages'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey('templates.id'), index=True)
    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    template_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    values: Mapped[dict] = mapped_column(JSON, default=dict)
    seo: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    published_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    edit_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    published_edit_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey('categories.id'), nullable=True, index=True)


class Publication(Base):
    __tablename__ = 'publications'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey('pages.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    slug: Mapped[str] = mapped_column(String(255), index=True)
    html: Mapped[str] = mapped_column(Text)
    seo_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint('page_id', 'version'),)


class Redirect(Base):
    __tablename__ = 'redirects'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_path: Mapped[str] = mapped_column(String(255), unique=True)
    to_path: Mapped[str] = mapped_column(String(255))


class Media(Base):
    __tablename__ = 'media'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    object_key: Mapped[str] = mapped_column(String(400), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(90))
    alt_text: Mapped[str] = mapped_column(String(300), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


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


class TemplateRevision(Base):
    """Immutable snapshot of a Template at one version (Stage 4: 'versioned
    template release mechanism'). Template.version is only an optimistic-
    concurrency counter -- it tells you a template changed, not what it
    looked like before. This is the read-only history that was missing:
    one row per version, written right after Template.version is bumped,
    mirroring how Publication already snapshots Page versions on publish.
    No rollback action reads this table yet -- see
    docs/architecture/STAGE4_REMAINING.md."""
    __tablename__ = 'template_revisions'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey('templates.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(80))
    object_key: Mapped[str] = mapped_column(String(400))
    sections: Mapped[list] = mapped_column(JSON, default=list)
    fields: Mapped[list] = mapped_column(JSON, default=list)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint('template_id', 'version'),)


class AuditLog(Base):
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Property(Base):
    """A property page stored as a database row (WordPress-like model).

    One row = one /properties/<slug>/ page. The property-template renders
    these fields; adding a field (e.g. `pincode`) is one new column here +
    one form input, with no per-page file edits. Demonstrates the DB-driven
    architecture the team is moving to.
    """
    __tablename__ = 'properties'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_code: Mapped[str] = mapped_column(String(50), index=True)        # "WE 1001"
    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True)   # "jp-nagar"
    address: Mapped[str] = mapped_column(Text, default='')
    pincode: Mapped[str] = mapped_column(String(16), default='', index=True)  # NEW field (senior's ask)
    hero_image: Mapped[str] = mapped_column(String(500), default='')
    about_heading: Mapped[str] = mapped_column(String(200), default='')
    about_body: Mapped[str] = mapped_column(Text, default='')
    amenities: Mapped[list] = mapped_column(JSON, default=list)               # ["Wi-Fi", ...]
    highlight_cards: Mapped[list] = mapped_column(JSON, default=list)         # [{title, body}, ...]
    room_cards: Mapped[list] = mapped_column(JSON, default=list)              # [{name, price, seats}, ...]
    map_embed: Mapped[str] = mapped_column(String(1000), default='')
    seo: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Category(Base):
    """A content category that groups pages (DB-driven; selectable in the admin menu).

    One row = one category in the sidebar menu; pages reference it via
    Page.category_id. Purely additive to the existing page model — a page with
    no category_id is simply uncategorised.
    """
    __tablename__ = 'categories'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(500), default='', nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default='active', nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Module(Base):
    """A page module ingested from the WE repo's modules.manifest.json.

    The admin reads these rows to drive its add/edit forms: admin_form is the
    field list, columns/table describe where values live, sections is the
    front-end composition. Kept in sync by POST /api/modules/sync. One row per
    WE module; connecting the admin to the WE repo = ingesting this manifest.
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
    # Existing pages use section_N_field_M keys, not new named module fields.
    # Preserve original metadata/provenance and block lossy saves until converted.
    legacy_page_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seo: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    template_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='draft', nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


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
