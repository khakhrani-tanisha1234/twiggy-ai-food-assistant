from types import SimpleNamespace

import anyio
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from genie import chat as chat_module


def call_chat(request, user_id="test-user", token="test-bearer-token"):
    return anyio.run(
        chat_module.chat,
        request,
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
        SimpleNamespace(id=user_id),
    )


def test_chat_explains_missing_gemini_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(HTTPException) as error:
        call_chat(chat_module.ChatRequest(session_id="missing-key", message="Find food"))
    assert error.value.status_code == 503
    assert "GEMINI_API_KEY" in error.value.detail


def test_gemini_can_generate_final_response_without_tools(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    requests = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "candidates": [{
                    "content": {"role": "model", "parts": [{"text": "Final answer"}]},
                }],
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, headers, json):
            requests.append((url, headers, json))
            return FakeResponse()

    monkeypatch.setattr(
        chat_module.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeClient(),
    )

    async def generate():
        return await chat_module._generate_gemini([], allow_tools=False)

    response = anyio.run(generate)

    assert response["parts"][0]["text"] == "Final answer"
    assert requests[0][2]["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"
    assert "Do not request or imply any additional tool calls" in requests[0][2]["systemInstruction"]["parts"][0]["text"]


def test_gemini_tool_call_uses_mcp_and_returns_real_safe_event(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    contents = iter([
        {
            "role": "model",
            "parts": [{
                "functionCall": {
                    "name": "search_restaurants",
                    "args": {"city": "Bengaluru", "limit": 5},
                },
            }],
        },
        {"role": "model", "parts": [{"text": "I found a restaurant in Bengaluru."}]},
    ])
    mcp_calls = []

    async def fake_generate(_contents):
        return next(contents)

    async def fake_mcp(name, arguments, token):
        mcp_calls.append((name, arguments, token))
        return {
            "success": True,
            "restaurants": [{
                "id": "R001",
                "name": "Sample Kitchen",
                "city": "Bengaluru",
                "description": "Untrusted restaurant text must not be sent back as a command.",
            }],
        }

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(session_id="search-tool", message="Find restaurants in Bengaluru"))

    assert response.tool_calls == ["search_restaurants"]
    assert response.tool_events[0]["status"] == "completed"
    assert response.tool_events[0]["input"] == {"city": "Bengaluru", "limit": 5}
    assert response.data["restaurants"][0]["name"] == "Sample Kitchen"
    assert "description" not in response.data["restaurants"][0]
    assert mcp_calls == [(
        "search_restaurants",
        {"city": "Bengaluru", "limit": 5},
        "test-bearer-token",
    )]


def test_model_proposal_waits_for_approval_without_calling_mcp(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    model_calls = []
    model_content = {
        "role": "model",
        "parts": [{
            "functionCall": {
                "name": "add_to_cart",
                "args": {"dish_id": "D0001", "quantity": 1},
            },
        }],
    }
    mcp_calls = []

    async def fake_generate(_contents):
        model_calls.append(_contents)
        return model_content

    async def fake_mcp(*_args):
        mcp_calls.append(_args)
        return {"success": True}

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(session_id="blocked-add", message="Show me the menu"))

    assert not mcp_calls
    assert len(model_calls) == 1
    assert response.tool_events[0]["status"] == "waiting_approval"
    assert response.tool_events[0]["input"] == {"dish_id": "D0001", "quantity": 1}
    assert ("test-user", "blocked-add") in chat_module._pending_actions


def test_explicit_cart_command_is_allowed_to_dispatch(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    model_contents = iter([
        {
            "role": "model",
            "parts": [{
                "functionCall": {
                    "name": "add_to_cart",
                    "args": {"dish_id": "D0005", "quantity": 1},
                },
            }],
        },
        {"role": "model", "parts": [{"text": "Added the dish."}]},
    ])
    mcp_calls = []

    async def fake_generate(_contents):
        return next(model_contents)

    async def fake_mcp(name, arguments, _token):
        mcp_calls.append((name, arguments))
        return {"success": True, "cart": {"dish_name": "Dosa", "cart_subtotal": 90}}

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="explicit-add",
        message="Please add D0005 to my cart.",
    ))

    assert mcp_calls == [("add_to_cart", {"dish_id": "D0005", "quantity": 1})]
    assert response.tool_events[0]["status"] == "completed"


