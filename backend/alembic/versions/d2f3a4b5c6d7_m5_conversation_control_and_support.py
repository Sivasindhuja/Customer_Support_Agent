"""m5 conversation control and support

Revision ID: d2f3a4b5c6d7
Revises: c1a4e8f9d2b0
Create Date: 2026-12-18

Add conversation control-state fields for human takeover and support dashboard flows.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d2f3a4b5c6d7"
down_revision: Union[str, None] = "c1a4e8f9d2b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("conversations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("control_mode", sa.String(length=32), nullable=False, server_default="ai"))
        batch_op.add_column(sa.Column("assigned_agent_id", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("human_control_updated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(batch_op.f("ix_conversations_control_mode"), ["control_mode"], unique=False)
        batch_op.create_index(batch_op.f("ix_conversations_assigned_agent_id"), ["assigned_agent_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_conversations_assigned_agent_id_users",
            "users",
            ["assigned_agent_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("support_tickets", schema=None) as batch_op:
        batch_op.add_column(sa.Column("priority", sa.String(length=16), nullable=False, server_default="normal"))
        batch_op.add_column(sa.Column("resolution_note", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("support_tickets", schema=None) as batch_op:
        batch_op.drop_column("resolution_note")
        batch_op.drop_column("priority")

    with op.batch_alter_table("conversations", schema=None) as batch_op:
        batch_op.drop_constraint("fk_conversations_assigned_agent_id_users", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_conversations_assigned_agent_id"))
        batch_op.drop_index(batch_op.f("ix_conversations_control_mode"))
        batch_op.drop_column("human_control_updated_at")
        batch_op.drop_column("escalated_at")
        batch_op.drop_column("assigned_agent_id")
        batch_op.drop_column("control_mode")
