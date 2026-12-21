"""Add append-only workflow journal events and task event sequencing."""

from alembic import op
import sqlalchemy as sa

revision = "0002_workflow_journal"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column("event_sequence", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "workflow_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("from_state", sa.String(length=24), nullable=True),
        sa.Column("to_state", sa.String(length=24), nullable=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=True),
        sa.Column("correlation_id", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "sequence", name="uq_workflow_event_task_sequence"),
        sa.UniqueConstraint("task_id", "idempotency_key", name="uq_workflow_event_idempotency"),
    )
    op.create_index("ix_workflow_events_task_id", "workflow_events", ["task_id"])
    op.create_index(
        "ix_workflow_events_task_type",
        "workflow_events",
        ["task_id", "event_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_events_task_type", table_name="workflow_events")
    op.drop_index("ix_workflow_events_task_id", table_name="workflow_events")
    op.drop_table("workflow_events")
    op.drop_column("tasks", "event_sequence")
