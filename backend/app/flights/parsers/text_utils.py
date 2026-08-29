"""Defensive string/number handling shared by every source parser
(FLIGHT_DATA_SPEC.md §6: "handle malformed input gracefully"). A real DroneLogbook
bug - non-printable characters in a DJI aircraft-detection string - is the
concrete precedent for sanitize_source_string()
(docs/research/dji-agras-bronformaten.md §2.3).
"""

import re
import unicodedata

_NUMERIC_PREFIX = re.compile(r"^\s*(-?\d+(?:\.\d+)?)")


def sanitize_source_string(value: str | None) -> str | None:
    """Strip surrounding whitespace and non-printable/control characters.
    Never invents a value - an all-whitespace/control-only input becomes None,
    the same "genuinely absent" state as a missing field (ARCHITECTURE.md §2.4).
    """
    if value is None:
        return None
    cleaned = "".join(ch for ch in value if unicodedata.category(ch)[0] != "C" or ch in "\t\n")
    cleaned = cleaned.strip()
    return cleaned or None


def parse_numeric_with_optional_unit(value: str) -> float:
    """Parse a leading number out of a source value that may carry a trailing
    unit suffix the source itself embedded (e.g. "6.5 m") - never guesses a
    unit, just tolerates one already being present in the raw string so a
    stray suffix doesn't fail parsing outright. Raises ValueError if no
    leading number is present at all, exactly like float() would.
    """
    match = _NUMERIC_PREFIX.match(value)
    if not match:
        raise ValueError(f"No leading numeric value found in {value!r}")
    return float(match.group(1))
