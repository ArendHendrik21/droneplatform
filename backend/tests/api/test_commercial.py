"""Quotes, invoices and the quoted/executed/invoiced comparison through the
API (PROJECT_SPEC.md §8, §17, §18; docs/adr/0010-quotes-invoices.md)."""

import hashlib
import io
import uuid
from datetime import date

import httpx
import pytest
from pypdf import PdfReader
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.commercial.models import DocumentKind, Quote
from app.commercial.tasks import _run_document_render
from app.config.settings import get_settings
from tests.api.test_customer_reports import _job_with_flights
from tests.integration.conftest import requires_database

pytestmark = requires_database

BILLING = {
    "legal_name": "Loonbedrijf De Vlieger B.V.",
    "address_line": "Dijkweg 1",
    "postal_code": "8251 AA",
    "city": "Dronten",
    "kvk_number": "12345678",
    "vat_number": "nl 1234 56789 b01",
    "iban": "NL91 ABNA 0417 1643 00",
}

AREA_LINE = {
    "description": "Bladbemesting per drone",
    "unit": "area",
    "quantity": "150000",
    "unit_price_cents": 4500,
    "vat_rate": "21",
}
TRAVEL_LINE = {"description": "Voorrijkosten", "unit": "piece", "quantity": "1", "unit_price_cents": 7500}


async def _member(make_org_member, mint_token):
    member = await make_org_member()
    return member, {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}


async def test_quote_to_invoice_with_the_three_way_comparison(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)  # 3 synthetic flights over a parcel

    summary = (await api_client.get(f"/api/v1/jobs/{job_id}/commercial", headers=headers)).json()
    assert "no_quote_decision" in [w["code"] for w in summary["warnings"]]
    assert set(summary["missing_billing_details"]) >= {"legal_name", "iban"}

    quote = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/quotes",
            json={
                "lines": [AREA_LINE, TRAVEL_LINE],
                "valid_until": "2026-12-31",
                "terms": "Prijzen excl. btw",
            },
            headers=headers,
        )
    ).json()
    assert quote["status"] == "draft" and quote["number"] is None
    assert quote["subtotal_cents"] == 67500 + 7500
    assert quote["vat_cents"] == 15750
    assert quote["area_m2"] == 150000

    # Sending needs the sender's billing details.
    refused = await api_client.post(f"/api/v1/quotes/{quote['id']}/send", headers=headers)
    assert refused.status_code == 422 and "billing details" in refused.text
    settings = await api_client.patch("/api/v1/organization", json=BILLING, headers=headers)
    assert settings.status_code == 200, settings.text
    assert settings.json()["vat_number"] == "NL123456789B01"  # normalised
    assert settings.json()["iban"] == "NL91ABNA0417164300"

    sent = (await api_client.post(f"/api/v1/quotes/{quote['id']}/send", headers=headers)).json()
    year = date.today().year
    assert sent["number"] == f"O-{year}-0001"
    assert sent["parties"]["sender"]["name"] == "Loonbedrijf De Vlieger B.V."
    assert sent["parties"]["customer"]["name"] == "Maatschap Jansen"
    assert (
        await api_client.put(f"/api/v1/quotes/{quote['id']}", json={"lines": [AREA_LINE]}, headers=headers)
    ).status_code == 409
    accepted = await api_client.post(
        f"/api/v1/quotes/{quote['id']}/decision", json={"decision": "accepted"}, headers=headers
    )
    assert accepted.json()["status"] == "accepted"

    # Invoice from the quote, with the executed area instead of the quoted one.
    invoice = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/invoices", json={"start_from": "executed"}, headers=headers
        )
    ).json()
    summary = (await api_client.get(f"/api/v1/jobs/{job_id}/commercial", headers=headers)).json()
    executed = summary["executed"]["area_m2"]
    assert invoice["area_basis"] == "executed"
    assert invoice["quote_id"] == quote["id"]
    assert invoice["area_m2"] == pytest.approx(executed, abs=0.001)
    assert [line["description"] for line in invoice["lines"]] == ["Bladbemesting per drone", "Voorrijkosten"]
    codes = [w["code"] for w in summary["warnings"]]
    assert "quoted_vs_executed" in codes  # 3 of the flights cover far less than 15 ha
    assert "not_invoiced" in codes  # a draft is not an invoice yet

    # Saving the draft with the area as the editor shows it (ha, 4 decimals)
    # keeps the basis; typing another area makes it "manual".
    shown = [dict(line) for line in invoice["lines"]]
    shown[0]["quantity"] = str(round(executed / 10_000, 4) * 10_000)
    kept = await api_client.put(f"/api/v1/invoices/{invoice['id']}", json={"lines": shown}, headers=headers)
    assert kept.json()["area_basis"] == "executed"
    retyped = [dict(line) for line in invoice["lines"]]
    retyped[0]["quantity"] = "1000"
    invoice_url = f"/api/v1/invoices/{invoice['id']}"
    typed = await api_client.put(invoice_url, json={"lines": retyped}, headers=headers)
    assert typed.json()["area_basis"] == "manual"
    await api_client.put(invoice_url, json={"lines": invoice["lines"]}, headers=headers)

    issued = (await api_client.post(f"/api/v1/invoices/{invoice['id']}/issue", headers=headers)).json()
    assert issued["number"] == f"F-{year}-0001"
    assert issued["status"] == "issued"
    assert issued["due_date"] is not None
    summary = (await api_client.get(f"/api/v1/jobs/{job_id}/commercial", headers=headers)).json()
    assert summary["invoiced"]["area_m2"] == pytest.approx(executed, abs=0.001)
    codes = [w["code"] for w in summary["warnings"]]
    assert "executed_vs_invoiced" not in codes and "not_invoiced" not in codes
    assert "quoted_vs_invoiced" in codes

    # The PDF is rendered by the worker from the frozen document.
    await _run_document_render(DocumentKind.INVOICE, uuid.UUID(invoice["id"]), member["org_id"])
    pdf = await api_client.get(f"/api/v1/invoices/{invoice['id']}/pdf", headers=headers)
    assert pdf.status_code == 200
    assert hashlib.sha256(pdf.content).hexdigest() == pdf.headers["x-content-sha256"]
    pdf_text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert f"Factuur F-{year}-0001" in pdf_text and "NL91ABNA0417164300" in pdf_text

    # Corrections are new invoices; numbers stay consecutive.
    assert (
        await api_client.post(f"/api/v1/invoices/{invoice['id']}/cancel", headers=headers)
    ).status_code == 409
    second = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/invoices", json={"start_from": "manual"}, headers=headers
        )
    ).json()
    await api_client.put(f"/api/v1/invoices/{second['id']}", json={"lines": [TRAVEL_LINE]}, headers=headers)
    issued_second = (await api_client.post(f"/api/v1/invoices/{second['id']}/issue", headers=headers)).json()
    assert issued_second["number"] == f"F-{year}-0002"
    paid = (await api_client.post(f"/api/v1/invoices/{invoice['id']}/paid", headers=headers)).json()
    assert paid["status"] == "paid" and paid["paid_at"]


