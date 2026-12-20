"""Global content modules: Form, Experience, Reviews.

These are the three blocks Ahmed wants editable in one place and reflected
everywhere they are used -- including the already-live public site, without
needing to republish every page. Each one is a handful of SharedContent rows
("module_<name>_<field>"), pre-seeded (idempotently, never overwriting an
existing row) from the real text currently on the live WE site, so the admin
starts from real content rather than a blank template -- mirroring how the
Legal templates were seeded from the real live pages.

The public site's `live-shared-modules.js` runtime fetches every row in this
prefix through `/_we_live/shared-modules` and patches the matching
`data-we-shared="<key>"` element's text on every page load, the same pattern
already used for the mega-menu feed and the per-page content patches.
"""

MODULE_PREFIX = 'module_'

# (key, default value) -- defaults are the real copy already live on the site.
FORM_DEFAULTS: tuple[tuple[str, str], ...] = (
    ('module_form_heading', 'A workspace partner for your business growth.'),
    ('module_form_intro', 'Move in to a fully managed office, scale at your pace and stay focused on your business.'),
    ('module_form_label_first_name', 'First name'),
    ('module_form_label_last_name', 'Last name'),
    ('module_form_label_whatsapp', 'WhatsApp number'),
    ('module_form_label_email', 'Email'),
    ('module_form_label_team_size', 'Team size'),
    ('module_form_label_workspace_type', 'Workspace type'),
    ('module_form_label_message', 'Anything else?'),
    ('module_form_cta', 'Request a callback'),
)

EXPERIENCE_DEFAULTS: tuple[tuple[str, str], ...] = (
    ('module_experience_value1_title', 'No Deception in Dealing'),
    ('module_experience_value1_copy', 'Straightforward conversations and honest dealings.'),
    ('module_experience_value2_title', 'No Unnecessary Constraints'),
    ('module_experience_value2_copy', 'Flexible workspace options built around your business.'),
    ('module_experience_value3_title', 'No Compromise on Quality'),
    ('module_experience_value3_copy', 'A workplace designed for a dependable everyday experience.'),
    ('module_experience_value4_title', 'No Hidden Terms & Charges'),
    ('module_experience_value4_copy', 'Clear pricing and transparent terms, so you know what to expect before committing.'),
    ('module_experience_stat_seats_value', '500+'),
    ('module_experience_stat_seats_label', 'Seats'),
    ('module_experience_stat_years_value', '2+'),
    ('module_experience_stat_years_label', 'Years of Experience'),
    ('module_experience_stat_companies_value', '109+'),
    ('module_experience_stat_companies_label', 'Companies Assisted'),
)

REVIEWS_DEFAULTS: tuple[tuple[str, str], ...] = (
    ('module_reviews_heading', 'Stories that make work feel better'),
    ('module_reviews_item1_quote',
     'The best you can ask for in the heart of Jayanagar, near main road, yet very quiet. '
     'I thoroughly enjoy coming to office and look forward to meet amazing people especially '
     'the staff at Emlen.'),
    ('module_reviews_item1_author', 'Saandeep K Das'),
    ('module_reviews_item1_company', 'Upman Placements Pvt Ltd'),
)

ALL_MODULE_DEFAULTS: tuple[tuple[str, str], ...] = FORM_DEFAULTS + EXPERIENCE_DEFAULTS + REVIEWS_DEFAULTS


def bootstrap_shared_modules(db) -> int:
    """Create any missing module_* SharedContent rows with their real-content
    default. Never touches a row that already exists, so an admin's edits are
    never overwritten by a later login/bootstrap."""
    from sqlalchemy import select
    from .models import SharedContent  # local import: avoid a cycle with main.py

    existing = {k for (k,) in db.execute(
        select(SharedContent.key).where(SharedContent.key.like(f'{MODULE_PREFIX}%'))).all()}
    created = 0
    for key, default in ALL_MODULE_DEFAULTS:
        if key in existing:
            continue
        db.add(SharedContent(key=key, value=default))
        created += 1
    return created
