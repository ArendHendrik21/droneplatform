import uuid
from dataclasses import dataclass

from app.users.models import OrganizationRole


@dataclass(frozen=True, slots=True)
class RequestContext:
    """Everything downstream request handling needs, resolved server-side.

    Never constructed from client-supplied organization_id/role directly -
    only from a validated JWT plus a database-verified membership row
    (ARCHITECTURE.md §19, §13).
    """

    user_id: uuid.UUID
    email: str
    organization_id: uuid.UUID
    role: OrganizationRole
