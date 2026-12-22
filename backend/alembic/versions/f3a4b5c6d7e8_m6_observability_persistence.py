"""m6 observability persistence

Revision ID: f3a4b5c6d7e8
Revises: d2f3a4b5c6d7
Create Date: 2026-12-22

Persist observability traces and counters so metrics/traces survive restarts.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, None] = "d2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "observability_trace_events",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_observability_trace_events_event_type"), "observability_trace_events", ["event_type"], unique=False)
    op.create_index(op.f("ix_observability_trace_events_request_id"), "observability_trace_events", ["request_id"], unique=False)
    op.create_index(op.f("ix_observability_trace_events_conversation_id"), "observability_trace_events", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_observability_trace_events_created_at"), "observability_trace_events", ["created_at"], unique=False)

    op.create_table(
        "observability_counters",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    op.drop_table("observability_counters")
    op.drop_index(op.f("ix_observability_trace_events_created_at"), table_name="observability_trace_events")
    op.drop_index(op.f("ix_observability_trace_events_conversation_id"), table_name="observability_trace_events")
    op.drop_index(op.f("ix_observability_trace_events_request_id"), table_name="observability_trace_events")
    op.drop_index(op.f("ix_observability_trace_events_event_type"), table_name="observability_trace_events")
    op.drop_table("observability_trace_events")
