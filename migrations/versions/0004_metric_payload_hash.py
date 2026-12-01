"""metric payload_hash

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01 14:00:00
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

metric = sa.table(
    "metric",
    sa.column("id", sa.BigInteger()),
    sa.column("function_id", sa.BigInteger()),
    sa.column("occurred_at", sa.DateTime(timezone=True)),
    sa.column("calls_count", sa.BigInteger()),
    sa.column("duration_ms", sa.BigInteger()),
    sa.column("memory_mb", sa.BigInteger()),
    sa.column("is_cold_start", sa.Boolean()),
    sa.column("payload_hash", sa.CHAR(64)),
)


def hash_row(row) -> str:
    moment = row.occurred_at
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment = moment.astimezone(UTC)
    payload = {
        "function_id": row.function_id,
        "occurred_at": f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z",
        "calls_count": row.calls_count,
        "duration_ms": row.duration_ms,
        "memory_mb": row.memory_mb,
        "is_cold_start": bool(row.is_cold_start),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade() -> None:
    op.add_column("metric", sa.Column("payload_hash", sa.CHAR(64), nullable=True))
    op.add_column(
        "metric",
        sa.Column("hash_version", sa.SmallInteger(), server_default=sa.text("1"), nullable=False),
    )
    bind = op.get_bind()
    rows = bind.execute(sa.select(*metric.c).where(metric.c.payload_hash.is_(None))).all()
    for row in rows:
        bind.execute(
            sa.update(metric).where(metric.c.id == row.id).values(payload_hash=hash_row(row))
        )
    with op.batch_alter_table("metric") as batch:
        batch.alter_column("payload_hash", existing_type=sa.CHAR(64), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("metric") as batch:
        batch.drop_column("hash_version")
        batch.drop_column("payload_hash")
