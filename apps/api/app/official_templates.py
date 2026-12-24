"""Idempotent, approved templates derived from the three existing public pages.

The upstream URLs are fixed and trusted. This module never accepts arbitrary
fetch destinations, never overwrites users' templates/pages, and seeds DRAFTS
rather than publishing to the public site.
"""
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin
import re
from bs4 import BeautifulSoup

from .template_engine import extract
from .repeaters import overlay_metadata

PUBLIC_SITE = 'https://workspacebyemlen.co.uk'
MAX_SOURCE_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class OfficialPage:
    code: str
    title: str
    category: str
    path: str
    page_title: str
    page_slug: str


OFFICIAL_PAGES = (
    OfficialPage('managed', 'Managed Offices — Approved 2026', 'Solution Category',
                 '/managed-office/south-bangalore/', 'Managed Offices', 'managed-offices-base'),
    OfficialPage('one-person', 'One Person Office — Approved 2026', 'Solution',
                 '/managed-office/one-person-office/', 'One Person Office', 'one-person-office-base'),
    OfficialPage('property', 'WE 1001 Jayanagar — Approved 2026', 'Property',
                 '/workspaces/', 'WE 1001 — Jayanagar', 'we-1001-jayanagar-reference'),
    OfficialPage('property-jp-nagar', 'JP Nagar — Approved 2026', 'Property',
                 '/properties/jp-nagar/', 'JP Nagar', 'jp-nagar-property-base'),
    OfficialPage('property-bannerghatta-road', 'Bannerghatta Road — Approved 2026', 'Property',
                 '/properties/bannerghatta-road/', 'Bannerghatta Road', 'bannerghatta-road-property-base'),
    OfficialPage('property-arekere', 'Arekere — Approved 2026', 'Property',
                 '/properties/arekere/', 'Arekere', 'arekere-property-base'),
    OfficialPage('property-birmingham', 'Birmingham — Approved 2026', 'Property',
                 '/properties/birmingham/', 'Birmingham', 'birmingham-property-base'),
    # City/country location landing pages. Both are built from the same
    # shared composer in the WE site repo (packages/site_builder/pages/
    # city.py -- country.py imports it directly), so one reference capture
    # of each covers every live city/country page's section structure.
    OfficialPage('city', 'Bangalore — Approved 2026', 'Location',
                 '/locations/bangalore/', 'Bangalore', 'bangalore-location-base'),
    OfficialPage('country', 'India — Approved 2026', 'Location',
                 '/locations/india/', 'India', 'india-location-base'),
    # Dedicated solution landing pages (2026 rollout). Each reuses the same
    # lightweight, already-approved sections (property-detail hero, quadrant
    # highlights, enquiry value cards, the real location directory and the
    # homepage testimonials) -- see the WE site repo's
    # packages/site_builder/pages/solution.py for the composer that built them.
    OfficialPage('private-office', 'Private Offices — Approved 2026', 'Solution',
                 '/managed-office/private-office/', 'Private Offices', 'private-office-base'),
    OfficialPage('small-team-office', 'Small Team Office — Approved 2026', 'Solution',
                 '/managed-office/small-team-office/', 'Small Team Office', 'small-team-office-base'),
    OfficialPage('large-team-office', 'Large Team Office — Approved 2026', 'Solution',
                 '/managed-office/large-team-office/', 'Large Team Office', 'large-team-office-base'),
    OfficialPage('full-floor-office', 'Full Floor Office — Approved 2026', 'Solution',
                 '/managed-office/full-floor-office/', 'Full Floor Office', 'full-floor-office-base'),
    OfficialPage('coworking', 'Coworking Solutions — Approved 2026', 'Solution Category',
                 '/coworking/', 'Coworking Solutions', 'coworking-solutions-base'),
    OfficialPage('day-office', 'Day Office — Approved 2026', 'Solution Category',
                 '/managed-office/day-office/', 'Day Office', 'day-office-base'),
    OfficialPage('enterprise-gcc', 'Enterprise & GCC — Approved 2026', 'Solution Category',
                 '/managed-office/enterprise-gcc/', 'Enterprise & GCC', 'enterprise-gcc-base'),
    OfficialPage('dedicated-desk', 'Dedicated Desk — Approved 2026', 'Solution',
                 '/coworking/dedicated-desk/', 'Dedicated Desk', 'dedicated-desk-base'),
    OfficialPage('coworking-access-plans', 'Coworking Access Plans — Approved 2026', 'Solution',
                 '/coworking/access-plans/', 'Coworking Access Plans', 'coworking-access-plans-base'),
    OfficialPage('day-pass', 'Day Pass — Approved 2026', 'Solution',
                 '/coworking/day-pass/', 'Day Pass', 'day-pass-base'),
    OfficialPage('meeting-rooms', 'Meeting & Event Spaces — Approved 2026', 'Solution Category',
                 '/meeting-rooms/', 'Meeting & Event Spaces', 'meeting-rooms-base'),
    OfficialPage('training-rooms', 'Training Rooms — Approved 2026', 'Solution',
                 '/meeting-rooms/training-rooms/', 'Training Rooms', 'training-rooms-base'),
    OfficialPage('event-space', 'Event Space — Approved 2026', 'Solution',
                 '/meeting-rooms/event-space/', 'Event Space', 'event-space-base'),
    OfficialPage('virtual-office', 'Virtual Office Solutions — Approved 2026', 'Solution Category',
                 '/virtual-office/', 'Virtual Office Solutions', 'virtual-office-base'),
    # Legal policy pages (privacy, terms, house rules, etc.) are their own
    # module. Each of the 7 real policy routes gets its own approved
    # reference page, seeded from that policy's actual current content, so
    # admins edit the real text for that policy rather than duplicating a
    # generic one. See the WE site repo's legal_policies list in
    # packages/site_builder/pipeline.py for the full set of policy routes.
    # 'legal' (bare code, no prefix) is kept for backward compatibility with
    # the Privacy Policy template already bootstrapped under that key.
    OfficialPage('legal', 'Privacy Policy — Approved 2026', 'Legal',
                 '/legal/privacy-policy/', 'Privacy Policy', 'privacy-policy-base'),
    OfficialPage('legal-terms-of-use', 'Terms of Use — Approved 2026', 'Legal',
                 '/legal/terms-of-use/', 'Terms of Use', 'terms-of-use-base'),
    OfficialPage('legal-payment-policy', 'Payment & Refund Policy — Approved 2026', 'Legal',
                 '/legal/payment-policy/', 'Payment & Refund Policy', 'payment-policy-base'),
    OfficialPage('legal-house-rules', 'House Rules — Approved 2026', 'Legal',
                 '/legal/house-rules/', 'House Rules', 'house-rules-base'),
    OfficialPage('legal-equal-opportunity-statement', 'Equal Opportunity Statement — Approved 2026', 'Legal',
                 '/legal/equal-opportunity-statement/', 'Equal Opportunity Statement',
                 'equal-opportunity-statement-base'),
    OfficialPage('legal-meeting-policy', 'Meeting & Conference Room Policy — Approved 2026', 'Legal',
                 '/legal/meeting-policy/', 'Meeting & Conference Room Policy', 'meeting-policy-base'),
    OfficialPage('legal-internet-access-tos', 'Data Connection & Internet Access ToS — Approved 2026', 'Legal',
                 '/legal/internet-access-tos/', 'Data Connection & Internet Access ToS',
                 'internet-access-tos-base'),
)

