
import os
import uuid
import threading

from pathlib import Path

from fastapi import HTTPException
from groq import Groq
from llm_reliability import RATE_LIMIT_DETAIL, rate_limit_http

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.errors import GraphRecursionError

from graph_agent import (
    build_graph_agent,
    RECURSION_LIMIT
)

from tool_agent import SYSTEM_PROMPT


# =====================================
# MEMORY CONFIGURATION
# =====================================

MEMORY_DB = Path(__file__).with_name(
    "conversation_memory.db"
)

MAX_HISTORY_TURNS = 10
MAX_USER_MESSAGE_LENGTH = 2000
MAX_HISTORY_MESSAGE_LENGTH = 8000

# Single-process synchronization
SESSION_LOCK = threading.RLock()


MEMORY_SYSTEM_PROMPT = SYSTEM_PROMPT + """

Additional conversational memory rules:

- Use previous conversation messages to understand
  contextual references such as "that product",
  "those headphones", and "the cheaper one".

- If the customer provides missing information in
  a follow-up message, combine it with the
  earlier shopping request.

- Use current commerce tools to verify prices
  and inventory before making factual claims.

- Previous tool results may be outdated.

- Do not invent remembered preferences.

- Default quantity to one unless the customer
  specifies another quantity.

- Never create orders or modify inventory.
"""


# =====================================
# SESSION MANAGEMENT
# =====================================

def create_session():

    return {
        "session_id": uuid.uuid4().hex,
        "message": "New conversation session created"
    }


def normalize_session_id(session_id):

    try:
        return uuid.UUID(
            str(session_id)
        ).hex

    except (ValueError, TypeError, AttributeError):

        raise HTTPException(
            status_code=422,
            detail="Invalid session ID"
        )


def session_config(session_id):

    return {
        "configurable": {
            "thread_id": normalize_session_id(
                session_id
            )
        },
        "recursion_limit": RECURSION_LIMIT
    }


# =====================================
# CONVERSATION HISTORY
# =====================================

def get_conversation_messages(messages):

    history = []

    for message in messages:

        role = message.get("role")

        if role not in {"user", "assistant"}:
            continue

        # Do not include unfinished tool requests
        # in the next customer-facing conversation.

        if message.get("tool_calls"):
            continue

        content = message.get("content")

        if not isinstance(content, str):
            continue

        if not content.strip():
            continue

        history.append({
            "role": role,
            "content": content[
                :MAX_HISTORY_MESSAGE_LENGTH
            ]
        })

    return history


def trim_history(messages):

    history = get_conversation_messages(
        messages
    )

    # Keep up to ten previous user/assistant pairs.

    history = history[
        -(MAX_HISTORY_TURNS * 2):
    ]

    # Avoid starting history with an orphaned
    # assistant response.

    while history and history[0]["role"] != "user":
        history.pop(0)

    return history


# =====================================
# GROQ CLIENT
# =====================================

def get_groq_client():

    key = os.environ.get("GROQ_API_KEY")

    if not key:

        raise HTTPException(
            status_code=503,
            detail="GROQ_API_KEY is not configured"
        )

    return Groq(
        api_key=key,
        timeout=60,
        max_retries=0
    )


# =====================================
# MEMORY-ENABLED AI AGENT
# =====================================

def run_memory_agent(
    message,
    session_id,
    connect,
    client=None,
    memory_db=MEMORY_DB
):

    if not isinstance(message, str):

        raise HTTPException(
            status_code=422,
            detail="Message must be a string"
        )

    message = message.strip()

    if not message:

        raise HTTPException(
            status_code=422,
            detail="Message cannot be empty"
        )

    if len(message) > MAX_USER_MESSAGE_LENGTH:

        raise HTTPException(
            status_code=422,
            detail="Message exceeds maximum length"
        )

    session_id = normalize_session_id(
        session_id
    )

    if client is None:
        client = get_groq_client()

    model = os.environ.get(
        "GROQ_MODEL",
        "openai/gpt-oss-20b"
    )

    config = session_config(session_id)

    # Serialize graph operations in this
    # local, single-process application.

    with SESSION_LOCK:

        with SqliteSaver.from_conn_string(
            str(memory_db)
        ) as checkpointer:

            agent = build_graph_agent(
                connect=connect,
                client=client,
                model=model,
                checkpointer=checkpointer
            )

            # Retrieve the latest checkpoint.

            previous_state = agent.get_state(
                config
            ).values or {}

            previous_messages = previous_state.get(
                "messages",
                []
            )

            # If the previous request failed or was
            # interrupted, do not carry an unfinished
            # user turn into the next request.

            history = trim_history(
                previous_messages
            )

            while history and history[-1]["role"] == "user":
                history.pop()

            messages = [
                {
                    "role": "system",
                    "content": MEMORY_SYSTEM_PROMPT
                },
                *history,
                {
                    "role": "user",
                    "content": message
                }
            ]

            # Reset transient graph execution values
            # for each new user request.

            initial_state = {
                "messages": messages,
                "pending_calls": [],
                "tool_trace": [],
                "node_trace": [],
                "rounds": 0,
                "answer": "",
                "error": "",
                "retry_after_seconds": None
            }

            try:

                final_state = agent.invoke(
                    initial_state,
                    config=config
                )

            except GraphRecursionError:

                raise HTTPException(
                    status_code=502,
                    detail="Graph recursion limit reached"
                )

            if final_state.get("error"):
                if final_state["error"] == RATE_LIMIT_DETAIL:
                    raise rate_limit_http(final_state.get("retry_after_seconds"))

                raise HTTPException(
                    status_code=502,
                    detail=final_state["error"]
                )

            conversation = get_conversation_messages(
                final_state["messages"]
            )

            return {
                "session_id": session_id,
                "answer": final_state["answer"],
                "memory_used": bool(history),
                "previous_messages_used": len(
                    history
                ),
                "conversation_turns": sum(
                    item["role"] == "user"
                    for item in conversation
                ),
                "tool_trace": final_state[
                    "tool_trace"
                ],
                "node_trace": final_state[
                    "node_trace"
                ],
                "tool_call_count": len(
                    final_state["tool_trace"]
                ),
                "rounds": final_state["rounds"],
                "order_created": False,
                "orchestrator": "LangGraph",
                "memory_backend": "SQLite"
            }


# =====================================
# RETRIEVE SESSION HISTORY
# =====================================

def get_session_history(
    session_id,
    memory_db=MEMORY_DB
):

    session_id = normalize_session_id(
        session_id
    )

    config = session_config(session_id)

    with SESSION_LOCK:

        with SqliteSaver.from_conn_string(
            str(memory_db)
        ) as checkpointer:

            checkpoint = checkpointer.get_tuple(
                config
            )

            if checkpoint is None:

                return {
                    "session_id": session_id,
                    "messages": [],
                    "message_count": 0
                }

            values = checkpoint.checkpoint.get(
                "channel_values",
                {}
            )

            history = get_conversation_messages(
                values.get("messages", [])
            )

            return {
                "session_id": session_id,
                "messages": history,
                "message_count": len(history)
            }


# =====================================
# DELETE SESSION MEMORY
# =====================================

def clear_session(
    session_id,
    memory_db=MEMORY_DB
):

    session_id = normalize_session_id(
        session_id
    )

    with SESSION_LOCK:

        with SqliteSaver.from_conn_string(
            str(memory_db)
        ) as checkpointer:

            checkpointer.delete_thread(
                session_id
            )

    return {
        "session_id": session_id,
        "cleared": True,
        "message": "Conversation memory cleared"
    }
