"""Workspace by Emlen API. Publishing is local only; the public WordPress site is not changed.

Stage 4 modularization: this module now only creates the FastAPI app,
configures the lifespan/startup check and CORS, and mounts the domain
routers in app/routers/*.py. Every route's path, method, status code and
handler body is unchanged from the former monolithic version of this
file -- see docs/architecture/MAIN_ROUTER_SPLIT.md for exactly how the
split was done and verified (byte-for-byte extraction, route-table diff,
full test suite).
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import SessionLocal
from .security import seed_admin
from .storage import ObjectStore

from .routers import (health, auth, users, overview, templates, official,
    pages, live, seo, shared, media, redirects, leads, publishing, properties,
    categories, modules)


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
    yield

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
