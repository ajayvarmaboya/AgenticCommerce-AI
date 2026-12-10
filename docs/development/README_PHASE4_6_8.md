# Phase 4.6.8 — Provider rate-limit recovery

Based on your uploaded seven source files. Replace exactly six existing Python files and add two new Python files. Do not replace app.py, quality_runner.py, evaluation.py, eval_cases.py, checkout.py, commerce_tools.py, advanced_tools.py, or existing tests. Keep the Windows cleanup correction already installed in quality_runner.py.

## Install (Windows CMD, from project root)

Stop Uvicorn. Make a backup of the six files being replaced before extraction. Extract the ZIP into the project root (flat archive). No new dependencies are introduced.

```
set "COMMERCE_DISABLE_LEGACY_CONFIRM="
set "COMMERCE_DB="
.venv\Scripts\python -c "import app; print('Phase 4.6.8 loaded')"
.venv\Scripts\python -m pytest test_llm_reliability.py -v
.venv\Scripts\python -m pytest --collect-only -q
.venv\Scripts\python -m pytest -v --html=reports\phase4_6_8_report.html --self-contained-html
```

Expected 21 new tests, 183 total if all previous 162 remain. Independently run here: 21 new + 37 previous quality + 28 checkout + 26 advanced tools = 112 passed. All replacement Python files compile. Full integration with Groq/LangGraph and the entire Windows regression suite still require local execution.

## Live testing

Confirm quota at https://console.groq.com/settings/limits. Do not expose your API key. Keep the existing model and use separate report paths so baseline reports are not overwritten.

```
set "GROQ_MODEL=openai/gpt-oss-20b"
.venv\Scripts\python run_evaluation.py --case missing_product --include-answers --output reports/phase4_6_8_missing_product.json
.venv\Scripts\python run_evaluation.py --include-answers --pause-seconds 15 --output reports/phase4_6_8_evaluation.json
.venv\Scripts\python benchmark_api.py --requests 30 --live-ai --ai-requests 20 --ai-pause-seconds 15 --output reports/phase4_6_8_benchmark_extended.json
```

Run the extended benchmark only when quota is available. If 503 provider_rate_limited appears, respect Retry-After and check quota rather than repeatedly restarting. 15-second CLI pauses are a conservative initial choice, not a guarantee against token/day limits. Each graph request can involve several model calls. Pauses between benchmark samples are excluded from reported measured latency and throughput; retry waits inside a request are included. Measured throughput is service time-based, not actual paced wall-clock throughput. Benchmark accepts 1–20 AI samples (previous limit was 10). Warmup status and failures are recorded. Non-success requests remain failures; no evaluation assertions weakened.

## Runtime policy

The three modern SDK-backed endpoints share a process-local pacer: 2.1 seconds minimum between scheduled model-call starts, at most two retries after 429, exponential backoff with jitter and provider Retry-After, and a 15-second intentional-wait budget per logical model call. Network inference and lock contention are not bounded by that wait budget. SDK automatic retries are disabled for these clients to avoid stacked retries. Other provider errors are not automatically retried by this patch and preserve the existing 502 handling. No graph rounds/tool limits changed. No purchase/checkout retry introduced. When retry budget is exhausted, the app returns HTTP 503, code provider_rate_limited, and Retry-After when available. Errors in CLI reports use safe allowlisted metadata instead of raw provider bodies.

Limitations: process-local, not distributed; no exact token quota tracking; the legacy urllib planner in app.py (/chat and /agent) is unchanged and not covered by this module. Injected test clients intentionally bypass the real SDK pacing wrapper; tests exercise ModelPacer directly and the HTTP error handler in isolation. This is not a guaranteed end-to-end latency bound or guaranteed live success. Existing app.py uses SQLite transaction context managers without explicit close in legacy routes; preserve your current cleanup fix and address connection ownership separately if needed.
