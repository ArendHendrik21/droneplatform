"""Observation rules that need no database (TESTING.md §9a)."""

import uuid
from datetime import UTC, datetime

import pytest

from app.observations.models import ObservationCategory, ObservationOrigin, ObservationStatus
from app.observations.service import (
    DiagnosisLanguageError,
    InvalidObservationGeometryError,
    ObservationStateError,
    diagnosis_terms,
    new_proposal,
    parse_observation_geometry,
    review,
)

ORG, PROP = uuid.uuid4(), uuid.uuid4()


def _proposal(description: str = "NDVI 0.21 lager dan het perceelgemiddelde (0.58) over 340 m2"):
    return new_proposal(
        organization_id=ORG,
        property_id=PROP,
        job_id=None,
        geometry_wkt="POINT (5.6 52.5)",
        observed_at=datetime(2026, 6, 1, tzinfo=UTC),
        category=ObservationCategory.CROP_CONDITION,
        description=description,
    )


def test_a_system_proposal_is_unsigned_and_not_a_finding() -> None:
    proposal = _proposal()
    assert proposal.status == ObservationStatus.PROPOSED
    assert proposal.signed_by_user_id is None and proposal.signed_at is None
    assert proposal.origin == ObservationOrigin.SYSTEM_PROPOSED


@pytest.mark.parametrize(
    "text",
    [
        "Waarschijnlijk phytophthora in de aardappelen",
        "Schimmelinfectie op de bladeren",
        "Lage waarde, veroorzaakt door stikstoftekort",
        "Aphid damage likely",
        "Low vigour due to drought",
    ],
)
def test_the_system_may_not_name_a_cause(text: str) -> None:
    assert diagnosis_terms(text)
    with pytest.raises(DiagnosisLanguageError):
        _proposal(text)


@pytest.mark.parametrize(
    "text",
    [
        "NDVI 0.21 lager dan het perceelgemiddelde",
        "Afwijking van 2,3 standaardafwijkingen over 0,04 ha",
        "Lower reflectance than the field average",
    ],
)
def test_measurements_and_deviations_are_fine(text: str) -> None:
    assert diagnosis_terms(text) == []


def test_review_signs_and_amend_needs_a_change() -> None:
    user = uuid.uuid4()
    proposal = _proposal()
    with pytest.raises(ObservationStateError):
        review(proposal, decision=ObservationStatus.AMENDED, user_id=user, note=None, changes={})
    with pytest.raises(ObservationStateError):
        review(proposal, decision=ObservationStatus.PROPOSED, user_id=user, note=None, changes={})
    review(proposal, decision=ObservationStatus.ACCEPTED, user_id=user, note="Gezien in het veld", changes={})
    assert proposal.status == ObservationStatus.ACCEPTED
    assert proposal.signed_by_user_id == user and proposal.signed_at is not None
    with pytest.raises(ObservationStateError):
        review(proposal, decision=ObservationStatus.REJECTED, user_id=user, note=None, changes={})


def test_an_operator_entry_is_never_a_proposal() -> None:
    with pytest.raises(ValueError, match="not from an operator"):
        new_proposal(
            organization_id=ORG,
            property_id=PROP,
            job_id=None,
            geometry_wkt="POINT (5.6 52.5)",
            observed_at=datetime(2026, 6, 1, tzinfo=UTC),
            category=ObservationCategory.OTHER,
            description="x",
            origin=ObservationOrigin.OPERATOR_MANUAL,
        )


def test_geometry_is_a_point_or_area_in_lon_lat() -> None:
    assert parse_observation_geometry({"type": "Point", "coordinates": [5.6, 52.5]}).geom_type == "Point"
    square = {"type": "Polygon", "coordinates": [[[5.6, 52.5], [5.61, 52.5], [5.61, 52.51], [5.6, 52.5]]]}
    assert parse_observation_geometry(square).geom_type == "Polygon"
    for bad in (
        {"type": "LineString", "coordinates": [[5.6, 52.5], [5.7, 52.6]]},
        {"type": "Point", "coordinates": [155000, 463000]},  # RD New metres, not lon/lat
        {"type": "Point"},
    ):
        with pytest.raises(InvalidObservationGeometryError):
            parse_observation_geometry(bad)
