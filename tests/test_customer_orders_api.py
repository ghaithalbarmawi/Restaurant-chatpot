from __future__ import annotations

import asyncio
import base64
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.api.routes import customers as customer_routes


@pytest.fixture
def owner_auth(monkeypatch, settings):
    password = "owner-test-password"
    configured = settings.model_copy(update={"owner_password": password})
    monkeypatch.setattr(customer_routes, "get_settings", lambda: configured)
    encoded = base64.b64encode(f"owner:{password}".encode()).decode()
    return {
        "password": password,
        "headers": {"Authorization": f"Basic {encoded}"},
    }


async def test_owner_password_login(client, owner_auth):
    wrong = await client.post(
        "/api/v1/customers/owner/login",
        json={"password": "wrong-password"},
    )
    assert wrong.status_code == 401

    accepted = await client.post(
        "/api/v1/customers/owner/login",
        json={"password": owner_auth["password"]},
    )
    assert accepted.status_code == 200
    assert accepted.json() == {"authenticated": True}


async def test_owner_access_fails_closed_without_configured_password(
    client, monkeypatch, settings
):
    unconfigured = settings.model_copy(update={"owner_password": ""})
    monkeypatch.setattr(customer_routes, "get_settings", lambda: unconfigured)

    login = await client.post(
        "/api/v1/customers/owner/login",
        json={"password": "any-password"},
    )
    customers = await client.get("/api/v1/customers")
    assert login.status_code == 503
    assert customers.status_code == 503


async def test_owner_customer_management_requires_password(client, owner_auth):
    profile = {
        "customer_id": "owner-test-customer",
        "name": "Owner Test",
        "mobile_number": "03001234567",
        "address": "Owner Test Road",
    }
    update = {**profile, "customer_id": "owner-test-updated"}
    requests = [
        client.get("/api/v1/customers"),
        client.post("/api/v1/customers", json=profile),
        client.put("/api/v1/customers/owner-test-customer", json=update),
        client.delete("/api/v1/customers/owner-test-customer"),
    ]
    responses = await asyncio.gather(*requests)
    assert all(response.status_code == 401 for response in responses)