async def test_frozen_documents_cannot_be_rewritten_in_the_database(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    await api_client.patch("/api/v1/organization", json=BILLING, headers=headers)
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "J"}, headers=headers)).json()["id"]
    quote = (
        await api_client.post(f"/api/v1/jobs/{job_id}/quotes", json={"lines": [AREA_LINE]}, headers=headers)
    ).json()
    await api_client.post(f"/api/v1/quotes/{quote['id']}/send", headers=headers)

    engine = create_async_engine(get_settings().database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            with pytest.raises(DBAPIError, match="frozen"):
                async with session.begin():
                    await session.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(member["org_id"])},
                    )
                    await session.execute(
                        update(Quote).where(Quote.id == uuid.UUID(quote["id"])).values(total_cents=1)
                    )
        async with async_sessionmaker(engine)() as session:
            with pytest.raises(DBAPIError, match="permission denied"):
                async with session.begin():
                    await session.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(member["org_id"])},
                    )
                    await session.execute(
                        text("DELETE FROM quotes WHERE id = :id"), {"id": uuid.UUID(quote["id"])}
                    )
    finally:
        await engine.dispose()


async def test_skipping_the_quote_is_recorded_and_documents_stay_in_their_org(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    job_id = (
        await api_client.post("/api/v1/jobs", json={"reference": "Zonder offerte"}, headers=headers)
    ).json()["id"]
    assert (
        await api_client.put(
            f"/api/v1/jobs/{job_id}/quote-skip",
            json={"reason": "Vaste klant, prijsafspraak per seizoen"},
            headers=headers,
        )
    ).status_code == 204
    summary = (await api_client.get(f"/api/v1/jobs/{job_id}/commercial", headers=headers)).json()
    assert summary["quote_skipped"] is True
    assert summary["quote_skip_reason"] == "Vaste klant, prijsafspraak per seizoen"
    assert "no_quote_decision" not in [w["code"] for w in summary["warnings"]]

    # An invoice without a quote starts empty; without a customer it cannot be issued.
    no_quote = await api_client.post(
        f"/api/v1/jobs/{job_id}/invoices", json={"start_from": "quoted"}, headers=headers
    )
    assert no_quote.status_code == 422
    draft = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/invoices", json={"start_from": "manual"}, headers=headers
        )
    ).json()
    await api_client.patch("/api/v1/organization", json=BILLING, headers=headers)
    await api_client.put(f"/api/v1/invoices/{draft['id']}", json={"lines": [TRAVEL_LINE]}, headers=headers)
    refused = await api_client.post(f"/api/v1/invoices/{draft['id']}/issue", headers=headers)
    assert refused.status_code == 422 and "customer" in refused.text
    cancelled = await api_client.post(f"/api/v1/invoices/{draft['id']}/cancel", headers=headers)
    assert cancelled.json()["status"] == "cancelled" and cancelled.json()["number"] is None

    _, other = await _member(make_org_member, mint_token)
    assert (await api_client.get(f"/api/v1/jobs/{job_id}/commercial", headers=other)).status_code == 404
    assert (await api_client.post(f"/api/v1/invoices/{draft['id']}/paid", headers=other)).status_code == 404
