import pytest

from app.config import get_settings
from app.services.assistant_service import generate_llm_reply
from app.services.guardrails import SCOPE_REFUSAL


@pytest.fixture
def concierge_flag(monkeypatch):
    monkeypatch.delenv("CONCIERGE_FLOWS_ENABLED", raising=False)
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("CONCIERGE_FLOWS_ENABLED", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_flag_off_keeps_existing_behavior(client, monkeypatch, concierge_flag):
    async def fake_reply(messages):
        del messages
        return {"reply": "Provider reply", "model": "test-model"}

    monkeypatch.setattr(
        "app.services.assistant_service.generate_llm_reply",
        fake_reply,
    )
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "What dishes do you have vegetarian?"},
    )
    assert response.status_code == 200
    assert response.json()["model"] != "flow-guard"


@pytest.mark.asyncio
async def test_delivery_flow_guard(client, monkeypatch, concierge_flag):
    monkeypatch.setenv("CONCIERGE_FLOWS_ENABLED", "true")
    get_settings.cache_clear()

    async def fake_reply(messages):
        return {"reply": "unexpected", "model": "provider"}

    monkeypatch.setattr("app.services.assistant_service.generate_llm_reply", fake_reply)
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "I want delivery"},
    )
    assert response.status_code == 200
    assert response.json()["model"] == "flow-guard"
    assert "branch" in response.json()["reply"].casefold()


@pytest.mark.asyncio
async def test_off_topic_with_flow_on(client, monkeypatch, concierge_flag):
    monkeypatch.setenv("CONCIERGE_FLOWS_ENABLED", "true")
    get_settings.cache_clear()
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "Who is the CEO of Meta?"},
    )
    assert response.status_code == 200
    assert response.json()["model"] == "scope-guard"
    assert response.json()["reply"] == SCOPE_REFUSAL


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("How does delivery work?", "delivery address"),
        ("Sorry, I don't have delivery-fee information.", "delivery fee"),
        ("How does takeaway work?", "pickup time"),
        ("Can I check table availability?", "live table availability"),
    ],
)
async def test_channel_information_is_specific(
    client,
    monkeypatch,
    concierge_flag,
    message,
    expected,
):
    monkeypatch.setenv("CONCIERGE_FLOWS_ENABLED", "true")
    get_settings.cache_clear()

    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": message},
    )
    assert response.status_code == 200
    assert response.json()["model"] == "flow-guard"
    assert expected in response.json()["reply"].casefold()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "I'd like to pick up",
        "I want take-away",
        "I want to book a table",
        "I'd like to make a reservation",
    ],
)
async def test_alternate_channel_triggers_start_the_flow(
    client,
    monkeypatch,
    concierge_flag,
    message,
):
    monkeypatch.setenv("CONCIERGE_FLOWS_ENABLED", "true")
    get_settings.cache_clear()
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": message},
    )
    assert response.status_code == 200
    assert response.json()["model"] == "flow-guard"
    assert "branch" in response.json()["reply"].casefold()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("history", "message", "expected_prompt"),
    [
        (
            [
                {"role": "user", "content": "I want takeaway"},
                {
                    "role": "assistant",
                    "content": "Which branch would you like to use?",
                },
                {"role": "user", "content": "UTG-KHI-001"},
                {
                    "role": "assistant",
                    "content": "Which menu item would you like?",
                },
                {"role": "user", "content": "Chicken Biryani"},
                {
                    "role": "assistant",
                    "content": "How many would you like?",
                },
            ],
            "2",
            "pickup time",
        ),
        (
            [
                {"role": "user", "content": "I want to book a table"},
                {
                    "role": "assistant",
                    "content": "Which branch would you like to use?",
                },
                {"role": "user", "content": "UTG-KHI-001"},
                {
                    "role": "assistant",
                    "content": "How many people are in your party?",
                },
            ],
            "4 people",
            "date",
        ),
    ],
)
async def test_flow_history_keeps_branch_and_channel_state(
    client,
    monkeypatch,
    concierge_flag,
    history,
    message,
    expected_prompt,
):
    monkeypatch.setenv("CONCIERGE_FLOWS_ENABLED", "true")
    get_settings.cache_clear()
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": message, "history": history},
    )
    assert response.status_code == 200
    assert response.json()["model"] == "flow-guard"
    assert expected_prompt in response.json()["reply"].casefold()
    assert "which branch" not in response.json()["reply"].casefold()
