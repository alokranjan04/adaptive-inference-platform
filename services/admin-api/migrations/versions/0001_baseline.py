"""Baseline: the control-plane schema exactly as docs/03-data/schema.sql (TC-DAT-001).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-06

This migration is frozen. Later schema changes go into new revisions *and* into schema.sql in
the same PR; tests/contract/test_schema_contract.py checks they agree.
"""

from pathlib import Path

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

SQL = Path(__file__).with_suffix(".sql")


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8"))
    op.execute("RESET search_path")  # schema.sql sets search_path; keep alembic_version in public


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS sopi CASCADE")