LEGAL_PAGE_CODES = {
    'legal-terms-of-use', 'legal-payment-policy', 'legal-house-rules',
    'legal-equal-opportunity-statement', 'legal-meeting-policy', 'legal-internet-access-tos',
}

SOLUTION_PAGE_CODES = {
    'private-office', 'small-team-office', 'large-team-office', 'full-floor-office',
    'dedicated-desk', 'coworking-access-plans',
    'day-pass', 'training-rooms', 'event-space',
}

# Category landing pages that use solution-style HTML but are classified as
# 'Solution Category' in the admin.  Each gets its own template (like the
# managed-office master) rather than sharing the One-Person Office master.
CATEGORY_PAGE_CODES = {
    'coworking', 'day-office', 'enterprise-gcc', 'meeting-rooms', 'virtual-office',
}

LOCATION_PAGE_CODES = {'city', 'country'}

SOLUTION_SECTIONS = (
    ('1A · Hero', ('hero',)),
    ('1B · Values', ('values', 'value', 'highlight')),
    ('3 · Options', ('options', 'office options', 'office type')),
    ('4 · Customisation', ('customisation', 'customization', 'customise', 'customize')),
    ('6 · Benefits', ('benefits', 'benefit')),
    ('7 · How to Get Started', ('how to get started', 'steps', 'journey', 'process')),
    ('8 · Locations', ('locations', 'location')),
    ('9 · FAQs', ('faqs', 'faq', 'questions')),
)
PROPERTY_SECTIONS = (
    ('1A · Hero', ('hero',)),
    ('2 · Photos', ('gallery', 'photos', 'images')),
    ('4 · Amenities', ('amenities', 'facility', 'facilities')),
    ('5 · Solutions', ('solutions', 'solution', 'offices')),
    ('6 · Location & Landmarks', ('landmarks', 'locations', 'location', 'map')),
    ('7 · Testimonials', ('testimonials', 'testimonial', 'reviews', 'review')),
    ('9 · FAQs', ('faqs', 'faq', 'questions')),
)
CATEGORY_SECTIONS = (
    ('1 · Hero', ('hero',)),
    ('2 · Office Types', ('offices', 'office types')),
    ('3 · Other Solutions', ('other solutions', 'more solutions')),
    ('4 · Guided Discovery', ('discovery', 'questions', 'finder')),
    ('5 · Benefits', ('benefits',)),
    ('6 · Why Us', ('why us',)),
    ('7 · FAQs', ('faqs', 'faq')),
)
LEGAL_SECTIONS = (
    ('1 · Hero', ('hero', 'legal-hero')),
    ('2 · Policy Body', ('policy-body', 'legal-body', 'policy', 'article')),
)
LOCATION_SECTIONS = (
    ('1 · Hero', ('hero',)),
    ('2 · Highlights', ('highlights',)),
    ('3 · Services', ('services', 'solutions', 'office types')),
    ('4 · Locations', ('locations', 'location', 'presence')),
    ('5 · Area Guide', ('guide',)),
    ('6 · Property Brochure', ('brochure', 'find-fit', 'find your fit')),
    ('7 · Benefits', ('benefits',)),
    ('8 · Clientele', ('clientele',)),
    ('9 · Enquiry', ('enquiry',)),
    ('10 · Testimonials', ('stories', 'testimonials', 'reviews')),
    ('11 · FAQs', ('faq', 'faqs')),
)


def official_key(code: str) -> str:
    return f'templates/official-workspace-{code}-editor-v2.html'


def legacy_official_key(code: str) -> str:
    return f'templates/official-workspace-{code}-2026.html'


