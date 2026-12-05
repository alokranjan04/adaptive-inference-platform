"""TC-DAT-001 (live half): alembic upgrade head on the compose Postgres yields the reference schema."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
EXPECTED_TABLES = 26


def _dsn() -> str:
    return os.environ["SOPI_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def _alembic(*args: str) -> None:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "packages/sopi-core/src")}
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "services/admin-api/alembic.ini", *args],
        cwd=ROOT,
        env=env,
        check=True,
    )


def test_upgrade_downgrade_upgrade() -> None:
    _alembic("upgrade", "head")
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    with psycopg.connect(_dsn()) as conn:
        n = conn.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema='sopi' AND table_type='BASE TABLE'"
        ).fetchone()
        assert n and n[0] == EXPECTED_TABLES
        ver = conn.execute("SELECT version_num FROM public.alembic_version").fetchone()
        assert ver and ver[0] == "0001_baseline"


def test_audit_log_is_append_only() -> None:
    with psycopg.connect(_dsn()) as conn, pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        conn.execute("UPDATE sopi.audit_log SET action = action")
        conn.execute("DELETE FROM sopi.audit_log")
