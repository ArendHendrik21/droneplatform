# ARCHITECTURE.md

## 1. Purpose

This document defines the technical architecture for the drone operations management platform.

The platform is intended to become a production-grade SaaS application for agricultural drone operators. It must support the complete operational workflow from customer/job intake through pre-flight intelligence, flight-data ingestion, geospatial analysis, customer reporting, documents, quotations and invoicing.

The architecture is deliberately designed to avoid a fragile AI-generated prototype ("vibecoding"). AI coding agents may implement against this architecture, but may not silently replace its fundamental technology or architectural decisions.

---

## 2. Architectural Principles

### 2.1 Production first

The system must be designed for real customer data, multiple organizations, security, auditability, maintainability and future integrations.

### 2.2 Modular monolith

The initial product is a modular monolith, not a microservice architecture.

All business domains live in one backend application but have explicit module boundaries. A module must not reach into another module's internal implementation without going through a defined interface/service.

We will only split services when a concrete scaling, reliability or organizational reason exists.

### 2.3 Source data is authoritative

Original uploaded files are preserved unchanged.

Derived values must never be presented as if they were directly measured source values.

Every important derived or imported value must have provenance:
- source
- source field where applicable
- unit
- value
- whether it is source data or calculated
- calculation method/version where applicable

### 2.4 Missing data is not zero

If a source does not contain a value, the system must represent it as unavailable/null/unknown.

The system must never invent values to make a report look complete.

### 2.5 Server-side authorization

Security must never depend on frontend visibility.

Every protected request must be authorized server-side, including organization/tenant isolation.

### 2.6 Database changes are migrations

The production database must never be modified by deleting/recreating the database.

All schema changes use versioned migrations.

### 2.7 Tests are part of the product

New core functionality requires automated tests.

Real DJI/XAG demo files are regression fixtures for the flight-data pipeline.

### 2.8 Human/legal accountability

Compliance and legal information must be source-based and versioned. AI-generated text must never independently determine whether an operation is legally permitted.

---

## 3. High-Level System

```text
                        USERS
                          |
                          v
                 +------------------+
                 | Next.js Frontend |
                 | TypeScript/React |
                 +--------+---------+
                          |
                       HTTPS/REST
                          |
                          v
                 +------------------+
                 | FastAPI Backend  |
                 | Modular Monolith |
                 +---+---+---+------+
                     |   |   |
          +----------+   |   +----------------+
          |              |                    |
          v              v                    v
   +-------------+ +------------+     +---------------+
   | PostgreSQL  | | Redis +    |     | Object        |
   | + PostGIS   | | Workers    |     | Storage       |
   +-------------+ +------------+     +---------------+
          |
          +--------------------+
          |
          v
     Geospatial data

External/managed infrastructure:
- Supabase: managed PostgreSQL, Auth and Storage
- Map tile/data provider: replaceable
- Future DJI/API integrations: replaceable adapters
```

---

## 4. Technology Stack

### Frontend

- Next.js 16.x
- TypeScript
- React
- Tailwind CSS
- MapLibre GL JS

### Backend

- Python
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic

### Database

- PostgreSQL
- PostGIS

### Geospatial processing

- Shapely
- pyproj
- PostGIS spatial functions

### Background processing

- Redis
- Celery

Long-running work such as flight parsing, geometry calculations and report generation must run outside the synchronous HTTP request whenever practical.

### Authentication

- Supabase Auth initially
- OIDC-compatible design so the identity provider can be replaced later if required

### Storage

- Supabase Storage initially
- Accessed through an internal storage abstraction
- S3-compatible design

### Testing

- pytest
- Playwright

### Quality

- Ruff
- ESLint
- Prettier
- TypeScript type checking

### CI/CD

- GitHub
- GitHub Actions

---

## 5. Frontend Architecture

The frontend is a Next.js application.

Primary responsibilities:
- user interface
- navigation
- forms
- dashboards
- interactive map
- document views
- upload interface
- customer/job views
- report preview

The frontend must not:
- connect directly to PostgreSQL
- contain secrets
- perform authorization decisions
- implement authoritative business rules that can be bypassed through the API

### Map

MapLibre GL JS is the map rendering engine.

Map layers should be independently controllable, for example:
- field/property
- flight route
- calculated coverage
- application data
- environmental layers
- legal/compliance zones

The map must adapt to available data. A layer must not be displayed as authoritative if its underlying data is unavailable.

---

## 6. Backend Architecture

