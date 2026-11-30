"""Line items and totals for quotes and invoices (docs/adr/0010-quotes-invoices.md).

Pure functions, no database. Money is in euro cents (integers); quantities
are Decimals. An area line keeps its quantity in m2 - the stored unit for
area everywhere in the platform (ARCHITECTURE.md §14) - and its price per
hectare, the unit operators quote in. Each line is rounded to the cent
(half up), VAT is calculated per rate over the rounded line totals, which is
how Dutch invoices show it.
"""

import enum
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field, field_validator

M2_PER_HECTARE = Decimal(10_000)
CENT = Decimal(1)


class LineUnit(enum.StrEnum):
    AREA = "area"  # quantity in m2, unit price per ha
    VOLUME = "volume"  # litres
    MASS = "mass"  # kilograms
    HOUR = "hour"
    PIECE = "piece"
    KM = "km"


UNIT_LABELS_NL: dict[LineUnit, str] = {
    LineUnit.AREA: "ha",
    LineUnit.VOLUME: "L",
    LineUnit.MASS: "kg",
    LineUnit.HOUR: "uur",
    LineUnit.PIECE: "st.",
    LineUnit.KM: "km",
}


class Line(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    unit: LineUnit
    quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    unit_price_cents: int = Field(ge=0, le=100_000_000)
    vat_rate: Decimal = Field(ge=0, le=100, decimal_places=2)

    @field_validator("description")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("description must not be blank")
        return value

    def priced_quantity(self) -> Decimal:
        """The quantity the price applies to: hectares for an area line."""
        if self.unit == LineUnit.AREA:
            return self.quantity / M2_PER_HECTARE
        return self.quantity

    def total_cents(self) -> int:
        return int((self.priced_quantity() * self.unit_price_cents).quantize(CENT, rounding=ROUND_HALF_UP))

    def as_json(self) -> dict:
        return {
            "description": self.description,
            "unit": self.unit.value,
            "quantity": str(self.quantity),
            "unit_price_cents": self.unit_price_cents,
            "vat_rate": str(self.vat_rate.normalize()),
        }


@dataclass(frozen=True, slots=True)
class Totals:
    subtotal_cents: int
    vat_cents: int
    total_cents: int
    vat_by_rate: dict[str, dict[str, int]]  # rate -> {"base_cents", "vat_cents"}


def parse_lines(raw: list[dict]) -> list[Line]:
    return [Line.model_validate(item) for item in raw]


def totals(lines: list[Line]) -> Totals:
    by_rate: dict[Decimal, int] = {}
    for line in lines:
        by_rate[line.vat_rate] = by_rate.get(line.vat_rate, 0) + line.total_cents()
    vat_by_rate = {}
    vat_total = 0
    for rate in sorted(by_rate):
        base = by_rate[rate]
        vat = int((Decimal(base) * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP))
        vat_by_rate[str(rate.normalize())] = {"base_cents": base, "vat_cents": vat}
        vat_total += vat
    subtotal = sum(by_rate.values())
    return Totals(subtotal_cents=subtotal, vat_cents=vat_total, total_cents=subtotal + vat_total,
                  vat_by_rate=vat_by_rate)


def area_m2(lines: list[Line]) -> Decimal | None:
    """Total area on the document, or None if it has no area line (a
    document without area is not the same as one with 0 ha)."""
    areas = [line.quantity for line in lines if line.unit == LineUnit.AREA]
    return sum(areas, Decimal(0)) if areas else None
