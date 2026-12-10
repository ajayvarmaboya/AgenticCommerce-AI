
import os
import json
import logging

from typing import TypedDict, Any

from groq import Groq, APIError
from llm_reliability import complete, ProviderRateLimited, RATE_LIMIT_DETAIL, rate_limit_http
from fastapi import HTTPException

from langgraph.graph import (
    StateGraph,
    START,
    END
)

from langgraph.errors import GraphRecursionError

from commerce_tools import (
    build_commerce_tools,
    create_tool_definitions
)

from tool_agent import (
    execute_tool,
    SYSTEM_PROMPT
)


logger = logging.getLogger(__name__)


# =====================================
# EXECUTION LIMITS
# =====================================

MAX_ROUNDS = 5
MAX_TOOL_CALLS = 10
RECURSION_LIMIT = 25


# =====================================
# GRAPH STATE
# =====================================

class CommerceState(TypedDict, total=False):

    messages: list[dict]

    pending_calls: list[dict]

    tool_trace: list[dict]

    node_trace: list[str]

    rounds: int

    answer: str

    error: str
    retry_after_seconds: int | None


# =====================================
# BUILD LANGGRAPH AGENT
# =====================================

def build_graph_agent(
    connect,
    client,
    model,
    max_rounds=MAX_ROUNDS,
    max_tool_calls=MAX_TOOL_CALLS,
    checkpointer=None
):

    registry = build_commerce_tools(connect)

    tools = create_tool_definitions(registry)


    # ---------------------------------
    # NODE 1: CALL THE LLM
    # ---------------------------------

    def call_model(state: CommerceState):

        trace = state["node_trace"] + [
            "call_model"
        ]

        rounds = state["rounds"] + 1

        try:

            completion = (
                complete(client,
                    model=model,
                    messages=state["messages"],
                    tools=tools,
                    tool_choice="auto",
                    temperature=0.2
                )
            )

        except ProviderRateLimited as error:
            return {
                "error": RATE_LIMIT_DETAIL,
                "retry_after_seconds": error.seconds,
                "node_trace": trace,
                "rounds": rounds,
                "pending_calls": []
            }

        except APIError as error:

            logger.error(
                "Groq request failed: %s",
                type(error).__name__
            )

            return {
                "error": "Groq API request failed",
                "node_trace": trace,
                "rounds": rounds,
                "pending_calls": []
            }

        if not completion.choices:

            return {
                "error": "Empty LLM response",
                "node_trace": trace,
                "rounds": rounds,
                "pending_calls": []
            }

        assistant = completion.choices[0].message

        calls = assistant.tool_calls or []

        pending_calls = []

        for call in calls:

            pending_calls.append({
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.function.name,
                    "arguments": call.function.arguments
                }
            })

        assistant_message = {
            "role": "assistant",
            "content": assistant.content or ""
        }

        if pending_calls:

            assistant_message["tool_calls"] = (
                pending_calls
            )

        return {
            "messages": state["messages"] + [
                assistant_message
            ],
            "pending_calls": pending_calls,
            "answer": (
                "" if pending_calls
                else assistant.content or ""
            ),
            "rounds": rounds,
            "node_trace": trace
        }


    # ---------------------------------
    # CONDITIONAL ROUTING
    # ---------------------------------

    def route_after_model(state: CommerceState):

        if state.get("error"):

            return "handle_error"

        pending = state.get(
            "pending_calls",
            []
        )

        if not pending:

            if state.get("answer", "").strip():
                return "finalize"

            return "handle_error"

        # Reserve a model round for the final answer

        if state["rounds"] >= max_rounds:

            return "handle_limit"

        total_calls = (
            len(state["tool_trace"])
            + len(pending)
        )

        if total_calls > max_tool_calls:

            return "handle_limit"

        return "execute_tools"


    # ---------------------------------
    # NODE 2: EXECUTE REQUESTED TOOLS
    # ---------------------------------

    def execute_tools(state: CommerceState):

        messages = list(
            state["messages"]
        )

        trace = list(
            state["tool_trace"]
        )

        for call in state["pending_calls"]:

            name = call["function"]["name"]

            arguments = call["function"][
                "arguments"
            ]

            result = execute_tool(
                name,
                arguments,
                registry
            )

            trace.append({
                "round": state["rounds"],
                "tool": name,
                "arguments": arguments,
                "result": result
            })

            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "name": name,
                "content": json.dumps(result)
            })

        return {
            "messages": messages,
            "tool_trace": trace,
            "pending_calls": [],
            "node_trace": state["node_trace"] + [
                "execute_tools"
            ]
        }


    # ---------------------------------
    # NODE 3: FINALIZE RESPONSE
    # ---------------------------------

    def finalize(state: CommerceState):

        return {
            "node_trace": state["node_trace"] + [
                "finalize"
            ]
        }


    # ---------------------------------
    # NODE 4: HANDLE EXECUTION LIMITS
    # ---------------------------------

    def handle_limit(state: CommerceState):

        return {
            "error": "Agent execution limit reached",
            "answer": "",
            "node_trace": state["node_trace"] + [
                "handle_limit"
            ]
        }


    # ---------------------------------
    # NODE 5: HANDLE ERRORS
    # ---------------------------------

    def handle_error(state: CommerceState):

        return {
        "error": (
            state.get("error")
            or "Model returned no final answer"
        ),
        "answer": "",
        "node_trace": state["node_trace"] + [
            "handle_error"
        ]
    }



    # =================================
    # CREATE THE GRAPH
    # =================================

    graph = StateGraph(CommerceState)

    graph.add_node(
        "call_model",
        call_model
    )

    graph.add_node(
        "execute_tools",
        execute_tools
    )

    graph.add_node(
        "finalize",
        finalize
    )

    graph.add_node(
        "handle_limit",
        handle_limit
    )

    graph.add_node(
        "handle_error",
        handle_error
    )


    # =================================
    # DEFINE GRAPH CONNECTIONS
    # =================================

    graph.add_edge(
        START,
        "call_model"
    )

    graph.add_conditional_edges(
        "call_model",
        route_after_model,
        {
            "execute_tools": "execute_tools",
            "finalize": "finalize",
            "handle_limit": "handle_limit",
            "handle_error": "handle_error"
        }
    )

    # Return tool results to the model

    graph.add_edge(
        "execute_tools",
        "call_model"
    )

    graph.add_edge(
        "finalize",
        END
    )

    graph.add_edge(
        "handle_limit",
        END
    )

    graph.add_edge(
        "handle_error",
        END
    )

    return graph.compile(
    checkpointer=checkpointer
)


