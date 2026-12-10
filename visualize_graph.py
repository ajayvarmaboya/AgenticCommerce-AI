from unittest.mock import Mock

from app import connect

from graph_agent import build_graph_agent


graph = build_graph_agent(
    connect=connect,
    client=Mock(),
    model="test-model"
)

mermaid = graph.get_graph().draw_mermaid()

print(mermaid)

with open(
    "graph_architecture.mmd",
    "w",
    encoding="utf-8"
) as file:

    file.write(mermaid)