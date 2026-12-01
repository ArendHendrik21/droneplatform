"""Import this module (for its side effects) before configuring, querying, or
flushing any ORM mapped class.

SQLAlchemy resolves string-based ForeignKey targets (e.g. `"properties.id"`)
only against tables whose model module has actually been imported somewhere.
A model that exists solely as a FK target - never imported by whatever code
path runs first - leaves every mapper referencing it unconfigurable, raising
NoReferencedTableError on first use. Importing every model module up front,
from one place everything shares (API app, Celery worker, Alembic, tests),
avoids depending on import order across unrelated features.
"""

from app.application_records.models import ApplicationRecord  # noqa: F401
from app.audit.models import AuditLogEntry  # noqa: F401
from app.commercial.models import DocumentCounter, Invoice, Quote  # noqa: F401
from app.compliance.models import ComplianceVerification  # noqa: F401
from app.customers.models import Customer  # noqa: F401
from app.documents.models import CalendarFeed, Document  # noqa: F401
from app.dossier.models import OrganizationExport  # noqa: F401
from app.flights.ingestion.models import FlightSourceFile  # noqa: F401
from app.flights.normalization.models import (  # noqa: F401
    Flight,
    FlightSourceLink,
    FlightTrackPoint,
    FlightValueProvenance,
)
from app.jobs.models import Job, JobCompletion  # noqa: F401
from app.observations.models import Observation  # noqa: F401
from app.observations.photos import ObservationPhoto  # noqa: F401
from app.organizations.models import Organization  # noqa: F401
from app.processing.models import ProcessingRun  # noqa: F401
from app.properties.models import Property  # noqa: F401
from app.reports.models import CustomerReport, ReportDelivery  # noqa: F401
from app.users.models import OrganizationMember, User  # noqa: F401