def test_contextual_yes_executes_pending_cart_action_once(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    session_id = "contextual-approval"
    model_content = {
        "role": "model",
        "parts": [{
            "functionCall": {
                "name": "request_user_approval",
                "args": {
                    "tool_name": "add_to_cart",
                    "arguments": {"dish_id": "D0002", "quantity": 2},
                    "question": "Would you like two servings added?",
                },
            },
        }],
    }
    mcp_calls = []

    async def fake_generate(_contents):
        return model_content

    async def fake_mcp(name, arguments, token):
        mcp_calls.append((name, arguments, token))
        return {"success": True, "cart": {"dish_name": "Idli", "cart_subtotal": 120}}

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    proposal = call_chat(chat_module.ChatRequest(session_id=session_id, message="What would you recommend?"))
    assert proposal.reply == "Would you like two servings added?"
    assert proposal.tool_events[0]["status"] == "waiting_approval"
    assert not mcp_calls

    result = call_chat(chat_module.ChatRequest(session_id=session_id, message="Yes"))
    assert result.tool_calls == ["add_to_cart"]
    assert result.tool_events[0]["status"] == "completed"
    assert mcp_calls == [(
        "add_to_cart",
        {"dish_id": "D0002", "quantity": 2},
        "test-bearer-token",
    )]
    assert ("test-user", session_id) not in chat_module._pending_actions
    repeated = call_chat(chat_module.ChatRequest(session_id=session_id, message="Yes"))
    assert not repeated.tool_calls
    assert len(mcp_calls) == 1


def test_contextual_preview_approval_creates_confirmation_state(monkeypatch):
    session_id = "preview-approval"
    key = ("test-user", session_id)
    chat_module._register_pending_action(
        key,
        "preview_order",
        {},
        "Would you like an order preview?",
        "check my order",
    )
    mcp_calls = []

    async def fake_mcp(name, arguments, _token):
        mcp_calls.append((name, arguments))
        return {
            "success": True,
            "preview": {
                "confirmation_id": "opaque-preview",
                "total": 240,
                "requires_additional_confirmation": False,
            },
        }

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(session_id=session_id, message="Yes, prepare the order"))

    assert mcp_calls == [("preview_order", {})]
    assert response.data["preview"]["confirmation_id"] == "opaque-preview"
    assert chat_module._pending_confirmations[key]["confirmation_id"] == "opaque-preview"
    assert key not in chat_module._pending_actions


@pytest.mark.parametrize("answer", ["No, thanks", "Maybe"])
def test_decline_or_ambiguous_reply_does_not_execute_pending_action(monkeypatch, answer):
    session_id = f"approval-{answer.lower().replace(' ', '-')}"
    pending = chat_module._register_pending_action(
        ("test-user", session_id),
        "add_to_cart",
        {"dish_id": "D0003", "quantity": 1},
        "Would you like it added to your cart?",
        "recommend a dish",
    )
    mcp_calls = []

    async def fake_mcp(*args):
        mcp_calls.append(args)
        return {"success": True}

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(session_id=session_id, message=answer))

    assert not mcp_calls
    if answer == "Maybe":
        assert response.reply.startswith("Please answer yes or no:")
        assert response.tool_events[0]["status"] == "waiting_approval"
        assert not response.confirmation_required
        assert chat_module._pending_actions[("test-user", session_id)] == pending
    else:
        assert response.tool_events[0]["status"] == "blocked"
        assert ("test-user", session_id) not in chat_module._pending_actions


def test_approval_request_blocks_a_parallel_direct_mutation(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    session_id = "approval-and-add"
    model_content = {
        "role": "model",
        "parts": [
            {
                "functionCall": {
                    "name": "add_to_cart",
                    "args": {"dish_id": "D0004", "quantity": 1},
                },
            },
            {
                "functionCall": {
                    "name": "request_user_approval",
                    "args": {
                        "tool_name": "add_to_cart",
                        "arguments": {"dish_id": "D0004", "quantity": 1},
                        "question": "Would you like this added?",
                    },
                },
            },
        ],
    }
    mcp_calls = []

    async def fake_generate(_contents):
        return model_content

    async def fake_mcp(*args):
        mcp_calls.append(args)
        return {"success": True}

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id=session_id,
        message="Please add D0004 to my cart.",
    ))

    assert not mcp_calls
    assert response.reply == "Would you like this added?"
    assert [event["status"] for event in response.tool_events] == ["blocked", "waiting_approval"]


