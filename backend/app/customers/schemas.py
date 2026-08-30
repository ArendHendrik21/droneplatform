import uuid

from pydantic import BaseModel, ConfigDict


class CustomerCreateRequest(BaseModel):
    name: str
    contact_email: str | None = None
    contact_phone: str | None = None


class CustomerUpdateRequest(BaseModel):
    """All fields optional - a PATCH-style partial update. Fields omitted
    from the request body are left unchanged (FastAPI/Pydantic distinguishes
    "field absent" from "field explicitly null" via `exclude_unset`).
    """

    name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    contact_email: str | None
    contact_phone: str | None
