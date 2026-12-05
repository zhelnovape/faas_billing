from pydantic import BaseModel, ConfigDict

from app.core.time import UtcDatetime


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ts: UtcDatetime
    actor: str
    action: str
    entity_type: str
    entity_id: int | None
    details: dict | None
    request_id: str | None
