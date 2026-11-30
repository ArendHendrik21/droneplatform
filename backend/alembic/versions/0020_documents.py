"""documents: uploaded documents for the organization, a customer or a job

PROJECT_SPEC.md §16; SECURITY.md §13; docs/adr/0012-documents.md.

One row is one version of one document. The file is stored once, unchanged,
with its SHA-256, size, type, original name, uploader and time. A new
version is a new row that names the version it supersedes; the old row
stays. Nothing is deleted: a document is withdrawn with a reason.

Scope follows the columns: no customer and no job is an organization
document (permit, operator registration, insurance, certificate, subsidy
decision); customer_id is a customer document; job_id a job document
(a job document also carries the job's customer, if any).

The application role may SELECT and INSERT, and UPDATE only the descriptive
columns and the withdrawal/superseded columns; the file columns are fixed
by grant and by a trigger.

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = (
    "authorization",  # operational authorisation, declaration, permit, exemption
    "operator_registration",
    "certificate",  # remote pilot competence, pesticide user certificate
    "insurance",
    "notification",  # e.g. SCIA, cross-border application
    "subsidy",
    "product_label",
    "customer_provided",
    "other",
)

EDITABLE = (
    "title",
    "kind",
    "reference",
    "issued_by",
    "valid_from",
    "valid_until",
    "notes",
    "superseded_by_id",
    "withdrawn_at",
    "withdrawn_by_user_id",
    "withdrawn_reason",
    "updated_at",
)


def upgrade() -> None:
    kind = postgresql.ENUM(*KINDS, name="document_kind", create_type=False)
    kind.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column("kind", kind, nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("reference", sa.String(120), nullable=True),
        sa.Column("issued_by", sa.String(200), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        # The file, fixed at upload.
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(64), nullable=False, index=True),
        sa.Column("storage_key", sa.String(512), nullable=False, unique=True),
        sa.Column(
            "uploaded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        # Versions: a new version names the one it supersedes.
        sa.Column(
            "supersedes_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="RESTRICT"),
            nullable=True,
            unique=True,
        ),
        sa.Column(
            "superseded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="RESTRICT"),
            nullable=True,
            unique=True,
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "withdrawn_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("withdrawn_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_reason IS NULL)", name="ck_documents_withdrawn_has_reason"
        ),
        sa.CheckConstraint(
            "valid_from IS NULL OR valid_until IS NULL OR valid_from <= valid_until",
            name="ck_documents_validity_order",
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_documents_size"),
    )
    op.execute(
        """
        CREATE FUNCTION documents_refuse_file_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.original_filename IS DISTINCT FROM OLD.original_filename
               OR NEW.mime_type IS DISTINCT FROM OLD.mime_type
               OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes
               OR NEW.sha256_checksum IS DISTINCT FROM OLD.sha256_checksum
               OR NEW.storage_key IS DISTINCT FROM OLD.storage_key
               OR NEW.uploaded_by_user_id IS DISTINCT FROM OLD.uploaded_by_user_id
               OR NEW.supersedes_id IS DISTINCT FROM OLD.supersedes_id
               OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
               OR NEW.customer_id IS DISTINCT FROM OLD.customer_id
               OR NEW.job_id IS DISTINCT FROM OLD.job_id
               OR (OLD.withdrawn_at IS NOT NULL AND NEW.withdrawn_at IS DISTINCT FROM OLD.withdrawn_at)
               OR (OLD.superseded_by_id IS NOT NULL
                   AND NEW.superseded_by_id IS DISTINCT FROM OLD.superseded_by_id)
            THEN
                RAISE EXCEPTION 'document % keeps its file and place; upload a new version', OLD.id
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER documents_refuse_file_change BEFORE UPDATE ON documents "
        "FOR EACH ROW EXECUTE FUNCTION documents_refuse_file_change()"
    )
    apply_standard_tenant_rls("documents")
    op.execute(f"GRANT SELECT, INSERT ON documents TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE ({', '.join(EDITABLE)}) ON documents TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("documents")
    op.execute("DROP FUNCTION IF EXISTS documents_refuse_file_change()")
    op.execute("DROP TYPE IF EXISTS document_kind")
