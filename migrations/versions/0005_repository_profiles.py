"""Persist immutable repository profile snapshots by project and commit."""

from alembic import op
import sqlalchemy as sa

revision = "0005_repository_profiles"
down_revision = "0004_task_leases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repository_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("commit_sha", sa.String(length=40), nullable=False),
        sa.Column("profile_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "commit_sha", name="uq_repository_profile_commit"),
    )
    op.create_index("ix_repository_profiles_project_id", "repository_profiles", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_repository_profiles_project_id", table_name="repository_profiles")
    op.drop_table("repository_profiles")
