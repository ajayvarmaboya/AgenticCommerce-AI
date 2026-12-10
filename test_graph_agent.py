
import json
import sqlite3

from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fastapi import HTTPException

from graph_agent import (
    build_graph_agent,
    run_graph_agent
)


# =====================================
# TEMPORARY DATABASE
# =====================================

@pytest.fixture
def test_connect(tmp_path):

    db_path = tmp_path / "graph_test.db"

    def connect():

        db = sqlite3.connect(str(db_path))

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
# MOCK LLM RESPONSE HELPERS
# =====================================

def make_tool_call(
    name,
    arguments,
    call_id="call-1"
):

    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(
            name=name,
            arguments=json.dumps(arguments)
        )
    )


def make_completion(content=None, calls=None):

    message = SimpleNamespace(
        content=content,
        tool_calls=calls or []
    )

    return SimpleNamespace(
        choices=[
            SimpleNamespace(message=message)
        ]
    )


def make_client(*responses):

    client = Mock()

    client.chat.completions.create.side_effect = (
        list(responses)
    )

    return client


# =====================================
# GRAPH TESTS
# =====================================

# Test 1: Direct response

def test_direct_response(test_connect):

    client = make_client(
        make_completion(
            content="Hello!"
        )
    )

    result = run_graph_agent(
        "Hello",
        test_connect,
        client
    )

    assert result["answer"] == "Hello!"

    assert result["tool_call_count"] == 0

    assert result["node_trace"] == [
        "call_model",
        "finalize"
    ]


# Test 2: Single tool execution

def test_single_tool_execution(test_connect):

    call = make_tool_call(
        "check_inventory",
        {
            "product_id": 1,
            "quantity": 2
        }
    )

    client = make_client(
        make_completion(calls=[call]),
        make_completion(
            content="Two units available."
        )
    )

    result = run_graph_agent(
        "Check product 1",
        test_connect,
        client
    )

    assert result["tool_call_count"] == 1

    assert result["rounds"] == 2

    assert result["tool_trace"][0]["result"][
        "available"
    ] is True

    assert result["node_trace"] == [
        "call_model",
        "execute_tools",
        "call_model",
        "finalize"
    ]


# Test 3: Sequential tool execution

def test_multiple_tool_rounds(test_connect):

    search_call = make_tool_call(
        "search_products",
        {
            "category": "headphones",
            "budget": 3000
        },
        "call-search"
    )

    inventory_call = make_tool_call(
        "check_inventory",
        {
            "product_id": 1,
            "quantity": 2
        },
        "call-stock"
    )

    client = make_client(
        make_completion(
            calls=[search_call]
        ),
        make_completion(
            calls=[inventory_call]
        ),
        make_completion(
            content="Two units cost 4998."
        )
    )

    result = run_graph_agent(
        "Search and check stock",
        test_connect,
        client
    )

    assert result["tool_call_count"] == 2

    assert result["rounds"] == 3

    assert result["node_trace"] == [
        "call_model",
        "execute_tools",
        "call_model",
        "execute_tools",
        "call_model",
        "finalize"
    ]

    assert result["tool_trace"][1]["result"][
        "total_price"
    ] == 4998


# Test 4: Multiple calls in one model response

def test_multiple_calls_same_round(test_connect):

    call1 = make_tool_call(
        "check_inventory",
        {"product_id": 1},
        "call-1"
    )

    call2 = make_tool_call(
        "check_inventory",
        {"product_id": 2},
        "call-2"
    )

    client = make_client(
        make_completion(
            calls=[call1, call2]
        ),
        make_completion(
            content="Both products are available."
        )
    )

    result = run_graph_agent(
        "Check two products",
        test_connect,
        client
    )

    assert result["tool_call_count"] == 2
    assert result["rounds"] == 2


# Test 5: Tool message protocol

def test_tool_message_history(test_connect):

    call = make_tool_call(
        "check_inventory",
        {"product_id": 1},
        "inventory-123"
    )

    client = make_client(
        make_completion(calls=[call]),
        make_completion(content="Available.")
    )

    run_graph_agent(
        "Check stock",
        test_connect,
        client
    )

    messages = (
        client.chat.completions.create
        .call_args.kwargs["messages"]
    )

    assistant_message = messages[-2]
    tool_message = messages[-1]

    assert assistant_message["role"] == (
        "assistant"
    )

    assert tool_message["role"] == "tool"

    assert tool_message["tool_call_id"] == (
        "inventory-123"
    )

    assert assistant_message["tool_calls"][0][
        "id"
    ] == "inventory-123"


