"""Prefill rules for the Application record (docs/adr/0005-application-record.md
§3, §6): which values a job's application flights may supply, and that a
value missing on any one flight is never turned into a partial total."""

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

from app.application_records.models import QuantityUnit
from app.application_records.prefill import FlightFacts, ParcelAreaFacts, propose_from_flights
from app.flights.normalization.models import DerivationType


def _flight(**overrides) -> FlightFacts:
    base = FlightFacts(
        flight_id=uuid.uuid4(),
        source_format="dji_kml",
        primary_source_file_id=uuid.uuid4(),
        started_at=datetime(2026, 6, 1, 6, 30, tzinfo=UTC),
        covered_area_m2=Decimal("12000.000"),
        application_volume_liters=None,
        application_product=None,
        application_dosage_value=None,
        application_dosage_unit=None,
        aircraft_manufacturer="DJI",
        aircraft_model="Agras T50",
        aircraft_identifier=None,
        pilot_name=None,
    )
    return replace(base, **overrides)


def test_no_flights_proposes_nothing_and_says_so() -> None:
    result = propose_from_flights([])
    assert result.values == {}
    assert result.notes == ["This job has no application flights to take values from"]


def test_single_flight_copies_date_time_area_and_equipment_with_provenance() -> None:
    flight = _flight(
        derivations={"covered_area_m2": DerivationType.CALCULATED},
        calculations={"covered_area_m2": ("buffered route coverage", 2)},
    )
    result = propose_from_flights([flight])

    assert result.values["started_at"].value == flight.started_at
    assert result.values["started_at"].provenance.derivation_type is DerivationType.SOURCE
    assert result.values["started_at"].provenance.source_file_id == flight.primary_source_file_id

    # 06:30 UTC on 1 June is 08:30 in Amsterdam, same date.
    assert result.values["application_date"].value == date(2026, 6, 1)
    date_prov = result.values["application_date"].provenance
    assert date_prov.derivation_type is DerivationType.CALCULATED
    assert "Europe/Amsterdam" in date_prov.calculation_method

    area = result.values["area_treated_m2"]
    assert area.value == Decimal("12000.000")
    assert area.provenance.normalized_unit == "m2"
    assert area.provenance.derivation_type is DerivationType.CALCULATED
    assert area.provenance.source_field == f"flight:{flight.flight_id}.covered_area_m2"
    # A CALCULATED value copied from a flight keeps the flight's method and version.
    assert "buffered route coverage" in area.provenance.calculation_method
    assert area.provenance.calculation_version == 2

    assert result.values["equipment"].value == "DJI Agras T50"


def test_local_date_follows_amsterdam_not_utc() -> None:
    # 23:30 UTC on 1 June is 01:30 on 2 June in Amsterdam (CEST).
    flight = _flight(started_at=datetime(2026, 6, 1, 23, 30, tzinfo=UTC))
    result = propose_from_flights([flight])
    assert result.values["application_date"].value == date(2026, 6, 2)


def test_local_date_follows_the_organization_time_zone() -> None:
    # 22:30 UTC on 1 June: still 1 June in Lisbon (WEST, UTC+1), already
    # 2 June in Athens (EEST, UTC+3).
    flight = _flight(started_at=datetime(2026, 6, 1, 22, 30, tzinfo=UTC))
    lisbon = propose_from_flights([flight], time_zone="Europe/Lisbon")
    athens = propose_from_flights([flight], time_zone="Europe/Athens")
    assert lisbon.values["application_date"].value == date(2026, 6, 1)
    assert athens.values["application_date"].value == date(2026, 6, 2)
    assert athens.time_zone == "Europe/Athens"
    assert athens.values["application_date"].provenance.calculation_method.endswith("Europe/Athens")


def test_regulatory_fields_are_never_prefilled() -> None:
    result = propose_from_flights([_flight()])
    for field_name in ("authorisation_number", "parcel_reference", "crop_name", "crop_eppo_code",
                       "growth_stage_bbch"):
        assert field_name not in result.values


