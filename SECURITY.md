# SECURITY.md

## 1. Purpose

This document defines mandatory security requirements for the drone operations platform.

The application will eventually handle:
- customer information
- business information
- flight records
- location/geospatial data
- documents
- invoices
- potentially sensitive operational/compliance information

Security is therefore a product requirement, not a later cleanup task.

---

## 2. Security Principles

1. Deny by default.
2. Authorize on the server.
3. Minimize stored sensitive data.
4. Preserve auditability.
5. Never trust uploaded files.
6. Never trust client-side validation.
7. Never store secrets in source code.
8. Never invent legal/compliance information.
9. Keep dependencies updated.
10. Prefer proven security components over custom implementations.

---

## 3. Authentication

Authentication is initially provided through Supabase Auth.

The backend must validate the authenticated identity before granting protected access.

Do not implement custom password storage unless there is a documented architectural reason.

Support for MFA should be available for appropriate accounts.

Session/token handling must follow the identity provider's secure recommendations.

---

## 4. Authorization

Authentication answers:

> Who are you?

Authorization answers:

> What are you allowed to access?

Every protected API endpoint must enforce authorization.

Authorization must consider:
- organization
- user role
- object ownership
- action permission

Frontend hiding is not authorization.

---

## 5. Multi-Tenant Isolation

Organization data must be isolated.

A user from organization A must never be able to access:
- customers of B
- jobs of B
- flights of B
- documents of B
- invoices of B

even if the user manually constructs an API request.

Use server-side authorization and, where appropriate, PostgreSQL Row Level Security as defense in depth.

---

## 6. Roles

Initial roles may include:

- owner
- administrator
- operator
- office/staff
- read-only/customer

Permissions should be explicit rather than relying on arbitrary role-name checks throughout the codebase.

---

## 7. Secrets

Never commit:
- passwords
- API keys
- JWT secrets
- database credentials
- service-role keys
- cloud credentials
- private certificates

Use:
- environment variables for local development
- managed secrets/environment configuration in production

Provide `.env.example` with placeholder names only.

Supabase service-role credentials must never be exposed to browser/client code.

---

## 8. File Upload Security

All uploaded files are untrusted.

Controls must include:

- maximum upload size
- allowed file extensions
- content/MIME validation
- safe filename handling
- random storage keys
- antivirus/malware scanning where appropriate
- no execution permissions
- isolated processing where practical

Never trust a filename extension alone.

---

## 9. XML/KML Security

KML is XML and may be malicious.

Use a secure XML parser.

Protect against:
- external entity expansion
- entity attacks
- oversized documents
- malformed XML
- resource exhaustion

Do not resolve arbitrary external URLs while parsing uploaded KML.

---

## 10. ZIP/KMZ Security

KMZ and ZIP files are untrusted archives.

Protect against:
- path traversal (`../`)
- absolute paths
- symlinks where unsafe
- zip bombs
- excessive extraction size
- excessive file counts
- unexpected executable content

Extraction must occur into a controlled temporary directory.

Never execute extracted content.

---

## 11. Database Security

- Use parameterized queries/ORM mechanisms.
- Never construct SQL by unsafe string concatenation with user input.
- Use least-privilege database credentials.
- Production database access must not be publicly exposed unnecessarily.
- Enable backups.
- Use encrypted connections.
- Use migrations for schema changes.

---

## 12. Object Storage Security

Source files and documents must not be publicly readable by default.

Use:
- private buckets
- authorization checks
- short-lived signed URLs where appropriate

Do not expose permanent public URLs for private customer documents.

---

## 13. Data Integrity

Important source files should have SHA-256 checksums.

The system should preserve:
- original file
- upload timestamp
- uploader
- source relationship
- processing/version history

Do not overwrite original source files during processing.

---

## 14. Audit Logging

Record important security and business events.

Examples:
- login
- failed login/security events where available
- permission changes
- file upload
- file deletion
- flight processing
- report generation
- invoice changes
- document access where appropriate
- administrative changes

Audit logs must be protected against unauthorized modification.

---

## 15. Logging Rules

Do not log:
- passwords
- authentication tokens
- full payment credentials
- private document contents
- unnecessary personal information

Logs should use IDs rather than sensitive values where possible.

---

## 16. API Security

All production APIs must use HTTPS.

Implement where appropriate:
- authentication
- authorization
- request validation
- rate limiting
- pagination
- maximum request sizes
- safe error messages

Do not return stack traces or internal implementation details to users in production.

---

## 17. Frontend Security

Never place:
- database credentials
- service-role keys
- private API keys

in browser-exposed code.

Treat all client input as untrusted.

Use framework-supported protections against XSS/CSRF where applicable.

Avoid injecting raw HTML unless it is explicitly sanitized and required.

---

## 18. Dependency Security

Use automated dependency scanning.

Keep:
- Python packages
- npm packages
- OS/container dependencies

reasonably current.

Security-critical updates should be evaluated promptly.

---

## 19. Production Configuration

Production must never run with development debug settings.

Examples of forbidden production configuration:

```text
DEBUG=true
development secret keys
public database
permissive CORS
public private documents
```

CORS must explicitly allow only required origins.

---

## 20. Backups and Recovery

Production data must have automated backups.

Recovery procedures should be documented.

The recovery plan must cover:
- database
- object storage/source files
- configuration/secrets where recoverable
- application deployment

A backup is not considered useful until restoration has been tested.

---

## 21. Legal/Compliance Safety

The application must not make unsupported claims such as:

> "This flight is legal."

Instead:

> "No relevant restriction was identified in the configured sources. Operator verification required."

All legal/compliance information should identify:
- source
- version/date
- jurisdiction
- effective date where available

---

## 22. AI Safety Rules

AI coding agents must not:
- disable security controls to make tests pass
- remove authorization
- expose private storage
- add secrets
- bypass migrations
- silently change permission logic
- generate legal rules from general model knowledge
- fabricate missing drone data

Any security-sensitive architectural change requires explicit review.

---

## 23. Incident Response

The application should eventually support:
- error monitoring
- security event monitoring
- credential rotation
- account/session revocation
- backup restoration

A documented incident-response procedure should exist before production launch.

---

## 24. Security Definition of Done

A feature is not production-ready if it:
- exposes cross-tenant data
- bypasses authorization
- stores secrets insecurely
- accepts unsafe uploads
- leaks sensitive information in logs
- disables required security checks
- cannot be migrated safely
