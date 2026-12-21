"""Add durable worker leases and monotonic fencing tokens."""

from alembic import op
import sqlalchemy as sa

revision = "0004_task_leases"
down_revision = "0003_policy_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_leases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("owner", sa.String(length=120), nullable=False),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", name="uq_task_lease_task"),
    )
    op.create_index("ix_task_leases_expires_at", "task_leases", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_task_leases_expires_at", table_name="task_leases")
    op.drop_table("task_leases")
