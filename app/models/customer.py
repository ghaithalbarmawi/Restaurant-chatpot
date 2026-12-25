from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Numeric
from sqlmodel import Field, SQLModel


class Customer(SQLModel, table=True):
    __tablename__ = "customers"

    customer_id: str = Field(primary_key=True, max_length=64)
    name: str = Field(max_length=128)
    mobile_number: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=512)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True),
    )


class CustomerOrder(SQLModel, table=True):
    __tablename__ = "customer_orders"

    order_id: str = Field(primary_key=True, max_length=32)
    customer_id: str = Field(
        foreign_key="customers.customer_id", max_length=64, index=True
    )
    order_type: str = Field(max_length=16, index=True)
    status: str = Field(default="Confirmed", max_length=32)
    items: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    subtotal: float = Field(default=0, sa_type=Numeric(10, 2))
    fee: float = Field(default=0, sa_type=Numeric(10, 2))
    total: float = Field(default=0, sa_type=Numeric(10, 2))
    details: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    eta: str = Field(max_length=64)
    payment: str = Field(max_length=64)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True),
        index=True,
    )