def embedded_styles(item: OfficialPage, html: str) -> str:
    """Embed reviewed CSS with the official page to fix sandboxed srcdoc previews.

    Bundled style assets follow the same build revision as the source HTML.
    No remote CSS or JavaScript execution is required for the admin preview.
    """
    soup=BeautifulSoup(html,'html.parser')
    if soup.find('style',attrs={'data-we-approved-design':'v2'}):
        return html
    css_dir=Path(__file__).with_name('official_pages')/'css'
    sources={
        'managed':'category.css',
        'coworking':'category.css',
        'one-person':'one-person.css',
        'property':'property.css',
        **{code:'property.css' for code in ('property-jp-nagar','property-bannerghatta-road','property-arekere','property-birmingham')},
        'legal':'legal.css',
        **{code:'solution.css' for code in SOLUTION_PAGE_CODES},
        **{code:'solution.css' for code in CATEGORY_PAGE_CODES if code != 'coworking'},
        **{code:'legal.css' for code in LEGAL_PAGE_CODES},
        **{code:'location.css' for code in LOCATION_PAGE_CODES},
    }
    approved={'site.css','site-navigation.css','site-footer.css',
              'matched-card-corners.css',sources[item.code]}
    css=[]
    for tag in list(soup.find_all('link',rel=lambda x:x and 'stylesheet' in x)):
        url=str(tag.get('href',''))
        if '/assets/css/' not in url:continue
        filename=url.rsplit('/',1)[-1]
        lookup=('site.css' if filename=='site.css' else
                'site-navigation.css' if filename.startswith('site-navigation.') else
                'site-footer.css' if filename.startswith('site-footer.') else
                'matched-card-corners.css' if filename.startswith('matched-card-corners.') else
                sources[item.code] if filename.startswith(sources[item.code].split('.')[0]+'.') else None)
        if lookup in approved:
            if lookup not in css:css.append(lookup)
            tag.decompose()
    for filename in ('site.css','site-navigation.css','site-footer.css',
                     'matched-card-corners.css',sources[item.code]):
        if filename not in css:css.append(filename)
    style=soup.new_tag('style')
    style['data-we-approved-design']='v2'
    style.string='\n'.join((css_dir/filename).read_text(encoding='utf-8')
                           for filename in css)
    (soup.head or soup.html).append(style)
    output=str(soup)
    if len(output.encode('utf-8'))>MAX_SOURCE_BYTES:
        raise ValueError('Official template plus bundled CSS exceeds the importer limit')
    return output


def prepare_html(html: str) -> str:
    """Resolve *asset* references to the known public host for admin previews.

    Page/CTA hyperlinks remain whatever they were in the approved template.
    An admin iframe's origin must not accidentally rewrite static assets to the
    admin host. Never change data URIs, external sources, or anchor links.
    """
    if len(html.encode('utf-8')) > MAX_SOURCE_BYTES:
        raise ValueError('The official HTML exceeds the 8 MB importer limit')
    soup = BeautifulSoup(html, 'html.parser')
    if not soup.html:
        raise ValueError('The official source is not a complete HTML document')
    for tag in soup.find_all(True):
        for attribute in ('src', 'poster'):
            value = tag.get(attribute)
            if isinstance(value, str) and value.startswith('/assets/'):
                tag[attribute] = urljoin(PUBLIC_SITE, value)
        if tag.name == 'link' and 'stylesheet' in tag.get('rel', []):
            value = tag.get('href')
            if isinstance(value, str) and value.startswith('/'):
                tag['href'] = urljoin(PUBLIC_SITE, value)
        # Bundled page links to approved PDFs/icons are browser assets too.
        # Without this, the editor preview incorrectly loads /assets/ from
        # admin.workspacebyemlen.co.uk instead of the public website.
        if tag.name in ('a', 'link'):
            value = tag.get('href')
            if isinstance(value, str) and value.startswith('/assets/'):
                tag['href'] = urljoin(PUBLIC_SITE, value)
        if tag.get('srcset'):
            parts = []
            for part in str(tag['srcset']).split(','):
                part = part.strip()
                if part.startswith('/assets/'):
                    words = part.split(maxsplit=1)
                    part = urljoin(PUBLIC_SITE, words[0]) + (' ' + words[1] if len(words)>1 else '')
                parts.append(part)
            tag['srcset'] = ', '.join(parts)
        style = tag.get('style')
        if isinstance(style, str):
            tag['style'] = re.sub(
                r'url\(\s*([\'"]?)(/assets/[^)\'"]+)\1\s*\)',
                lambda m: 'url("' + urljoin(PUBLIC_SITE, m.group(2)) + '")', style
            )
    return str(soup)


def fetch_official(item: OfficialPage) -> str:
    """Import the approved, versioned HTML *bundled inside the API image*.

    The production API network is internal-only and deliberately has no
    internet egress. Never fetch live site pages during login or bootstrap.
    These snapshots are copied from the public WE repo's built HTML, so they
    include real content, section markup and hashed stylesheet references.
    The browser loads normal public assets via HTTPS while the API stays private.
    """
    names = {
        'managed': 'managed.html',
        'one-person': 'one-person.html',
        'property': 'property.html',
        'property-jp-nagar':'property-jp-nagar.html',
        'property-bannerghatta-road':'property-bannerghatta-road.html',
        'property-arekere':'property-arekere.html',
        'property-birmingham':'property-birmingham.html',
        'legal': 'legal.html',
        **{code: code + '.html' for code in SOLUTION_PAGE_CODES},
        **{code: code + '.html' for code in CATEGORY_PAGE_CODES},
        **{code: code + '.html' for code in LEGAL_PAGE_CODES},
        **{code: code + '.html' for code in LOCATION_PAGE_CODES},
    }
    filename = names.get(item.code)
    if filename is None:
        raise ValueError('Unknown official template')
    path = Path(__file__).with_name('official_pages') / filename
    try:
        source = path.read_text(encoding='utf-8')
    except OSError as exc:
        raise RuntimeError(f'Missing bundled approved template: {item.code}') from exc
    if '<html' not in source.lower() or '<section' not in source.lower():
        raise ValueError(f'Invalid bundled approved template: {item.code}')
    return prepare_html(source)


