"""Photos on an observation (docs/adr/0016-observation-photos.md)."""

import hashlib
import io
import uuid

import httpx
import pytest
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.observations import photos
from tests.api.test_commercial import _member
from tests.api.test_observations import _body, _property
from tests.integration.conftest import requires_database

pytestmark = requires_database


def _dms(value: float) -> tuple[float, float, float]:
    degrees = int(value)
    minutes_full = (value - degrees) * 60
    minutes = int(minutes_full)
    return (degrees, minutes, round((minutes_full - minutes) * 60, 4))


def jpeg(
    lat: float | None = None, lon: float | None = None, taken: str | None = "2026:06:01 10:15:00"
) -> bytes:
    image = Image.new("RGB", (64, 48), (90, 140, 60))
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[36867] = taken
    if lat is not None and lon is not None:
        gps = exif.get_ifd(0x8825)
        gps[1], gps[2] = ("N" if lat >= 0 else "S"), _dms(abs(lat))
        gps[3], gps[4] = ("E" if lon >= 0 else "W"), _dms(abs(lon))
    out = io.BytesIO()
    image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def test_exif_time_and_position_are_read_and_missing_stays_missing() -> None:
    facts = photos.read(jpeg(52.548, 5.735))
    assert facts.mime_type == "image/jpeg" and (facts.width_px, facts.height_px) == (64, 48)
    assert facts.taken_at.isoformat() == "2026-06-01T10:15:00"
    assert abs(facts.latitude - 52.548) < 1e-4 and abs(facts.longitude - 5.735) < 1e-4
    bare = photos.read(jpeg(taken=None))
    assert bare.taken_at is None and bare.latitude is None and bare.longitude is None
    with pytest.raises(photos.PhotoUploadError):
        photos.read(b"%PDF-1.4 not a photo")
    with pytest.raises(photos.PhotoUploadError):
        photos.read(b"")
    assert 110 < photos.distance_m(52.548, 5.735, 52.549, 5.735) < 112


