
import json
import sqlite3
import uuid

from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fastapi import HTTPException

from memory_agent import (
    create_session,
    normalize_session_id,
    run_memory_agent,
    get_session_history,
    clear_session,
    trim_history,
    MAX_HISTORY_TURNS
)


# =====================================
# TEST FIXTURES
# =====================================

@pytest.fixture
def memory_db(tmp_path):

    return tmp_path / "test_memory.db"


@pytest.fixture
def session_id():

    return uuid.uuid4().hex


@pytest.fixture
def connect_test_db(tmp_path):

    database = tmp_path / "commerce_test.db"

    def connect():

        db = sqlite3.connect(str(database))
        db.row_factory = sqlite3.Row

        return db

    with closing(connect()) as db:

        db.executescript("""
            CREATE TABLE products (
                id INTEGER PRIMARY KEY,
                name TEXT,
                category TEXT,
                price INTEGER,
                stock INTEGER
            );

            INSERT INTO products VALUES
            (1, 'Wireless headphones',
             'headphones', 2499, 5),
            (2, 'Premium headphones',
             'headphones', 3999, 2),
            (3, 'USB keyboard',
             'keyboard', 899, 8);
        """)

        db.commit()

    return connect


# =====================================
# MOCK GROQ RESPONSES
# =====================================

def completion(content=None, calls=None):

    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=content,
                    tool_calls=calls or []
                )
            )
        ]
    )


def mock_client(*responses):

    client = Mock()

    client.chat.completions.create.side_effect = (
        list(responses)
    )

    return client


def tool_call(name, arguments, call_id):

    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(
            name=name,
            arguments=json.dumps(arguments)
        )
    )


# =====================================
# SESSION TESTS
# =====================================

# Test 1: Unique session IDs

def test_unique_session_ids():

    first = create_session()["session_id"]
    second = create_session()["session_id"]

    assert first != second

    assert len(first) == 32
    assert len(second) == 32

    assert uuid.UUID(first).hex == first


# Test 2: Invalid session ID

def test_invalid_session_id():

    with pytest.raises(HTTPException) as error:

        normalize_session_id("invalid-id")

    assert error.value.status_code == 422


# Test 3: UUID normalization

def test_session_id_normalization():

    value = uuid.uuid4()

    assert normalize_session_id(
        str(value)
    ) == value.hex


# =====================================
# MEMORY TESTS
# =====================================

# Test 4: First request has no prior memory