# Stable section IDs come from the approved public website markup, not
# descriptions that may change with each marketing copy revision.
OFFICIAL_SECTION_IDS = {
    'Solution Category': {
        # Managed-office master layout
        'top': '1 · Hero',
        'offices': '2 · Office Types',
        'other-wrap': '3 · Other Solutions',
        'office-checklist': '4 · Office Consultation',
        'benefits': '5 · Benefits',
        'why-us': '6 · Why Us',
        'faq': '7 · FAQs',
        # Solution-style pages reclassified as categories
        'home': '1A · Hero',
        'values': '1B · Values',
        'options': '3 · Options',
        'customise': '4 · Customisation',
        'consultation': 'Office Consultation',
        'how-it-works': '7 · How to Get Started',
        'locations': '8 · Locations',
        'faqs': '9 · FAQs',
    },
    'Solution': {
        'home': '1A · Hero',
        'values': '1B · Values',
        'options': '3 · Options',
        'customise': '4 · Customisation',
        'benefits': '6 · Benefits',
        'consultation': 'Office Consultation',
        'how-it-works': '7 · How to Get Started',
        'locations': '8 · Locations',
        'why-us': 'Why Us',
        'faqs': '9 · FAQs',
    },
    'Property': {
        'top': '1A · Hero',
        'photos': '2 · Photos',
        'highlights': '3 · Highlights',
        'amenities': '4 · Amenities',
        'property-about': '3 · About WE 1001',
        'property-cms-solutions': '5 · Solutions',
        'solutions': '5 · Solutions',
        'property-brochure': '8 · Property Brochure',
        'locations': '6 · Location & Landmarks',
        'testimonials': '7 · Testimonials',
        'enquiry': '8 · Enquiry',
        'faqs': '9 · FAQs',
    },
    'Legal': {
        'legal-hero': '1 · Hero',
        'legal-body': '2 · Policy Body',
    },
    'Location': {
        'city-hero': '1 · Hero',
        'city-highlights': '2 · Highlights',
        'city-services': '3 · Services',
        'city-locations': '4 · Locations',
        'city-guide': '5 · Area Guide',
        'find-fit': '6 · Property Brochure',
        'benefits': '7 · Benefits',
        'city-clientele': '8 · Clientele',
        'city-enquiry': '9 · Enquiry',
        'stories': '10 · Testimonials',
        'city-faq': '11 · FAQs',
    },
}


def _rename_sections(category: str, sections: list[dict], html: str) -> list[dict]:
    """Map each exact extracted node back to its original, stable section ID.

    Marketing headings can change without renaming editor sections. The
    sanitizer has already attached data-we-section IDs, so this is a precise
    mapping even if designers add content or rearrange nesting.
    """
    soup = BeautifulSoup(html, 'html.parser')
    official = OFFICIAL_SECTION_IDS.get(category, {})
    presets = (SOLUTION_SECTIONS if category == 'Solution' else
               PROPERTY_SECTIONS if category == 'Property' else
               LEGAL_SECTIONS if category == 'Legal' else
               LOCATION_SECTIONS if category == 'Location' else
               CATEGORY_SECTIONS + SOLUTION_SECTIONS if category == 'Solution Category' else
               CATEGORY_SECTIONS)
    used = set()
    result = []
    for index, original in enumerate(sections):
        section = dict(original)
        node = soup.find(attrs={'data-we-section': section['id']})
        original_id = (str(node.get('id') or '').lower().strip() if node else '')
        candidates = []
        if original_id in official:
            candidates.append(official[original_id])
        if node:
            for class_name in node.get('class', []):
                if str(class_name).lower() in official:
                    candidates.append(official[str(class_name).lower()])
        # Legacy HTML fragments may have no canonical section IDs.
        hint = (original_id + ' ' + str(section['name'])).lower().strip()
        candidates.extend(title for title, markers in presets
                          if any(marker in hint for marker in markers))
        if index == 0 and not candidates:
            candidates.append(presets[0][0])
        for title in candidates:
            if title not in used:
                section['name'] = title
                used.add(title)
                break
        result.append(section)
    return result


def read_only_section(category: str, name: str) -> bool:
    text=name.lower()
    if category in ('Solution', 'Solution Category'):
        return 'consultation' in text or 'why us' in text
    return False


def _auto_fields(category: str, sections: list[dict], fields: list[dict],
                 source: str, preserve_existing: bool=False) -> list[dict]:
    """Assign editorial fields only to actual content and actionable CTAs.

    Button-like selectors/tabs and FAQs must not gain destination controls.
    This works on both freshly imported templates and pre-existing annotated
    official sources without changing their field keys or saved page values.
    """
    soup=BeautifulSoup(source,'html.parser')
    names={s['id']:s['name'].lower() for s in sections}
    counters={}
    result=[]
    for raw in fields:
        f=dict(raw)
        section=names.get(f['section_id'],'')
        marker=f.get('marker') or 'data-we-field'
        node=soup.find(attrs={marker:f['key']})
        ancestor=node
        classes=set()
        while ancestor is not None and getattr(ancestor,'name',None):
            classes.update(ancestor.get('class',[]))
            ancestor=ancestor.parent
        is_faq='faq' in section or bool(classes&{'faq-item','faq-toggle','faq-answer'})
        selection=bool(classes&{'cz-seg-btn','cz-tile','bn-dot','bn-dot-n','bn-dot-bar',
                                'cz-seg','bn-nav','faq-sign','we-tabs','sol-tab'})
        if node is not None and (node.has_attr('data-size') or node.has_attr('data-pref') or
                                  node.has_attr('data-i') or node.get('role') in ('tab','radio','switch')):
            selection=True
        question=is_faq and (f.get('tag') in ('button','summary') or
               bool(classes&{'faq-toggle'}))
        answer=is_faq and bool(classes&{'faq-answer'})
        is_empty_link=f.get('kind')=='link' and str(f.get('default') or '').strip() in ('','#','#!')
        is_faq_link=f.get('kind')=='link' and bool(classes&{'faq-item','faq-toggle'})
        is_control_link=f.get('kind')=='link' and (selection or is_faq_link)
        locked=read_only_section(category,section) or selection or is_empty_link or is_control_link
        if f['kind']=='icon' or locked:
            f['mode']='static'
        elif not preserve_existing:
            f['mode']='page' if f['kind'] in ('text','textarea','image','link') else 'static'
        f['global_key']=f.get('global_key') if f['mode']=='global' else None

        if f['kind']=='image':
            name='Office card image' if 'options' in section or 'solutions' in section else 'Image'
        elif f['kind']=='link':
            name='CTA destination'
        elif question:
            name='Question'
        elif answer:
            name='Answer'
        elif f['tag']=='h1':
            name='Main heading'
        elif f.get('tag') in ('h2','h3','h4','h5','h6'):
            name='Heading'
        elif f.get('tag')=='li':
            val=' '.join(str(f.get('default','')).split())
            name=('Bullet point — '+val[:62]) if val else 'Bullet point'
        elif f.get('tag')=='p':
            name='Description'
        elif f.get('tag') in ('a','button'):
            name='CTA text' if f['kind'] in ('text','textarea') else 'CTA destination'
        elif f.get('tag') in ('div','strong','b','span'):
            name='Description' if f['kind']=='textarea' else 'Text'
        else:
            name='Description' if f['kind']=='textarea' else 'Text'
        # Preserve an explicitly custom admin label when refining old fields.
        previous=str(f.get('label') or '')
        old_generated=previous.startswith(('Text:','Paragraph:','Button text:','Link destination:',
                                           'List item:', 'H1 heading:','H2 heading:','H3 heading:')) or (
                                           previous in ('Description','CTA link','Link to anchor / destination'))
        if not preserve_existing or old_generated or not previous:
            f['label']=name[:120]
        result.append(f)
    return result