async def test_upload_list_download_caption_and_withdraw(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    observation = (
        await api_client.post("/api/v1/observations", json=_body(property_id), headers=headers)
    ).json()
    url = f"/api/v1/observations/{observation['id']}/photos"

    near = jpeg(52.5481, 5.7351)  # about 13 m from the spot (52.548, 5.735)
    created = await api_client.post(
        url,
        files={"file": ("IMG_0001.JPG", near, "image/jpeg")},
        data={"caption": "Meeldauw"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    photo = created.json()
    assert photo["caption"] == "Meeldauw" and photo["sha256_checksum"] == hashlib.sha256(near).hexdigest()
    assert 5 < photo["distance_to_observation_m"] < 20 and photo["far_from_spot"] is False

    far = (
        await api_client.post(
            url, files={"file": ("far.jpg", jpeg(52.56, 5.735), "image/jpeg")}, headers=headers
        )
    ).json()
    assert far["far_from_spot"] is True
    no_gps = (
        await api_client.post(
            url, files={"file": ("plain.jpg", jpeg(taken=None), "image/jpeg")}, headers=headers
        )
    ).json()
    assert no_gps["distance_to_observation_m"] is None and no_gps["taken_at"] is None
    assert (
        await api_client.post(url, files={"file": ("x.jpg", b"%PDF-1.4", "image/jpeg")}, headers=headers)
    ).status_code == 422

    download = await api_client.get(f"/api/v1/observation-photos/{photo['id']}/file", headers=headers)
    assert download.status_code == 200 and download.content == near
    assert download.headers["content-type"] == "image/jpeg"

    patched = await api_client.patch(
        f"/api/v1/observation-photos/{photo['id']}",
        json={"caption": "Meeldauw, rand perceel"},
        headers=headers,
    )
    assert patched.json()["caption"] == "Meeldauw, rand perceel"

    withdrawn = await api_client.post(
        f"/api/v1/observation-photos/{far['id']}/withdraw", json={"reason": "Verkeerde foto"}, headers=headers
    )
    assert withdrawn.json()["withdrawn_reason"] == "Verkeerde foto"
    listed = (await api_client.get(url, headers=headers)).json()
    assert [p["id"] for p in listed] == [photo["id"], no_gps["id"]]
    everything = (await api_client.get(url, params={"include_withdrawn": True}, headers=headers)).json()
    assert len(everything) == 3
    assert (
        await api_client.post(
            f"/api/v1/observation-photos/{far['id']}/withdraw", json={"reason": "x"}, headers=headers
        )
    ).status_code == 409

    _, other = await _member(make_org_member, mint_token)
    assert (
        await api_client.get(f"/api/v1/observation-photos/{photo['id']}/file", headers=other)
    ).status_code == 404
    assert (await api_client.get(url, headers=other)).status_code == 404

    engine = create_async_engine(get_settings().database_url)
    try:
        for sql, error in (
            (
                "UPDATE observation_photos SET sha256_checksum = repeat('0', 64) WHERE id = :id",
                "permission denied",
            ),
            ("DELETE FROM observation_photos WHERE id = :id", "permission denied"),
            ("UPDATE observation_photos SET caption = 'x' WHERE id = :far", "already withdrawn"),
        ):
            async with async_sessionmaker(engine)() as session:
                with pytest.raises(DBAPIError, match=error):
                    async with session.begin():
                        await session.execute(
                            text("SELECT set_config('app.current_org_id', :org, true)"),
                            {"org": str(member["org_id"])},
                        )
                        await session.execute(
                            text(sql), {"id": uuid.UUID(photo["id"]), "far": uuid.UUID(far["id"])}
                        )
    finally:
        await engine.dispose()


async def test_current_photos_reach_the_customer_report(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    from pypdf import PdfReader

    from app.reports.tasks import _run_report_generate

    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    job_id = (
        await api_client.post(
            "/api/v1/jobs", json={"reference": "Foto's", "property_id": property_id}, headers=headers
        )
    ).json()["id"]
    observation = (
        await api_client.post("/api/v1/observations", json=_body(property_id, job_id=job_id), headers=headers)
    ).json()
    url = f"/api/v1/observations/{observation['id']}/photos"
    near = jpeg(52.5481, 5.7351)
    kept = (
        await api_client.post(
            url, files={"file": ("a.jpg", near, "image/jpeg")}, data={"caption": "Meeldauw"}, headers=headers
        )
    ).json()
    dropped = (
        await api_client.post(url, files={"file": ("b.jpg", jpeg(taken=None), "image/jpeg")}, headers=headers)
    ).json()
    await api_client.post(
        f"/api/v1/observation-photos/{dropped['id']}/withdraw", json={"reason": "Dubbel"}, headers=headers
    )

    created = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    await _run_report_generate(uuid.UUID(created["id"]), member["org_id"])
    report = (await api_client.get(f"/api/v1/reports/{created['id']}", headers=headers)).json()
    assert report["snapshot"]["schema_version"] >= 3  # photos since schema 3
    [item] = report["snapshot"]["sections"]["observations"]["items"]
    assert [p["photo_id"] for p in item["photos"]] == [kept["id"]]
    [photo] = item["photos"]
    assert photo["sha256"] == hashlib.sha256(near).hexdigest()
    assert photo["caption"] == "Meeldauw" and photo["taken_local"] == "01-06-2026 10:15"
    assert 5 < photo["distance_m"] < 20

    pdf = (await api_client.get(f"/api/v1/reports/{created['id']}/pdf", headers=headers)).content
    reader = PdfReader(io.BytesIO(pdf))
    text_ = "\n".join(page.extract_text() for page in reader.pages)
    assert "Foto's bij de waarnemingen" in text_ and "Meeldauw" in text_
    assert sum(len(page.images) for page in reader.pages) == 1


def test_photo_missing_or_with_a_wrong_checksum_is_left_out() -> None:
    from app.reports.tasks import _load_photos

    good, bad = jpeg(), jpeg(taken=None)

    from botocore.exceptions import ClientError

    class Storage:
        def download(self, *, key: str) -> bytes:
            if key == "gone":
                raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
            if key == "down":
                raise ClientError({"Error": {"Code": "SlowDown"}}, "GetObject")
            return {"good": good, "bad": b"replaced"}[key]

    loaded = _load_photos(
        Storage(),
        {"g" * 64: "gone", hashlib.sha256(good).hexdigest(): "good", hashlib.sha256(bad).hexdigest(): "bad"},
    )
    assert loaded == {hashlib.sha256(good).hexdigest(): good}
    with pytest.raises(ClientError):
        _load_photos(Storage(), {"d" * 64: "down"})
