"""tariff version history

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01 15:00:00
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
PRICE_SCALE = Decimal("0.000000001")

tariff = sa.table("tariff", sa.column("id", sa.BigInteger()))
version = sa.table(
    "tariff_version",
    sa.column("id", sa.BigInteger()),
    sa.column("tariff_id", sa.BigInteger()),
    sa.column("valid_from", sa.DateTime(timezone=True)),
    sa.column("price_per_call", sa.Numeric(18, 9)),
    sa.column("price_per_ms", sa.Numeric(18, 9)),
    sa.column("price_per_gb_second", sa.Numeric(18, 9)),
    sa.column("cold_start_surcharge", sa.Numeric(18, 9)),
    sa.column("params_hash", sa.CHAR(64)),
)


def format_price(value) -> str:
    return str(Decimal(value).quantize(PRICE_SCALE, rounding=ROUND_HALF_UP))


def hash_row(row) -> str:
    payload = {
        "price_per_call": format_price(row.price_per_call),
        "price_per_ms": format_price(row.price_per_ms),
        "price_per_gb_second": format_price(row.price_per_gb_second),
        "cold_start_surcharge": format_price(row.cold_start_surcharge),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade() -> None:
    bind = op.get_bind()
    counts = bind.execute(
        sa.select(tariff.c.id, sa.func.count(version.c.id))
        .select_from(tariff.outerjoin(version, version.c.tariff_id == tariff.c.id))
        .group_by(tariff.c.id)
        .having(sa.func.count(version.c.id) != 1)
    ).all()
    if counts:
        ids = ", ".join(str(row[0]) for row in counts)
        raise RuntimeError(f"Tariffs without exactly one version: {ids}. Resolve manually.")

    op.add_column("tariff_version", sa.Column("params_hash", sa.CHAR(64), nullable=True))
    bind.execute(sa.update(version).values(valid_from=EPOCH))
    for row in bind.execute(sa.select(*version.c)).all():
        bind.execute(
            sa.update(version).where(version.c.id == row.id).values(params_hash=hash_row(row))
        )
    with op.batch_alter_table("tariff_version") as batch:
        batch.alter_column("params_hash", existing_type=sa.CHAR(64), nullable=False)
        batch.create_unique_constraint(
            "uq_tariff_version_tariff_id_version_number", ["tariff_id", "version_number"]
        )
        batch.create_unique_constraint(
            "uq_tariff_version_tariff_id_valid_from", ["tariff_id", "valid_from"]
        )


def downgrade() -> None:
    with op.batch_alter_table("tariff_version") as batch:
        batch.drop_constraint("uq_tariff_version_tariff_id_valid_from", type_="unique")
        batch.drop_constraint("uq_tariff_version_tariff_id_version_number", type_="unique")
        batch.drop_column("params_hash")