def refine_existing(item: OfficialPage, source: str, sections: list[dict],
                    fields: list[dict]):
    """Migrate an old official template non-destructively; keep field IDs.

    Saved values remain keyed to the exact same annotated elements. New
    repeaters/variants are re-detected; published snapshots are not altered.
    """
    source=embedded_styles(item,source)
    sections=[dict(sec) for sec in sections]
    fields=_auto_fields(item.category,sections,fields,source,preserve_existing=True)
    source,sections=overlay_metadata(source,sections,fields)
    return source,sections,fields



# The public workspace page fills some sections in JavaScript. CMS previews
# deliberately sandbox scripts, so render editable HTML equivalents instead
# of importing empty gallery/FAQ/card containers.
PROPERTY_CSS = """
#property-cms-solutions{padding:60px 0;background:#fffaf6;color:#161616}
#property-cms-solutions .property-cms-inner{width:min(1290px,calc(100% - 40px));margin:auto}
#property-cms-solutions .property-cms-head h2{font:800 clamp(32px,3.7vw,50px)/1.12 'Bricolage Grotesque',Arial,sans-serif;letter-spacing:-.045em}
#property-cms-solutions .property-cms-head p{margin:12px 0 22px;color:#615856;font:400 16px/1.6 Poppins,Arial,sans-serif}
#property-cms-solutions .property-cms-input{position:absolute;opacity:0;pointer-events:none}
#property-cms-solutions .property-cms-tabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0 25px}
#property-cms-solutions .property-cms-tabs label{padding:15px 8px;text-align:center;border-radius:999px;background:#fff;border:1px solid #e7ded7;font:700 14px Poppins,Arial,sans-serif;cursor:pointer}
#property-cms-solutions .property-cms-panel{display:none}
#property-cms-tab-private:checked~.property-cms-tabs label[for=property-cms-tab-private],
#property-cms-tab-coworking:checked~.property-cms-tabs label[for=property-cms-tab-coworking],
#property-cms-tab-meeting:checked~.property-cms-tabs label[for=property-cms-tab-meeting],
#property-cms-tab-additional:checked~.property-cms-tabs label[for=property-cms-tab-additional]{background:#ed2024;color:#fff;border-color:#ed2024}
#property-cms-tab-private:checked~.property-cms-panels #property-cms-private,
#property-cms-tab-coworking:checked~.property-cms-panels #property-cms-coworking,
#property-cms-tab-meeting:checked~.property-cms-panels #property-cms-meeting,
#property-cms-tab-additional:checked~.property-cms-panels #property-cms-additional{display:block}
#property-cms-solutions .property-tab-cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:15px}
#property-cms-solutions .property-cms-card{padding:22px;border-radius:24px;background:linear-gradient(145deg,#fff,#fff8f2);border:1px solid #eee7e4;box-shadow:0 12px 24px rgba(64,38,29,.06)}
#property-cms-solutions .property-cms-card-photo{display:block;width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:15px;margin:0 0 15px;background:#f8ebe0}
#property-cms-solutions .property-cms-card h3{font:800 22px/1.2 'Bricolage Grotesque',Arial,sans-serif}
#property-cms-solutions .property-cms-card p{margin:12px 0;font:400 14px/1.65 Poppins,Arial,sans-serif;color:#514b47}
#property-cms-solutions .property-cms-card small{display:block;color:#ed2024;margin:10px 0;font:700 13px Poppins,Arial,sans-serif}
#property-cms-solutions .property-cms-card a{display:inline-block;background:#ed2024;color:#fff;border-radius:99px;padding:11px 16px;text-decoration:none;font:700 13px Poppins,Arial,sans-serif}
#photos .property-cms-gallery{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0}
#photos .property-cms-gallery figure{margin:0;position:relative;min-height:160px;border-radius:22px;overflow:hidden;background:#fff2e9}
#photos .property-cms-gallery figure:first-child{grid-column:span 2;grid-row:span 2}
#photos .property-cms-gallery img{display:block;width:100%;height:100%;min-height:160px;object-fit:cover}
#photos .property-cms-gallery figcaption{position:absolute;left:10px;bottom:10px;background:rgba(255,255,255,.86);border-radius:18px;padding:6px 10px;font:600 12px Poppins,Arial,sans-serif}
#testimonials .property-cms-reviews{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;width:min(1290px,calc(100% - 40px));margin:24px auto}
#testimonials .property-cms-review{margin:0;background:linear-gradient(140deg,#fff,#fff7f3);border:1px solid #f0e8e2;border-radius:23px;padding:24px;box-shadow:0 9px 25px rgba(66,37,27,.055)}
#testimonials .property-cms-review blockquote{margin:13px 0 22px;font:500 16px/1.52 Poppins,Arial,sans-serif;color:#292320}
#testimonials .property-cms-review strong{display:block;font:700 14px Poppins,Arial,sans-serif;color:#161616}
#testimonials .property-cms-review small{display:block;color:#716866;font:400 12px Poppins,Arial,sans-serif}
#locations .property-cms-map-link{display:inline-flex;margin:13px 0;padding:10px 16px;border-radius:999px;background:#ed2024;color:#fff;text-decoration:none;font:700 13px Poppins,Arial,sans-serif}

@media(max-width:900px){#property-cms-solutions .property-tab-cards{grid-template-columns:repeat(2,minmax(0,1fr))}#photos .property-cms-gallery{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:900px){#testimonials .property-cms-reviews{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:580px){#property-cms-solutions .property-cms-tabs{grid-template-columns:repeat(2,minmax(0,1fr))}#property-cms-solutions .property-tab-cards{grid-template-columns:1fr}}
@media(max-width:580px){#testimonials .property-cms-reviews{grid-template-columns:1fr}}
"""