# =====================================
# RUN THE COMMERCE GRAPH
# =====================================

def run_graph_agent(message, connect, client=None):

    if client is None:

        key = os.environ.get("GROQ_API_KEY")

        if not key:

            raise HTTPException(
                status_code=503,
                detail="GROQ_API_KEY is not configured"
            )

        client = Groq(
            api_key=key,
            timeout=60,
            max_retries=0
        )

    model = os.environ.get(
        "GROQ_MODEL",
        "openai/gpt-oss-20b"
    )

    agent = build_graph_agent(
        connect=connect,
        client=client,
        model=model
    )

    initial_state = {
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            },
            {
                "role": "user",
                "content": message
            }
        ],
        "pending_calls": [],
        "tool_trace": [],
        "node_trace": [],
        "rounds": 0
    }

    try:

        final_state = agent.invoke(
            initial_state,
            config={
                "recursion_limit": RECURSION_LIMIT
            }
        )

    except GraphRecursionError:

        raise HTTPException(
            status_code=502,
            detail="Graph recursion limit reached"
        )

    if final_state.get("error"):

        if final_state["error"] == RATE_LIMIT_DETAIL:
            raise rate_limit_http(final_state.get("retry_after_seconds"))

        logger.warning(
            "Graph execution failed: %s",
            final_state.get("node_trace")
        )

        raise HTTPException(
            status_code=502,
            detail=final_state["error"]
        )

    return {
        "answer": final_state["answer"],
        "tool_trace": final_state["tool_trace"],
        "node_trace": final_state["node_trace"],
        "tool_call_count": len(
            final_state["tool_trace"]
        ),
        "rounds": final_state["rounds"],
        "order_created": False,
        "orchestrator": "LangGraph"
    }
