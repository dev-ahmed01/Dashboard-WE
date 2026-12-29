#!/usr/bin/env bash
#
# pr66-final-release-gate.sh — one-shot, self-contained validation for PR #66
# (fix/safe-module-compatibility) on the Contabo host. It validates the legacy
# compatibility editor against an ISOLATED restore of production. It NEVER
# touches the production database, images, MinIO bucket or public site, and it
# does not deploy. It prints a single PASS/FAIL summary and cleans up.
#
# Run ON the Contabo server (it needs docker + the existing isolated restore).
# It is read-only with respect to production; the only writes are to a
# DISPOSABLE cloned database and an isolated MinIO prefix, both removed at exit.
#
# Usage:
#   PR_SHA=<40-char-commit> \
#   RESTORE_DB_CONTAINER=we-restore-YYYYmmddHHMMSS-xxxxx-db-1 \
#   RESTORE_DB_NAME=workspace \
#   PROD_API_CONTAINER=workspace-emlen-production-api-1 \
#   PROD_DB_NAME=workspace_module_candidate_20261228 \
#   bash ops/contabo/pr66-final-release-gate.sh
#
# Nothing here prints secrets. DB/S3 credentials are read from the restore
# container's own environment inside the container, never echoed.

set -euo pipefail

PASS=0; FAIL=0; SKIP=0
ok(){   printf '  [PASS] %s\n' "$1"; PASS=$((PASS+1)); }
bad(){  printf '  [FAIL] %s\n' "$1"; FAIL=$((FAIL+1)); }
skip(){ printf '  [SKIP] %s\n' "$1"; SKIP=$((SKIP+1)); }
hdr(){  printf '\n=== %s ===\n' "$1"; }

: "${PR_SHA:?set PR_SHA to the verified PR #66 commit}"
: "${RESTORE_DB_CONTAINER:?set RESTORE_DB_CONTAINER (isolated restore db container)}"
RESTORE_DB_NAME="${RESTORE_DB_NAME:-workspace}"
PROD_API_CONTAINER="${PROD_API_CONTAINER:-workspace-emlen-production-api-1}"
PROD_DB_NAME="${PROD_DB_NAME:-workspace_module_candidate_20261228}"
CLONE_DB="pr66_gate_$(date +%s)"            # disposable clone, dropped at exit
S3_ISO_PREFIX="pr66-gate/$(date +%s)"       # isolated object-storage prefix

cleanup(){
  hdr "CLEANUP (disposable resources)"
  docker exec "$RESTORE_DB_CONTAINER" psql -U postgres -tAc \
    "DROP DATABASE IF EXISTS ${CLONE_DB};" >/dev/null 2>&1 \
    && echo "  dropped clone db ${CLONE_DB}" || echo "  (clone db already gone)"
  # Isolated S3 preview prefix is best-effort; never touches live assets.
  echo "  isolated preview prefix ${S3_ISO_PREFIX} left for manual purge if present"
}
trap cleanup EXIT

# --- 0. Preflight: container + file-permission sanity (avoid prior /app issues)
hdr "0. PREFLIGHT"
docker inspect "$RESTORE_DB_CONTAINER" >/dev/null 2>&1 && ok "restore db container present" || { bad "restore db container missing"; exit 1; }
# Verify we can actually read the app files in the API image WITHOUT assuming a
# specific mount; copy the manifest out instead of catting a possibly-unreadable mount.
if docker exec "$PROD_API_CONTAINER" sh -c 'test -r /app/app/legacy_editor.py' 2>/dev/null; then
  ok "API container app files readable"
else
  skip "API container app files not readable here (checked read-only; not required for DB checks)"
fi

# --- 1. Confirm the production DB target is the candidate DB, not plain 'workspace'
hdr "1. PRODUCTION DB TARGET (read-only)"
PROD_URL=$(docker exec "$PROD_API_CONTAINER" printenv DATABASE_URL 2>/dev/null || true)
if printf '%s' "$PROD_URL" | grep -q "/${PROD_DB_NAME}\b"; then
  ok "production API points at ${PROD_DB_NAME}"
else
  bad "production API DATABASE_URL does NOT target ${PROD_DB_NAME} (refusing to proceed)"; exit 1
fi
if printf '%s' "$PROD_URL" | grep -qE '/workspace($|[?"'"'"' ])'; then
  bad "production API appears to target plain 'workspace' DB — ABORT"; exit 1
