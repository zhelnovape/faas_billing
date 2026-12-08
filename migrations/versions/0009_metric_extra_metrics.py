"""metric extra_metrics instead of calls_count

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06 12:00:00
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

metric = sa.table(
    "metric",
    sa.column("id", sa.BigInteger()),
    sa.column("function_id", sa.BigInteger()),
    sa.column("occurred_at", sa.DateTime(timezone=True)),
    sa.column("duration_ms", sa.BigInteger()),
    sa.column("memory_mb", sa.BigInteger()),
    sa.column("is_cold_start", sa.Boolean()),
    sa.column("payload_hash", sa.CHAR(64)),
    sa.column("hash_version", sa.SmallInteger()),
)


def hash_row(row, with_calls: bool) -> str:
    moment = row.occurred_at
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment = moment.astimezone(UTC)
    payload = {
        "function_id": row.function_id,
        "occurred_at": f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z",
        "duration_ms": row.duration_ms,
        "memory_mb": row.memory_mb,
        "is_cold_start": bool(row.is_cold_start),
    }
    if with_calls:
        payload["calls_count"] = 1
    else:
        payload["extra_metrics"] = {}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def rehash(version: int) -> None:
    bind = op.get_bind()
    for row in bind.execute(sa.select(*metric.c)).all():
        bind.execute(
            sa.update(metric)
            .where(metric.c.id == row.id)
            .values(payload_hash=hash_row(row, version == 1), hash_version=version)
        )


def upgrade() -> None:
    bind = op.get_bind()
    many = bind.execute(sa.text("SELECT count(*) FROM metric WHERE calls_count <> 1")).scalar()
    if many:
        raise RuntimeError(f"Metrics with calls_count <> 1: {many}. Split them into events first")
    op.add_column(
        "metric",
        sa.Column(
            "extra_metrics",
            sa.JSON().with_variant(JSONB(), "postgresql"),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    with op.batch_alter_table("metric") as batch:
        batch.drop_column("calls_count")
    rehash(2)


def downgrade() -> None:
    op.add_column(
        "metric",
        sa.Column("calls_count", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
    )
    with op.batch_alter_table("metric") as batch:
        batch.alter_column("calls_count", existing_type=sa.BigInteger(), server_default=None)
        batch.drop_column("extra_metrics")
    rehash(1)