def test_area_missing_on_one_flight_leaves_area_empty_not_a_partial_sum() -> None:
    flights = [_flight(), _flight(covered_area_m2=None)]
    result = propose_from_flights(flights)
    assert "area_treated_m2" not in result.values
    assert any("Area treated" in note and "1 of 2" in note for note in result.notes)


def test_area_over_several_flights_is_summed_and_flagged_as_calculated() -> None:
    flights = [_flight(covered_area_m2=Decimal("10000")), _flight(covered_area_m2=Decimal("2500.5"))]
    result = propose_from_flights(flights)
    area = result.values["area_treated_m2"]
    assert area.value == Decimal("12500.5")
    assert area.provenance.derivation_type is DerivationType.CALCULATED
    assert "counted more than once" in area.provenance.calculation_method
    assert area.provenance.source_format == "flights"
    assert any("overlap" in note for note in result.notes)


def test_flights_on_different_local_dates_leave_date_and_time_empty() -> None:
    flights = [
        _flight(started_at=datetime(2026, 6, 1, 8, 0, tzinfo=UTC)),
        _flight(started_at=datetime(2026, 6, 3, 8, 0, tzinfo=UTC)),
    ]
    result = propose_from_flights(flights)
    assert "application_date" not in result.values
    assert "started_at" not in result.values
    assert any("2 different dates" in note for note in result.notes)


def test_same_day_flights_use_the_earliest_start() -> None:
    early = datetime(2026, 6, 1, 6, 0, tzinfo=UTC)
    flights = [_flight(started_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC)), _flight(started_at=early)]
    result = propose_from_flights(flights)
    assert result.values["started_at"].value == early
    assert result.values["started_at"].provenance.derivation_type is DerivationType.CALCULATED


def test_quantity_is_summed_in_litres_only_when_every_flight_reports_it() -> None:
    complete = [
        _flight(application_volume_liters=Decimal("12.5")),
        _flight(application_volume_liters=Decimal("7.5")),
    ]
    result = propose_from_flights(complete)
    assert result.values["quantity_applied_value"].value == Decimal("20.0")
    assert result.values["quantity_applied_unit"].value is QuantityUnit.LITRES

    partial = [_flight(application_volume_liters=Decimal("12.5")), _flight()]
    result = propose_from_flights(partial)
    assert "quantity_applied_value" not in result.values
    assert "quantity_applied_unit" not in result.values


def test_no_volume_on_any_flight_adds_no_note() -> None:
    result = propose_from_flights([_flight()])
    assert not any("Quantity" in note for note in result.notes)


def test_product_name_only_when_the_flights_agree() -> None:
    agree = [_flight(application_product="Product X"), _flight(application_product="Product X")]
    result = propose_from_flights(agree)
    assert result.values["product_name"].value == "Product X"

    disagree = [_flight(application_product="A"), _flight(application_product="B")]
    result = propose_from_flights(disagree)
    assert "product_name" not in result.values


def test_applicator_only_when_every_flight_names_a_pilot() -> None:
    result = propose_from_flights([_flight(pilot_name="J. de Vries")] * 2)
    assert result.values["applicator_name"].value == "J. de Vries"

    result = propose_from_flights([_flight(pilot_name="J. de Vries"), _flight(pilot_name=None)])
    assert "applicator_name" not in result.values


def test_several_pilots_are_all_named_as_applicator() -> None:
    # Two drones, two pilots (ADR 0018): one record naming both.
    flights = [
        _flight(pilot_name="J. de Vries"),
        _flight(pilot_name="M. Rossi"),
        _flight(pilot_name="J. de Vries "),
    ]
    applicator = propose_from_flights(flights).values["applicator_name"]
    assert applicator.value == "J. de Vries; M. Rossi"
    assert applicator.provenance.derivation_type is DerivationType.CALCULATED
    assert applicator.provenance.calculation_method == "distinct pilots of 3 application flights"
    assert applicator.provenance.source_field.count("pilot_name") == 3


