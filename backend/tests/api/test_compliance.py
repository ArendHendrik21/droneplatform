"""Compliance checklist through the API (PROJECT_SPEC.md §6, §7, §23;
docs/adr/0013-compliance-checklist.md)."""

import re
import uuid

import httpx
import pytest

from app.compliance import rules as register
from tests.api.test_commercial import _member
from tests.api.test_customer_reports import _job_with_flights
from tests.api.test_documents import _upload
from tests.integration.conftest import requires_database

pytestmark = requires_database


def test_rules_select_by_place_work_and_registration() -> None:
    def ids(**kwargs):
        return {r.id for r in register.applicable(**kwargs)}

    scouting_it = ids(location="IT-52", work_type=register.WorkType.RECONNAISSANCE, registration_country="IT")
    assert scouting_it == {"eu.uas.operator-registration", "it.enac.insurance"}
    spraying_bz_from_at = ids(
        location="IT-BZ", work_type=register.WorkType.SPRAYING_PPP, registration_country="AT"
    )
    assert {
        "eu.uas.cross-border",
        "it.enac.cross-border",
        "it.ppp.drone-derogation",
        "it-bz.ppp.provincial-notice",
    } <= (spraying_bz_from_at)
    spraying_tuscany_from_it = ids(
        location="IT-52", work_type=register.WorkType.SPRAYING_PPP, registration_country="IT"
    )
    assert "eu.uas.cross-border" not in spraying_tuscany_from_it
    assert "it-bz.ppp.provincial-notice" not in spraying_tuscany_from_it
    # A country the register does not cover yet gets the EU rules only.
    assert all(
        r.startswith("eu.")
        for r in ids(location="NL", work_type=register.WorkType.SPREADING, registration_country="NL")
    )
    # Every rule has a source and a check date; none says an operation is allowed.
    for rule in register.RULES:
        assert rule.source and rule.source_url.startswith("https://") and rule.last_checked
        assert not re.search(r"\b(is|are|be) (legal|allowed|permitted|lawful)\b", rule.requires.lower())


async def test_checklist_needs_its_inputs_then_takes_statements_with_evidence(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    job = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()

    body = (await api_client.get(f"/api/v1/jobs/{job_id}/compliance", headers=headers)).json()
    assert body["items"] == [] and len(body["missing"]) == 3
    completion = (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    check = next(c for c in completion["checks"] if c["code"] == "compliance")
    assert check["state"] == "open" and "kind of work is not set" in check["text"]

    await api_client.patch(
        f"/api/v1/properties/{job['property_id']}", json={"location_code": "IT-52"}, headers=headers
    )
    await api_client.patch(f"/api/v1/jobs/{job_id}", json={"work_type": "spraying_ppp"}, headers=headers)
    await api_client.patch("/api/v1/organization", json={"uas_registration_country": "at"}, headers=headers)
    assert (await api_client.get("/api/v1/organization", headers=headers)).json()[
        "uas_registration_country"
    ] == "AT"

    body = (await api_client.get(f"/api/v1/jobs/{job_id}/compliance", headers=headers)).json()
    assert body["missing"] == [] and body["location_label"] == "Italy · Toscana" and body["country_covered"]
    rules = {i["rule_id"]: i for i in body["items"]}
    assert "it.enac.cross-border" in rules and "it-bz.ppp.provincial-notice" not in rules
    assert all(i["state"] == "open" for i in body["items"])
    assert rules["it.ppp.drone-derogation"]["rule_status"] == "awaiting_implementation"

    insurance = (
        await api_client.post(
            "/api/v1/documents",
            headers=headers,
            **_upload(kind="insurance", title="RC droni", valid_until="2027-12-31"),
        )
    ).json()
    body = (await api_client.get(f"/api/v1/jobs/{job_id}/compliance", headers=headers)).json()
    insurance_item = next(i for i in body["items"] if i["rule_id"] == "it.enac.insurance")
    assert [d["id"] for d in insurance_item["candidate_documents"]] == [insurance["id"]]

    url = f"/api/v1/jobs/{job_id}/compliance"
    assert (
        await api_client.post(f"{url}/it.enac.insurance", json={"outcome": "verified"}, headers=headers)
    ).status_code == 422
    assert (
        await api_client.post(f"{url}/it.enac.insurance", json={"outcome": "not_applicable"}, headers=headers)
    ).status_code == 422
    assert (
        await api_client.post(f"{url}/nl.made-up", json={"outcome": "verified", "note": "x"}, headers=headers)
    ).status_code == 404
    _, other = await _member(make_org_member, mint_token)
    foreign = (
        await api_client.post(
            "/api/v1/documents", headers=other, **_upload(kind="insurance", title="Not yours")
        )
    ).json()
    assert (
        await api_client.post(
            f"{url}/it.enac.insurance",
            json={"outcome": "verified", "document_id": foreign["id"]},
            headers=headers,
        )
    ).status_code == 422

    body = (
        await api_client.post(
            f"{url}/it.enac.insurance",
            json={"outcome": "verified", "document_id": insurance["id"]},
            headers=headers,
        )
    ).json()
    item = next(i for i in body["items"] if i["rule_id"] == "it.enac.insurance")
    assert item["state"] == "verified" and item["statement"]["document"]["title"] == "RC droni"

    # Setting aside needs a reason, and stays distinguishable from verified (§23).
    for rule_id in [i["rule_id"] for i in body["items"] if i["rule_id"] != "it.enac.insurance"]:
        await api_client.post(
            f"{url}/{rule_id}",
            json={"outcome": "not_applicable", "note": "Proefbehandeling met onderzoeksinstituut"},
            headers=headers,
        )
    completion = (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    check = next(c for c in completion["checks"] if c["code"] == "compliance")
    assert check["state"] == "done" and check["text"].startswith("1 verified by the operator, ")

    # Reopening brings it back as open; the history stays.
    await api_client.post(f"{url}/it.enac.insurance", json={"outcome": "reopened"}, headers=headers)
    body = (await api_client.get(url, headers=headers)).json()
    assert next(i for i in body["items"] if i["rule_id"] == "it.enac.insurance")["state"] == "open"
    assert (await api_client.get(url, headers=other)).status_code == 404


async def test_a_changed_rule_shows_verifications_as_made_against_another_version(
    api_client: httpx.AsyncClient, mint_token, make_org_member, monkeypatch: pytest.MonkeyPatch
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    job = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    await api_client.patch(
        f"/api/v1/properties/{job['property_id']}", json={"location_code": "IT"}, headers=headers
    )
    await api_client.patch(f"/api/v1/jobs/{job_id}", json={"work_type": "reconnaissance"}, headers=headers)
    await api_client.patch("/api/v1/organization", json={"uas_registration_country": "IT"}, headers=headers)
    url = f"/api/v1/jobs/{job_id}/compliance"
    await api_client.post(
        f"{url}/it.enac.insurance", json={"outcome": "verified", "note": "Polis 2026"}, headers=headers
    )

    original = register.RULES_BY_ID["it.enac.insurance"]
    changed = type(original)(
        **{**{f: getattr(original, f) for f in original.__dataclass_fields__}, "requires": "Changed text."}
    )
    monkeypatch.setattr(
        register, "RULES", tuple(changed if r.id == original.id else r for r in register.RULES)
    )
    body = (await api_client.get(url, headers=headers)).json()
    item = next(i for i in body["items"] if i["rule_id"] == "it.enac.insurance")
    assert item["state"] == "source_changed" and item["statement"]["rule_changed_since"] is True
    assert uuid.UUID(body["job_id"])