def test_first_request(
    connect_test_db,
    session_id,
    memory_db
):

    client = mock_client(
        completion("Hello!")
    )

    result = run_memory_agent(
        "Hello",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    assert result["memory_used"] is False

    assert result["previous_messages_used"] == 0

    assert result["conversation_turns"] == 1


# Test 5: Follow-up receives previous messages

def test_follow_up_memory(
    connect_test_db,
    session_id,
    memory_db
):

    client = mock_client(
        completion(
            "Wireless headphones cost 2499."
        ),
        completion(
            "Two units cost 4998."
        )
    )

    run_memory_agent(
        "Find headphones",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    result = run_memory_agent(
        "How much for two?",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    assert result["memory_used"] is True

    assert result["previous_messages_used"] == 2

    assert result["conversation_turns"] == 2

    messages = (
        client.chat.completions.create
        .call_args.kwargs["messages"]
    )

    assert any(
        item["role"] == "user"
        and item["content"] == "Find headphones"
        for item in messages
    )

    assert any(
        item["role"] == "assistant"
        and item["content"] ==
            "Wireless headphones cost 2499."
        for item in messages
    )


# Test 6: Separate conversations remain isolated

def test_session_isolation(
    connect_test_db,
    memory_db
):

    session_a = uuid.uuid4().hex
    session_b = uuid.uuid4().hex

    client = mock_client(
        completion("Headphones available."),
        completion("Keyboards available.")
    )

    run_memory_agent(
        "Find headphones",
        session_a,
        connect_test_db,
        client,
        memory_db
    )

    result_b = run_memory_agent(
        "Find keyboards",
        session_b,
        connect_test_db,
        client,
        memory_db
    )

    assert result_b["memory_used"] is False

    history_a = get_session_history(
        session_a,
        memory_db
    )

    history_b = get_session_history(
        session_b,
        memory_db
    )

    assert history_a["messages"][0][
        "content"
    ] == "Find headphones"

    assert history_b["messages"][0][
        "content"
    ] == "Find keyboards"


# Test 7: Persistence across graph instances

def test_persistent_memory(
    connect_test_db,
    session_id,
    memory_db
):

    first_client = mock_client(
        completion("Headphones found.")
    )

    run_memory_agent(
        "Find headphones",
        session_id,
        connect_test_db,
        first_client,
        memory_db
    )

    second_client = mock_client(
        completion("Two are available.")
    )

    result = run_memory_agent(
        "Are two available?",
        session_id,
        connect_test_db,
        second_client,
        memory_db
    )

    assert result["memory_used"] is True

    assert result["conversation_turns"] == 2

    assert memory_db.exists()


# Test 8: Retrieve conversation history

def test_retrieve_history(
    connect_test_db,
    session_id,
    memory_db
):

    client = mock_client(
        completion("Hello!")
    )

    run_memory_agent(
        "Hi",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    history = get_session_history(
        session_id,
        memory_db
    )

    assert history["message_count"] == 2

    assert history["messages"] == [
        {
            "role": "user",
            "content": "Hi"
        },
        {
            "role": "assistant",
            "content": "Hello!"
        }
    ]


# Test 9: Clear conversation

def test_clear_conversation(
    connect_test_db,
    session_id,
    memory_db
):

    client = mock_client(
        completion("Hello!")
    )

    run_memory_agent(
        "Hi",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    result = clear_session(
        session_id,
        memory_db
    )

    assert result["cleared"] is True

    history = get_session_history(
        session_id,
        memory_db
    )

    assert history["messages"] == []

    assert history["message_count"] == 0


# Test 10: Restart conversation after clearing

def test_restart_after_clear(
    connect_test_db,
    session_id,
    memory_db
):

    client = mock_client(
        completion("First conversation."),
        completion("New conversation.")
    )

    run_memory_agent(
        "Find headphones",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    clear_session(
        session_id,
        memory_db
    )

    result = run_memory_agent(
        "Hello",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    assert result["memory_used"] is False

    assert result["conversation_turns"] == 1


# Test 11: Empty message validation

def test_empty_message(
    connect_test_db,
    session_id,
    memory_db
):

    with pytest.raises(HTTPException) as error:

        run_memory_agent(
            "   ",
            session_id,
            connect_test_db,
            Mock(),
            memory_db
        )

    assert error.value.status_code == 422


# Test 12: Excessively long message

def test_long_message(
    connect_test_db,
    session_id,
    memory_db
):

    with pytest.raises(HTTPException) as error:

        run_memory_agent(
            "a" * 2001,
            session_id,
            connect_test_db,
            Mock(),
            memory_db
        )

    assert error.value.status_code == 422


# Test 13: Conversation context trimming

def test_history_trimming():

    messages = [
        {
            "role": "system",
            "content": "System prompt"
        }
    ]

    for index in range(20):

        messages.extend([
            {
                "role": "user",
                "content": f"Question {index}"
            },
            {
                "role": "assistant",
                "content": f"Answer {index}"
            }
        ])

    history = trim_history(messages)

    assert len(history) == (
        MAX_HISTORY_TURNS * 2
    )

    assert history[0]["content"] == (
        "Question 10"
    )

    assert history[-1]["content"] == (
        "Answer 19"
    )


# Test 14: Remove intermediate tool messages

def test_history_filters_tool_messages():

    messages = [
        {
            "role": "user",
            "content": "Check inventory"
        },
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "call-1"}]
        },
        {
            "role": "tool",
            "content": '{"stock":5}'
        },
        {
            "role": "assistant",
            "content": "Five units available."
        }
    ]

    history = trim_history(messages)

    assert len(history) == 2

    assert all(
        item["role"] in {"user", "assistant"}
        for item in history
    )


# Test 15: Context-aware native tool execution

def test_contextual_tool_execution(
    connect_test_db,
    session_id,
    memory_db
):

    first_call = tool_call(
        "search_products",
        {
            "category": "headphones",
            "budget": 3000
        },
        "search-1"
    )

    second_call = tool_call(
        "check_inventory",
        {
            "product_id": 1,
            "quantity": 2
        },
        "stock-1"
    )

    client = mock_client(
        completion(calls=[first_call]),
        completion(
            "Product ID 1 is Wireless headphones."
        ),
        completion(calls=[second_call]),
        completion(
            "Two units cost 4998."
        )
    )

    run_memory_agent(
        "Find headphones under 3000",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    result = run_memory_agent(
        "Check two of those",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    assert result["memory_used"] is True

    assert result["tool_call_count"] == 1

    assert result["tool_trace"][0]["tool"] == (
        "check_inventory"
    )

    assert result["tool_trace"][0]["result"][
        "total_price"
    ] == 4998

    assert result["order_created"] is False


# Test 16: Reset graph counters per turn

def test_execution_state_reset(
    connect_test_db,
    session_id,
    memory_db
):

    call = tool_call(
        "check_inventory",
        {"product_id": 1},
        "inventory-1"
    )

    client = mock_client(
        completion(calls=[call]),
        completion("Product available."),
        completion("Thank you!")
    )

    first = run_memory_agent(
        "Check stock",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    second = run_memory_agent(
        "Thanks",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    assert first["rounds"] == 2
    assert first["tool_call_count"] == 1

    assert second["rounds"] == 1
    assert second["tool_call_count"] == 0

    assert second["node_trace"] == [
        "call_model",
        "finalize"
    ]


# Test 17: Unknown session has empty history

def test_unknown_session(memory_db):

    history = get_session_history(
        uuid.uuid4().hex,
        memory_db
    )

    assert history["message_count"] == 0

    assert history["messages"] == []


# Test 18: Clearing one session preserves another

def test_clear_session_isolation(
    connect_test_db,
    memory_db
):

    first = uuid.uuid4().hex
    second = uuid.uuid4().hex

    client = mock_client(
        completion("First answer."),
        completion("Second answer.")
    )

    run_memory_agent(
        "First question",
        first,
        connect_test_db,
        client,
        memory_db
    )

    run_memory_agent(
        "Second question",
        second,
        connect_test_db,
        client,
        memory_db
    )

    clear_session(first, memory_db)

    first_history = get_session_history(
        first,
        memory_db
    )

    second_history = get_session_history(
        second,
        memory_db
    )

    assert first_history["message_count"] == 0

    assert second_history["message_count"] == 2


# Test 19: Recover after failed graph execution

def test_recovery_after_failure(
    connect_test_db,
    session_id,
    memory_db
):

    client = mock_client(
        completion(content=None),
        completion("Recovered successfully.")
    )

    with pytest.raises(HTTPException):

        run_memory_agent(
            "Failed request",
            session_id,
            connect_test_db,
            client,
            memory_db
        )

    result = run_memory_agent(
        "New request",
        session_id,
        connect_test_db,
        client,
        memory_db
    )

    assert result["answer"] == (
        "Recovered successfully."
    )

    assert result["rounds"] == 1

    assert result["memory_used"] is False
