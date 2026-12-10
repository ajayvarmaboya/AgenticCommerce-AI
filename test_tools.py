
import json
import sqlite3

from contextlib import closing
from unittest.mock import Mock

import pytest

from commerce_tools import build_commerce_tools
from tool_agent import execute_tool, run_tool_agent


# =====================================
# ISOLATED TEST DATABASE
# =====================================

@pytest.fixture
def connect_test_db(tmp_path):

    db_path = tmp_path / "test_commerce.db"

    def connect():

        db = sqlite3.connect(str(db_path))
        db.row_factory = sqlite3.Row

        return db

    with closing(connect()) as db:

        db.executescript("""
            CREATE TABLE products(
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
            (3, 'Budget headphones',
             'headphones', 1499, 0),
            (4, 'USB keyboard',
             'keyboard', 899, 8);
        """)

        db.commit()

    return connect


@pytest.fixture
def registry(connect_test_db):

    return build_commerce_tools(connect_test_db)


# Test 1: Product search

def test_product_search(registry):

    result = execute_tool(
        "search_products",
        json.dumps({
            "category": "headphones",
            "budget": 3000,
            "quantity": 1
        }),
        registry
    )

    assert result["count"] == 1

    assert result["products"][0]["id"] == 1


# Test 2: Empty product search

def test_empty_search(registry):

    result = execute_tool(
        "search_products",
        json.dumps({
            "category": "headphones",
            "budget": 500,
            "quantity": 1
        }),
        registry
    )

    assert result["products"] == []
    assert result["count"] == 0


# Test 3: Inventory available

def test_inventory_available(registry):

    result = execute_tool(
        "check_inventory",
        '{"product_id": 1, "quantity": 2}',
        registry
    )

    assert result["available"] is True
    assert result["total_price"] == 4998


# Test 4: Insufficient inventory

def test_insufficient_inventory(registry):

    result = execute_tool(
        "check_inventory",
        '{"product_id": 1, "quantity": 10}',
        registry
    )

    assert result["available"] is False


# Test 5: Product not found

def test_product_not_found(registry):

    result = execute_tool(
        "check_inventory",
        '{"product_id": 999, "quantity": 1}',
        registry
    )

    assert result["error"] == "Product not found"


# Test 6: Product recommendation

def test_recommendation(registry):

    result = execute_tool(
        "recommend_product",
        json.dumps({
            "category": "headphones",
            "budget": 5000,
            "quantity": 1
        }),
        registry
    )

    assert result["recommendation"]["id"] == 1
    assert result["total_price"] == 2499


# Test 7: Unauthorized tool

def test_unauthorized_tool(registry):

    result = execute_tool(
        "create_order",
        '{"product_id": 1}',
        registry
    )

    assert "error" in result


# Test 8: Invalid JSON

def test_invalid_json(registry):

    result = execute_tool(
        "search_products",
        "invalid-json",
        registry
    )

    assert result["error"] == "Invalid JSON arguments"


# Tests 9-13: Invalid arguments

@pytest.mark.parametrize(
    "arguments",
    [
        {"product_id": -1, "quantity": 1},
        {"product_id": 1, "quantity": 0},
        {"product_id": 1, "quantity": -1},
        {"product_id": "1", "quantity": 1},
        {"product_id": 1, "price": 0}
    ]
)
def test_invalid_arguments(registry, arguments):

    result = execute_tool(
        "check_inventory",
        json.dumps(arguments),
        registry
    )

    assert result["error"] == "Invalid tool arguments"


# Test 14: Tools must not modify inventory

def test_inventory_remains_unchanged(
    registry,
    connect_test_db
):

    execute_tool(
        "recommend_product",
        json.dumps({
            "category": "headphones",
            "budget": 3000,
            "quantity": 2
        }),
        registry
    )

    with closing(connect_test_db()) as db:

        stock = db.execute(
            "SELECT stock FROM products WHERE id=1"
        ).fetchone()[0]

    assert stock == 5


# =====================================
# MOCKED NATIVE LLM TOOL CALLING
# =====================================

def make_completion(content=None, calls=None):

    completion = Mock()

    message = completion.choices = [Mock()]

    message[0].message.content = content
    message[0].message.tool_calls = calls or []

    return completion


# Test 15: Complete native tool-calling loop

def test_native_tool_calling(connect_test_db):

    tool_call = Mock()

    tool_call.id = "test-call-1"

    tool_call.function.name = "check_inventory"

    tool_call.function.arguments = (
        '{"product_id":1,"quantity":2}'
    )

    tool_call.model_dump.return_value = {
        "id": "test-call-1",
        "type": "function",
        "function": {
            "name": "check_inventory",
            "arguments": (
                '{"product_id":1,"quantity":2}'
            )
        }
    }

    client = Mock()

    client.chat.completions.create.side_effect = [
        make_completion(calls=[tool_call]),
        make_completion(
            content="Two units are available."
        )
    ]

    result = run_tool_agent(
        "Check two units of product 1",
        connect=connect_test_db,
        client=client
    )

    assert result["tool_call_count"] == 1

    assert result["tool_trace"][0]["tool"] == (
        "check_inventory"
    )

    assert result["tool_trace"][0]["result"][
        "available"
    ] is True

    assert result["order_created"] is False

    assert client.chat.completions.create.call_count == 2

    messages = (
        client.chat.completions.create
        .call_args.kwargs["messages"]
    )

    tool_message = messages[-1]

    assert tool_message["role"] == "tool"

    assert tool_message["tool_call_id"] == "test-call-1"


# Test 16: Direct answer without a tool

def test_direct_answer(connect_test_db):

    client = Mock()

    client.chat.completions.create.return_value = (
        make_completion(
            content="Hello! How can I help you?"
        )
    )

    result = run_tool_agent(
        "Hello",
        connect=connect_test_db,
        client=client
    )

    assert result["tool_call_count"] == 0
    assert result["order_created"] is False
    assert result["rounds"] == 1