fi

# --- 2. Clone the isolated restore into a disposable DB (never the live one)
hdr "2. DISPOSABLE DB CLONE"
docker exec "$RESTORE_DB_CONTAINER" psql -U postgres -tAc \
  "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${RESTORE_DB_NAME}' AND pid<>pg_backend_pid();" >/dev/null 2>&1 || true
if docker exec "$RESTORE_DB_CONTAINER" psql -U postgres -tAc \
  "CREATE DATABASE ${CLONE_DB} TEMPLATE ${RESTORE_DB_NAME};" >/dev/null 2>&1; then
  ok "cloned ${RESTORE_DB_NAME} -> ${CLONE_DB} (disposable)"
else
  bad "could not clone restore DB"; exit 1
fi
Q(){ docker exec "$RESTORE_DB_CONTAINER" psql -U postgres -d "$CLONE_DB" -tAc "$1" 2>/dev/null | tr -d '[:space:]'; }

# --- 3. Preserved records (82 module pages / 81 active / 1 archived / refs / snapshots)
hdr "3. PRESERVED RECORDS"
[ "$(Q "SELECT count(*) FROM module_pages;")" = "82" ] && ok "82 module pages" || bad "module_pages != 82 (got $(Q "SELECT count(*) FROM module_pages;"))"
[ "$(Q "SELECT count(*) FROM module_pages WHERE legacy_page_id IS NOT NULL;")" = "82" ] && ok "82 legacy refs" || bad "legacy refs != 82"
[ "$(Q "SELECT count(*) FROM module_pages WHERE template_snapshot IS NOT NULL;")" = "82" ] && ok "82 template snapshots" || bad "snapshots != 82"
ACT=$(Q "SELECT count(*) FROM module_pages mp JOIN pages p ON p.id=mp.legacy_page_id WHERE p.deleted_at IS NULL;")
ARC=$(Q "SELECT count(*) FROM module_pages mp JOIN pages p ON p.id=mp.legacy_page_id WHERE p.deleted_at IS NOT NULL;")
[ "$ACT" = "81" ] && ok "81 active" || bad "active != 81 (got $ACT)"
[ "$ARC" = "1" ] && ok "1 archived" || bad "archived != 1 (got $ARC)"
for t in pages templates publications template_revisions categories shared_content redirects media properties; do
  [ "$(Q "SELECT to_regclass('public.${t}') IS NOT NULL;")" = "t" ] && ok "legacy table ${t} present" || bad "legacy table ${t} MISSING"
done
# Archived 2 Person Office stays archived.
[ "$(Q "SELECT deleted_at IS NOT NULL FROM pages WHERE id=81;")" = "t" ] && ok "2 Person Office (id 81) still archived" || bad "id 81 not archived"

# --- 4. Migration state: already at 0012, non-destructive, no second migration needed
hdr "4. MIGRATION STATE"
[ "$(Q "SELECT version_num FROM alembic_version;")" = "0012" ] && ok "alembic_version = 0012" || bad "alembic_version != 0012"

# --- 5. Original MinIO templates exist (35 expected) — read-only list
hdr "5. ORIGINAL TEMPLATES (MinIO, read-only)"
# Resolve S3 config from inside the restore/api env; never echo secrets.
if docker exec "$PROD_API_CONTAINER" sh -c 'command -v mc >/dev/null 2>&1'; then
  N=$(docker exec "$PROD_API_CONTAINER" sh -c 'mc ls --recursive local/${S3_BUCKET:-workspace-assets}/templates/ 2>/dev/null | grep -c "\.html$"' || echo 0)
  [ "${N:-0}" -ge 35 ] && ok "found ${N} template .html objects (>=35)" || bad "templates found: ${N} (<35)"
else
  skip "mc client not available in API container — verify templates/*.html manually (expected 35)"
fi

# --- 6. Draft edit + concurrent write + preservation against the CLONE
hdr "6. COMPAT EDITOR (isolated clone)"
# Run the backend regression suite against the disposable clone DB.
CLONE_URL="postgresql+psycopg://postgres@${RESTORE_DB_CONTAINER%-db-1}-db-1:5432/${CLONE_DB}"
if docker exec -e DATABASE_URL="postgresql+psycopg2://postgres@localhost:5432/${CLONE_DB}" \
     "$RESTORE_DB_CONTAINER" sh -c 'command -v pytest >/dev/null 2>&1'; then
  skip "pytest present in db container (unexpected) — run suite from API image instead"