FastAPI is the HTTP/API layer.

Suggested structure:

```text
backend/
├── app/
│   ├── main.py
│   ├── config/
│   ├── api/
│   ├── auth/
│   ├── organizations/
│   ├── users/
│   ├── customers/
│   ├── properties/
│   ├── jobs/
│   ├── quotes/
│   ├── invoices/
│   ├── documents/
│   ├── flights/
│   │   ├── ingestion/
│   │   ├── parsers/
│   │   │   ├── dji/
│   │   │   └── xag/
│   │   ├── normalization/
│   │   └── analysis/
│   ├── geospatial/
│   ├── compliance/
│   ├── reports/
│   ├── notifications/
│   ├── audit/
│   └── shared/
└── tests/
```

The exact directory structure may evolve, but domain boundaries must remain explicit.

---

## 7. Domain Boundaries

Core domains:

### Organizations
Multi-tenant company/account boundary.

### Users
Users, roles and organization membership.

### Customers
Customer/company/person records.

### Properties
Fields, parcels and relevant geographic objects.

### Jobs
The central business object representing an operational assignment.

### Quotes
Commercial quotation information.

### Flights
Imported and normalized drone flight information.

### Documents
Uploaded and generated files.

### Invoices
Invoice data and generated invoice documents.

### Geospatial
Shared spatial calculations and GIS services.

### Compliance
Legal/regulatory/environmental information and checks.

### Reports
Customer-facing and internal reports.

### Audit
Immutable/restricted history of important actions.

---

## 8. Core Business Flow

The intended high-level flow is:

```text
Customer
   |
   v
Job / Assignment
   |
   +--> Quote
   |
   +--> Pre-flight intelligence
   |
   +--> Compliance checks
   |
   v
Actual flight
   |
   v
Flight data upload/sync
   |
   v
Raw source preservation
   |
   v
Parsing
   |
   v
Normalization
   |
   v
Geospatial analysis
   |
   +--> Coverage
   +--> Flight statistics
   +--> Application analysis where supported
   +--> Data completeness
   +--> Discrepancies
   |
   v
Interactive map
   |
   +--> Customer report
   +--> Technical export
   +--> Other documents
   |
   v
Invoice / completion
```

Specific workflow steps may be optional. When an operator opts out of a supported step, the system must record that the step was skipped rather than treating it as completed.

---

## 9. Flight Data Architecture

Flight data comes from multiple possible sources.

Initial sources:
- DJI KML
- XAG KML
- uploaded supporting reports
- operator-entered information

Future sources:
- DJI Agras platform/account integrations
- richer telemetry
- additional drone manufacturers
- APIs or partner systems

All sources are converted into a normalized internal flight model.

```text
Raw DJI KML ----Raw XAG KML -----+--> Parser --> Normalized Flight
Other source ----/
```

### Important rule

A KML flight log is not automatically a complete telemetry/application record.

For example:
- route geometry may be available
- task metadata may be available
- point-level telemetry may not be available
- flow/application-rate data may not be available

The system must represent these distinctions explicitly.

---

## 10. Flight Processing Pipeline

```text
Upload
  |
  v
File validation
  |
  v
Secure raw-file storage
  |
  v
Source detection
  |
  v
Parser
  |
  v
Normalized data
  |
  v
Validation
  |
  v
Geospatial analysis
  |
  v
Persist analysis results
  |
  v
Generate map/report data
  |
  v
Optional document generation
```

The original source file must never be overwritten by parsing.

Every processing run should record the parser/software version used.

---

## 11. Raw Files and Object Storage

Original source files and generated documents live in object storage, not PostgreSQL.

Examples:
- `.kml`
- `.kmz`
- `.zip`
- source reports
- PDFs
- customer documents
- generated reports
- invoices

The database stores metadata and references.

### Storage abstraction

Application code should use an internal interface such as:

```text
StorageService
├── upload()
├── download()
├── delete()
├── create_signed_url()
└── get_metadata()
```

Business logic must not be tightly coupled to a specific storage vendor.

### Source file integrity

For important source files, store at least:
- SHA-256 checksum
- original filename
- MIME/type information
- upload timestamp
- uploader
- organization
- job
- storage key
- parser version when processed

---

## 12. Database Architecture

PostgreSQL is the system of record.

PostGIS is enabled for spatial data.

Typical relationships:

