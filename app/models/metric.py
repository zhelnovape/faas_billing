from datetime import datetime

from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, BigIntPK
from app.services.payload_hash import HASH_VERSION


class Metric(Base):
    __tablename__ = "metric"
    __table_args__ = (
        UniqueConstraint("client_id", "event_id", name="uq_metric_client_id_event_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128))
    client_id: Mapped[int] = mapped_column(ForeignKey("client.id"))
    function_id: Mapped[int] = mapped_column(ForeignKey("faas_function.id"))
    tariff_version_id: Mapped[int] = mapped_column(ForeignKey("tariff_version.id"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    duration_ms: Mapped[int] = mapped_column(BigInteger)
    memory_mb: Mapped[int] = mapped_column(BigInteger)
    is_cold_start: Mapped[bool] = mapped_column(Boolean, default=False)
    extra_metrics: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), default=dict, server_default=text("'{}'")
    )
    payload_hash: Mapped[str] = mapped_column(CHAR(64))
    hash_version: Mapped[int] = mapped_column(SmallInteger, default=HASH_VERSION)