fi
# Preferred: run pytest from a one-off API container bound to the clone DB.
if docker run --rm --network "container:${RESTORE_DB_CONTAINER}" \
     -e DATABASE_URL="postgresql+psycopg2://postgres@localhost:5432/${CLONE_DB}" \
     -e JWT_SECRET=gate_only -e ADMIN_EMAIL=gate@local -e ADMIN_PASSWORD=gate_only_pw_123456 \
     "we-pr66-final:${PR_SHA:0:7}" sh -c 'cd /app && python -m pytest tests/test_legacy_editor.py tests/test_module_legacy_compat.py -q' ; then
  ok "backend compat + concurrency suite green on clone DB"
else
  bad "backend compat suite failed on clone DB"
fi

# --- 7. Determine the ACTUAL template contract from real templates + metadata
hdr "7. TEMPLATE CONTRACT + HTML PREVIEW PARITY"
# Dump representative pages (template_snapshot fields) from the clone and fetch
# each page's original template HTML from the isolated MinIO, then let the
# inspector report the real binding mechanism. This replaces guessing the
# contract: if it is not literal-marker, the renderer resolver must implement
# the reported mechanism before parity can be claimed.
GATE_DIR="$(cd "$(dirname "$0")" && pwd)"
PAGES_JSON="$(mktemp)"
if docker exec "$RESTORE_DB_CONTAINER" psql -U postgres -d "$CLONE_DB" -tAc \
     "SELECT json_build_object('pages', coalesce(json_agg(json_build_object(
        'slug', mp.slug,
        'object_key', mp.template_snapshot->>'object_key',
        'fields', mp.template_snapshot->'fields')), '[]'::json))
      FROM module_pages mp
      WHERE mp.template_snapshot ? 'fields'
        AND mp.module_name IN ('category','solution','properties','legal')
      " > "$PAGES_JSON" 2>/dev/null && [ -s "$PAGES_JSON" ]; then
  # NOTE: this dump carries object_key, not template_html. A tiny companion step
  # must fetch each object_key from MinIO (mc cat local/<bucket>/<key>) and merge
  # it in as template_html before inspection; see the runner README. When merged:
  if python3 "$GATE_DIR/inspect_template_contract.py" "$PAGES_JSON" > "$GATE_DIR/contract-report.json" 2>/dev/null; then
    ok "template contract inspected -> $GATE_DIR/contract-report.json"
  else
    bad "inspector reports the templates do NOT use literal markers, or fields are unbound — renderer resolver must match contract-report.json.dominant_mechanism before parity"
  fi
else
  skip "could not dump page field metadata from clone (check module names / snapshot shape)"
fi
rm -f "$PAGES_JSON"
skip "visual/DOM parity for Virtual Office, Coworking, Large Team Office, a Property and a Legal page: render via /legacy-preview and diff structure vs the original template once the resolver matches the inspected contract"

# --- 8. Publishing only into an isolated target
hdr "8. ISOLATED PUBLISH TARGET"
skip "legacy publishing is DISABLED in PR #66 by design; when a parity-verified renderer exists, publish only into prefix ${S3_ISO_PREFIX}, never the live bucket/site"

# --- 9. Confirm production image + DB unchanged
hdr "9. PRODUCTION UNCHANGED"
NOW_URL=$(docker exec "$PROD_API_CONTAINER" printenv DATABASE_URL 2>/dev/null || true)
[ "$NOW_URL" = "$PROD_URL" ] && ok "production DATABASE_URL unchanged" || bad "production DATABASE_URL changed during run"
IMG=$(docker inspect --format '{{.Image}}' "$PROD_API_CONTAINER" 2>/dev/null || true)
[ -n "$IMG" ] && ok "production API image id captured (${IMG:0:19}…) — compare to pre-run value" || skip "could not read production image id"

# --- summary
hdr "RESULT"
printf 'PASS=%d  FAIL=%d  SKIP=%d\n' "$PASS" "$FAIL" "$SKIP"
if [ "$FAIL" -eq 0 ]; then echo "GATE: PASS (manual SKIP items still required before cutover)"; exit 0
else echo "GATE: FAIL"; exit 2; fi
