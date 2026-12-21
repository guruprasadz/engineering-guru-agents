"""Persist policy decisions and human approval requests."""

from alembic import op
import sqlalchemy as sa

revision = "0003_policy_approvals"
down_revision = "0002_workflow_journal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "policy_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("capability", sa.String(80), nullable=False),
        sa.Column("resource", sa.String(2048), nullable=False),
        sa.Column("requested_by", sa.String(120), nullable=False),
        sa.Column("request_reason", sa.String(2000), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decision_reason", sa.String(2000), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("task_id", "idempotency_key", name="uq_policy_approval_idempotency"),
    )
    op.create_index("ix_policy_approvals_task_status", "policy_approvals", ["task_id", "status"])
    op.create_table(
        "policy_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("capability", sa.String(80), nullable=False),
        sa.Column("resource", sa.String(2048), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("allowed", sa.Boolean(), nullable=False),
        sa.Column("effect", sa.String(24), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.Column("policy_version", sa.String(80), nullable=False),
        sa.Column("approval_id", sa.String(36), sa.ForeignKey("policy_approvals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_policy_decisions_task_created", "policy_decisions", ["task_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_policy_decisions_task_created", table_name="policy_decisions")
    op.drop_table("policy_decisions")
    op.drop_index("ix_policy_approvals_task_status", table_name="policy_approvals")
    op.drop_table("policy_approvals")
