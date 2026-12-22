"""m5_a1_memory_foundations

Revision ID: c1a4e8f9d2b0
Revises: bcc5b3de57a6
Create Date: 2026-11-15

Evolve placeholder customer_memory into typed customer_memory_records (M5-A1 foundations).
Data-preserving upgrade for legacy placeholder rows; downgrade preserves recoverable legacy
records and fails explicitly if incompatible non-legacy records exist.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c1a4e8f9d2b0"
down_revision: Union[str, None] = "bcc5b3de57a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_SOURCE_TYPE = "legacy_customer_memory"


# (JSON handling performed in Python within migration for deterministic, bind-safe preservation.)


def upgrade() -> None:
    op.create_table(
        "customer_memory_records",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("memory_type", sa.String(length=32), nullable=False),
        sa.Column("memory_key", sa.String(length=128), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("importance", sa.Integer(), nullable=True),
        sa.Column("source_type", sa.String(length=64), nullable=True),
        sa.Column("source_id", sa.String(length=64), nullable=True),
        sa.Column("source_ref_json", sa.Text(), nullable=True),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("ticket_id", sa.String(length=32), nullable=True),
        sa.Column("escalation_id", sa.String(length=32), nullable=True),
        sa.Column("tool_execution_id", sa.String(length=32), nullable=True),
        sa.Column("actor_type", sa.String(length=32), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["escalation_id"], ["escalations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["ticket_id"], ["support_tickets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tool_execution_id"], ["tool_executions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("customer_memory_records", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_customer_memory_records_customer_id"), ["customer_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_memory_type"), ["memory_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_memory_key"), ["memory_key"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_source_type"), ["source_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_source_id"), ["source_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_conversation_id"), ["conversation_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_ticket_id"), ["ticket_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_escalation_id"), ["escalation_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_tool_execution_id"), ["tool_execution_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_expires_at"), ["expires_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_customer_memory_records_updated_at"), ["updated_at"], unique=False)
        batch_op.create_index("ix_cmr_customer_type_status", ["customer_id", "memory_type", "status"], unique=False)
        batch_op.create_index("ix_cmr_customer_updated", ["customer_id", "updated_at"], unique=False)
        batch_op.create_index("ix_cmr_customer_expires", ["customer_id", "expires_at"], unique=False)

    bind = op.get_bind()
    insp = sa.inspect(bind)

    # Preserve legacy placeholder records before dropping old table (safe if absent/empty).
    if "customer_memory" in insp.get_table_names():
        legacy_rows = bind.execute(
            sa.text(
                "SELECT id, customer_id, memory_key, memory_value, source, created_at, updated_at "
                "FROM customer_memory ORDER BY id"
            )
        ).mappings().all()
        old_count = len(legacy_rows)
        if old_count > 0:
            import json

            insert_stmt = sa.text(
                "INSERT INTO customer_memory_records ("
                "id, customer_id, memory_type, memory_key, content, status, "
                "confidence, importance, source_type, source_id, source_ref_json, "
                "conversation_id, ticket_id, escalation_id, tool_execution_id, "
                "actor_type, expires_at, deleted_at, metadata_json, created_at, updated_at"
                ") VALUES ("
                ":id, :customer_id, :memory_type, :memory_key, :content, :status, "
                ":confidence, :importance, :source_type, :source_id, :source_ref_json, "
                ":conversation_id, :ticket_id, :escalation_id, :tool_execution_id, "
                ":actor_type, :expires_at, :deleted_at, :metadata_json, :created_at, :updated_at"
                ")"
            )
            copied = 0
            for row in legacy_rows:
                bind.execute(
                    insert_stmt,
                    {
                        "id": row["id"],
                        "customer_id": row["customer_id"],
                        "memory_type": "semantic",  # legacy classification only
                        "memory_key": row["memory_key"],
                        "content": row["memory_value"],
                        "status": "inactive",  # not auto-retrieved as trusted active memory
                        "confidence": None,
                        "importance": None,
                        "source_type": LEGACY_SOURCE_TYPE,
                        "source_id": None,
                        "source_ref_json": json.dumps(
                            {"legacy_table": "customer_memory", "legacy_source": row["source"]},
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        "conversation_id": None,
                        "ticket_id": None,
                        "escalation_id": None,
                        "tool_execution_id": None,
                        "actor_type": None,
                        "expires_at": None,
                        "deleted_at": None,
                        "metadata_json": json.dumps(
                            {"legacy_classification": "semantic"},
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                    },
                )
                copied += 1
            new_legacy_count = bind.execute(
                sa.text("SELECT COUNT(*) FROM customer_memory_records WHERE source_type = :st"),
                {"st": LEGACY_SOURCE_TYPE},
            ).scalar() or 0
            if copied != old_count:
                raise RuntimeError(
                    f"M5-A1 migration data preservation failed: expected to copy {old_count} legacy customer_memory rows, copied {copied}."
                )
            if new_legacy_count != old_count:
                raise RuntimeError(
                    f"M5-A1 migration data preservation failed: expected {old_count} preserved legacy records, found {new_legacy_count}."
                )

        # Drop old table/indexes/constraints after successful preservation (or if empty).
        existing_indexes = {ix["name"] for ix in insp.get_indexes("customer_memory")}
        existing_uqs = {uq["name"] for uq in insp.get_unique_constraints("customer_memory")}
        with op.batch_alter_table("customer_memory", schema=None) as batch_op:
            idx_name = "ix_customer_memory_customer_id"
            if idx_name in existing_indexes:
                batch_op.drop_index(idx_name)
            uq_name = "uq_customer_memory_key"
            if uq_name in existing_uqs:
                batch_op.drop_constraint(uq_name, type_="unique")
        op.drop_table("customer_memory")


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # If non-legacy memory records exist, safe downgrade is impossible without data loss.
    if "customer_memory_records" in insp.get_table_names():
        non_legacy_count = bind.execute(
            sa.text("SELECT COUNT(*) FROM customer_memory_records WHERE source_type IS DISTINCT FROM :st"),
            {"st": LEGACY_SOURCE_TYPE},
        ).scalar() if bind.dialect.name != "sqlite" else bind.execute(
            sa.text("SELECT COUNT(*) FROM customer_memory_records WHERE source_type != :st OR source_type IS NULL"),
            {"st": LEGACY_SOURCE_TYPE},
        ).scalar()
        non_legacy_count = non_legacy_count or 0
        if non_legacy_count > 0:
            raise RuntimeError(
                "Downgrade blocked: customer_memory_records contains non-legacy records that cannot be represented by "
                "the old customer_memory schema. Refusing to silently discard data. Manually migrate/archive incompatible "
                f"records before downgrading (found {non_legacy_count} non-legacy record(s))."
            )

    # Restore placeholder table, then restore recoverable legacy records (if any), then drop new table.
    op.create_table(
        "customer_memory",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("memory_key", sa.String(length=128), nullable=False),
        sa.Column("memory_value", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("customer_id", "memory_key", name="uq_customer_memory_key"),
    )
    with op.batch_alter_table("customer_memory", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_customer_memory_customer_id"), ["customer_id"], unique=False)

    insp = sa.inspect(bind)
    if "customer_memory_records" in insp.get_table_names():
        legacy_rows = bind.execute(
            sa.text(
                "SELECT id, customer_id, memory_key, content, source_ref_json, created_at, updated_at "
                "FROM customer_memory_records WHERE source_type = :st ORDER BY id"
            ),
            {"st": LEGACY_SOURCE_TYPE},
        ).mappings().all()
        legacy_count = len(legacy_rows)
        if legacy_count > 0:
            import json

            def _extract_legacy_source(source_ref_json):
                if source_ref_json is None:
                    return None
                try:
                    obj = json.loads(source_ref_json)
                except Exception as e:
                    raise RuntimeError(
                        f"Downgrade legacy restoration failed: cannot parse source_ref_json for legacy record: {e}"
                    ) from e
                if not isinstance(obj, dict) or obj.get("legacy_table") != "customer_memory":
                    raise RuntimeError(
                        "Downgrade legacy restoration failed: legacy provenance metadata is missing or malformed."
                    )
                if "legacy_source" not in obj:
                    raise RuntimeError(
                        "Downgrade legacy restoration failed: legacy_source is missing from provenance metadata."
                    )
                return obj.get("legacy_source")

            insert_stmt = sa.text(
                "INSERT INTO customer_memory (id, customer_id, memory_key, memory_value, source, created_at, updated_at) "
                "VALUES (:id, :customer_id, :memory_key, :memory_value, :source, :created_at, :updated_at)"
            )
            restored = 0
            for row in legacy_rows:
                bind.execute(
                    insert_stmt,
                    {
                        "id": row["id"],
                        "customer_id": row["customer_id"],
                        "memory_key": row["memory_key"],
                        "memory_value": row["content"],
                        "source": _extract_legacy_source(row["source_ref_json"]),
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                    },
                )
                restored += 1
            restored_count = bind.execute(sa.text("SELECT COUNT(*) FROM customer_memory")).scalar() or 0
            if restored != legacy_count:
                raise RuntimeError(
                    f"Downgrade legacy restoration failed: expected to restore {legacy_count} legacy records, restored {restored}."
                )
            if restored_count != legacy_count:
                raise RuntimeError(
                    f"Downgrade legacy restoration failed: expected {legacy_count} restored legacy records, found {restored_count}."
                )

        existing_indexes = {ix["name"] for ix in insp.get_indexes("customer_memory_records")}
        drop_names = [
            "ix_cmr_customer_expires",
            "ix_cmr_customer_updated",
            "ix_cmr_customer_type_status",
            "ix_customer_memory_records_updated_at",
            "ix_customer_memory_records_expires_at",
            "ix_customer_memory_records_tool_execution_id",
            "ix_customer_memory_records_escalation_id",
            "ix_customer_memory_records_ticket_id",
            "ix_customer_memory_records_conversation_id",
            "ix_customer_memory_records_source_id",
            "ix_customer_memory_records_source_type",
            "ix_customer_memory_records_status",
            "ix_customer_memory_records_memory_key",
            "ix_customer_memory_records_memory_type",
            "ix_customer_memory_records_customer_id",
        ]
        with op.batch_alter_table("customer_memory_records", schema=None) as batch_op:
            for name in drop_names:
                if name in existing_indexes:
                    batch_op.drop_index(name)
        op.drop_table("customer_memory_records")
