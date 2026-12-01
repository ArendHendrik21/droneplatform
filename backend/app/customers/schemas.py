import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CustomerCreateRequest(BaseModel):
    name: str
    contact_email: str | None = None
    contact_phone: str | None = None
    billing_address_line: str | None = Field(default=None, max_length=300)
    billing_postal_code: str | None = Field(default=None, max_length=20)
    billing_city: str | None = Field(default=None, max_length=100)
    billing_country_code: str | None = Field(default=None, min_length=2, max_length=2)
    vat_number: str | None = Field(default=None, max_length=20)
    report_language: Literal["nl", "en", "it", "de"] | None = None


class CustomerUpdateRequest(BaseModel):
    """All fields optional - a PATCH-style partial update. Fields omitted
    from the request body are left unchanged (FastAPI/Pydantic distinguishes
    "field absent" from "field explicitly null" via `exclude_unset`).
    """

    name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    billing_address_line: str | None = Field(default=None, max_length=300)
    billing_postal_code: str | None = Field(default=None, max_length=20)
    billing_city: str | None = Field(default=None, max_length=100)
    billing_country_code: str | None = Field(default=None, min_length=2, max_length=2)
    vat_number: str | None = Field(default=None, max_length=20)
    report_language: Literal["nl", "en", "it", "de"] | None = None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    contact_email: str | None
    contact_phone: str | None
    billing_address_line: str | None = None
    billing_postal_code: str | None = None
    billing_city: str | None = None
    billing_country_code: str | None = None
    vat_number: str | None = None
    report_language: str | None = None
