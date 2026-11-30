"""Organization time zone (alembic 0011). Flight timestamps are stored in
UTC; the Application record's date and start hour are local (EU 2023/564
Annex A item 2), so each organization says which zone that is."""

from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

DEFAULT_TIME_ZONE = "Europe/Amsterdam"


class InvalidTimeZoneError(ValueError):
    pass


@lru_cache(maxsize=1)
def _known_zones() -> frozenset[str]:
    return frozenset(available_timezones())


def validate_time_zone(name: str) -> str:
    """Return the name if it is an IANA zone (e.g. "Europe/Rome"); raise
    otherwise. Abbreviations ("CET") and offsets ("+01:00") are refused:
    they do not follow daylight saving time."""
    name = name.strip()
    if name not in _known_zones() or "/" not in name:
        raise InvalidTimeZoneError(
            f"Unknown time zone {name!r}: use an IANA name such as Europe/Amsterdam"
        )
    ZoneInfo(name)
    return name
