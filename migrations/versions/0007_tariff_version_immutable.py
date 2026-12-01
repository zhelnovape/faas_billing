"""tariff version immutable

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02 13:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """
        CREATE FUNCTION forbid_tariff_version_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'tariff_version is immutable';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_tariff_version_immutable
        BEFORE UPDATE OR DELETE ON tariff_version
        FOR EACH ROW EXECUTE FUNCTION forbid_tariff_version_change()
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP TRIGGER trg_tariff_version_immutable ON tariff_version")
    op.execute("DROP FUNCTION forbid_tariff_version_change()")
