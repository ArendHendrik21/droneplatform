"""observation photos: images attached to an observation, kept unchanged

docs/BACKLOG.md "Observation photos"; docs/adr/0016-observation-photos.md.

One row per photo. The file is stored once, unchanged (SECURITY.md §13),
with its SHA-256, size, sniffed type, original name, uploader and time.
From the image's own EXIF data the time it was taken and its GPS position
are read when present, and the distance from that position to the
observation's spot is stored as a check - not as a correction of the spot.
Nothing is deleted: a photo is withdrawn with a reason, once.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "observation_photos",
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
            "observation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("observations.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False, unique=True),
        sa.Column("width_px", sa.Integer(), nullable=True),
        sa.Column("height_px", sa.Integer(), nullable=True),
        # From the image's EXIF data; NULL when the image does not carry it.
        sa.Column("taken_at", sa.DateTime(timezone=False), nullable=True),  # EXIF time has no zone
        sa.Column("exif_latitude", sa.Float(), nullable=True),
        sa.Column("exif_longitude", sa.Float(), nullable=True),
        sa.Column("distance_to_observation_m", sa.Float(), nullable=True),
        sa.Column("caption", sa.String(300), nullable=True),
        sa.Column(
            "uploaded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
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
            "(withdrawn_at IS NULL) = (withdrawn_reason IS NULL)",
            name="ck_observation_photos_withdrawn_reason",
        ),
        sa.CheckConstraint(
            "(exif_latitude IS NULL) = (exif_longitude IS NULL)", name="ck_observation_photos_exif_pair"
        ),
    )
    op.execute(
        """
        CREATE FUNCTION observation_photos_refuse_rewrite() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.withdrawn_at IS NOT NULL THEN
                RAISE EXCEPTION 'photo % was already withdrawn', OLD.id
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER observation_photos_refuse_rewrite BEFORE UPDATE ON observation_photos "
        "FOR EACH ROW EXECUTE FUNCTION observation_photos_refuse_rewrite()"
    )
    apply_standard_tenant_rls("observation_photos")
    op.execute(f"GRANT SELECT, INSERT ON observation_photos TO {APP_ROLE}")
    op.execute(
        f"GRANT UPDATE (caption, withdrawn_at, withdrawn_by_user_id, withdrawn_reason, updated_at) "
        f"ON observation_photos TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.drop_table("observation_photos")
    op.execute("DROP FUNCTION IF EXISTS observation_photos_refuse_rewrite()")
