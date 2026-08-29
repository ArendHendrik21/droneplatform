import io
import zipfile

import openpyxl
import pytest

from app.flights.parsers.base import ParserError
from app.flights.parsers.security import MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES, safe_open_xlsx_workbook


def _make_valid_xlsx(sheet_name: str = "flight record") -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = sheet_name
    wb.active.append(["Flight time"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_safe_open_xlsx_happy_path() -> None:
    workbook = safe_open_xlsx_workbook(_make_valid_xlsx())
    assert "flight record" in workbook.sheetnames


def test_safe_open_xlsx_rejects_malformed_zip() -> None:
    with pytest.raises(ParserError, match="Malformed XLSX"):
        safe_open_xlsx_workbook(b"this is not a zip file at all")


def test_safe_open_xlsx_rejects_path_traversal() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("../../etc/passwd", "not a real payload")
    with pytest.raises(ParserError, match="unsafe path"):
        safe_open_xlsx_workbook(buf.getvalue())

def test_safe_open_xlsx_rejects_zip_bomb_by_declared_uncompressed_size() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        info = zipfile.ZipInfo("xl/workbook.xml")
        zf.writestr(info, "<workbook/>")
        zf.NameToInfo["xl/workbook.xml"].file_size = MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES + 1
    with pytest.raises(ParserError, match="zip bomb guard"):
        safe_open_xlsx_workbook(buf.getvalue())


def test_safe_open_xlsx_rejects_missing_content_types() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "not a real workbook")
    with pytest.raises(ParserError, match=r"\[Content_Types\].xml"):
        safe_open_xlsx_workbook(buf.getvalue())


def test_safe_open_xlsx_rejects_macro_enabled_workbook() -> None:
    wb = openpyxl.Workbook()
    wb.active.title = "flight record"
    buf = io.BytesIO()
    wb.save(buf)
    content = buf.getvalue()

    # Simulate a VBA-carrying workbook by adding the marker part a real
    # .xlsm would have natively - detection is by entry name, not content.
    src = zipfile.ZipFile(io.BytesIO(content))
    out_buf = io.BytesIO()
    with zipfile.ZipFile(out_buf, "w") as out:
        for item in src.infolist():
            out.writestr(item, src.read(item.filename))
        out.writestr("xl/vbaProject.bin", b"fake-vba-payload")

    with pytest.raises(ParserError, match="VBA project"):
        safe_open_xlsx_workbook(out_buf.getvalue())