def test_too_many_pilots_for_the_field_leave_it_to_the_operator() -> None:
    flights = [_flight(pilot_name=f"Pilot {n} " + "x" * 30) for n in range(8)]
    result = propose_from_flights(flights)
    assert "applicator_name" not in result.values
    assert any(note.startswith("Applicator: the flights name 8 pilots") for note in result.notes)


def test_equipment_does_not_repeat_a_manufacturer_already_in_the_model_name() -> None:
    result = propose_from_flights([_flight(aircraft_model="DJI Agras T40")])
    assert result.values["equipment"].value == "DJI Agras T40"


def test_equipment_lists_distinct_aircraft_and_is_left_empty_if_one_is_unknown() -> None:
    flights = [
        _flight(aircraft_identifier="SN1"),
        _flight(aircraft_identifier="SN2"),
        _flight(aircraft_identifier="SN1"),
    ]
    result = propose_from_flights(flights)
    assert result.values["equipment"].value == "DJI Agras T50 (SN1); DJI Agras T50 (SN2)"

    result = propose_from_flights([_flight(), _flight(aircraft_manufacturer=None, aircraft_model=None)])
    assert "equipment" not in result.values


def test_long_source_field_lists_are_truncated_to_the_column_length() -> None:
    flights = [_flight() for _ in range(10)]
    result = propose_from_flights(flights)
    source_field = result.values["area_treated_m2"].provenance.source_field
    assert source_field is not None and len(source_field) <= 200


def _parcel(**overrides) -> ParcelAreaFacts:
    base = ParcelAreaFacts(
        boundary_id=uuid.uuid4(),
        boundary_version=3,
        covered_m2=Decimal("15184.113"),
        flight_count=2,
        flights_without_coverage=0,
        calculation_crs="EPSG:32631",
        algorithm_version=1,
    )
    return replace(base, **overrides)


def test_parcel_coverage_replaces_the_summed_flight_area() -> None:
    flights = [_flight(covered_area_m2=Decimal("10000")), _flight(covered_area_m2=Decimal("9000"))]
    parcel = _parcel()
    result = propose_from_flights(flights, parcel=parcel)
    area = result.values["area_treated_m2"]
    assert area.value == Decimal("15184.113")  # not the 19 000 m² sum
    assert area.provenance.derivation_type is DerivationType.CALCULATED
    assert area.provenance.source_format == "parcel_coverage"
    assert str(parcel.boundary_id) in area.provenance.source_field
    assert area.provenance.calculation_crs == "EPSG:32631"
    assert any("boundary version 3" in note for note in result.notes)
    assert not any("summed over several flights" in note for note in result.notes)


def test_parcel_coverage_with_a_flight_lacking_coverage_is_not_used() -> None:
    flights = [_flight(), _flight(covered_area_m2=None)]
    result = propose_from_flights(flights, parcel=_parcel(flights_without_coverage=1))
    assert "area_treated_m2" not in result.values
    assert any("Area treated" in note and "1 of 2" in note for note in result.notes)


def test_a_flight_spray_rate_is_never_the_product_dose() -> None:
    # XAG "dosage" 4.47 ml/m² = 44.7 L/ha of spray liquid, not product.
    flights = [_flight(application_dosage_value=Decimal("44.7"), application_dosage_unit="L/ha")] * 2
    result = propose_from_flights(flights)
    assert "dose_value" not in result.values
    assert "dose_unit" not in result.values
    note = next(n for n in result.notes if n.startswith("Dose:"))
    assert "44.7 L/ha" in note and "spray liquid" in note


def test_quantity_from_flights_is_labelled_as_spray_liquid() -> None:
    result = propose_from_flights([_flight(application_volume_liters=Decimal("38.441"))])
    assert result.values["quantity_applied_value"].value == Decimal("38.441")
    assert any(n.startswith("Quantity applied: the spray liquid") for n in result.notes)
