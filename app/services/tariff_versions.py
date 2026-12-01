from app.models import TariffVersion
from app.services.params_hash import params_hash


class TariffHashMismatch(Exception):
    pass


def verify_params_hash(version: TariffVersion) -> None:
    expected = params_hash(
        version.price_per_call,
        version.price_per_ms,
        version.price_per_gb_second,
        version.cold_start_surcharge,
    )
    if expected != version.params_hash:
        raise TariffHashMismatch(version.id)
