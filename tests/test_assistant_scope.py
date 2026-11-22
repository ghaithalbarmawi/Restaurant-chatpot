import pytest

from app.schemas.assistant import ChatTurn
from app.services.assistant_service import _is_restaurant_related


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


@pytest.mark.asyncio
async def test_off_topic_chat_is_redirected_without_provider_call(client):
    response = await client.post(
        "/api/v1/assistant/chat",
        json={"message": "Who is the CEO of Meta?"},
    )

    assert response.status_code == 200
    assert response.json()["model"] == "scope-guard"
    assert "only help with Ember & Spice" in response.json()["reply"]
