"""Dashboard-WE API routes: health domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
from functools import lru_cache
from pathlib import Path
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text
from ..db import SessionLocal
from ..storage import ObjectStore

router = APIRouter()


@router.get('/api/health')
def health():
    """Liveness only: the process can respond, but backing stores may be unavailable."""
    return {'ok':True,'service':'Workspace by Emlen API'}


@lru_cache(maxsize=1)
def _migration_heads() -> set[str]:
    config = AlembicConfig(str(Path(__file__).resolve().parents[2] / 'alembic.ini'))
    return set(ScriptDirectory.from_config(config).get_heads())


@router.get('/api/health/ready')
def readiness():
    """Fail closed if PostgreSQL schema or object storage is not ready for editors."""
    try:
        with SessionLocal() as db:
            db.execute(text('SELECT 1'))
            revisions = set(db.execute(text('SELECT version_num FROM alembic_version')).scalars())
            if not revisions or revisions != _migration_heads():
                raise ValueError('Schema revision mismatch')
        store = ObjectStore()
        store.client.head_bucket(Bucket=store.bucket)
    except Exception:
        # Never expose database/storage endpoints, credentials or exception details.
        raise HTTPException(status_code=503, detail='Service unavailable') from None
    return {'status':'ready'}