async def test_customer_and_owner_customer_management(client, db_session, owner_auth):
    customer_id = f"test-{uuid4().hex}"
    updated_customer_id = f"updated-{uuid4().hex}"
    owner_created_id = f"owner-{uuid4().hex}"
    name = "Test Customer"
    mobile_number = "03001234567"
    address = "12 Test Street, Karachi"
    try:
        login = await client.post(
            "/api/v1/customers/register",
            json={
                "customer_id": customer_id,
                "name": name,
                "mobile_number": mobile_number,
                "address": address,
            },
        )
        assert login.status_code == 201
        assert login.json() == {
            "customer_id": customer_id,
            "name": name,
            "mobile_number": mobile_number,
            "address": address,
        }

        signed_in = await client.post(
            "/api/v1/customers/login",
            json={"customer_id": customer_id, "name": name},
        )
        assert signed_in.status_code == 200
        assert signed_in.json() == {"customer_id": customer_id, "name": name}

        order = await client.post(
            "/api/v1/orders",
            json={
                "customer_id": customer_id,
                "customer_name": name,
                "order_type": "takeaway",
                "items": [{"name": "Chicken Biryani", "price": 420, "qty": 2}],
                "subtotal": 840,
                "fee": 0,
                "total": 840,
                "details": {"branch": "PECHS"},
                "eta": "15-20 mins",
                "payment": "Pay at counter",
            },
        )
        assert order.status_code == 201
        saved = order.json()
        assert saved["order_type"] == "takeaway"
        assert saved["items"][0]["name"] == "Chicken Biryani"
        assert saved["created_at"]

        history = await client.get(
            f"/api/v1/customers/{customer_id}/orders",
            params={"name": name},
        )
        assert history.status_code == 200
        assert [row["order_id"] for row in history.json()] == [saved["order_id"]]

        rejected = await client.get(
            f"/api/v1/customers/{customer_id}/orders",
            params={"name": "Someone Else"},
        )
        assert rejected.status_code == 401
        assert (await client.get("/api/v1/customers/orders")).status_code == 401

        unknown = await client.post(
            "/api/v1/customers/login",
            json={"customer_id": f"missing-{customer_id}", "name": name},
        )
        assert unknown.status_code == 401

        duplicate = await client.post(
            "/api/v1/customers/register",
            json={
                "customer_id": customer_id,
                "name": name,
                "mobile_number": mobile_number,
                "address": address,
            },
        )
        assert duplicate.status_code == 409

        assert (await client.get("/api/v1/customers")).status_code == 401
        assert (
            await client.get(
                "/api/v1/customers",
                headers={"X-Admin-Token": "invalid"},
            )
        ).status_code == 401
        assert (
            await client.get(
                "/api/v1/customers",
                headers={"Authorization": "Basic d3Jvbmc6d3Jvbmc="},
            )
        ).status_code == 401
        owner_customers = await client.get(
            "/api/v1/customers",
            headers=owner_auth["headers"],
        )
        assert owner_customers.status_code == 200
        assert any(row["customer_id"] == customer_id for row in owner_customers.json())
        owner_orders = await client.get(
            "/api/v1/customers/orders",
            headers=owner_auth["headers"],
        )
        assert owner_orders.status_code == 200
        assert any(row["order_id"] == saved["order_id"] for row in owner_orders.json())

        owner_created = await client.post(
            "/api/v1/customers",
            headers=owner_auth["headers"],
            json={
                "customer_id": owner_created_id,
                "name": "Owner Added",
                "mobile_number": "03005554444",
                "address": "Owner Road, Karachi",
            },
        )
        assert owner_created.status_code == 201
        assert owner_created.json()["customer_id"] == owner_created_id

        updated_name = "Updated Customer"
        updated_mobile = "03007654321"
        updated_address = "34 Updated Road, Karachi"
        update_payload = {
            "customer_id": updated_customer_id,
            "name": updated_name,
            "mobile_number": updated_mobile,
            "address": updated_address,
        }
        updated = await client.put(
            f"/api/v1/customers/{customer_id}",
            json=update_payload,
        )
        assert updated.status_code == 401
        updated = await client.put(
            f"/api/v1/customers/{customer_id}",
            headers=owner_auth["headers"],
            json=update_payload,
        )
        assert updated.status_code == 200
        assert updated.json() == {
            "customer_id": updated_customer_id,
            "name": updated_name,
            "mobile_number": updated_mobile,
            "address": updated_address,
        }

        history_after_update = await client.get(
            f"/api/v1/customers/{updated_customer_id}/orders",
            params={"name": updated_name},
        )
        assert [row["order_id"] for row in history_after_update.json()] == [
            saved["order_id"]
        ]

        deleted = await client.delete(
            f"/api/v1/customers/{updated_customer_id}",
        )
        assert deleted.status_code == 401
        deleted = await client.delete(
            f"/api/v1/customers/{updated_customer_id}",
            headers=owner_auth["headers"],
        )
        assert deleted.status_code == 204
        assert (
            await client.get(
                f"/api/v1/customers/{updated_customer_id}/orders",
                params={"name": updated_name},
            )
        ).status_code == 401
        remaining_orders = await db_session.execute(
            text(
                "SELECT count(*) FROM customer_orders "
                "WHERE customer_id IN (:customer_id, :updated_customer_id, :owner_created_id)"
            ),
            {
                "customer_id": customer_id,
                "updated_customer_id": updated_customer_id,
                "owner_created_id": owner_created_id,
            },
        )
        assert remaining_orders.scalar_one() == 0
    finally:
        await db_session.execute(
            text(
                "DELETE FROM customer_orders "
                "WHERE customer_id IN (:customer_id, :updated_customer_id, :owner_created_id)"
            ),
            {
                "customer_id": customer_id,
                "updated_customer_id": updated_customer_id,
                "owner_created_id": owner_created_id,
            },
        )
        await db_session.execute(
            text(
                "DELETE FROM customers "
                "WHERE customer_id IN (:customer_id, :updated_customer_id, :owner_created_id)"
            ),
            {
                "customer_id": customer_id,
                "updated_customer_id": updated_customer_id,
                "owner_created_id": owner_created_id,
            },
        )
        await db_session.commit()