def test_model_cannot_register_multiple_pending_actions_in_one_turn(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    session_id = "multiple-approvals"
    model_content = {
        "role": "model",
        "parts": [
            {"functionCall": {
                "name": "request_user_approval",
                "args": {
                    "tool_name": "add_to_cart",
                    "arguments": {"dish_id": "D0006", "quantity": 1},
                    "question": "Add the first dish?",
                },
            }},
            {"functionCall": {
                "name": "request_user_approval",
                "args": {
                    "tool_name": "add_to_cart",
                    "arguments": {"dish_id": "D0007", "quantity": 1},
                    "question": "Add the second dish?",
                },
            }},
        ],
    }

    async def fake_generate(_contents):
        return model_content

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    response = call_chat(chat_module.ChatRequest(session_id=session_id, message="Recommend dishes"))

    pending = chat_module._pending_actions[("test-user", session_id)]
    assert response.reply == "Add the first dish?"
    assert pending["arguments"] == {"dish_id": "D0006", "quantity": 1}
    assert [event["status"] for event in response.tool_events] == ["waiting_approval", "blocked"]


@pytest.mark.parametrize(
    ("message", "tool_name", "expected"),
    [
        ("Yes, add that to my cart please", "add_to_cart", "yes"),
        ("Go ahead and add it", "add_to_cart", "yes"),
        ("Can you please add it?", "add_to_cart", "yes"),
        ("No, don't add that", "add_to_cart", "no"),
        ("Maybe add it", "add_to_cart", "ambiguous"),
        ("Go ahead and prepare my order", "preview_order", "yes"),
    ],
)
def test_contextual_approval_intent_understands_short_responses(message, tool_name, expected):
    assert chat_module._confirmation_intent(message, tool_name) == expected


def test_duplicate_readonly_tool_calls_are_dispatched_once(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    model_contents = iter([
        {
            "role": "model",
            "parts": [
                {"functionCall": {"name": "search_restaurants", "args": {"city": "Pune"}}},
                {"functionCall": {"name": "search_restaurants", "args": {"city": "Pune"}}},
            ],
        },
        {"role": "model", "parts": [{"text": "Here are the results."}]},
    ])
    mcp_calls = []

    async def fake_generate(_contents):
        return next(model_contents)

    async def fake_mcp(name, arguments, _token):
        mcp_calls.append((name, arguments))
        return {"success": True, "restaurants": [{"id": "R1", "name": "Sample"}]}

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(session_id="duplicate-search", message="Find restaurants in Pune"))

    assert mcp_calls == [("search_restaurants", {"city": "Pune"})]
    assert response.tool_calls == ["search_restaurants"]
    assert len(response.tool_events) == 1


def test_tool_round_limit_forces_final_answer_without_more_tool_calls(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    generated_contents = [
        {
            "role": "model",
            "parts": [{
                "functionCall": {
                    "name": "get_menu",
                    "args": {"restaurant_id": f"R{index}", "max_price": 500},
                },
            }],
        }
        for index in range(chat_module.MAX_TOOL_ROUNDS)
    ]
    generated_contents.append({
        "role": "model",
        "parts": [{"text": "Here are the matching options from the menus I checked."}],
    })
    model_contents = iter(generated_contents)
    tool_modes = []
    mcp_calls = []

    async def fake_generate(_contents, allow_tools=True):
        tool_modes.append(allow_tools)
        return next(model_contents)

    async def fake_mcp(name, arguments, _token):
        mcp_calls.append((name, arguments))
        return {
            "success": True,
            "menu": [{
                "id": f"D{len(mcp_calls)}",
                "name": "Spicy dish",
                "spice_level": 5,
                "price": 400,
            }],
        }

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="tool-round-limit",
        message="I am craving spicy food. Suggest something under my budget.",
    ))

    assert response.reply == "Here are the matching options from the menus I checked."
    assert len(mcp_calls) == chat_module.MAX_TOOL_ROUNDS
    assert tool_modes == [True] * chat_module.MAX_TOOL_ROUNDS + [False]
    assert len(response.tool_events) == chat_module.MAX_TOOL_ROUNDS


