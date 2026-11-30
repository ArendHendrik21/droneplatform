"""Line totals and VAT for quotes and invoices (docs/adr/0010-quotes-invoices.md)."""

import io
from decimal import Decimal

import pytest
from pydantic import ValidationError
from pypdf import PdfReader

from app.commercial.lines import Line, area_m2, parse_lines, totals
from app.commercial.pdf import euro, render_document_pdf


def _line(**overrides) -> dict:
    line = {
        "description": "Bladbemesting per drone",
        "unit": "area",
        "quantity": "153709",  # m2 = 15.3709 ha
        "unit_price_cents": 4500,  # EUR 45 per ha
        "vat_rate": "21",
    }
    line.update(overrides)
    return line


def test_area_lines_are_stored_in_m2_and_priced_per_hectare() -> None:
    line = Line.model_validate(_line())
    assert line.priced_quantity() == Decimal("15.3709")
    assert line.total_cents() == 69169  # 15.3709 x 4500 = 69169.05 -> half up per line


def test_vat_is_calculated_per_rate_over_the_rounded_lines() -> None:
    lines = parse_lines(
        [
            _line(),
            _line(description="Voorrijkosten", unit="piece", quantity="1", unit_price_cents=7500),
            _line(
                description="Middel (doorbelast)",
                unit="volume",
                quantity="30",
                unit_price_cents=1250,
                vat_rate="9",
            ),
        ]
    )
    result = totals(lines)
    assert result.subtotal_cents == 69169 + 7500 + 37500
    assert result.vat_by_rate == {
        "9": {"base_cents": 37500, "vat_cents": 3375},
        "21": {"base_cents": 76669, "vat_cents": 16100},  # 16100.49 -> 16100
    }
    assert result.total_cents == result.subtotal_cents + 3375 + 16100


def test_no_area_line_is_not_zero_area() -> None:
    assert area_m2(parse_lines([_line(unit="hour", quantity="2")])) is None
    assert area_m2(parse_lines([_line(), _line(quantity="1000")])) == Decimal("154709")


@pytest.mark.parametrize(
    "bad",
    [
        {"description": "  "},
        {"quantity": "-1"},
        {"unit_price_cents": -5},
        {"vat_rate": "121"},
        {"unit": "acre"},
    ],
)
def test_invalid_lines_are_refused(bad: dict) -> None:
    with pytest.raises(ValidationError):
        Line.model_validate(_line(**bad))


def test_euro_format() -> None:
    assert euro(123456) == "€ 1.234,56"
    assert euro(5) == "€ 0,05"


def test_invoice_pdf_shows_numbers_vat_and_payment() -> None:
    document = {
        "kind": "invoice",
        "number": "F-2026-0007",
        "issue_date": "2026-06-20",
        "due_date": "2026-07-04",
        "parties": {
            "job": {"reference": "2026-041", "property_name": "Kavel 12"},
            "sender": {
                "name": "Loonbedrijf De Vlieger B.V.",
                "address_line": "Dijkweg 1",
                "postal_code": "8251 AA",
                "city": "Dronten",
                "country_code": "NL",
                "kvk_number": "12345678",
                "vat_number": "NL123456789B01",
                "iban": "NL91ABNA0417164300",
            },
            "customer": {
                "name": "Maatschap Jansen",
                "address_line": "Polderweg 3",
                "postal_code": "8256 AB",
                "city": "Biddinghuizen",
                "country_code": "NL",
                "vat_number": None,
            },
        },
        "lines": [_line()],
        "notes": None,
    }
    pdf = render_document_pdf(document)
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "Factuur F-2026-0007" in text
    assert "15,37 ha" in text
    assert "€ 691,69" in text
    assert "Btw 21% over € 691,69" in text
    assert "NL91ABNA0417164300" in text
    assert "Maatschap Jansen" in text
    assert render_document_pdf(document) == pdf  # deterministic