PROPERTY_CARD_TABS = (
    ('private', 'Private Office', (
        ('One Person Office','A quiet, private workspace to focus on what matters.','Private workspace',
         'one-person-office-dfb5956b.webp'),
        ('Small Team Office','A comfortable team base without the setup overhead.','Team-ready',
         'jp-nagar-workspace-7a871d3c.webp'),
        ('Large Team Office','More space to collaborate, plan and keep growing.','Room to grow',
         'bannerghatta-road-workspace-e85c27e2.webp'),
        ('Full Floor Office','A dedicated workspace for larger teams and operations.','Dedicated floor',
         'workstations-2d09a12b.jpg'),
    )),
    ('coworking', 'Coworking', (
        ('Dedicated Desk','Keep a familiar desk in a shared professional environment.','Regular workspace',
         'community-work-17db361c.jpg'),
        ('Coworking Access Plans','Flexible access for hybrid work and changing schedules.','Flexible access',
         'workstations-2d09a12b.jpg'),
        ('Day Pass','Get a professional place to work whenever you need one.','Day access',
         'jayanagar-workspace-8305969a.jpg'),
    )),
    ('meeting', 'Meeting Rooms', (
        ('Meeting Rooms','A dedicated setting for team and client conversations.','Professional setting',
         'meeting-space-dee1cf8a.jpg'),
        ('Training Rooms','A comfortable space for workshops and group sessions.','Group sessions',
         'private-meeting-room-ca25c712.webp'),
    )),
    ('additional', 'Additional', (
        ('Virtual Office','Build a professional business presence with a lighter footprint.','Business presence',
         'welcome-area-712a74c1.webp'),
        ('Day Office','Use a private workspace for the day when you need extra focus.','Private space',
         'one-person-office-dfb5956b.webp'),
        ('Event Space','A flexible environment for hosting professional gatherings.','Events',
         'community-work-17db361c.jpg'),
        ('Enterprise & GCC','Discuss tailored workspace needs for larger organisations.','Custom plans',
         'workstations-2d09a12b.jpg'),
    )),
)