```text
Organization
  |
  +-- Users
  |
  +-- Customers
  |     |
  |     +-- Jobs
  |
  +-- Properties
  |
  +-- Jobs
        |
        +-- Flights
        +-- Documents
        +-- Quotes
        +-- Invoices
```

Spatial data should use appropriate PostGIS geometry/geography types and spatial indexes.

Database schema changes must use Alembic migrations.

---

## 13. Multi-Tenancy

The application is multi-tenant from the beginning.

Most organization-owned records must have an explicit organization relationship.

Examples:
- customers
- jobs
- flights
- documents
- quotes
- invoices
- compliance configuration

Tenant isolation must be enforced server-side.

Where appropriate, PostgreSQL Row Level Security may provide an additional defense-in-depth layer.

---

## 14. Provenance

Important values must retain provenance.

A conceptual value record should be able to answer:

```text
What is the value?
What unit is it in?
Where did it come from?
Which source field produced it?
Was it directly imported or calculated?
If calculated, how?
Which software/parser version produced it?
```

Example:

```text
value: 4.76
unit: ha
type: calculated
source: DJI KML route geometry
method: coverage calculation
calculation_version: 1
```

This is essential for customer trust, debugging and future audit/legal use.

---

## 15. Geospatial Architecture

Geospatial calculations should be split appropriately between:

### PostGIS
For:
- spatial queries
- intersections
- containment
- spatial indexes
- large dataset operations

### Python/Shapely
For:
- parser-level geometry handling
- geometry transformations
- specialized calculations
- coverage algorithms

### pyproj
For:
- coordinate reference system transformations
- distance/area calculations where appropriate

Coordinate reference systems must be explicit. The system must not silently assume that raw coordinates are in a projected metric CRS.

---

## 16. Interactive Map Architecture

The map is a primary product output, not merely a visualization added after report generation.

Possible layers:
- field boundary
- flight route
- calculated coverage
- application rate
- application/flow data
- environmental information
- legal/compliance zones

Each layer has:
- data source
- availability state
- visualization state
- provenance

The UI must distinguish:
- source-reported values
- calculated values
- unavailable values

---

## 17. Background Jobs

Long-running operations must use background workers where appropriate.

Examples:
- large file parsing
- ZIP/KMZ processing
- flight normalization
- geospatial analysis
- coverage calculations
- PDF/report generation
- bulk imports
- external synchronization

The API should return a processing state rather than keeping an HTTP request open for expensive work.

Conceptually:

```text
POST /flight-upload
       |
       v
Create processing job
       |
       v
Return job status
       |
       v
Worker processes asynchronously
```

---

## 18. API Architecture

FastAPI exposes a versioned API.

Example:

```text
/api/v1/organizations
/api/v1/customers
/api/v1/jobs
/api/v1/flights
/api/v1/documents
/api/v1/reports
```

API schemas are defined with Pydantic.

OpenAPI is generated from the FastAPI application.

Breaking API changes require an explicit versioning/migration strategy.

---

## 19. Authentication and Authorization

Supabase Auth is the initial identity provider.

The backend must validate authentication tokens and resolve:
- user identity
- organization membership
- role
- permissions

Roles should be explicit.

Example initial roles:
- organization owner
- administrator
- operator
- office/staff
- read-only/customer (if customer portal is later enabled)

Authorization must happen on the backend.

---

## 20. Security Requirements

Minimum production requirements:

- HTTPS
- secure authentication
- server-side authorization
- tenant isolation
- secret management through environment/secret infrastructure
- no secrets in Git
- no debug mode in production
- upload size limits
- file type validation
- safe XML parsing
- secure ZIP/KMZ extraction
- path traversal protection
- malware scanning where appropriate
- rate limiting
- secure cookies/tokens
- dependency/security scanning
- database backups
- audit logging
- minimal sensitive data in logs

### File parsing

XML must be parsed using a secure parser/configuration. Untrusted XML must not be processed with unsafe entity expansion behavior.

ZIP/KMZ extraction must protect against:
- path traversal
- excessive compression ratios
- huge extracted payloads
- unexpected file types

---

## 21. Audit Logging

Important events must be recorded.

Examples:
- login/security events
- customer creation/update
- job creation/update
- file upload
- flight import
- flight reprocessing
- compliance check execution
- report generation
- document creation/deletion
- invoice changes
- permission changes

Audit records should contain enough information to reconstruct important system actions without storing unnecessary sensitive information.

---

## 22. Compliance Architecture

Compliance data is a separate domain.

The system should distinguish:

