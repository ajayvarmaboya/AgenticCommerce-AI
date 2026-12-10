# Phase 4.4 installation

Copy advanced_tools.py and test_advanced_tools.py into the existing project root. Do not replace your existing database or agent modules.

In commerce_tools.py add:

```python
from advanced_tools import build_advanced_tools, DESCRIPTIONS
```

Inside build_commerce_tools(connect), change the existing final `return {` (the three-tool registry, not an inner tool's return) to `registry = {`. Immediately after its closing brace, add at the same indentation:

```python
    registry.update(build_advanced_tools(connect))
    return registry
```

Inside create_tool_definitions(registry), immediately after the existing descriptions dictionary and before the loop, add:

```python
    descriptions.update(DESCRIPTIONS)
```

In tool_agent.py, immediately after the existing SYSTEM_PROMPT string, append:

```python
SYSTEM_PROMPT += """
Advanced tools:
- Use compare_products for known product IDs.
- Use optimize_budget for a TOTAL basket budget, not a unit budget.
- Use rank_products for explicit customer preferences; ask if unclear.
- Use suggest_alternatives for same-category alternatives.
- Use calculate_cart_total for exact totals and combined stock checks.
- Premium is a name label, not evidence of quality.
- Never describe an infeasible basket as affordable or reserved.
- Use fresh tool results for prices, stock and totals. These are estimates, not orders.
- No tool creates an order, changes prices, or reserves inventory.
"""
```

No new dependencies. Run in Windows CMD from project root:

```cmd
.venv\Scripts\python -m pytest test_advanced_tools.py -v
.venv\Scripts\python -m pytest -v
if not exist reports mkdir reports
.venv\Scripts\python -m pytest -v --html=reports\phase4_4_report.html --self-contained-html
.venv\Scripts\python -m uvicorn app:app --reload
```

Expected new tests: 26; expected total if all prior 71 tests remain present: 97. The 26 isolated tests were run in the assistant environment; local integration and live LLM behavior are not verified. The tests exercise validated tool functions directly, not the complete Groq/LangGraph integration. The original connection factory initializes the catalogue; advanced tools set query_only after obtaining a connection and issue only SELECT queries thereafter. The application is a local prototype.
