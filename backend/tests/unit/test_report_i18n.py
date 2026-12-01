"""Report languages (docs/adr/0020-report-languages.md)."""

import ast
import io
import string
from pathlib import Path

import pytest
from pypdf import PdfReader

from app.reports import i18n, pdf, snapshot
from app.reports.i18n import CATALOG, T, use_language
from tests.unit.test_report_pdf import _snapshot, _with_photos

REPORT_CODE = [Path(pdf.__file__), Path(snapshot.__file__)]


def _literal(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _texts_in_code() -> set[str]:
    """Every literal passed to T(), every Dutch value of the label tables
    and module constants that are passed to T() indirectly."""
    texts: set[str] = set()
    for path in REPORT_CODE:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            is_t_call = isinstance(node, ast.Call) and getattr(node.func, "id", None) == "T" and node.args
            if is_t_call and (text := _literal(node.args[0])) is not None:
                texts.add(text)
    for table in (
        snapshot.SECTION_TITLES,
        snapshot._COVERAGE_STATUS_TEXT,
        snapshot._COVERAGE_WARNING_TEXT,
        snapshot._FLIGHT_WARNING_TEXT,
        snapshot.FLIGHT_TYPE_LABELS,
        snapshot.ORIGIN_LABELS,
        snapshot.RECORD_FIELD_LABELS,
        snapshot.OBSERVATION_CATEGORY_LABELS,
        snapshot.OBSERVATION_SEVERITY_LABELS,
        snapshot.BOUNDARY_SOURCE_LABELS,
        pdf._TYPE_OF_USE,
    ):
        texts.update(table.values())
    texts.update({snapshot.DISCLAIMER, snapshot.COVERAGE_METHOD, pdf.UNAVAILABLE, pdf.NOT_FILLED})
    texts.update(style["label"] for style in pdf.LAYER_STYLE.values())
    # Row labels given to the table helpers, which call T() on them.
    for path in REPORT_CODE:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name in {
                "_header",
                "_coverage",
                "_field",
                "_record_rows",
            }:
                for inner in ast.walk(node):
                    is_row = isinstance(inner, ast.Tuple) and len(inner.elts) in (2, 3)
                    if is_row and (text := _literal(inner.elts[0])) is not None:
                        texts.add(text)
    texts.update(["Datum", "Tijd", "Soort", "Toestel", "Duur", "Oppervlak", "Volume"])
    texts.update(["Gegeven", "Waarde", "Herkomst", "Nr.", "Gezien op", "Ernst", "Omschrijving"])
    return texts


def test_every_report_text_has_every_language() -> None:
    missing = sorted(t for t in _texts_in_code() if t not in CATALOG)
    assert missing == []


@pytest.mark.parametrize("key", sorted(CATALOG))
def test_translations_keep_the_placeholders(key: str) -> None:
    fields = {f for _, f, _, _ in string.Formatter().parse(key) if f}
    for translation in CATALOG[key]:
        assert {f for _, f, _, _ in string.Formatter().parse(translation) if f} == fields
        assert translation.strip()


def test_dutch_is_the_text_itself_and_an_unknown_text_is_an_error() -> None:
    assert T("Dekking") == "Dekking" and T("Middel_severity") == "Middel"
    with use_language("it"):
        assert T("Dekking") == "Copertura" and T("Middel_severity") == "Media" and T("Middel") == "Prodotto"
        assert T("Opdracht {reference}", reference="A-1") == "Incarico A-1"
        with pytest.raises(KeyError):
            T("Iets nieuws zonder vertaling")
    with use_language("xx"):
        assert i18n.current() == "nl"


def test_dates_and_numbers_follow_the_language() -> None:
    expected = {
        "nl": ("14-06-2026", "2,40 ha"),
        "en": ("14/06/2026", "2.40 ha"),
        "it": ("14/06/2026", "2,40 ha"),
    }
    for language, (date, area) in {**expected, "de": ("14.06.2026", "2,40 ha")}.items():
        with use_language(language):
            assert pdf.fmt_date("2026-06-14") == date
            assert pdf.fmt_ha(24_000) == area


def _text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("it", ["Rapporto di trattamento", "Incarico", "Copertura", "pagina 1 di"]),
        ("de", ["Behandlungsbericht", "Auftrag", "Abdeckung", "Seite 1 von"]),
        ("en", ["Treatment report", "Job", "Coverage", "page 1 of"]),
    ],
)
def test_pdf_renders_in_the_snapshot_language(language: str, words: list[str]) -> None:
    report = _with_photos()
    report["language"] = language
    text = _text(pdf.render_report_pdf(report))
    for word in words:
        assert word in text


def test_a_snapshot_without_a_language_is_dutch() -> None:
    report = _snapshot()
    report.pop("language", None)
    assert "Behandelrapport" in _text(pdf.render_report_pdf(report))

