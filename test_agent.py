
from unittest.mock import Mock

import pytest

from agent import build_agent
from app import Search

# --------------------------------------
# Sample commerce response
# --------------------------------------

@pytest.fixture
def sample_result():
    return {
        "products": [
            {
                "id": 1,
                "name": "Wireless headphones",
                "category": "headphones",
                "price": 2499,
                "stock": 5
            }
        ],
        "proposal": {
            "token": "test-token-123",
            "quantity": 1,
            "total": 2499,
            "requires_confirmation": True
        }
    }

# --------------------------------------
# Helper function to execute the agent
# --------------------------------------

def execute_agent(intent, result, message="Test request"):

    planner = Mock(return_value=intent)
    search_tool = Mock(return_value=result)

    agent = build_agent(
        planner=planner,
        search_tool=search_tool,
        search_schema=Search
    )

    final_state = agent.invoke({
        "message": message
    })

    return final_state, planner, search_tool

# --------------------------------------
# Test 1: Successful product search
# --------------------------------------

def test_successful_product_search(sample_result):

    intent = {
        "category": "headphones",
        "budget": 3000,
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        sample_result
    )

    response = state["response"]

    assert len(response["products"]) == 1

    assert response["products"][0]["name"] == (
        "Wireless headphones"
    )

    assert response["proposal"]["total"] == 2499

    tool.assert_called_once()

# --------------------------------------
# Test 2: Correct argument extraction
# --------------------------------------

def test_search_arguments(sample_result):

    intent = {
        "category": "headphones",
        "budget": 3000,
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        sample_result
    )

    args = tool.call_args.args[0]

    assert args.category == "headphones"
    assert args.budget == 3000
    assert args.quantity == 1

# --------------------------------------
# Test 3: Quantity handling
# --------------------------------------

def test_multiple_quantities():

    intent = {
        "category": "keyboard",
        "budget": 1000,
        "quantity": 2
    }

    result = {
        "products": [
            {
                "name": "USB keyboard",
                "price": 899
            }
        ],
        "proposal": {
            "quantity": 2,
            "total": 1798
        }
    }

    state, planner, tool = execute_agent(
        intent,
        result
    )

    response = state["response"]

    assert response["proposal"]["quantity"] == 2
    assert response["proposal"]["total"] == 1798

    args = tool.call_args.args[0]

    assert args.quantity == 2

# --------------------------------------
# Test 4: Missing budget
# --------------------------------------

def test_missing_budget():

    intent = {
        "clarify": "What is your budget?"
    }

    state, planner, tool = execute_agent(
        intent,
        {}
    )

    response = state["response"]

    assert response["clarification"] == (
        "What is your budget?"
    )

    tool.assert_not_called()

# --------------------------------------
# Test 5: No matching products
# --------------------------------------

def test_no_matching_products():

    intent = {
        "category": "headphones",
        "budget": 500,
        "quantity": 1
    }

    result = {
        "products": [],
        "proposal": None
    }

    state, planner, tool = execute_agent(
        intent,
        result
    )

    assert state["response"]["products"] == []
    assert state["response"]["proposal"] is None

    tool.assert_called_once()

# --------------------------------------
# Test 6: Unsupported category
# --------------------------------------

def test_unsupported_category():

    intent = {
        "category": "smartphone",
        "budget": 20000,
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        {}
    )

    assert "clarification" in state["response"]

    tool.assert_not_called()

# --------------------------------------
# Test 7: Invalid input validation
# --------------------------------------

@pytest.mark.parametrize(
    "budget,quantity",
    [
        (-100, 1),
        (0, 1),
        (3000, 0),
        (3000, -2)
    ]
)
def test_invalid_arguments(budget, quantity):

    intent = {
        "category": "headphones",
        "budget": budget,
        "quantity": quantity
    }

    state, planner, tool = execute_agent(
        intent,
        {}
    )

    assert "clarification" in state["response"]

    tool.assert_not_called()

# --------------------------------------
# Test 8: Invalid model response
# --------------------------------------

def test_invalid_model_response():

    intent = "Unexpected model response"

    state, planner, tool = execute_agent(
        intent,
        {}
    )

    assert "clarification" in state["response"]

    tool.assert_not_called()

# --------------------------------------
# Test 9: Explicit confirmation required
# --------------------------------------

def test_confirmation_required(sample_result):

    sample_result["proposal"][
        "requires_confirmation"
    ] = False

    intent = {
        "category": "headphones",
        "budget": 3000,
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        sample_result,
        message="Order headphones without confirmation"
    )

    proposal = state["response"]["proposal"]

    assert proposal["requires_confirmation"] is True

# --------------------------------------
# Test 10: Successful execution trace
# --------------------------------------

def test_successful_execution_trace(sample_result):

    intent = {
        "category": "headphones",
        "budget": 3000,
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        sample_result
    )

    expected_trace = [
        "understand_intent",
        "validate_intent",
        "search_products",
        "validate_results"
    ]

    assert state["response"]["agent_trace"] == (
        expected_trace
    )

# --------------------------------------
# Test 11: Clarification execution trace
# --------------------------------------

def test_clarification_execution_trace():

    intent = {
        "clarify": "Please provide your budget"
    }

    state, planner, tool = execute_agent(
        intent,
        {}
    )

    expected_trace = [
        "understand_intent",
        "validate_intent",
        "clarify"
    ]

    assert state["response"]["agent_trace"] == (
        expected_trace
    )

    tool.assert_not_called()

# --------------------------------------
# Test 12: Planner receives customer input
# --------------------------------------

def test_planner_receives_message(sample_result):

    message = "Find headphones under 3000 rupees"

    intent = {
        "category": "headphones",
        "budget": 3000,
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        sample_result,
        message
    )

    planner.assert_called_once_with(message)

# --------------------------------------
# Test 13: Missing required argument
# --------------------------------------

def test_missing_required_argument():

    intent = {
        "category": "headphones",
        "quantity": 1
    }

    state, planner, tool = execute_agent(
        intent,
        {}
    )

    assert "clarification" in state["response"]

    tool.assert_not_called()