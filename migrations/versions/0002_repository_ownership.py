"""Add nullable repository ownership for API authorization.

Revision ID: 0002_repository_ownership
Revises: 0001_repository_revision
Create Date: 2026-12-10
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_repository_ownership"
down_revision = "0001_repository_revision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "repositories",
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index("ix_repositories_owner_id", "repositories", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_repositories_owner_id", table_name="repositories")
    op.drop_column("repositories", "owner_id")
