import pytest

from app.flights.ingestion.service import (
    MAX_UPLOAD_SIZE_BYTES,
    UploadValidationError,
    compute_sha256,
    validate_upload,
)


def test_validate_upload_accepts_kml(dji_sample_kml_bytes: bytes) -> None:
    validate_upload(
        filename="mission.kml", size_bytes=len(dji_sample_kml_bytes), content_head=dji_sample_kml_bytes[:64]
    )


def test_validate_upload_rejects_oversized_file() -> None:
    with pytest.raises(UploadValidationError, match="maximum upload size"):
        validate_upload(
            filename="mission.kml", size_bytes=MAX_UPLOAD_SIZE_BYTES + 1, content_head=b"<?xml"
        )


def test_validate_upload_rejects_empty_file() -> None:
    with pytest.raises(UploadValidationError, match="empty"):
        validate_upload(filename="mission.kml", size_bytes=0, content_head=b"")


def test_validate_upload_rejects_disallowed_extension() -> None:
    with pytest.raises(UploadValidationError, match="Unsupported file extension"):
        validate_upload(filename="mission.exe", size_bytes=100, content_head=b"MZ\x90\x00")


def test_validate_upload_rejects_extension_spoofing() -> None:
    # SECURITY.md §8: never trust a filename extension alone - content must
    # actually look like KML/KMZ.
    with pytest.raises(UploadValidationError, match="does not match a KML or KMZ signature"):
        validate_upload(filename="totally-a-mission.kml", size_bytes=100, content_head=b"MZ\x90\x00\x03\x00")


def test_compute_sha256_is_deterministic() -> None:
    assert compute_sha256(b"hello world") == compute_sha256(b"hello world")
    assert compute_sha256(b"hello world") != compute_sha256(b"hello worlD")


def test_validate_upload_accepts_xlsx(dji_sample_xlsx_bytes: bytes) -> None:
    validate_upload(
        filename="agms_flight_record.xlsx",
        size_bytes=len(dji_sample_xlsx_bytes),
        content_head=dji_sample_xlsx_bytes[:64],
    )


def test_validate_upload_rejects_xlsx_extension_with_non_zip_content() -> None:
    # ADR 0002 decision 4: XLSX is routed by extension but content-sniffed as
    # defense-in-depth, exactly like KML/KMZ.
    with pytest.raises(UploadValidationError, match="does not match an XLSX"):
        validate_upload(filename="fake.xlsx", size_bytes=100, content_head=b"not a zip at all")
