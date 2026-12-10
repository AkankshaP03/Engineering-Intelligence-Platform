"""Persist extracted graph artifacts per repository revision.

Revision ID: 0003_revision_graph_indexes
Revises: 0002_repository_ownership
Create Date: 2026-12-10
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_revision_graph_indexes"
down_revision = "0002_repository_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "graph_indexes",
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=False),
        sa.Column("snapshot_sha256", sa.String(length=64), nullable=False),
        sa.Column("graph_data", sa.JSON(), nullable=False),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["repository_id", "commit_sha"],
            ["revisions.repository_id", "revisions.commit_sha"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("repository_id", "commit_sha"),
    )


def downgrade() -> None:
    op.drop_table("graph_indexes")
