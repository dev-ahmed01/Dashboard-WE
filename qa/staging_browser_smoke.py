"""Disposable live-stack smoke: Chromium + React + FastAPI + PostgreSQL + MinIO.
No real client credentials or website changes. Requires the staging-smoke workflow.
"""
from pathlib import Path
import os
import httpx
from playwright.sync_api import sync_playwright, expect

ROOT = "http://127.0.0.1:5173"
API = "http://127.0.0.1:8000"
OUT = Path("qa/artifacts")
OUT.mkdir(exist_ok=True, parents=True)

def api_json(method, path, token, **kwargs):
    r = httpx.request(method, API + path, headers={"Authorization":f"Bearer {token}"}, timeout=20, **kwargs)
    assert r.status_code < 400, f"{method} {path}: {r.status_code} {r.text[:600]}"
    return r.json()

def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width":1440,"height":900})
        js_errors = []
        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(ROOT, wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Welcome back.")).to_be_visible()
        identifier = page.get_by_label("Username or email")
        expect(identifier).to_have_attribute("type", "text")
        expect(page.get_by_text("Secure sign-in · Access configured during deployment")).to_have_count(0)
        identifier.fill("admin")
        assert identifier.evaluate("(el) => el.checkValidity()"), "Username must not trigger browser email validation"
        page.get_by_placeholder("Your password").fill(os.environ["ADMIN_PASSWORD"])
        page.get_by_role("button", name="Show password").click()
        expect(page.locator("#login-password")).to_have_attribute("type", "text")
        page.get_by_role("button", name="Hide password").click()
        expect(page.locator("#login-password")).to_have_attribute("type", "password")
        page.screenshot(path=str(OUT/"00_login_screen.png"))
        identifier.fill(os.environ["ADMIN_EMAIL"])
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("heading", name="Category", exact=True)).to_be_visible(timeout=15000)
        # Typography hierarchy is deliberately restrained on desktop.
        def px(selector, property_name="fontSize"):
            return page.locator(selector).first.evaluate(
                "(el, key) => parseFloat(getComputedStyle(el)[key])", property_name
            )
        assert px(".category-heading h1") == 32, "Page title should be 32px"
        assert page.locator(".category-heading p").count() == 0, "Dashboard heading has no redundant description"
        assert px(".category-tabs button") == 14, "Tab labels should be 14px"
        assert px(".category-sidebar .nav-item") == 13, "Sidebar label should be 13px"
        assert px(".category-table-head") == 11, "Table header should be 11px"
        assert page.locator(".category-shell .topbar").is_hidden(), "Redundant account breadcrumb bar must be hidden"
        page.screenshot(path=str(OUT/"01_admin_dashboard.png"))

        # First-time administrator: upload a real HTML fragment and map one variable field.
        # Scoped to the content-type nav only: a separate "Site tools" nav
        # (Leads/Publishing/Templates/SEO/Media Library/Team Access) shares
        # the same .navigation class and would otherwise inflate this count.
        assert page.locator(".navigation:not(.we-admin-nav) .nav-item").count() == 6, \
            "Category, Solution, Property, Location, Legal and Shared Components must be visible"
        for label in ("Category", "Solution", "Property", "Location", "Legal", "Shared Components"):
            assert page.locator(".navigation").get_by_role("button", name=label).count() == 1
        assert page.locator(".category-sidebar>.we-logo-lockup").evaluate(
            "(el) => getComputedStyle(el).backgroundColor"
        ) in ("rgba(0, 0, 0, 0)", "transparent"), "Sidebar logo must not sit on a white card"
        page.locator(".navigation").get_by_role("button", name="Leads").click()
        expect(page.get_by_role("heading", name="Leads", exact=True)).to_be_visible()
        assert page.get_by_role("tab", name="Spam", exact=True).count() == 0, "Spam filter must be hidden"
        assert page.locator(".we-leads-filters").get_by_role("tab").count() == 5
        page.locator(".navigation").get_by_role("button", name="Shared Components").click()
        expect(page.get_by_role("heading", name="Shared Components")).to_be_visible()
        for name in ("Experience", "Reviews"):
            tab=page.get_by_role("tab", name=name, exact=True)
            expect(tab).to_be_visible()
            tab.click()
            expect(page.locator(".we-shared-field").first).to_be_visible(timeout=30000)
        page.locator(".navigation").get_by_role("button", name="Category").click()
        # Subsequent admin page loads must be read-only. Earlier releases
        # synchronised and repaired production templates on EVERY sign-in,
        # producing an opaque 500 banner while browsing unrelated modules.
        maintenance = []
        page.on("request", lambda request: maintenance.append(request.url)
                if request.method == "POST" and "/api/official/" in request.url else None)
        page.reload(wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Category", exact=True)).to_be_visible(timeout=15000)
        page.wait_for_timeout(1500)
        assert not maintenance, f"Unexpected automatic production template mutation: {maintenance}"
        assert page.locator(".alert.error").count()==0, "Admin should not show a startup maintenance error"
        # Each module reuses the approved Category tabs without losing the editor.
        page.locator(".navigation").get_by_role("button", name="Solution").click()
        expect(page.get_by_role("heading", name="Solution", exact=True)).to_be_visible()
        expect(page.get_by_text("One Person Office", exact=False).first).to_be_visible(timeout=30000)
        page.locator(".tabs").get_by_role("tab", name="Add Page").click()
        page.locator("#category-template-select").select_option(label="One Person Office — Approved 2026")
        frame=page.frame_locator('iframe[title="Selected template preview"]')
        expect(frame.locator('style[data-we-approved-design="v2"]')).to_have_count(1,timeout=30000)
        assert frame.locator(".sol-grid").evaluate("(el) => getComputedStyle(el).display")=="grid", "Bundled design must style the preview"
        assert frame.locator("#consultation .lm-offer-big").count()==1, "Static lead magnet remains visible"
        assert frame.locator("#why-us #enquiry").count()==1, "Static Why Us enquiry remains visible"
        page.locator(".tabs").get_by_role("tab", name="All Pages").click()
        page.locator(".navigation").get_by_role("button", name="Property").click()
        expect(page.get_by_role("heading", name="Property", exact=True)).to_be_visible()
        expect(page.locator(".category-tabs").get_by_role("tab", name="All Pages")).to_be_visible(timeout=30000)
        page.locator(".navigation").get_by_role("button", name="Category").click()
        expect(page.get_by_role("heading", name="Category", exact=True)).to_be_visible()
        expect(page.locator(".category-tabs").get_by_role("tab", name="Edit Template")).to_be_visible(timeout=30000)
        assert page.locator(".module-blueprint").count() == 0
        assert page.locator(".module-preload").count() == 0
        assert page.get_by_text("CONTENT MANAGEMENT").count() == 0
        tabs = page.locator(".category-tabs").get_by_role("tab")
        assert tabs.count() == 3
        widths = [tabs.nth(i).bounding_box()["width"] for i in range(3)]
        assert max(widths) - min(widths) < 3, f"Unequal category tabs: {widths}"
        # Run the upload/map/create-page exercise under Legal, not Category.
        # Category (like Solution and Property) now restricts new pages to
        # its one reviewed master template for consistency, so an ad-hoc
        # uploaded template is correctly never offered there for a new page.
        # Legal has no single-master requirement, so it still exercises the
        # exact same generic upload/editor/publish mechanics end to end.
        page.locator(".navigation").get_by_role("button", name="Legal").click()
        expect(page.get_by_role("heading", name="Legal", exact=True)).to_be_visible()
        page.locator(".tabs").get_by_role("tab", name="Edit Template").click()
        page.locator(".we-template-advanced summary").click()
        assert px(".category-upload-dropzone", "minHeight") == 139, "Upload panel should be compact"
        page.screenshot(path=str(OUT/"02_upload_screen.png"))
        html = """<!doctype html><html><head><style>body{font-family:Arial}
        .hero{padding:40px;background:#fff}</style></head><body><main>
        <section class="hero" data-we-section="hero" data-we-name="Hero">
        <h1 data-we-field="hero_heading" data-we-label="Main headline">Original office headline</h1>
        <p>Locked original supporting content</p>
         <div class="cards"><article><div class="card-title">Offices in prime locations</div><svg viewBox="0 0 20 20"><path d="M0 0L10 10"/></svg><p>Move-in ready locations</p></article><article><div class="card-title">Multiple pricing plans</div><svg viewBox="0 0 20 20"><path d="M0 0L10 10"/></svg><p>Flexible pricing</p></article></div>
         <a href="#enquiry">Request a callback <svg viewBox="0 0 20 20"><path d="M0 0L10 10"/></svg></a>
         <a href="tel:+919814953954">Call now</a></section>
        <section data-we-section="benefits" data-we-name="Benefits">
        <h2>Flexible benefits</h2><p>Editable benefit description</p></section>
        <section data-we-section="faq" data-we-name="FAQs">
        <h2>Questions answered</h2><p>This section remains static</p></section>
        </main></body></html>"""
        page.locator('input[type="file"]').set_input_files(
            {"name":"staging-smoke.html","mimeType":"text/html","buffer":html.encode()}
        )
        page.get_by_placeholder("e.g. Managed Office Category").fill("Staging Template")
        page.get_by_role("button", name="Detect and map sections").click()
        expect(page.get_by_text("3 structural sections detected", exact=False)).to_be_visible(timeout=15000)
        expect(page.get_by_role("heading", name="Sections", exact=False)).to_be_visible()
        cards = page.locator(".category-section-card")
        expect(cards).to_have_count(3)
        # Keyboard alternative to dragging uses the same persisted reorder endpoint.
        cards.nth(1).locator(".we-template-drag").press("ArrowUp")
        expect(cards.first.locator(".we-template-section-name")).to_contain_text("Benefits")
        cards.first.locator(".we-template-drag").press("ArrowDown")
        expect(cards.first.locator(".we-template-section-name")).to_contain_text("Hero")
        expect(page.get_by_role("button", name="Preview", exact=True)).to_be_visible()
        page.get_by_role("button", name="Preview", exact=True).click()
        expect(page.locator('iframe[title="Mapped template preview"]')).to_be_visible()
        page.get_by_role("button", name="Hide preview").click()
        expect(cards.first.locator(".map-field")).to_have_count(0)
        cards.first.locator(".we-template-section-name").click()
        expect(cards.first.locator(".map-field").first).to_be_visible()
        cards.nth(1).locator(".we-template-section-name").click()
        expect(cards.first.locator(".map-field")).to_have_count(0)
        expect(cards.nth(1).locator(".map-field").first).to_be_visible()
        cards.first.locator(".we-template-section-name").click()
        expect(cards.nth(1).locator(".map-field")).to_have_count(0)
        expect(cards.first.locator(".map-field").first).to_be_visible()
        # Detected names/content are informative text, not editable mapping fields.
        expect(cards.first.locator("input[aria-label^='Field name:']")).to_have_count(0)
        expect(cards.first.locator(".category-field-summary strong").first).to_be_visible()
        lock_switch = cards.first.get_by_role("switch", name="Keep Hero static")
        expect(lock_switch).to_be_checked()
        expect(cards.first.locator("select[aria-label^='Behavior:']")).to_have_count(0)
        heading_level = cards.first.locator("select[aria-label^='Heading level:']").first
        expect(heading_level).to_be_disabled()
        # Unlock, set one field, lock all controls, then restore previous choices.
        lock_switch.uncheck()
        mode = cards.first.locator("select[aria-label^='Behavior:']").first
        expect(mode).to_have_value("page")
        expect(heading_level).to_be_enabled()
        mode.select_option("static")
        lock_switch.check()
        expect(cards.first.locator("select[aria-label^='Behavior:']")).to_have_count(0)
        expect(heading_level).to_be_disabled()
        lock_switch.uncheck()
        expect(mode).to_have_value("static")
        mode.select_option("page")
        # Save the button's text and URL as editable fields, so they can be
        # shown together under one named button group in the page editor.
        ctas=cards.first.locator(".map-field").filter(has_text="Request a callback")
        assert ctas.count()==2, "Expected separate extracted button text and link"
        for i in range(ctas.count()):
            ctas.nth(i).locator("select[aria-label^='Behavior:']").select_option("page")
        # Keep the Call now destination static to verify it remains visible
        # but cannot be changed in the page editor.
        call_link=cards.first.locator(".map-field").filter(has_text="Link destination: Call now")
        expect(call_link).to_have_count(1)
        call_link.locator("select[aria-label^='Behavior:']").select_option("static")
        # The callback CTA icon is independently editable, not a raw SVG URL.
        svg_fields=cards.first.locator(".map-field").filter(has_text="SVG icon")
        assert svg_fields.count()>=3
        svg_fields.last.locator("select[aria-label^='Behavior:']").select_option("page")
        # Keep the FAQs section fully Static, but make Benefits editable.
        cards.nth(1).locator(".we-template-section-name").click()
        cards.nth(1).get_by_role("switch", name="Keep Benefits static").uncheck()
        cards.first.locator(".we-template-section-name").click()
        page.locator(".approve input[type=checkbox]").check()
        page.screenshot(path=str(OUT/"02_template_mapping.png"))
        page.get_by_role("button", name="Save changes").click()
        expect(page.get_by_text("Template mapping saved", exact=False)).to_be_visible()
        # Deletion is a straightforward yes/no confirmation, no typing.
        page.get_by_role("button", name="Delete template Staging Template").click()
        delete_dialog=page.get_by_role("dialog", name="Delete this template?")
        expect(delete_dialog).to_be_visible()
        expect(delete_dialog.get_by_placeholder("Type the confirmation phrase")).to_have_count(0)
        expect(delete_dialog.get_by_role("button", name="Remove template")).to_be_enabled()
        delete_dialog.get_by_role("button", name="Cancel").click()
        expect(delete_dialog).to_have_count(0)
        # The official Managed Offices preset remains alongside this QA template.
        expect(page.get_by_role("button", name="Delete template Staging Template")).to_have_count(1)

        # Page creation: name -> approved template -> editor.
        page.locator(".tabs").get_by_role("tab", name="Add Page").click()
        page.locator("#category-template-select").select_option(label="Staging Template")
        expect(page.locator('iframe[title="Selected template preview"]')).to_be_visible()
        expect(page.locator(".we-add-workspace")).to_be_visible()
        expect(page.locator(".we-template-choice.is-selected")).to_have_count(1)
        assert px(".we-add-field label") >= 11, "Creation form labels must remain legible"
        assert px(".we-add-field input", "height") >= 44, "Creation form inputs must be touch-friendly"
        page.screenshot(path=str(OUT/"02_add_page.png"))
        page.get_by_placeholder("Enter page name").fill("QA Bengaluru Office")
        page.locator(".category-form-actions").get_by_role("button", name="Add Page").click()
        expect(page.locator(".editor-layout")).to_be_visible(timeout=15000)
        expect(page.locator("#section-editing")).to_be_visible()
        # Keep all section headings visible; FAQs stays explicitly locked.
        expect(page.locator(".editor-section-block")).to_have_count(3)
        expect(page.locator(".editor-section-block").get_by_text("FAQs")).to_have_count(1)
        expect(page.locator("#seo-settings")).to_be_visible()
        expect(page.get_by_label("URL slug")).to_have_count(0)
        expect(page.locator("#page-preview")).to_have_count(0)
        # Native repeaters use the real HTML cards and reproduce their layout.
        highlights=page.locator(".editor-repeat-group").first
        expect(highlights).to_be_visible()
        expect(highlights.locator(".editor-repeat-item")).to_have_count(2)
        expect(highlights.get_by_role("button", name="Add another card")).to_be_visible()
        expect(page.locator(".editor-block-cta")).to_have_count(2)
        expect(page.locator(".editor-block-cta").first.locator("strong")).to_have_text("Request a callback")
        expect(page.locator(".editor-block-cta").nth(1).locator("strong")).to_have_text("Call now")
        expect(page.locator(".editor-block-cta").nth(1).locator(".editor-fixed-destination code")).to_have_text("tel:+919814953954")
        expect(page.locator(".editor-block-cta input[aria-label='Button destination']")).to_have_value("#enquiry")
        # Link editing must update the real href, even for an HTTPS URL whose
        # destination cannot be embedded inside the local CMS preview.
        recording="https://kommodo.ai/i/sCYKuA1fO4ob1o92TkHk"
        page.locator(".editor-block-cta").first.get_by_label("Button destination").fill(recording)
        expect(page.locator(".editor-block-cta").first.get_by_role("link", name="Test this link")).to_have_attribute("href",recording)
        expect(page.locator(".editor-repeat-count")).to_have_count(1)
        side_frame=page.frame_locator('iframe[title="Selected section preview"]')
        expect(side_frame.locator('a[href="'+recording+'"]')).to_have_count(1,timeout=15000)
        # SVG icon picker has recognizable names; changes immediately render
        # a real inline SVG and the original CTA label remains intact.
        cta_icon=page.locator(".editor-block-cta").first.locator(".editor-context-icon")
        cta_icon.locator("summary").click()
        cta_icon.get_by_label("Choose icon",exact=False).select_option("icon:arrow-up-right")
        expect(side_frame.locator('a[href="'+recording+'"] svg path')).to_have_count(2,timeout=15000)
        expect(page.locator(".editor-block-cta").first.get_by_label("Button destination")).to_have_value(recording)
        # Verify a real click in the preview opens the exact destination through
        # a parent-controlled link tester without navigating away from the CMS.
        page.evaluate("window.__testOpened=[];window.open=(url)=>{window.__testOpened.push(url);return null;}")
        side_frame.locator('a[href="'+recording+'"]').click()
        assert recording in page.evaluate("window.__testOpened"), "Preview click did not open the changed CTA link"
        expect(page.locator(".editor-side-preview-feedback")).to_contain_text("separate tab")
        expect(side_frame.locator('a[href="'+recording+'"]')).to_have_count(1)
        # A newly added card is saved as a repeater and updates the live preview.
        highlights.get_by_role("button", name="Add another card").click()
        new_card=highlights.locator(".editor-repeat-item.added").first
        expect(new_card).to_have_attribute("open", "")
        new_card.get_by_label("Card heading").fill("New flexible office benefit")
        expect(new_card.get_by_label("Card heading")).to_have_value("New flexible office benefit")
        expect(highlights.locator(".editor-repeat-item")).to_have_count(3)
        side_frame=page.frame_locator('iframe[title="Selected section preview"]')
        expect(side_frame.get_by_text("New flexible office benefit")).to_be_visible(timeout=15000)
        expect(page.locator(".editor-side-preview")).to_be_visible()
        side_bounds=page.locator(".editor-side-preview").bounding_box()
        fields_bounds=page.locator(".editor-section-rows").bounding_box()
        assert side_bounds["x"]>=fields_bounds["x"]+fields_bounds["width"]-2
        # Opening another section should bring its heading into view.
        page.locator(".editor-section-toggle").nth(1).click()
        expect(side_frame.get_by_text("Flexible benefits")).to_be_visible(timeout=15000)
        page.wait_for_timeout(850)
        benefits_pos=page.locator(".editor-section-block").nth(1).bounding_box()
        assert 0 <= benefits_pos["y"] < 180, "Opening a section should scroll it into view"
        page.locator(".editor-section-toggle").first.click()
        expect(side_frame.get_by_text("New flexible office benefit")).to_be_visible(timeout=15000)
        page.get_by_label("Main headline").fill("Unsaved QA Hero")
        expect(page.get_by_text("Unsaved changes", exact=True)).to_be_visible()
        expect(side_frame.get_by_text("Unsaved QA Hero")).to_be_visible(timeout=15000)
        # Arrow icon is preserved even after the CTA text is rewritten.
        page.locator(".editor-block-cta").first.get_by_label("Button text").fill("Schedule a callback")
        expect(side_frame.get_by_text("Schedule a callback")).to_be_visible(timeout=15000)
        # The original CTA's inline SVG must not be erased with its label.
        expect(side_frame.locator('a[href="'+recording+'"] svg path')).to_have_count(2)
        page.screenshot(path=str(OUT/"03_page_editor_repeaters.png"))
        page.get_by_role("button", name="Full-page preview").click()
        expect(page.locator(".preview-modal")).to_be_visible()
        frame = page.frame_locator('iframe[title="Website preview"]')
        expect(frame.get_by_text("Unsaved QA Hero")).to_be_visible(timeout=12000)
        page.screenshot(path=str(OUT/"04_unsaved_preview.png"))
        # V21: Visual edit mode operates on the SAME draft as the page editor.
        page.get_by_role("button", name="Edit design").click()
        expect(page.locator(".visual-inspector")).to_be_visible()
        frame.locator('h1').click()
        inspector=page.locator(".visual-inspector")
        expect(inspector.get_by_label("Selected element content")).to_be_visible()
        inspector.get_by_label("Selected element content").fill("Visual editor headline")
        inspector.get_by_label("Font size", exact=True).fill("44")
        expect(frame.get_by_text("Visual editor headline")).to_be_visible(timeout=15000)
        expect(frame.locator('h1')).to_have_attribute("style", __import__('re').compile(r'font-size:44px'))
        inspector.get_by_label("Lock selected element").check()
        expect(inspector.get_by_text("This element is locked", exact=False)).to_be_visible()
        inspector.get_by_label("Lock selected element").uncheck()
        # Never expose the Cards per row selector: page editors resize actual
        # cards in the design canvas without needing layout jargon.
        assert page.get_by_text("Cards per row").count()==0
        inspector.get_by_label("Choose repeatable section").select_option(index=1)
        inspector.get_by_role("button", name="Add another card").click()
        expect(frame.locator('.cards > article')).to_have_count(4,timeout=15000)
        # Select a card and apply a size override without affecting other cards.
        frame.locator('.cards > article').first.click(position={'x':15,'y':15})
        expect(inspector.get_by_label("Selected card width")).to_be_visible()
        inspector.get_by_label("Selected card width").select_option("2")
        inspector.get_by_label("Height",exact=True).fill("400")
        expect(frame.locator('.cards > article').first).to_have_attribute("style", __import__('re').compile(r'grid-column:span 2.*height:400px'))
        # V23: Canva-style tools work on the SAME draft and render live.
        page.get_by_role("button", name="Add text", exact=True).click()
        expect(frame.locator('[data-we-design-element]')).to_have_count(1,timeout=15000)
        inspector.get_by_label("Overlay text", exact=True).fill("Flexible office CTA statement")
        expect(frame.get_by_text("Flexible office CTA statement")).to_be_visible(timeout=15000)
        inspector.get_by_label("Overlay Horizontal position").fill("85")
        expect(frame.locator('[data-we-design-element]')).to_have_attribute(
          "style",__import__('re').compile(r'left:85px'))
        page.get_by_role("button", name="Undo design change").click()
        expect(frame.locator('[data-we-design-element]')).to_have_attribute(
          "style",__import__('re').compile(r'left:32px'))
        page.get_by_role("button", name="Redo design change").click()
        expect(frame.locator('[data-we-design-element]')).to_have_attribute(
          "style",__import__('re').compile(r'left:85px'))
        inspector.get_by_role("button", name="Duplicate").click()
        expect(frame.locator('[data-we-design-element]')).to_have_count(2,timeout=15000)
        inspector.get_by_label("Lock overlay").check()
        assert inspector.get_by_role("button", name="Delete").is_disabled()
        inspector.get_by_label("Lock overlay").uncheck()
        inspector.get_by_role("button", name="Delete").click()
        expect(frame.locator('[data-we-design-element]')).to_have_count(1,timeout=15000)
        page.get_by_role("button", name="Add shape").click()
        expect(frame.locator('[data-we-design-element]')).to_have_count(2,timeout=15000)
        if page.get_by_role("button", name="Show layers").get_attribute("aria-pressed")=="false":
            page.get_by_role("button", name="Show layers").click()
        expect(inspector.locator(".designer-layers")).to_be_visible()
        page.get_by_role("button", name="Toggle alignment grid").click()
        page.get_by_label("Preview device").select_option("mobile")
        page.get_by_label("Canvas zoom").select_option("75")
        page.get_by_label("Preview device").select_option("desktop")
        page.get_by_label("Canvas zoom").select_option("100")
        # Verify keyboard nudging from a real focused page element.
        frame.locator('[data-we-design-element]').last.click()
        page.keyboard.press("ArrowRight")
        expect(frame.locator('[data-we-design-element]').last).to_have_attribute(
          "style",__import__('re').compile(r'left:33px'))
        # Drag the on-page corner handle to resize the selected shape.
        # This must persist in the server-rendered preview, not just the DOM.
        last_shape=frame.locator('[data-we-design-element]').last
        resize=frame.locator('[data-we-resize-handle]')
        expect(resize).to_be_visible(timeout=15000)
        box=resize.bounding_box()
        assert box is not None
        page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
        page.mouse.down()
        page.mouse.move(box['x']+box['width']/2+50,box['y']+box['height']/2+40,steps=9)
        page.mouse.up()
        expect(last_shape).to_have_attribute(
          "style",__import__('re').compile(r'width:2\d\dpx!important'),timeout=15000)
        page.screenshot(path=str(OUT/"04_visual_editor.png"))
        page.get_by_role("button", name="Close preview").click()
        page.locator(".page-top").get_by_role("button", name="Save draft").click()
        expect(page.get_by_text("Draft changes saved", exact=False)).to_be_visible()

        # Publishing with SEO data: draft changes must not leak into already-published sitemap.
        page.locator("#seo-settings").scroll_into_view_if_needed()
        page.get_by_label("SEO title").fill("QA office for Bengaluru")
        page.get_by_label("Meta description").fill("A staging-only office page for verifying metadata and publication.")
        expect(page.locator(".we-seo-workspace")).to_be_visible()
        expect(page.locator(".seo-serp-result")).to_contain_text("QA office for Bengaluru")
        # Search/Social mode switch was intentionally removed as clutter.
        assert page.locator(".we-seo-preview-tabs").count()==0
        expect(page.locator(".we-search-preview-desktop")).to_be_visible()
        page.locator(".we-seo-social-fields summary").click()
        page.get_by_label("Social title").fill("QA social link title")
        page.get_by_role("radio", name="Index", exact=True).check()
        expect(page.get_by_role("radio", name="Index", exact=True)).to_be_checked()
        page.get_by_role("checkbox", name="Nofollow").check()
        expect(page.get_by_role("checkbox", name="Nofollow")).to_be_checked()
        page.get_by_role("checkbox", name="Nofollow").uncheck()
        page.get_by_role("checkbox", name="No Archive").check()
        page.get_by_role("checkbox", name="No Image Index").check()
        page.get_by_role("checkbox", name="No Snippet").check()
        expect(page.locator(".seo-serp-muted")).to_contain_text("No Snippet")
        page.locator(".page-top").get_by_role("button", name="Publish locally").click()
        expect(page.get_by_text("Published to the local CMS only", exact=False)).to_be_visible(timeout=15000)
        published_html = httpx.get(API+"/site/qa-bengaluru-office/").text
        assert 'index,follow,noarchive,noimageindex,nosnippet' in published_html
        assert 'QA social link title' in published_html
        sitemap = httpx.get(API+"/sitemap.xml").text
        assert "qa-bengaluru-office" in sitemap, sitemap[:500]
        page.screenshot(path=str(OUT/"05_published.png"))
        page.get_by_role("radio", name="No Index", exact=True).check()
        page.locator(".page-top").get_by_role("button", name="Save draft").click()
        assert "qa-bengaluru-office" in httpx.get(API+"/sitemap.xml").text

        # Remove a referenced template without losing its published page or edit form.
        page.locator(".page-top .backlink").click()
        page.locator(".tabs").get_by_role("tab", name="Edit Template").click()
        page.get_by_label("Template", exact=True).select_option(label="Staging Template")
        page.locator(".we-template-advanced summary").click()
        page.get_by_role("button", name="Delete template Staging Template").click()
        page.get_by_role("dialog", name="Delete this template?").get_by_role("button", name="Remove template").click()
        expect(page.get_by_text("removed from your library", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="Delete template Staging Template")).to_have_count(0)
        page.locator(".tabs").get_by_role("tab", name="All Pages").click()
        assert page.locator(".category-table-row").count() >= 1
        expect(page.locator(".category-table-row").get_by_text("Staging Template")).to_be_visible()
        assert "qa-bengaluru-office" in httpx.get(API+"/sitemap.xml").text

        # Editor: existing role restrictions unchanged (no uploading or publishing).
        t = httpx.post(API+"/api/auth/login", json={"email":os.environ["ADMIN_EMAIL"],"password":os.environ["ADMIN_PASSWORD"]})
        t.raise_for_status()
        token = t.json()["access_token"]
        api_json("POST","/api/users",token,json={"email":"smoke-editor@example.test","password":"Smoke-Editor-Password-2026","role":"editor"})
        page.get_by_role("button", name="Sign out").click()
        page.get_by_placeholder("Enter username or email").fill("smoke-editor@example.test")
        page.get_by_placeholder("Your password").fill("Smoke-Editor-Password-2026")
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("heading", name="Category", exact=True)).to_be_visible(timeout=15000)
        assert page.locator(".tabs").get_by_role("tab",name="Edit Template").count()==0
        assert page.locator(".navigation").get_by_role("button",name="Templates").count()==0
        # The QA page lives under Legal (see above), not the default Category landing.
        page.locator(".navigation").get_by_role("button", name="Legal").click()
        expect(page.get_by_role("heading", name="Legal", exact=True)).to_be_visible()
        page.locator(".category-table-row").first.locator(".category-actions summary").click()
        page.locator(".category-table-row").first.get_by_role("button",name="Edit page").click()
        expect(page.locator(".editor-layout")).to_be_visible()
        assert page.get_by_role("button",name="Publish locally").count()==0
        page.screenshot(path=str(OUT/"06_editor_permissions.png"))
        assert not js_errors, f"JavaScript page errors: {js_errors}"
        browser.close()
        print("PASS real browser: login, upload, map, approve, add page, unsaved preview, save, SEO publish, sitemap, editor role")

if __name__ == "__main__":
    run()
