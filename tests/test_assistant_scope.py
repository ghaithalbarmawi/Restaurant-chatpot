import pytest

from app.schemas.assistant import ChatTurn
from app.services.assistant_service import _is_restaurant_related
from app.services.guardrails import (
    MAX_REPLY_WORDS,
    SCOPE_REFUSAL,
    is_reply_in_scope,
    limit_reply_length,
)


@pytest.mark.parametrize(
    "message",
    [
        "Who is the CEO of Meta?",
        "Is tomorrow Friday?",
        "What is the weather tomorrow?",
    ],
)
def test_unrelated_questions_are_out_of_scope(message):
    assert not _is_restaurant_related(message, [])


@pytest.mark.parametrize(
    "message",
    [
        "What should I order for two?",
        "Is this branch open tonight?",
        "Do you have anything vegetarian?",
    ],
)
def test_restaurant_questions_are_in_scope(message):
    assert _is_restaurant_related(message, [])


def test_follow_up_needs_restaurant_context():
    history = [ChatTurn(role="user", content="Recommend a biryani for dinner.")]

    assert _is_restaurant_related("Which one?", history)
    assert not _is_restaurant_related("Is tomorrow Friday?", history)


def test_generated_reply_scope_guard_fails_closed():
    assert is_reply_in_scope("Chicken Biryani is on the menu.")
    assert is_reply_in_scope("Yes, it is.")
    assert is_reply_in_scope("The branch is open 24/7.")
    assert is_reply_in_scope("Yes, we do.")
    assert not is_reply_in_scope("Paris is the capital of France.")


def test_generated_reply_length_is_capped():
    reply = limit_reply_length("Chicken Biryani " * (MAX_REPLY_WORDS + 10))

    assert len(reply.split()) == MAX_REPLY_WORDS
    assert reply.endswith("…")


@pytest.mark.asyncio
async def test_off_topic_chat_is_redirected_without_provider_call(client):
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "Who is the CEO of Meta?"},
    )

    assert response.status_code == 200
    assert response.json()["model"] == "scope-guard"
    assert "only help with Ember & Spice" in response.json()["reply"]


@pytest.mark.asyncio
async def test_off_topic_generated_reply_is_replaced(client, monkeypatch):
    async def fake_reply(messages):
        del messages
        return {"reply": "Paris is the capital of France.", "model": "test-model"}

    monkeypatch.setattr(
        "app.services.assistant_service.generate_llm_reply",
        fake_reply,
    )
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "Recommend a biryani."},
    )

    assert response.status_code == 200
    assert response.json()["model"] == "scope-guard"
    assert response.json()["reply"] == SCOPE_REFUSAL


@pytest.mark.asyncio
async def test_generated_reply_is_capped(client, monkeypatch):
    async def fake_reply(messages):
        del messages
        return {
            "reply": "Chicken Biryani " * 130,
            "model": "test-model",
        }

    monkeypatch.setattr(
        "app.services.assistant_service.generate_llm_reply",
        fake_reply,
    )
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "Tell me about chicken biryani."},
    )

    assert response.status_code == 200
    assert len(response.json()["reply"].split()) == MAX_REPLY_WORDS
