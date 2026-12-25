"""Add customer contact details."""

import sqlalchemy as sa

from alembic import op

revision = "20261215_customer_contact"
down_revision = "20261214_customer_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "customers",
        sa.Column("mobile_number", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "customers",
        sa.Column("address", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("customers", "address")
    op.drop_column("customers", "mobile_number")