1. authoritative external source
2. stored source/version
3. machine-readable rule/check
4. result
5. operator acknowledgement where required

The AI layer must not independently invent legal requirements.

A compliance result should have:
- source
- source version/date
- jurisdiction
- effective date
- rule/check identifier
- result
- explanation
- timestamp

---

## 23. Reporting Architecture

Reports are generated from persisted structured data.

The report generator must not independently recalculate business-critical values using hidden logic.

Customer reports should be derived from the same normalized/analysis data shown in the application.

Outputs may include:
- customer PDF
- technical export
- coverage map export
- source-data package

The interactive web application remains the primary rich presentation.

---

## 24. Document Architecture

Documents are associated with a job/customer and stored in object storage.

Documents should have metadata:
- type
- filename
- version
- created/generated timestamp
- created by
- source/template version
- job/customer relationship

Generated documents should be reproducible from stored structured data and a known template/version.

---

## 25. Observability

The production system should provide:
- structured application logs
- error tracking
- worker/job status
- health checks
- basic performance metrics

Logs must not contain unnecessary customer or sensitive information.

---

## 26. Configuration and Secrets

Configuration must be environment-based.

Never commit:
- API keys
- database passwords
- authentication secrets
- production credentials
- private certificates

Provide:
- `.env.example`
- local development configuration
- production secret configuration

---

## 27. CI/CD

Every pull request should run, as appropriate:

1. backend linting
2. backend tests
3. frontend linting
4. TypeScript checks
5. frontend build
6. integration tests
7. security/dependency checks
8. end-to-end tests for critical workflows

Production deployment should be separated from development.

---

## 28. Testing Strategy

### Unit tests
For:
- parsers
- normalizers
- validators
- calculations
- permissions

### Integration tests
For:
- database
- API
- file processing
- storage
- background jobs

### Geospatial tests
Use known geometries and tolerances.

### End-to-end tests
Use Playwright for critical browser workflows.

### Regression fixtures

Real/demo drone files are retained as test fixtures.

Initial fixtures:
- DJI Agras demo KML files
- XAG demo KML

Tests should verify known fields and expected parsing behavior.

---

## 29. AI Coding Agent Rules

Claude Code and other coding agents must follow these rules:

1. Read the architecture/specification documents before making architectural changes.
2. Do not replace the chosen stack without explicit approval.
3. Do not introduce microservices without explicit approval.
4. Do not remove tests to make a change pass.
5. Do not disable security controls to simplify development.
6. Do not store secrets in source code.
7. Do not modify production schema without a migration.
8. Do not delete databases to solve schema problems.
9. Do not invent missing flight data.
10. Do not present calculated data as source data.
11. Do not silently change legal/compliance rules.
12. Do not expose one organization's data to another.
13. Add tests for new core functionality.
14. Prefer small, reviewable changes.
15. Explain architectural deviations before implementing them.

---

## 30. Architecture Decision Records

Important architectural changes should be documented as ADRs.

Example:

```text
docs/
└── adr/
    ├── 0001-modular-monolith.md
    ├── 0002-postgresql-postgis.md
    ├── 0003-maplibre.md
    └── ...
```

An ADR should state:
- context
- decision
- alternatives considered
- consequences

---

## 31. Initial Deployment Philosophy

Development:
- local Docker-based dependencies where practical
- local development database/storage configuration
- seeded demo data

Production:
- managed PostgreSQL/Supabase
- managed object storage
- managed deployment for frontend/backend where appropriate
- HTTPS
- backups
- monitoring
- separate production credentials

The exact hosting vendor is deliberately not hard-coded into the application architecture.

---

## 32. Non-Goals for the First Architecture Phase

Do not introduce these without a concrete requirement:

- Kubernetes
- microservices
- Kafka
- service mesh
- custom identity provider
- custom database engine
- distributed event bus
- AI agent deciding legal compliance
- fully automated pesticide/legal recommendations

The architecture must remain capable of supporting these later if the product genuinely requires them, but they are not prerequisites for the initial production system.

---

## 33. Definition of Architectural Success

The architecture is successful if:

- a new developer can understand the system boundaries
- Claude Code can implement features without inventing architecture
- customer data is tenant-isolated
- original flight files remain recoverable
- every important derived value has provenance
- DJI/XAG parsers can evolve independently
- geospatial calculations are testable
- the interactive map can grow with new layers
- the database can evolve through migrations
- the application can scale without immediately becoming microservices
- major infrastructure components can be replaced without rewriting business logic
