import pytest

from app.organizations.time_zone import InvalidTimeZoneError, validate_time_zone


@pytest.mark.parametrize("name", ["Europe/Amsterdam", "Europe/Rome", "Europe/Lisbon", " Europe/Athens "])
def test_iana_names_are_accepted(name: str) -> None:
    assert validate_time_zone(name) == name.strip()


@pytest.mark.parametrize("name", ["CET", "UTC+1", "+01:00", "Europe/Atlantis", "", "Amsterdam"])
def test_abbreviations_offsets_and_unknown_names_are_refused(name: str) -> None:
    with pytest.raises(InvalidTimeZoneError):
        validate_time_zone(name)
