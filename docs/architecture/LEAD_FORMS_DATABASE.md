# Lead/forms database (Stage 5)

A Postgres-backed store for submissions from the public WE site's forms
-- the shared enquiry form (`GSEQ`, `packages/static/forms/enquiry.html`
on the WE side) and the per-family lead-magnet banners
(`solution_consultation()` / the `//HSLM//`-style sections named in the
unified template plan). Additive migration `0004_lead_submissions.py`;
model `app.models.LeadSubmission`; routes in `app/routers/leads.py`.

## Submission contract

`POST /api/leads` — unauthenticated (it's a public form), validated,
length-capped:

```json
{
  "form_key": "enquiry",          // which form: "enquiry", "lead-magnet", etc.
  "source_path": "/workspaces/",  // the WE page the visitor was on
  "name": "Asha Rao",
  "email": "asha@example.test",   // at least one of email/phone required
  "phone": "",
  "message": "Interested in a private office.",
  "fields": {"location_interest": "Jayanagar"}  // any extra form-specific fields
}
```

Returns `{"id": 42, "status": "received"}` on success, `422` if neither
`email` nor `phone` is given.

## Staff endpoints (require a logged-in session)

- `GET /api/leads?status=&form_key=&page=&page_size=` -- paginated,
  newest first.
- `PATCH /api/leads/{id}` with `{"status": "contacted"}` -- one of
  `new`, `contacted`, `qualified`, `closed`, `spam`.

## WE-side wiring: already built, just needs the real endpoint URL

Correction to an earlier assumption in this doc: WE's forms are **not**
markup-only. Every form on the public site (the dedicated enquiry page,
the home-page quick-enquiry widgets, the per-family lead-magnet
banners, the brochure dialog) already calls a shared client-side
delivery helper, `window.EmlenLead` (authored at
`source/runtime/site.js`, built into every page's JS bundle). It
already does exactly what this endpoint needs:

- `EmlenLead.deliver(message, payload, statusEl)` POSTs
  `{page, message, submittedAt, ...payload}` as JSON to
  `window.EMLEN_CONFIG.leadEndpoint`, shows a "Sending..."/success/retry
  status message, and **only** falls back to opening a WhatsApp deep
  link when `leadEndpoint` is empty -- so no lead is ever silently lost
  either way.
- `EMLEN_CONFIG.leadEndpoint` lives in `source/runtime/config.js`,
  which is deliberately uncached/unfingerprinted and documented in that
  file as something to be "edited on the server after deploy."

So wiring WE's forms to this API is **one line once both apps are
deployed**: set `leadEndpoint` in the deployed `config.js` to this API's
public `/api/leads` URL (e.g. `https://<dashboard-host>/api/leads`),
and set Dashboard-WE's `CORS_ORIGIN` to the live WE domain
(`ops/contabo/prepare-production.sh` already does the latter from the
`HOST` argument). This repo has no record of a real production
hostname for either app yet (`ops/contabo/DEPLOY.md` uses the literal
placeholder `WE-admin.your-owned-domain.tld`), so that one line is left
for whoever runs the actual deploy rather than guessed here.

What **was** a genuine gap, now fixed in this pass: `EmlenLead`'s
payload shape (`page`/`message`/`submittedAt` plus raw per-form fields,
sometimes with a `source` key, never `form_key`/`source_path`/`fields`
by those names) did not match `LeadSubmissionInput`'s original strict
contract (`form_key` required, `fields` expected as a nested dict) --
every real submission would have failed validation with a 422 the
moment `leadEndpoint` was set. `LeadSubmissionInput` now accepts extra
keys, and `submit_lead()` maps WE's shape onto the stored columns:
`source` (if present) or else a slug of `page` becomes `form_key`,
`page` becomes `source_path`, and every other extra field is kept in
`fields` for full fidelity. See
`test_we_site_shaped_payload_is_accepted_and_mapped` in
`apps/api/tests/test_lead_submissions.py` for the exact mapping this
locks in.

## Why no rate-limiting/spam infra here

There is no Redis or other shared rate-limit store wired up yet. The create
endpoint validates and caps input server-side, but real abuse protection
(rate limiting, CAPTCHA, honeypot fields) is ops-layer work that belongs
with the Contabo deployment package (`ops/contabo/`), not the API layer
itself -- flagged as follow-up, not faked here.