def hydrate_property(html: str) -> str:
    """Make the approved Property source editable without executing its scripts.

    Keep the original page and its styling. Add CMS-only cards where the public
    page relies on dynamic scripts; never fabricate commercial pricing/reviews.
    """
    soup=BeautifulSoup(html,'html.parser')
    if not soup.head or not soup.body:
        return html
    style=soup.new_tag('style')
    style['id']='property-cms-static-sections'
    style.string=PROPERTY_CSS
    soup.head.append(style)
    photos=soup.find(id='photos')
    if photos and not photos.select_one('.property-cms-gallery'):
        # Pick authentic embedded photo assets from the public page's scripts,
        # but do not interpret or execute JavaScript.
        sources=[]
        for match in re.finditer(
            r'(?:(?:data:image/(?:webp|jpeg|png);base64,[A-Za-z0-9+/=]{90,})|(?:/assets/img/[a-zA-Z0-9_.-]+))',
            html
        ):
            url=match.group(0)
            if url not in sources:
                sources.append(url)
            if len(sources)>=5:break
        if not sources:
            # Real, approved Workspace by Emlen public-site photography.
            # The compiled website keeps gallery data in external JavaScript,
            # which is intentionally disabled in CMS previews. These stable,
            # existing assets preserve a usable, fully populated gallery.
            sources = [
                PUBLIC_SITE+'/assets/img/jayanagar-workspace-8305969a.jpg',
                PUBLIC_SITE+'/assets/img/jp-nagar-workspace-7a871d3c.webp',
                PUBLIC_SITE+'/assets/img/bannerghatta-road-workspace-e85c27e2.webp',
                PUBLIC_SITE+'/assets/img/arekere-workspace-f3cbd409.webp',
                PUBLIC_SITE+'/assets/img/welcome-area-712a74c1.webp',
            ]
        if sources:
            wrapper=soup.new_tag('div')
            wrapper['class']='property-cms-gallery'
            wrapper['data-we-name']='Featured image and gallery'
            for idx in range(max(4,min(5,len(sources)))):
                fig=soup.new_tag('figure')
                img=soup.new_tag('img')
                img['src']=sources[idx%len(sources)]
                img['alt']='Featured workspace' if idx==0 else f'Workspace gallery image {idx}'
                fig.append(img)
                label=soup.new_tag('figcaption')
                label.string='Featured image' if idx==0 else f'Gallery photo {idx}'
                fig.append(label);wrapper.append(fig)
            gallery=photos.find(id='weGalGrid') or photos
            gallery.append(wrapper)
    # The public property solution grid is populated by JavaScript. When
    # importing raw built HTML, replace its empty interactive shell with a
    # self-contained CMS equivalent; never show two Solutions sections.
    live_solutions=soup.find(id='solutions')
    if live_solutions and not live_solutions.select_one('.we-solution-row'):
        live_solutions.decompose()
    if not soup.find(id='property-cms-solutions'):
        section=soup.new_tag('section',id='property-cms-solutions')
        section['data-we-name']='5 · Solutions'
        inner=soup.new_tag('div');inner['class']='property-cms-inner'
        head=soup.new_tag('div');head['class']='property-cms-head'
        h2=soup.new_tag('h2');h2.string='Solutions for every workday'
        p=soup.new_tag('p');p.string='Choose the format that fits your business. Ask our team for a current quote.'
        head.append(h2);head.append(p);inner.append(head)
        for idx,(code,title,items) in enumerate(PROPERTY_CARD_TABS):
            input_el=soup.new_tag('input',attrs={'type':'radio','name':'property-cms-tab','id':'property-cms-tab-'+code})
            input_el['class']='property-cms-input'
            if idx==0:input_el['checked']='checked'
            inner.append(input_el)
        tabs=soup.new_tag('div');tabs['class']='property-cms-tabs';tabs['role']='tablist'
        for code,title,_ in PROPERTY_CARD_TABS:
            tab=soup.new_tag('label');tab['for']='property-cms-tab-'+code
            tab.string=title
            tabs.append(tab)
        inner.append(tabs)
        panels=soup.new_tag('div');panels['class']='property-cms-panels'
        for code,title,items in PROPERTY_CARD_TABS:
            panel=soup.new_tag('div',id='property-cms-'+code);panel['class']='property-cms-panel'
            cards=soup.new_tag('div');cards['class']='property-tab-cards'
            cards['data-we-repeat-name']=title
            for name,description,highlight,photo in items:
                card=soup.new_tag('article');card['class']='property-cms-card'
                image=soup.new_tag('img',alt=f'Illustrative workspace for {name}')
                image['class']='property-cms-card-photo'
                image['src']=PUBLIC_SITE+'/assets/img/'+photo
                heading=soup.new_tag('h3');heading.string=name
                desc=soup.new_tag('p');desc.string=description
                badge=soup.new_tag('small');badge.string=highlight
                price=soup.new_tag('small');price.string='Pricing on request · Speak to our team'
                link=soup.new_tag('a',href='#enquiry');link.string='Get a quote'
                card.extend([image,heading,desc,badge,price,link])
                cards.append(card)
            panel.append(cards);panels.append(panel)
        inner.append(panels);section.append(inner)
        amenities=soup.find(id='amenities')
        if amenities:amenities.insert_after(section)
        else:(soup.find('main') or soup.body).append(section)

    # Original four approved reviews from WE property's reference source.
    # Preserve approved default reviews; editors can maintain verified testimonial content.
    testimonials=soup.find(id='testimonials')
    if testimonials and not testimonials.select_one('.property-cms-reviews'):
        approved_reviews=(
            ('Genuine support',
             'Their professionalism and attention to detail make a noticeable difference in the overall experience.',
             'Saritha Kumari','Henry Harvin Education'),
            ('Thoughtful spaces',
             'The space is modern, clean, and well-equipped.',
             'Jnanesh K','Workspace visitor'),
            ('Great location',
             'The best you can ask for in the heart of Jayanagar, near main road, yet very quiet.',
             'Saandeep K Das','Upman Placements Pvt Ltd'),
            ('Everyday comfort',
             'Excellent workplace in Jayanagar 3rd block.',
             'K Anand Anand','Workspace visitor'),
        )
        reviews=soup.new_tag('div')
        reviews['class']='property-cms-reviews'
        for tag,quote,name,role in approved_reviews:
            card=soup.new_tag('article');card['class']='property-cms-review'
            tag_el=soup.new_tag('small');tag_el.string=tag
            quote_el=soup.new_tag('blockquote');quote_el.string=quote
            author=soup.new_tag('strong');author.string=name
            desc=soup.new_tag('small');desc.string=role
            card.extend([tag_el,quote_el,author,desc]);reviews.append(card)
        testimonials.append(reviews)
    # An editable map destination remains available even though security
    # sandboxing removes embedded third-party map iframes from previews.
    locations=soup.find(id='locations')
    if locations:
        # The location stage was otherwise empty without the public JS.
        stage=locations.find(id='weLcPhotos')
        if stage is not None and not stage.find('img'):
            photo=soup.new_tag('img',alt='Workspace by Emlen — Jayanagar office')
            photo['src']=PUBLIC_SITE+'/assets/img/jayanagar-workspace-8305969a.jpg'
            photo['style']='width:100%;height:100%;object-fit:cover;display:block;border-radius:20px'
            stage.append(photo)
        detail=locations.find(id='weLcCard')
        if detail is not None and not detail.get_text(' ',strip=True):
            title=soup.new_tag('h3');title.string='Jayanagar workspace'
            copy=soup.new_tag('p');copy.string='Jayanagar 3rd Block, Bengaluru'
            detail.extend([title,copy])
    if locations and not locations.select_one('.property-cms-map-link'):
        map_link=soup.new_tag('a',href='https://www.google.com/maps/search/?api=1&query=Workspace+by+Emlen+Jayanagar')
        map_link['class']='property-cms-map-link'
        map_link.string='View workspace on Google Maps'
        map_frame=locations.select_one('.we-lc__mapframe') or locations
        map_frame.append(map_link)
    # Populate JS-rendered FAQ only if the source contains no actual cards.
    faqs=soup.find(id='faqs') or soup.find(id='faq')
    if faqs:
        wrapper=faqs.select_one('.faq-list')
        if wrapper is not None and not wrapper.find('details'):
            # Approved public-site FAQ copy, not generic placeholder text.
            content=(
                ('What workspace options are available?',
                 'Explore private offices, coworking, meeting rooms and flexible workspace options. The best choice depends on your team size, preferred location and working style.'),
                ('Can I choose a short-term plan?',
                 'There are flexible options for different needs. Our team can confirm available terms and minimum commitments for your chosen workspace.'),
                ('Are the offices fully furnished?',
                 'Our managed office options are designed to be move-in ready. Exact furniture, facilities and inclusions depend on the office and plan you select.'),
                ('Which locations can I choose from?',
                 'Our current featured neighbourhoods are Jayanagar, JP Nagar, Bannerghatta Road and Arekere. Ask our team about exact addresses and current availability.'),
                ('How quickly can I move in?',
                 'It depends on the office you choose, availability and any requested changes. The team can confirm the expected move-in date after understanding your needs.'),
            )
            for question,answer in content:
                detail=soup.new_tag('details')
                summary=soup.new_tag('summary');summary.string=question
                paragraph=soup.new_tag('p');paragraph.string=answer
                detail.append(summary);detail.append(paragraph);wrapper.append(detail)
    return str(soup)

