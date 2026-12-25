from __future__ import annotations

from datetime import UTC, datetime
from hmac import compare_digest
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import SessionDep
from app.config import get_settings
from app.models.customer import Customer, CustomerOrder
from app.schemas.customer import (
    CustomerLogin,
    CustomerOrderCreate,
    CustomerOrderOut,
    CustomerOut,
    OwnerLogin,
    CustomerRegister,
    CustomerUpdate,
)

router = APIRouter(tags=["customers"])
owner_basic = HTTPBasic(auto_error=False)


def require_customer_owner(
    credentials: HTTPBasicCredentials | None = Depends(owner_basic),
) -> None:
    expected_password = get_settings().owner_password
    if not expected_password:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner password is not configured.",
        )
    if (
        credentials
        and credentials.username == "owner"
        and compare_digest(credentials.password, expected_password)
    ):
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid owner credentials.",
        headers={"WWW-Authenticate": "Basic"},
    )


async def _get_customer(session: SessionDep, customer_id: str, name: str) -> Customer:
    customer = await session.get(Customer, customer_id)
    if customer is None or customer.name.casefold() != name.strip().casefold():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Customer ID or name does not match.",
        )
    return customer


@router.post("/customers/login", response_model=CustomerLogin)
async def login_customer(
    payload: CustomerLogin, session: SessionDep
) -> CustomerLogin:
    customer_id = payload.customer_id.strip()
    name = payload.name.strip()
    if not customer_id or not name:
        raise HTTPException(status_code=422, detail="ID and name are required.")

    customer = await session.get(Customer, customer_id)
    if customer is None or customer.name.casefold() != name.casefold():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Customer ID or name does not match.",
        )
    return CustomerLogin(
        customer_id=customer.customer_id,
        name=customer.name,
    )


@router.post("/customers/owner/login")
async def login_owner(payload: OwnerLogin) -> dict[str, bool]:
    expected_password = get_settings().owner_password
    if not expected_password:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner password is not configured.",
        )
    if not compare_digest(payload.password, expected_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect owner password.",
        )
    return {"authenticated": True}


async def _create_customer(
    payload: CustomerRegister, session: SessionDep
) -> CustomerOut:
    customer_id = payload.customer_id.strip()
    name = payload.name.strip()
    mobile_number = payload.mobile_number.strip()
    address = payload.address.strip()
    if not customer_id or not name or not mobile_number or not address:
        raise HTTPException(
            status_code=422,
            detail="ID, name, mobile number, and address are required.",
        )

    result = await session.execute(
        pg_insert(Customer)
        .values(
            customer_id=customer_id,
            name=name,
            mobile_number=mobile_number,
            address=address,
            created_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=["customer_id"])
    )
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That customer ID is already registered. Please sign in.",
        )
    await session.commit()
    return CustomerOut(
        customer_id=customer_id,
        name=name,
        mobile_number=mobile_number,
        address=address,
    )


@router.post(
    "/customers/register",
    response_model=CustomerOut,
    status_code=status.HTTP_201_CREATED,
)
async def register_customer(
    payload: CustomerRegister, session: SessionDep
) -> CustomerOut:
    return await _create_customer(payload, session)


@router.get(
    "/customers",
    response_model=list[CustomerOut],
    dependencies=[Depends(require_customer_owner)],
)
async def list_customers(session: SessionDep) -> list[CustomerOut]:
    result = await session.execute(
        select(Customer).order_by(Customer.name, Customer.customer_id)
    )
    return [
        CustomerOut(
            customer_id=customer.customer_id,
            name=customer.name,
            mobile_number=customer.mobile_number,
            address=customer.address,
        )
        for customer in result.scalars().all()
    ]


@router.get(
    "/customers/orders",
    response_model=list[CustomerOrderOut],
    dependencies=[Depends(require_customer_owner)],
)
async def list_all_customer_orders(session: SessionDep) -> list[CustomerOrder]:
    result = await session.execute(
        select(CustomerOrder).order_by(CustomerOrder.created_at.desc())
    )
    return list(result.scalars().all())


@router.post(
    "/customers",
    response_model=CustomerOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_customer_owner)],
)
async def owner_create_customer(
    payload: CustomerRegister, session: SessionDep
) -> CustomerOut:
    return await _create_customer(payload, session)


@router.put(
    "/customers/{customer_id}",
    response_model=CustomerOut,
    dependencies=[Depends(require_customer_owner)],
)
async def update_customer(
    customer_id: str,
    payload: CustomerUpdate,
    session: SessionDep,
) -> CustomerOut:
    customer = await session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    updated_id = payload.customer_id.strip()
    updated_name = payload.name.strip()
    mobile_number = payload.mobile_number.strip()
    address = payload.address.strip()
    if not updated_id or not updated_name or not mobile_number or not address:
        raise HTTPException(
            status_code=422,
            detail="Customer ID, name, mobile number, and address are required.",
        )

    if updated_id != customer_id:
        if await session.get(Customer, updated_id) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That customer ID is already in use.",
            )
        updated_customer = Customer(
            customer_id=updated_id,
            name=updated_name,
            mobile_number=mobile_number,
            address=address,
            created_at=customer.created_at,
        )
        session.add(updated_customer)
        await session.flush()
        await session.execute(
            update(CustomerOrder)
            .where(CustomerOrder.customer_id == customer_id)
            .values(customer_id=updated_id)
        )
        await session.delete(customer)
        customer = updated_customer
    else:
        customer.name = updated_name
        customer.mobile_number = mobile_number
        customer.address = address
    await session.commit()
    await session.refresh(customer)
    return CustomerOut(
        customer_id=customer.customer_id,
        name=customer.name,
        mobile_number=customer.mobile_number,
        address=customer.address,
    )


@router.delete(
    "/customers/{customer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_customer_owner)],
)
async def delete_customer(
    customer_id: str,
    session: SessionDep,
) -> Response:
    customer = await session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    await session.execute(
        delete(CustomerOrder).where(CustomerOrder.customer_id == customer_id)
    )
    await session.delete(customer)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/customers/{customer_id}/orders", response_model=list[CustomerOrderOut]
)
async def list_customer_orders(
    customer_id: str,
    session: SessionDep,
    name: str = Query(..., min_length=1, max_length=128),
) -> list[CustomerOrder]:
    await _get_customer(session, customer_id, name)
    result = await session.execute(
        select(CustomerOrder)
        .where(CustomerOrder.customer_id == customer_id)
        .order_by(CustomerOrder.created_at.desc())
    )
    return list(result.scalars().all())


@router.post(
    "/orders",
    response_model=CustomerOrderOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_customer_order(
    payload: CustomerOrderCreate, session: SessionDep
) -> CustomerOrder:
    customer = await _get_customer(
        session, payload.customer_id.strip(), payload.customer_name
    )
    prefix = {"delivery": "UT", "takeaway": "TKW", "dining": "TBL"}[
        payload.order_type
    ]
    order = CustomerOrder(
        order_id=f"{prefix}-{uuid4().hex[:10].upper()}",
        customer_id=customer.customer_id,
        order_type=payload.order_type,
        items=[item.model_dump() for item in payload.items],
        subtotal=payload.subtotal,
        fee=payload.fee,
        total=payload.total,
        details=payload.details,
        eta=payload.eta,
        payment=payload.payment,
    )
    session.add(order)
    await session.commit()
    await session.refresh(order)
    return order
