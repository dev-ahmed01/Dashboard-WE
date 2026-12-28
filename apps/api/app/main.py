"""Workspace by Emlen API. Publishing is local only; the public WordPress site is not changed.

Stage 4 modularization: this module now only creates the FastAPI app,
configures the lifespan/startup check and CORS, and mounts the domain
routers in app/routers/*.py. Every route's path, method, status code and
handler body is unchanged from the former monolithic version of this
file -- see docs/architecture/MAIN_ROUTER_SPLIT.md for exactly how the
split was done and verified (byte-for-byte extraction, route-table diff,
full test suite).
"""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import SessionLocal
from .security import seed_admin
from .storage import ObjectStore

from .routers import (health, auth, users, overview, templates, official,
    pages, live, seo, shared, media, redirects, leads, publishing, properties,
    categories, modules)


logger = logging.getLogger(__name__)


def _sync_we_definitions() -> None:
    # The WE repo's generated manifest is authoritative. Sync uses the
    # module table as an offline cache and safely refreshes presentation views
    # only if its field definitions changed.
    with SessionLocal() as db:
        modules._module_specs(db)


async def _we_sync_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(_sync_we_definitions)
        except Exception as exc:
            # Never crash the API if GitHub/DB is temporarily unavailable.
            logger.warning('WE manifest sync skipped (%s)', type(exc).__name__)
        await asyncio.sleep(300)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if s.app_environment == 'production' and (
        len(s.jwt_secret) < 32
        or not s.database_url.startswith('postgresql+psycopg://')
        or any('CHANGE_ME' in value for value in (
            s.jwt_secret, s.database_url, s.admin_password, s.s3_secret_key,
        ))
    ):
        raise RuntimeError('Production requires configured secrets and PostgreSQL')
    with SessionLocal() as db:
        seed_admin(db)
    ObjectStore().ensure_bucket()
    # Automatic manifest refresh only when the private WE repository is
    # connected in production. No new public endpoints or shared containers.
    task = asyncio.create_task(_we_sync_loop()) if (
        s.app_environment == 'production' and bool(s.we_repo_token)
    ) else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

app = FastAPI(title='Workspace by Emlen Page Manager API', version='10.0', lifespan=lifespan)
# The admin and the official public WE website are separate HTTPS origins.
# Only these trusted origins may call the API from a browser. Authentication is
# still required for all lead reads/updates and the rest of the admin routes.
_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys([_settings.cors_origin, _settings.public_lead_origin])),
    allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
    allow_headers=['Authorization', 'Content-Type'],
)

for _router_module in (health, auth, users, overview, templates, official, pages, live, seo, shared, media, redirects, leads, publishing, properties, categories, modules):
    app.include_router(_router_module.router)
