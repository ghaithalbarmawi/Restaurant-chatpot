"""Add customer profiles and order history."""

import sqlalchemy as sa

from alembic import op

revision = "20261214_customer_orders"
down_revision = "6464a5afd107"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("customer_id"),
    )
    op.create_table(
        "customer_orders",
        sa.Column("order_id", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("order_type", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("subtotal", sa.Numeric(10, 2), nullable=False),
        sa.Column("fee", sa.Numeric(10, 2), nullable=False),
        sa.Column("total", sa.Numeric(10, 2), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("eta", sa.String(length=64), nullable=False),
        sa.Column("payment", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.customer_id"]),
        sa.PrimaryKeyConstraint("order_id"),
    )
    op.create_index(
        "ix_customer_orders_customer_id",
        "customer_orders",
        ["customer_id"],
        unique=False,
    )
    op.create_index(
        "ix_customer_orders_order_type",
        "customer_orders",
        ["order_type"],
        unique=False,
    )
    op.create_index(
        "ix_customer_orders_created_at",
        "customer_orders",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_customer_orders_created_at", table_name="customer_orders")
    op.drop_index("ix_customer_orders_order_type", table_name="customer_orders")
    op.drop_index("ix_customer_orders_customer_id", table_name="customer_orders")
    op.drop_table("customer_orders")
    op.drop_table("customers")
