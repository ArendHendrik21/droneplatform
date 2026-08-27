"""Untrusted-input handling for KML/KMZ (SECURITY.md §9, §10; FLIGHT_DATA_SPEC.md §6).

KML is XML from an untrusted source: parsed with defusedxml, which disables
external entity resolution, DTD retrieval and other XXE/entity-expansion
vectors by default. KMZ is a ZIP archive: extracted with explicit protection
against path traversal, zip bombs and unexpected file counts/types.
"""

import io
import zipfile
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as safe_ET

from app.flights.parsers.base import ParserError

MAX_KML_BYTES = 50 * 1024 * 1024  # 50 MB - a single parsed KML document
MAX_KMZ_TOTAL_UNCOMPRESSED_BYTES = 150 * 1024 * 1024  # 150 MB across the whole archive
MAX_KMZ_FILE_COUNT = 200
MAX_KMZ_COMPRESSION_RATIO = 300  # defense-in-depth on top of the absolute size caps


def safe_parse_kml(content: bytes) -> Element:
    if len(content) > MAX_KML_BYTES:
        raise ParserError(f"KML document exceeds maximum allowed size ({MAX_KML_BYTES} bytes)")
    try:
        # defusedxml forbids external entities/DTDs/network access by default.
        root = safe_ET.fromstring(content)
    except Exception as exc:  # defusedxml raises various ParseError/EntitiesForbidden subclasses
        raise ParserError(f"Malformed or unsafe KML XML: {exc}") from exc
    return root


def safe_extract_kml_from_kmz(content: bytes) -> bytes:
    """Return the bytes of the primary .kml document inside a KMZ archive.

    KMZ is, by the OGC spec, a ZIP with exactly one top-level .kml document
    (conventionally doc.kml) plus optional supporting assets (images, icons)
    that this platform does not need and therefore never extracts.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ParserError(f"Malformed KMZ archive: {exc}") from exc

    infos = archive.infolist()
    if len(infos) > MAX_KMZ_FILE_COUNT:
        raise ParserError(f"KMZ archive contains too many entries (> {MAX_KMZ_FILE_COUNT})")

    total_uncompressed = 0
    kml_entries: list[zipfile.ZipInfo] = []

    for info in infos:
        name = info.filename
        if name.endswith("/"):
            continue  # directory entry

        # Path traversal / absolute path protection.
        if name.startswith("/") or ".." in name.replace("\\", "/").split("/"):
            raise ParserError(f"KMZ archive contains an unsafe path: {name!r}")

        # Reject symlinks (upper 16 bits of external_attr encode Unix file mode
        # when created on a Unix system; 0xA000 is S_IFLNK).
        unix_mode = info.external_attr >> 16
        if unix_mode and (unix_mode & 0xF000) == 0xA000:
            raise ParserError(f"KMZ archive contains a symlink, which is not permitted: {name!r}")

        total_uncompressed += info.file_size
        if total_uncompressed > MAX_KMZ_TOTAL_UNCOMPRESSED_BYTES:
            raise ParserError("KMZ archive exceeds maximum total uncompressed size (zip bomb guard)")

        if info.compress_size > 0:
            ratio = info.file_size / info.compress_size
            if ratio > MAX_KMZ_COMPRESSION_RATIO:
                raise ParserError(
                    f"KMZ archive entry {name!r} has a suspicious compression ratio ({ratio:.0f}:1)"
                )

        if name.lower().endswith(".kml"):
            kml_entries.append(info)

    if not kml_entries:
        raise ParserError("KMZ archive does not contain a .kml document")

    # Prefer the conventional doc.kml at the archive root; otherwise take the
    # first (shallowest) .kml entry.
    kml_entries.sort(key=lambda i: (i.filename.lower() != "doc.kml", i.filename.count("/")))
    chosen = kml_entries[0]

    with archive.open(chosen, "r") as f:
        data = f.read(MAX_KML_BYTES + 1)
    if len(data) > MAX_KML_BYTES:
        raise ParserError(f"Extracted KML document exceeds maximum allowed size ({MAX_KML_BYTES} bytes)")
    return data
