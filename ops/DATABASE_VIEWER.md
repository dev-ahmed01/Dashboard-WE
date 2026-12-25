# Viewing the database (the phpMyAdmin equivalent)

The data lives in **PostgreSQL**, never in the Git repo (code and migrations
are versioned; data is not). To browse it like the old WordPress site's
phpMyAdmin, the stack includes **Adminer** — a lightweight web DB viewer.

## Open it

**Locally (dev):**
```
docker compose up -d db adminer
# open http://localhost:8081
```

**Production (Contabo):** Adminer is bound to localhost on the VPS only — it is
never exposed publicly. Reach it through an SSH tunnel:
```
ssh -L 8081:localhost:8081 <your-vps>
# then open http://localhost:8081 in your browser
```

## Log in

| Field | Value |
|-------|-------|
| System | PostgreSQL |
| Server | `db` |
| Username | `workspace` |
| Password | your `POSTGRES_PASSWORD` (from `.env`) |
| Database | `workspace` |

You can then browse every table (`properties`, `pages`, `categories`,
`lead_submissions`, …), see columns like page name / slug / pincode / category,
and read rows — exactly like phpMyAdmin.

## "Is it on Contabo, and is shifting easy?"

Yes. Postgres runs as the `db` container on Contabo; its data is in the
`postgres-data` Docker volume. Moving to another server is a dump + restore:
```
docker compose exec db pg_dump -U workspace -Fc workspace > workspace.dump      # old box
docker compose exec -T db pg_restore -U workspace -d workspace --clean < workspace.dump   # new box
```
Nothing to migrate for the code (it's in Git) — only this one dump travels.
Want it even easier? Point `DATABASE_URL` at a managed Postgres (Neon / Supabase
/ DO) and moving servers becomes just a connection-string change.
