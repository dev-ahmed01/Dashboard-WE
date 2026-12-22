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

## What WE's side still needs to do (not done in this pass)

The WE repo's `packages/static/forms/enquiry.html` and the lead-magnet
banner markup (`solution_consultation()` and its property/category
equivalents) do not yet `fetch()` this endpoint -- they are currently
markup only, with no submit handler wired to a backend. Wiring that
submit handler, and setting `cors_origin` in Dashboard-WE's deployed
config to the live WE domain, is WE-side follow-up work, flagged here
rather than done blind: it needs the real production API origin, which
isn't available in this sandbox, and changing a shared, already-live
form's behaviour without being able to test it end-to-end against a
real deployment would be exactly the kind of unverified runtime change
`AGENTS.md` asks to avoid.

## Why no rate-limiting/spam infra here

This sandbox has no Redis or other shared rate-limit store. The create
endpoint validates and caps input server-side, but real abuse protection
(rate limiting, CAPTCHA, honeypot fields) is ops-layer work that belongs
with the Contabo deployment package (`ops/contabo/`), not the API layer
itself -- flagged as follow-up, not faked here.