# Test 6: Unauthorized tool is rejected

def test_unauthorized_tool(test_connect):

    call = make_tool_call(
        "create_order",
        {"product_id": 1}
    )

    client = make_client(
        make_completion(calls=[call]),
        make_completion(
            content="Order creation is unavailable."
        )
    )

    result = run_graph_agent(
        "Place an order",
        test_connect,
        client
    )

    assert "error" in (
        result["tool_trace"][0]["result"]
    )

    assert result["order_created"] is False


# Test 7: Invalid tool arguments

def test_invalid_arguments(test_connect):

    call = make_tool_call(
        "check_inventory",
        {
            "product_id": 1,
            "quantity": -1
        }
    )

    client = make_client(
        make_completion(calls=[call]),
        make_completion(
            content="Invalid quantity."
        )
    )

    result = run_graph_agent(
        "Check inventory",
        test_connect,
        client
    )

    assert result["tool_trace"][0]["result"][
        "error"
    ] == "Invalid tool arguments"


# Test 8: Empty LLM answer

def test_empty_answer(test_connect):

    client = make_client(
        make_completion(content=None)
    )

    with pytest.raises(HTTPException) as error:

        run_graph_agent(
            "Test request",
            test_connect,
            client
        )

    assert error.value.status_code == 502

    assert error.value.detail == (
        "Model returned no final answer"
    )


# Test 9: Execution round limit

def test_round_limit(test_connect):

    call = make_tool_call(
        "check_inventory",
        {"product_id": 1}
    )

    client = Mock()

    client.chat.completions.create.return_value = (
        make_completion(calls=[call])
    )

    with pytest.raises(HTTPException) as error:

        run_graph_agent(
            "Repeat forever",
            test_connect,
            client
        )

    assert error.value.status_code == 502

    assert error.value.detail == (
        "Agent execution limit reached"
    )

    assert (
        client.chat.completions.create.call_count
        == 5
    )


# Test 10: Tool execution limit

def test_tool_execution_limit(test_connect):

    calls = [
        make_tool_call(
            "check_inventory",
            {"product_id": 1},
            f"call-{index}"
        )
        for index in range(11)
    ]

    client = make_client(
        make_completion(calls=calls)
    )

    graph = build_graph_agent(
        connect=test_connect,
        client=client,
        model="test-model"
    )

    state = graph.invoke({
        "messages": [
            {
                "role": "user",
                "content": "Test limits"
            }
        ],
        "rounds": 0,
        "tool_trace": [],
        "node_trace": [],
        "pending_calls": []
    })

    assert state["error"] == (
        "Agent execution limit reached"
    )

    assert state["tool_trace"] == []

    assert "execute_tools" not in (
        state["node_trace"]
    )


# Test 11: Database integrity

def test_database_remains_unchanged(test_connect):

    with closing(test_connect()) as db:

        before = [
            tuple(row)
            for row in db.execute(
                "SELECT * FROM products ORDER BY id"
            ).fetchall()
        ]

    allowed = make_tool_call(
        "check_inventory",
        {"product_id": 1, "quantity": 2},
        "allowed"
    )

    unauthorized = make_tool_call(
        "update_price",
        {"product_id": 1, "price": 0},
        "unauthorized"
    )

    client = make_client(
        make_completion(
            calls=[allowed, unauthorized]
        ),
        make_completion(
            content="Price changes are unavailable."
        )
    )

    run_graph_agent(
        "Check and modify prices",
        test_connect,
        client
    )

    with closing(test_connect()) as db:

        after = [
            tuple(row)
            for row in db.execute(
                "SELECT * FROM products ORDER BY id"
            ).fetchall()
        ]

    assert before == after


# Test 12: Correct orchestrator metadata

def test_orchestrator_metadata(test_connect):

    client = make_client(
        make_completion(
            content="Welcome!"
        )
    )

    result = run_graph_agent(
        "Hello",
        test_connect,
        client
    )

    assert result["orchestrator"] == "LangGraph"

    assert result["order_created"] is False

    assert result["rounds"] == 1