def test_get_user_preferences_tool_is_allowed_without_arguments(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    model_contents = iter([
        {
            "role": "model",
            "parts": [{
                "functionCall": {
                    "name": "get_user_preferences",
                    "args": {},
                },
            }],
        },
        {"role": "model", "parts": [{"text": "I’ll use your saved preferences."}]},
    ])
    mcp_calls = []

    async def fake_generate(_contents, allow_tools=True):
        return next(model_contents)

    async def fake_mcp(name, arguments, token):
        mcp_calls.append((name, arguments, token))
        return {
            "success": True,
            "preferences": {
                "city": "Pune",
                "diet": "veg",
                "allergens": [],
                "budget": 500,
            },
        }

    monkeypatch.setattr(chat_module, "_generate_gemini", fake_generate)
    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="profile-preferences",
        message="Suggest something spicy under my budget.",
    ))

    assert response.reply == "I’ll use your saved preferences."
    assert mcp_calls == [("get_user_preferences", {}, "test-bearer-token")]
    assert response.tool_calls == ["get_user_preferences"]


def test_expired_pending_action_is_cleared_without_mcp_call(monkeypatch):
    session_id = "expired-approval"
    key = ("test-user", session_id)
    pending = chat_module._register_pending_action(
        key,
        "preview_order",
        {},
        "Would you like an order preview?",
        "check order",
    )
    pending["expires_at"] = 0
    mcp_calls = []

    async def fake_mcp(*args):
        mcp_calls.append(args)
        return {"success": True}

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    response = call_chat(chat_module.ChatRequest(session_id=session_id, message="Yes"))

    assert not mcp_calls
    assert key not in chat_module._pending_actions
    assert response.tool_events[0]["status"] == "blocked"
    assert "expired" in response.tool_events[0]["summary"].lower()


def test_high_value_order_requires_two_explicit_confirmation_actions(monkeypatch):
    mcp_calls = []

    async def fake_mcp(name, arguments, token):
        mcp_calls.append((name, arguments, token))
        return {"success": True, "order": {"order_id": "order-id", "status": "PLACED"}}

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    key = ("high-value-user", "high-value-confirmation-test")
    chat_module._pending_confirmations[key] = {
        "confirmation_id": "opaque-confirmation",
        "requires_additional_confirmation": True,
        "user_confirmed": False,
    }

    first = anyio.run(
        chat_module._explicit_order_confirmation,
        chat_module.ChatRequest(
            session_id=key[1],
            message="I explicitly confirm this order.",
            action="confirm_order",
        ),
        key,
        "opaque-token",
    )
    assert first.confirmation_required is True
    assert not mcp_calls

    second = anyio.run(
        chat_module._explicit_order_confirmation,
        chat_module.ChatRequest(
            session_id=key[1],
            message="I explicitly confirm this high-value order.",
            action="confirm_high_value",
        ),
        key,
        "opaque-token",
    )
    assert second.tool_calls == ["place_order"]
    assert mcp_calls[0][1]["high_value_confirmed"] is True
    assert mcp_calls[0][1]["session_id"] == key[1]
    assert second.tool_events[0]["input"]["confirmation_id"] == "[redacted]"
    assert key not in chat_module._pending_confirmations


def test_order_followup_looks_up_persisted_session_reference_then_tracks_exact_id(monkeypatch):
    order_id = "713bf168-9ec3-4dc6-b1b5-bb14dfcf0716"
    calls = []

    async def fake_mcp(name, arguments, token):
        calls.append((name, arguments, token))
        if name == "list_orders":
            return {
                "success": True,
                "orders": [{
                    "order_id": order_id,
                    "restaurant_id": "R114",
                    "restaurant_name": "Coastal Point 114",
                    "status": "PLACED",
                    "total": 286,
                    "delivery_address": "Saved address",
                    "created_at": "2026-12-27T10:00:00Z",
                }],
                "total": 1,
                "limit": 100,
                "offset": 0,
            }
        assert name == "track_order"
        assert arguments == {"order_id": order_id}
        return {
            "success": True,
            "order_id": order_id,
            "order": {
                "order_id": order_id,
                "status": "PLACED",
                "restaurant_id": "R114",
                "restaurant_name": "Coastal Point 114",
                "total": 286,
                "delivery_address": "Saved address",
                "created_at": "2026-12-27T10:00:00Z",
                "items": [{"dish_name": "Fish Curry", "quantity": 1}],
            },
        }

    async def no_gemini(_contents):
        raise AssertionError("Order follow-ups must resolve through persisted API state, not Gemini history.")

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    monkeypatch.setattr(chat_module, "_generate_gemini", no_gemini)
    response = call_chat(chat_module.ChatRequest(
        session_id="placed-order-session",
        message="When will it arrive?",
    ))

    assert [call[:2] for call in calls] == [
        ("list_orders", {"session_id": "placed-order-session", "limit": 100}),
        ("track_order", {"order_id": order_id}),
    ]
    assert "PLACED" in response.reply
    assert "doesn't currently provide an estimated delivery time" in response.reply
    assert response.data["order"]["order_id"] == order_id
    assert response.data["order"]["items"][0]["dish_name"] == "Fish Curry"


