from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CustomerLogin(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)


class OwnerLogin(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class CustomerRegister(CustomerLogin):
    mobile_number: str = Field(min_length=1, max_length=32)
    address: str = Field(min_length=1, max_length=512)


class CustomerUpdate(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    mobile_number: str = Field(min_length=1, max_length=32)
    address: str = Field(min_length=1, max_length=512)


class CustomerOut(BaseModel):
    customer_id: str
    name: str
    mobile_number: str | None = None
    address: str | None = None


class OrderItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    price: float = Field(ge=0)
    qty: int = Field(ge=1, le=100)


class CustomerOrderCreate(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    customer_name: str = Field(min_length=1, max_length=128)
    order_type: Literal["delivery", "takeaway", "dining"]
    items: list[OrderItemIn] = Field(default_factory=list, max_length=100)
    subtotal: float = Field(ge=0)
    fee: float = Field(default=0, ge=0)
    total: float = Field(ge=0)
    details: dict[str, Any] = Field(default_factory=dict)
    eta: str = Field(max_length=64)
    payment: str = Field(max_length=64)


class CustomerOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: str
    customer_id: str
    order_type: str
    status: str
    items: list[dict[str, Any]]
    subtotal: float
    fee: float
    total: float
    details: dict[str, Any]
    eta: str
    payment: str
    created_at: datetime
