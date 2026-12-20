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

# (key, default value) -- defaults are the real copy already live on the
# dedicated enquiry form (source/components/forms/enquiry.html in the WE
# site repo), which is reused, unchanged, on both /enquiry/ and the
# brochure-download flow.
FORM_DEFAULTS: tuple[tuple[str, str], ...] = (
    ('module_form_kicker', "Let's talk"),
    ('module_form_heading', 'Enquire about an office'),
    ('module_form_intro', 'Tell us what you need and our team will get in touch shortly.'),
    ('module_form_label_first_name', 'First name'),
    ('module_form_label_last_name', 'Last name (optional)'),
    ('module_form_label_whatsapp', 'WhatsApp number'),
    ('module_form_label_email', 'Email'),
    ('module_form_label_team_size', 'Team size'),
    ('module_form_label_city', 'Preferred city'),
    ('module_form_label_workspace_type', 'Office preference'),
    ('module_form_label_message', 'Requirements (optional)'),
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

# The "Stories that make work feel better" carousel (homepage and, reused
# unchanged, every city/location landing page). The heading itself isn't
# live-patched (its emphasis markup means it isn't a plain-text node), but
# each of its four real testimonials is.
REVIEWS_DEFAULTS: tuple[tuple[str, str], ...] = (
    ('module_reviews_heading', 'Stories that make work feel better'),
    ('module_reviews_item1_quote', '\u201cExcellent workplace in Jayanagar 3rd block.\u201d'),
    ('module_reviews_item1_author', 'K Anand Anand'),
    ('module_reviews_item1_role', 'Workspace visitor'),
    ('module_reviews_item2_quote',
     '\u201cTheir professionalism and attention to detail make a noticeable difference in '
     'the overall experience.\u201d'),
    ('module_reviews_item2_author', 'Saritha Kumari'),
    ('module_reviews_item2_role', 'Henry Harvin Education'),
    ('module_reviews_item3_quote', '\u201cThe space is modern, clean, and well-equipped.\u201d'),
    ('module_reviews_item3_author', 'Jnanesh K'),
    ('module_reviews_item3_role', 'Workspace visitor'),
    ('module_reviews_item4_quote',
     '\u201cThe best you can ask for in the heart of Jayanagar, near main road, yet very '
     'quiet.\u201d'),
    ('module_reviews_item4_author', 'Saandeep K Das'),
    ('module_reviews_item4_role', 'Upman Placements Pvt Ltd'),
    # The one-person-office page shows this same review as a single
    # spotlight testimonial, in its own longer phrasing - a distinct
    # on-page widget, so it is its own editable entry rather than reusing
    # item4 above verbatim.
    ('module_reviews_spotlight_quote',
     'The best you can ask for in the heart of Jayanagar, near main road, yet very quiet. '
     'I thoroughly enjoy coming to office and look forward to meet amazing people especially '
     'the staff at Emlen.'),
    ('module_reviews_spotlight_author', 'Saandeep K Das'),
    ('module_reviews_spotlight_role', 'Upman Placements Pvt Ltd'),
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
