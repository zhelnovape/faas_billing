"""metric client_id

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BigIntPK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.add_column("metric", sa.Column("client_id", BigIntPK, nullable=True))
    op.execute(
        "UPDATE metric SET client_id = "
        "(SELECT faas_function.client_id FROM faas_function "
        "WHERE faas_function.id = metric.function_id)"
    )
    with op.batch_alter_table("metric") as batch:
        batch.alter_column("client_id", existing_type=BigIntPK, nullable=False)
        batch.create_foreign_key("fk_metric_client_id_client", "client", ["client_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("metric") as batch:
        batch.drop_constraint("fk_metric_client_id_client", type_="foreignkey")
        batch.drop_column("client_id")
