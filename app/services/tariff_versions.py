from app.models import TariffVersion
from app.services.params_hash import params_hash


class TariffHashMismatch(Exception):
    def __init__(self, version_id: int, stored_hash: str, expected_hash: str):
        super().__init__(version_id)
        self.version_id = version_id
        self.stored_hash = stored_hash
        self.expected_hash = expected_hash


def verify_params_hash(version: TariffVersion) -> None:
    expected = params_hash(
        version.price_per_call,
        version.price_per_ms,
        version.price_per_gb_second,
        version.cold_start_surcharge,
    )
    if expected != version.params_hash:
        raise TariffHashMismatch(version.id, version.params_hash, expected)
