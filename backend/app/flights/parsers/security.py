"""Untrusted-input handling for KML/KMZ/XLSX (SECURITY.md §9, §10;
FLIGHT_DATA_SPEC.md §6; docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md).

KML is XML from an untrusted source: parsed with defusedxml, which disables
external entity resolution, DTD retrieval and other XXE/entity-expansion
vectors by default. KMZ and XLSX are both ZIP archives: extracted/opened with
explicit protection against path traversal, zip bombs and unexpected file
counts/types before their respective content parser (ElementTree / openpyxl)
ever sees them.
"""

import io
import zipfile
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as safe_ET
import openpyxl
from openpyxl.workbook.workbook import Workbook

from app.flights.parsers.base import ParserError

MAX_KML_BYTES = 50 * 1024 * 1024  # 50 MB - a single parsed KML document
MAX_KMZ_TOTAL_UNCOMPRESSED_BYTES = 150 * 1024 * 1024  # 150 MB across the whole archive
MAX_KMZ_FILE_COUNT = 200
MAX_KMZ_COMPRESSION_RATIO = 300  # defense-in-depth on top of the absolute size caps

# Smaller than the KMZ limits above - a DJI Agras Excel report is a handful of
# sheets/rows, not a multi-asset KMZ archive (ADR 0002).
MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB across the whole archive
MAX_XLSX_FILE_COUNT = 200
MAX_XLSX_COMPRESSION_RATIO = 300


def safe_parse_kml(content: bytes) -> Element:
    if len(content) > MAX_KML_BYTES:
        raise ParserError(f"KML document exceeds maximum allowed size ({MAX_KML_BYTES} bytes)")
    try:
        # defusedxml forbids external entities/DTDs/network access by default.
        root = safe_ET.fromstring(content)
    except Exception as exc:  # defusedxml raises various ParseError/EntitiesForbidden subclasses
        raise ParserError(f"Malformed or unsafe KML XML: {exc}") from exc
    return root


def _open_zip(content: bytes, *, format_label: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ParserError(f"Malformed {format_label} archive: {exc}") from exc


def _scan_zip_entries(
    archive: zipfile.ZipFile,
    *,
    format_label: str,
    max_file_count: int,
    max_total_uncompressed_bytes: int,
    max_compression_ratio: int,
    reject_symlinks: bool,
) -> list[zipfile.ZipInfo]:
    """Shared ZIP-bomb/path-traversal guard for KMZ and XLSX (both untrusted
    ZIP containers, SECURITY.md §10). Returns the non-directory entries;
    raises ParserError on any unsafe or oversized entry.
    """
    infos = archive.infolist()
    if len(infos) > max_file_count:
        raise ParserError(f"{format_label} archive contains too many entries (> {max_file_count})")

    total_uncompressed = 0
    entries: list[zipfile.ZipInfo] = []

    for info in infos:
        name = info.filename
        if name.endswith("/"):
            continue  # directory entry

        if name.startswith("/") or ".." in name.replace("\\", "/").split("/"):
            raise ParserError(f"{format_label} archive contains an unsafe path: {name!r}")

        if reject_symlinks:
            # Upper 16 bits of external_attr encode Unix file mode when
            # created on a Unix system; 0xA000 is S_IFLNK.
            unix_mode = info.external_attr >> 16
            if unix_mode and (unix_mode & 0xF000) == 0xA000:
                raise ParserError(
                    f"{format_label} archive contains a symlink, which is not permitted: {name!r}"
                )

        total_uncompressed += info.file_size
        if total_uncompressed > max_total_uncompressed_bytes:
            raise ParserError(
                f"{format_label} archive exceeds maximum total uncompressed size (zip bomb guard)"
            )

        if info.compress_size > 0:
            ratio = info.file_size / info.compress_size
            if ratio > max_compression_ratio:
                raise ParserError(
                    f"{format_label} archive entry {name!r} has a suspicious "
                    f"compression ratio ({ratio:.0f}:1)"
                )

        entries.append(info)

    return entries


def safe_extract_kml_from_kmz(content: bytes) -> bytes:
    """Return the bytes of the primary .kml document inside a KMZ archive.

    KMZ is, by the OGC spec, a ZIP with exactly one top-level .kml document
    (conventionally doc.kml) plus optional supporting assets (images, icons)
    that this platform does not need and therefore never extracts.
    """
    archive = _open_zip(content, format_label="KMZ")
    entries = _scan_zip_entries(
        archive,
        format_label="KMZ",
        max_file_count=MAX_KMZ_FILE_COUNT,
        max_total_uncompressed_bytes=MAX_KMZ_TOTAL_UNCOMPRESSED_BYTES,
        max_compression_ratio=MAX_KMZ_COMPRESSION_RATIO,
        reject_symlinks=True,
    )

    kml_entries = [info for info in entries if info.filename.lower().endswith(".kml")]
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


def safe_open_xlsx_workbook(content: bytes) -> Workbook:
    """Validate an XLSX (a ZIP container, OOXML spreadsheet) as an untrusted
    archive before handing it to openpyxl (ADR 0002 decision 4).

    - Same path-traversal/zip-bomb/entry-count guard as KMZ, with XLSX-sized
      limits. Symlinks are not meaningfully checked here since openpyxl reads
      via zipfile itself once we hand it the bytes, but the entry scan still
      protects the size/count/ratio properties before that read happens.
    - read_only=True avoids loading the full workbook into memory.
    - keep_links=False drops external-workbook link definitions rather than
      retaining them for anything downstream to resolve.
    - A workbook carrying a VBA project (macro-enabled content, normally a
      .xlsm) is refused outright - never expected from a DJI export. Checked
      directly against the raw archive's entry names rather than openpyxl's
      `vba_archive` attribute, which is only populated when the caller opts
      into `keep_vba=True` (irrelevant here - we never want to preserve it).
    """
    archive = _open_zip(content, format_label="XLSX")
    _scan_zip_entries(
        archive,
        format_label="XLSX",
        max_file_count=MAX_XLSX_FILE_COUNT,
        max_total_uncompressed_bytes=MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES,
        max_compression_ratio=MAX_XLSX_COMPRESSION_RATIO,
        reject_symlinks=False,
    )
    names = archive.namelist()
    if "[Content_Types].xml" not in names:
        raise ParserError("XLSX archive is missing [Content_Types].xml - not a valid OOXML workbook")
    if any(name.lower() == "xl/vbaproject.bin" for name in names):
        raise ParserError("XLSX workbook contains a VBA project, which is not permitted")

    try:
        workbook = openpyxl.load_workbook(
            io.BytesIO(content), read_only=True, data_only=True, keep_links=False
        )
    except Exception as exc:  # openpyxl raises various format-specific errors
        raise ParserError(f"Malformed or unsafe XLSX workbook: {exc}") from exc

    return workbook
