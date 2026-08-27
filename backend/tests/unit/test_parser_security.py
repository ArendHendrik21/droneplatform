import io
import zipfile

import pytest

from app.flights.parsers.base import ParserError
from app.flights.parsers.security import (
    MAX_KMZ_TOTAL_UNCOMPRESSED_BYTES,
    safe_extract_kml_from_kmz,
    safe_parse_kml,
)


def _make_kmz(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_safe_extract_kml_from_kmz_happy_path(dji_sample_kml_bytes: bytes) -> None:
    kmz = _make_kmz({"doc.kml": dji_sample_kml_bytes})
    extracted = safe_extract_kml_from_kmz(kmz)
    assert extracted == dji_sample_kml_bytes


def test_safe_extract_prefers_doc_kml_over_other_kml_files(dji_sample_kml_bytes: bytes) -> None:
    kmz = _make_kmz({"other.kml": b"<kml><Document/></kml>", "doc.kml": dji_sample_kml_bytes})
    extracted = safe_extract_kml_from_kmz(kmz)
    assert extracted == dji_sample_kml_bytes


def test_safe_extract_rejects_path_traversal(dji_sample_kml_bytes: bytes) -> None:
    kmz = _make_kmz({"../../etc/passwd.kml": dji_sample_kml_bytes})
    with pytest.raises(ParserError, match="unsafe path"):
        safe_extract_kml_from_kmz(kmz)


def test_safe_extract_rejects_absolute_path(dji_sample_kml_bytes: bytes) -> None:
    kmz = _make_kmz({"/etc/doc.kml": dji_sample_kml_bytes})
    with pytest.raises(ParserError, match="unsafe path"):
        safe_extract_kml_from_kmz(kmz)


def test_safe_extract_rejects_archive_with_no_kml() -> None:
    kmz = _make_kmz({"readme.txt": b"not a kml file"})
    with pytest.raises(ParserError, match="does not contain a .kml"):
        safe_extract_kml_from_kmz(kmz)


def test_safe_extract_rejects_malformed_zip() -> None:
    with pytest.raises(ParserError, match="Malformed KMZ"):
        safe_extract_kml_from_kmz(b"this is not a zip file at all")


def test_safe_extract_rejects_zip_bomb_by_declared_uncompressed_size() -> None:
    # A ZipInfo can declare an enormous uncompressed size even for a tiny
    # payload; our guard checks the declared size, not just actual bytes read.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("doc.kml")
        zf.writestr(info, b"<kml/>")
        # Forge the central directory's declared uncompressed size.
        zf.NameToInfo["doc.kml"].file_size = MAX_KMZ_TOTAL_UNCOMPRESSED_BYTES + 1
    with pytest.raises(ParserError, match="zip bomb guard"):
        safe_extract_kml_from_kmz(buf.getvalue())


def test_safe_parse_kml_rejects_malformed_xml() -> None:
    with pytest.raises(ParserError, match="Malformed or unsafe KML"):
        safe_parse_kml(b"<kml><Document></kml>")  # unclosed Document tag


def test_safe_parse_kml_rejects_dtd_with_entity_expansion() -> None:
    # Classic XXE/billion-laughs shape: defusedxml must reject this outright
    # rather than silently expanding it (SECURITY.md §9).
    malicious = b"""<?xml version="1.0"?>
    <!DOCTYPE kml [
      <!ENTITY xxe SYSTEM "file:///etc/passwd">
    ]>
    <kml><Document><name>&xxe;</name></Document></kml>"""
    with pytest.raises(ParserError):
        safe_parse_kml(malicious)


def test_safe_parse_kml_rejects_oversized_document() -> None:
    huge = b"<kml>" + b" " * (60 * 1024 * 1024) + b"</kml>"
    with pytest.raises(ParserError, match="exceeds maximum allowed size"):
        safe_parse_kml(huge)
