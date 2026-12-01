"""metric unique client_id event_id

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01 13:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_NAME = "uq_metric_client_id_event_id"
OLD_NAME = "metric_event_id_key"


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    old_names = [
        item["name"]
        for item in inspector.get_unique_constraints("metric")
        if item["column_names"] == ["event_id"]
    ]
    with op.batch_alter_table("metric") as batch:
        for name in old_names:
            batch.drop_constraint(name, type_="unique")
        batch.create_unique_constraint(NEW_NAME, ["client_id", "event_id"])


def downgrade() -> None:
    with op.batch_alter_table("metric") as batch:
        batch.drop_constraint(NEW_NAME, type_="unique")
        batch.create_unique_constraint(OLD_NAME, ["event_id"])
