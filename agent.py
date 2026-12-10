from typing import TypedDict,Any

from langgraph.graph import StateGraph,START,END
from pydantic import ValidationError

class AgentState(TypedDict,total=False):
    message:str
    intent:dict
    search_args:dict
    clarification:str
    result:dict
    response:dict
    trace:list[str]

def build_agent(planner,search_tool,search_schema):
    def understand_intent(state: AgentState):
        intent = planner(state["message"])

        return {
            "intent": intent,
            "trace": ["understand_intent"]
        }

    def validate_intent(state: AgentState):
        intent = state["intent"]

        trace = state["trace"] + [
            "validate_intent"
        ]

        if not isinstance(intent, dict):
            return {
                "clarification": "Please clarify your request.",
                "trace": trace
            }

        if "clarify" in intent:
            return {
                "clarification": str(intent["clarify"]),
                "trace": trace
            }

        try:
            args = search_schema.model_validate(intent)

            if args.category.lower() not in {
                "headphones", "keyboard"
            }:
                return {
                    "clarification":
                        "Currently we support headphones "
                        "and keyboards.",
                    "trace": trace
                }

            return {
                "search_args": args.model_dump(),
                "trace": trace
            }

        except ValidationError:
            return {
                "clarification":
                    "Please provide a valid category, "
                    "budget and quantity.",
                "trace": trace
            }

    # Conditional routing

    def choose_next_node(state: AgentState):
        if state.get("clarification"):
            return "clarify"

        return "search_products"

    # Node 3: Execute the commerce search tool

    def search_products(state: AgentState):
        args = search_schema.model_validate(
            state["search_args"]
        )

        result = search_tool(args)

        return {
            "result": result,
            "trace": state["trace"] + [
                "search_products"
            ]
        }

    # Node 4: Validate results and prepare response

    def validate_results(state: AgentState):
        result = state["result"]
        proposal = result.get("proposal")

        if proposal:
            proposal = {
                **proposal,
                "requires_confirmation": True
            }

        response = {
            "products": result.get("products", []),
            "proposal": proposal
        }

        trace = state["trace"] + [
            "validate_results"
        ]

        response["agent_trace"] = trace

        return {
            "response": response,
            "trace": trace
        }

    # Node 5: Ask for clarification

    def clarify(state: AgentState):
        trace = state["trace"] + ["clarify"]

        return {
            "response": {
                "clarification": state["clarification"],
                "agent_trace": trace
            },
            "trace": trace
        }

    # 3. Create the graph

    graph = StateGraph(AgentState)

    graph.add_node(
        "understand_intent",
        understand_intent
    )

    graph.add_node(
        "validate_intent",
        validate_intent
    )

    graph.add_node(
        "search_products",
        search_products
    )

    graph.add_node(
        "validate_results",
        validate_results
    )

    graph.add_node(
        "clarify",
        clarify
    )

    # 4. Connect the nodes

    graph.add_edge(
        START,
        "understand_intent"
    )

    graph.add_edge(
        "understand_intent",
        "validate_intent"
    )

    graph.add_conditional_edges(
        "validate_intent",
        choose_next_node,
        {
            "clarify": "clarify",
            "search_products": "search_products"
        }
    )

    graph.add_edge(
        "search_products",
        "validate_results"
    )

    graph.add_edge("validate_results", END)

    graph.add_edge("clarify", END)

    return graph.compile()