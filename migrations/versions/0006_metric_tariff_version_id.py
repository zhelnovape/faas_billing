"""metric tariff_version_id

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BigIntPK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    bind = op.get_bind()
    ambiguous = bind.execute(
        sa.text(
            "SELECT t.id FROM tariff t "
            "JOIN faas_function f ON f.tariff_id = t.id "
            "JOIN metric m ON m.function_id = f.id "
            "LEFT JOIN tariff_version v ON v.tariff_id = t.id "
            "GROUP BY t.id HAVING count(DISTINCT v.id) <> 1"
        )
    ).all()
    if ambiguous:
        ids = ", ".join(str(row[0]) for row in ambiguous)
        raise RuntimeError(
            f"Tariffs with metrics and not exactly one version: {ids}. Resolve manually."
        )

    op.add_column("metric", sa.Column("tariff_version_id", BigIntPK, nullable=True))
    op.execute(
        "UPDATE metric SET tariff_version_id = ("
        "SELECT v.id FROM tariff_version v "
        "JOIN faas_function f ON f.tariff_id = v.tariff_id "
        "WHERE f.id = metric.function_id)"
    )
    with op.batch_alter_table("metric") as batch:
        batch.alter_column("tariff_version_id", existing_type=BigIntPK, nullable=False)
        batch.create_foreign_key(
            "fk_metric_tariff_version_id_tariff_version",
            "tariff_version",
            ["tariff_version_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("metric") as batch:
        batch.drop_constraint("fk_metric_tariff_version_id_tariff_version", type_="foreignkey")
        batch.drop_column("tariff_version_id")