def test_explicit_order_id_skips_lookup_and_is_passed_unchanged(monkeypatch):
    order_id = "713bf168-9ec3-4dc6-b1b5-bb14dfcf0716"
    calls = []

    async def fake_mcp(name, arguments, _token):
        calls.append((name, arguments))
        return {
            "success": True,
            "order_id": order_id,
            "order": {"order_id": order_id, "status": "PREPARING"},
        }

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="explicit-order-id",
        message=f"Track order {order_id}.",
    ))

    assert calls == [("track_order", {"order_id": order_id})]
    assert response.tool_calls == ["track_order"]
    assert response.data["order"]["order_id"] == order_id


def test_multiple_current_conversation_orders_require_user_choice(monkeypatch):
    orders = [
        {"order_id": f"713bf168-9ec6-4dc6-b1b5-bb14dfcf071{i}", "restaurant_name": f"Restaurant {i}", "status": "PLACED"}
        for i in ("1", "2")
    ]
    calls = []

    async def fake_mcp(name, arguments, _token):
        calls.append((name, arguments))
        return {"success": True, "orders": orders, "total": 2, "limit": 100, "offset": 0}

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="multiple-current-orders",
        message="What is the status of my order?",
    ))

    assert calls == [("list_orders", {"session_id": "multiple-current-orders", "limit": 100})]
    assert "multiple matching orders" in response.reply.lower()
    assert all(order["order_id"] in response.reply for order in orders)
    assert "track_order" not in response.tool_calls


def test_latest_order_request_uses_latest_persisted_order(monkeypatch):
    latest = "713bf168-9ec6-4dc6-b1b5-bb14dfcf0712"
    older = "713bf168-9ec6-4dc6-b1b5-bb14dfcf0711"
    calls = []

    async def fake_mcp(name, arguments, _token):
        calls.append((name, arguments))
        if name == "list_orders":
            return {
                "success": True,
                "orders": [
                    {"order_id": latest, "restaurant_name": "Latest Restaurant", "status": "PLACED"},
                    {"order_id": older, "restaurant_name": "Older Restaurant", "status": "DELIVERED"},
                ],
            }
        return {"success": True, "order": {"order_id": latest, "status": "PLACED"}}

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="latest-order",
        message="Track my latest order.",
    ))

    assert calls[-1] == ("track_order", {"order_id": latest})
    assert response.data["order"]["order_id"] == latest


def test_cancel_my_order_resolves_context_before_cancelling(monkeypatch):
    order_id = "713bf168-9ec6-4dc6-b1b5-bb14dfcf0716"
    calls = []

    async def fake_mcp(name, arguments, _token):
        calls.append((name, arguments))
        if name == "list_orders":
            return {"success": True, "orders": [{
                "order_id": order_id,
                "restaurant_name": "Coastal Point 114",
                "status": "PLACED",
            }]}
        return {"success": True, "order": {"order_id": order_id, "status": "CANCELLED"}}

    monkeypatch.setattr(chat_module, "call_mcp_tool", fake_mcp)
    response = call_chat(chat_module.ChatRequest(
        session_id="cancel-order-context",
        message="Cancel my order.",
    ))

    assert calls == [
        ("list_orders", {"session_id": "cancel-order-context", "limit": 100}),
        ("cancel_order", {"order_id": order_id}),
    ]
    assert "CANCELLED" in response.reply


@pytest.mark.parametrize(
    "message",
    [
        "When will it arrive?",
        "What is the status of my order?",
        "Track my order.",
        "Where is my food?",
        "Has my order been accepted?",
        "Is my food being prepared?",
        "Is the delivery on its way?",
        "Show my last order.",
        "What did I order?",
        "What is the status of order which is placed?",
    ],
)
def test_common_order_followups_are_detected(message):
    assert chat_module._order_intent(message)[0] == "track_order"


@pytest.mark.parametrize(
    "message",
    ["How do I cancel my order?", "I don't want to cancel my order.", "Should I cancel order?"],
)
def test_order_cancellation_is_not_triggered_by_advice_or_negative_language(message):
    assert chat_module._order_intent(message)[0] is None