LOCATION_CMS_CARDS = 4

LOCATION_CSS = """
.location-cms-pill-input{position:absolute;opacity:0;pointer-events:none}
.we-collage-pill{cursor:pointer}
#location-cms-pill-0:checked~.we-collage-pills label[for=location-cms-pill-0],
#location-cms-pill-1:checked~.we-collage-pills label[for=location-cms-pill-1],
#location-cms-pill-2:checked~.we-collage-pills label[for=location-cms-pill-2],
#location-cms-pill-3:checked~.we-collage-pills label[for=location-cms-pill-3]{color:#161616!important;background:rgba(255,255,255,.7)!important;border-radius:999px!important}
#location-cms-pill-1:checked~.we-collage-pills label[for=location-cms-pill-0],
#location-cms-pill-2:checked~.we-collage-pills label[for=location-cms-pill-0],
#location-cms-pill-3:checked~.we-collage-pills label[for=location-cms-pill-0]{color:#595959!important;background:transparent!important}
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(1),
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(2),
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(3),
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(4){top:0!important;left:0!important;z-index:5!important;transform:scale(1.04)!important;filter:none!important}
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(1) .we-collage-card-points,
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(2) .we-collage-card-points,
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(3) .we-collage-card-points,
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(4) .we-collage-card-points{display:flex!important}
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(1),
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(1),
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(1),
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(2),
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(2),
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(2),
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(3),
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(3),
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(3),
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(4),
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(4),
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(4){top:8%!important;left:11%!important;z-index:1!important;transform:scale(.9)!important;filter:brightness(.85)!important}
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(1) .we-collage-card-points,
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(1) .we-collage-card-points,
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(1) .we-collage-card-points,
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(2) .we-collage-card-points,
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(2) .we-collage-card-points,
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(2) .we-collage-card-points,
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(3) .we-collage-card-points,
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(3) .we-collage-card-points,
#location-cms-pill-3:checked~.we-collage-stack figure:nth-of-type(3) .we-collage-card-points,
#location-cms-pill-0:checked~.we-collage-stack figure:nth-of-type(4) .we-collage-card-points,
#location-cms-pill-1:checked~.we-collage-stack figure:nth-of-type(4) .we-collage-card-points,
#location-cms-pill-2:checked~.we-collage-stack figure:nth-of-type(4) .we-collage-card-points{display:none!important}
"""


def hydrate_location(html: str) -> str:
    """Make the approved City/Country hero pill-nav interactive without JS.

    The public page swaps which workspace-solution photo is in front via an
    external script, which CMS previews strip along with every other script.
    Reimplement the same four-way switch as a pure CSS radio/label hack --
    the same technique hydrate_property uses for the Property page's own
    Solutions tabs -- so clicking a pill in the editor preview still brings
    that solution's photo and sub-options to the front. The four-deep
    diagonal fan on the live site is a JS animation; here the non-selected
    cards recede to one uniform "back" look, which is the CMS-safe
    equivalent, not a pixel copy of the live choreography.
    """
    soup = BeautifulSoup(html, 'html.parser')
    if not soup.head or not soup.body:
        return html
    collage = soup.find('div', class_='we-hero-collage')
    if collage is None or collage.select_one('.location-cms-pill-input'):
        return html
    pills_bar = collage.find('div', class_='we-collage-pills')
    stack = collage.find('div', class_='we-collage-stack')
    cards = stack.find_all('figure', class_='we-hero-collage-img') if stack else []
    pills = pills_bar.find_all('button', class_='we-collage-pill') if pills_bar else []
    if not (pills_bar and stack and cards and len(cards) == len(pills) == LOCATION_CMS_CARDS):
        return html
    for index in range(len(cards)):
        radio = soup.new_tag('input', type='radio', attrs={'name': 'location-cms-pill'})
        radio['id'] = f'location-cms-pill-{index}'
        radio['class'] = 'location-cms-pill-input'
        if index == 0:
            radio['checked'] = 'checked'
        collage.insert(index, radio)
    indicator = pills_bar.find('span', class_='we-collage-pill-indicator')
    if indicator:
        indicator.decompose()
    for index, pill in enumerate(pills):
        pill.name = 'label'
        pill['for'] = f'location-cms-pill-{index}'
        for stale in ('type', 'role', 'aria-selected', 'data-collage-pill'):
            if pill.has_attr(stale):
                del pill[stale]
    style = soup.new_tag('style')
    style['id'] = 'location-cms-static-sections'
    style.string = LOCATION_CSS
    soup.head.append(style)
    return str(soup)


def make_template(item: OfficialPage, html: str):
    """Return sanitized HTML, named sections and automatically editable fields."""
    if item.category == 'Property' and item.code == 'property':
        html = hydrate_property(html)
    if item.category == 'Location':
        html = hydrate_location(html)
    source, sections, fields = extract(embedded_styles(item,html))
    sections = _rename_sections(item.category, sections, source)
    fields = _auto_fields(item.category, sections, fields, source)
    source, sections = overlay_metadata(source, sections, fields)
    # Solution option cards stop at FOUR total, not four extra copies.
    for section in sections:
        if item.category == 'Solution' and 'options' in section['name'].lower():
            for group in section.get('repeaters', []):
                if group['kind'] in ('cards','solutions','options'):
                    group['kind']='options'
                    group['name']='Office options'
                    group['max_additions']=max(0,4-len(group['items']))
    return source, sections, fields

