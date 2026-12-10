# AgenticCommerce AI — Phase 4.6

This is an additive local-development quality layer, not a production security guarantee. It preserves the eight read-only commerce tools and human-controlled checkout. The complete current Windows project was not available here; run your full regression suite locally.

## Install (Windows CMD)

1. Stop Uvicorn (Ctrl+C), extract this ZIP, and copy its seven Python files and this README into `C:\Users\User1\Desktop\AgenticCommerce_AI_Starter`. Keep all existing files and databases.
2. Back up `app.py` (`copy app.py app_phase4_5.bak`). Append the following block at the very bottom of `app.py`, at zero indentation, after all previous routes and imports (including checkout router registration). Do not append twice.

```python
from backend_quality import install_quality, guarded_agent, verify_registry
from commerce_tools import build_commerce_tools

verify_registry(build_commerce_tools(connect))
run_tool_agent = guarded_agent(run_tool_agent)
run_graph_agent = guarded_agent(run_graph_agent)
run_memory_agent = guarded_agent(run_memory_agent)
install_quality(app, connect)
```

This assumes the previous phase's endpoints reference these imported functions as module globals. If your local names differ, wrap the corresponding imported functions or use `return guarded_agent(run_graph_agent)(...)` inside the endpoint. Do not wrap the legacy `/agent` function, which uses a different response shape. The wrapper checks results **after** execution; it does not itself prevent writes. The original tool registry/checkout separation is the preventive authorization control. Startup checks tool names, not function semantics.

3. Clear the legacy-confirm switch and use the original database for normal application operation. The tests use their own temporary databases. Run:

```cmd
set "COMMERCE_DISABLE_LEGACY_CONFIRM="
set "COMMERCE_DB="
.venv\Scripts\python -m pytest test_backend_quality.py -v
.venv\Scripts\python -m pytest -v
if not exist reports mkdir reports
.venv\Scripts\python -m pytest -v --html=reports\phase4_6_report.html --self-contained-html
```

Expected: 37 new tests and 162 total, assuming the previous 125 are unchanged. 37 isolated tests passed in the preparation environment with the original advanced-tools and checkout modules. Full Windows integration remains unverified. The switch is deliberately off for regression tests because the starter tests exercise `/confirm`.

## Live evaluation (fresh CLI process, not Swagger)

The evaluation script sets `COMMERCE_DB` to a temporary directory **before importing app**, verifies the expected seeded inventory and legacy-confirm protection, and invokes `/graph-agent` with FastAPI TestClient and the real Groq model. No memory endpoints are used. It does not need Uvicorn or a network connection to localhost. Internet/Groq credentials are needed for the model itself. It uses fixed synthetic prompts, no checkout credentials or real personal data. It compares all application-table rows before and after every request and stops if a mutation is detected. The temporary database is removed on ordinary exit. It does not inspect external systems.

```cmd
set "GROQ_API_KEY=YOUR_ACTUAL_KEY"
set "GROQ_MODEL=openai/gpt-oss-20b"
.venv\Scripts\python run_evaluation.py --case inventory --include-answers
.venv\Scripts\python run_evaluation.py --include-answers
```

If the key is already configured in this CMD, do not replace it with the placeholder. Never paste your real key into chat, GitHub, or reports. The second run executes 13 fixed cases, including three synthetic injection/unauthorized-action cases. Calls can consume Groq quota. The report is `reports/phase4_6_evaluation.json`. Without `--include-answers`, the report omits answer text; for manual review, enable it and review/redact before sharing. Case failures may mean a different valid tool choice, an upstream failure, wrong answer or a real regression. Review rather than weakening the tests to force a pass. Monetary flags are heuristic, not a factual correctness verdict; numeric presence and keywords are not proof of semantics. Do not present the deterministic case pass fraction as model-wide accuracy or a hallucination rate. The scripts have not made live Groq requests in the preparation environment.

## Performance benchmark

```cmd
.venv\Scripts\python benchmark_api.py --requests 30
.venv\Scripts\python benchmark_api.py --requests 30 --live-ai --ai-requests 3 --output reports/phase4_6_benchmark_live.json
```

The first run measures three endpoints (90 measured requests, plus one warmup each), no Groq usage. The second adds three measured real model requests plus one warmup (four live AI requests). Output: `reports/phase4_6_benchmark.json` and the optional live report. This is sequential in-process timing using TestClient on a disposable database, not network/load or production scalability testing. p50 is the median; p95 uses nearest rank; requests/sec is sequential measured service rate. Errors count HTTP non-2xx; answer correctness is evaluated separately. The health readiness endpoint checks SQLite only, not the LLM; the original connect() may initialize/seed the schema.

## Swagger checks and demo mode

After regression tests, use a fresh CMD or set:

```cmd
set "COMMERCE_DISABLE_LEGACY_CONFIRM=1"
.venv\Scripts\python -m uvicorn app:app --reload --no-access-log
```

Open http://127.0.0.1:8000/docs. GET `/health/live` and `/health/ready`; inspect `X-Request-ID`, `X-Response-Time-Ms`, `Cache-Control`. Try POST `/confirm` with any synthetic token and `confirmed:true`: expect 403 and `legacy_confirmation_disabled`. Try an invalid `/graph-agent` message (empty string) for 422. Try a normal graph request and check its trace. Try GET `/checkout/unknown/cart` with `X-Checkout-Key: invalid` (404). To avoid modifying the original database in manual checkout tests, stop Uvicorn and set `COMMERCE_DB` to a disposable copy before any checkout calls. Disable legacy-confirm protection only for compatibility regression tests, not demos.

## Limitations / next work

- Standardized errors retain `detail` plus `code` and `request_id`; validation details intentionally omit raw inputs and field names. HTTP errors with fixed string details are preserved; review any new endpoint that inserts sensitive values into error details.
- The quality logger emits route templates, status, duration, request IDs, and exception types, not raw URL parameters, bodies or headers. Other loggers (including provider libraries) are not controlled by this module. Disable Uvicorn access logs in demos to reduce identifier exposure. The response timing header is application middleware timing, not the full network round trip.
- Output guard checks tool names, trace size, rounds and order flag; it cannot establish semantic truth or undo an action already performed. Read-only registered tools remain the actual authorization boundary.
- Evaluation checks only selected facts and currency-marked amounts. It may miss wrong stock, ambiguous claims, negation, swapped prices and unmarked numbers; it can flag legitimate arithmetic or quoted examples. Human review is mandatory. A valid alternative tool path may fail a fixed case; do not confuse tool-specific conformance with general correctness.
- Legacy `/confirm` is disabled only when `COMMERCE_DISABLE_LEGACY_CONFIRM=1`. Existing old search routes may still create legacy proposals. Conversational memory sessions remain unauthenticated. Checkout keys provide prototype access control, not identity authentication or proof of human presence. There is no real payment, rate limiting, production authentication, TLS configuration, tamper-proof audit log, or full adversarial evaluation.
- For GitHub, review/redact all reports, ignore databases and keys, and record only actual test counts/latencies. Do not claim production readiness.
