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

**Production (Contabo):** the production stack is deliberately locked down —
exactly `db/minio/api/web`, no published ports, everything behind the Caddy
gateway (enforced by `ops/contabo/preflight.sh`). So we do **not** add Adminer
to the production compose. Instead view it on-demand, two safe ways:

*Quick SQL (always available):*
```
ssh <your-vps>
docker compose -f compose.production.yaml exec db psql -U workspace -d workspace
```

*Adminer, temporarily (no change to the locked-down stack):* run a throwaway
Adminer attached to the private network, bound to the VPS loopback, then tunnel:
```
ssh <your-vps>
docker run --rm -d --name adminer-tmp \
  --network workspace-emlen-production_private \
  -p 127.0.0.1:8081:8080 adminer:5
# from your machine:  ssh -L 8081:localhost:8081 <your-vps>  → http://localhost:8081
docker rm -f adminer-tmp     # remove when done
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

## Browser access by URL (no SSH tunnel) — `compose.adminer.yaml`

If you want to just open a link in the browser, run the optional Adminer
overlay. It serves Adminer at `https://<server-ip>:8443` behind **HTTPS + a
login**, and it is **not** part of the locked-down production stack.

One-time setup on the server (paste into Contabo's browser console or any shell):
```
# 1. the stack's DB network (prod is usually workspace-emlen-production_private)
docker network ls | grep emlen

# 2. make a password hash
docker run --rm caddy:2.8-alpine caddy hash-password --plaintext 'CHOOSE-A-PASSWORD'

# 3. add to .env
#    ADMINER_USER=you
#    ADMINER_PASS_HASH=<the hash from step 2>
#    STACK_NETWORK=<network from step 1>

# 4. start it
docker compose --env-file .env -f compose.adminer.yaml up -d
```
Then open **`https://91.90.83.21:8443`**, accept the one-time self-signed-cert
warning, enter the login from step 3, and you get the Postgres login
(Server `db`, user `workspace`, DB `workspace`, your `POSTGRES_PASSWORD`).

Stop it when you don't need it: `docker compose -f compose.adminer.yaml down`.

**Security notes:** it's protected by a password + HTTPS, but it is reachable
from the internet on port 8443. Harden it by (a) using a long password, and
ideally (b) restricting port 8443 to your own IP in the Contabo **Firewall**
(panel → Network → Firewall). A real (non-warning) certificate needs a domain
pointed at the box; the self-signed cert still encrypts the connection.
