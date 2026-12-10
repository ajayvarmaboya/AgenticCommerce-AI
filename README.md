# AgenticCommerce AI

**A full-stack agentic shopping assistant with a human-approved simulated checkout.**

AgenticCommerce AI combines natural-language product discovery, inventory-aware recommendations and budget optimization with a deterministic commerce backend. Instead of allowing an LLM to place orders, it separates read-only agent tools from a versioned checkout service that requires explicit user approval.

> Personal engineering portfolio project. All orders are simulated. No real payments, public deployment or production-readiness claim.

## Highlights

| Capability | Implementation |
| --- | --- |
| Agentic shopping | LangGraph multi-round tool orchestration with eight validated commerce tools |
| Conversation context | SQLite-backed conversation checkpoints |
| Shopping workspace | React, TypeScript, product filters, comparison, cart, orders, audit and agent traces |
| Checkout integrity | Expiring quotes, optimistic concurrency, transactional stock updates, idempotent confirmation |
| Reliability | Process-local provider pacing, bounded 429 retries, structured errors and request IDs |
| Recovery | Read-only synchronization after failed cart writes; explicit invalid-session recovery |
| Validation | 224 automated tests and 41 manual acceptance tests reported passing locally; additional isolated HTTP integration check passed |

## Architecture

```mermaid
flowchart LR
    U[User] --> UI[React + TypeScript]
    UI --> P[Vite API proxy]
    P --> A[FastAPI]
    A --> G[LangGraph agent]
    G --> R[LLM reliability layer]
    R --> L[Groq]
    G --> T[Read-only commerce tools]
    G --> M[(Conversation SQLite)]
    T --> D[(Commerce SQLite)]
    A --> C[Catalogue]
    C --> D
    A --> H[Checkout service]
    H --> D
```

The modern agent does not receive purchase tools. Checkout writes are handled by separate API routes, and order creation requires an explicit approval decision tied to a valid quote. See [architecture](docs/architecture.md) and [API reference](docs/api.md).

## Technology stack

- Backend: Python, FastAPI, Pydantic, SQLite, Uvicorn.
- AI: LangGraph, Groq SDK, SQLite checkpoint persistence.
- Frontend: React 19, TypeScript, Vite, Fetch API, CSS.
- Testing: pytest, Node.js test runner, isolated HTTP integration tests.

## Quick start (Windows CMD)

Prerequisites: Python with virtual environments, Node.js (22 recommended), npm and a Groq API key for live AI. Use the repository's reviewed requirements and npm lockfile. Exact Python compatibility and clean-clone reproducibility still require verification.

From the repository root:

```cmd
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
set "GROQ_API_KEY=YOUR_ACTUAL_KEY"
set "GROQ_MODEL=openai/gpt-oss-20b"
set "COMMERCE_DB=commerce_demo.db"
set "COMMERCE_MEMORY_DB=conversation_demo.db"
set "COMMERCE_DISABLE_LEGACY_CONFIRM=1"
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log
```

In a second CMD, from the repository root:

```cmd
cd frontend
npm ci
npm run dev
```

| Service | Local URL |
| --- | --- |
| Shopping workspace | http://127.0.0.1:5173 |
| Swagger API documentation | http://127.0.0.1:8000/docs |
| Readiness | http://127.0.0.1:8000/health/ready |

The backend initializes the demo catalogue when connecting to a new database. The frontend proxies `/api` requests to port 8000. Keep both servers running. `.env.example` documents configuration; the commands above set process environment variables explicitly. Do not expose the Groq key in frontend configuration or commit it.

## Demo walkthrough

1. Ask: “Recommend a headphone and keyboard combination within 4000 rupees.”
2. Inspect the returned answer and actual agent execution trace.
3. In the catalogue, add one Wireless headphones and one USB keyboard. With original seed prices and available stock, the total is ₹3,398.
4. Review the server-generated checkout quote and expiry.
5. Explicitly cancel or approve the simulated order. Inspect the order and audit views; approval updates inventory transactionally.

Actual model wording and current stock can vary. See [demo guide](docs/demo.md) for screenshots and recovery scenarios.


## Application Screenshots

### AI Shopping Assistant

Natural-language shopping recommendations grounded in
product catalogue data, pricing and inventory availability.

![AI Shopping Assistant](docs/ScreenShots/AI_assistant.png)

### Product Catalogue

Interactive product discovery with search, category filters,
price constraints and stock information.

![Product Catalogue](docs/ScreenShots/product catalogue.png)

### Product Comparison

Compare products using catalogue-backed pricing and
availability information.

![Product Comparison](docs/ScreenShots/product comparsion.png)

### Human-in-the-Loop Checkout

Server-authoritative checkout quotes with expiration,
explicit approval and cancellation controls.

![Human Approved Checkout](docs/ScreenShots/Human Approced Checkout.png)

### Orders and Audit History

Simulated order history and checkout lifecycle audit events.

![Orders and Audit](docs/ScreenShots/Orders and Audit.png)

### LangGraph Agent Execution Trace

Inspect actual model execution rounds, graph nodes,
tool calls, arguments and results.

![Agent Execution Trace](docs/ScreenShots/Agent Execution Trace.png)



###  Mobile Responsive Interface

Responsive shopping interface verified through browser
device emulation.

![Moblie Responsive Interface](docs/ScreenShots/Mobile Responsive Interface.png)

<p align="center">
  <img src="docs/screenshots/08-mobile.png"
       alt="Mobile Responsive Interface"
       width="350">
</p>

## Tests and build

Stop the demo backend before the regression run. From the root, use disposable database paths:

```cmd
if not exist reports mkdir reports
set "COMMERCE_DB=commerce_regression.db"
set "COMMERCE_MEMORY_DB=conversation_regression.db"
set "COMMERCE_DISABLE_LEGACY_CONFIRM=0"
.venv\Scripts\python -m pytest -v
cd frontend
npm ci
npm test
npm run build
cd ..
.venv\Scripts\python scripts\verify_checkout_recovery.py
```

Legacy confirmation is enabled only for compatibility tests. Restore the demo configuration (including `COMMERCE_DISABLE_LEGACY_CONFIRM=1`) before restarting the application. The isolated HTTP test uses its own temporary database and does not invoke Groq.

| Evidence | Result |
| --- | --- |
| Backend automated regression | 184 passed (local report by developer) |
| Frontend automated regression | 40 passed (local report by developer) |
| Manual acceptance | 41 passed (developer-confirmed; browser emulation for responsive layouts) |
| Isolated HTTP integration | 14 expected responses; all integrity assertions passed |
| Frontend production build | Successful (developer-confirmed) |

These are finite test results, not a guarantee of model accuracy, uptime or production throughput. See [testing evidence](docs/testing.md) for scope and limitations.

## Repository layout

```text
.
├── app.py                  # API entry point and legacy compatibility
├── agent.py                # Original planner-based agent
├── tool_agent.py           # Native tool calling
├── graph_agent.py          # Dynamic graph orchestration
├── memory_agent.py         # Conversation sessions and checkpoints
├── commerce_tools.py       # Commerce tool registry
├── advanced_tools.py       # Advanced commerce operations
├── checkout.py             # Versioned, transactional checkout
├── catalog.py              # Read-only catalogue
├── backend_quality.py      # Request/error and response guards
├── llm_reliability.py      # Provider pacing and retry policy
├── test_*.py               # Backend tests
├── frontend/               # React workspace and Node tests
├── scripts/                # Isolated HTTP recovery checks
├── docs/                   # Technical documentation
└── requirements.txt
```

## Security and limitations

- Local prototype; no full identity/authentication system or real payment processing.
- Checkout keys are hashed server-side but accessible to same-origin browser scripts via session storage. Conversation UUIDs are not authentication.
- Quotes do not reserve stock. Confirmation checks price, inventory and version again.
- Provider pacing is process-local. Non-429 failures are handled without automatic provider retries; live browser rate-limit recovery is not directly tested.
- Browser emulation is not physical-device certification. Model answers remain probabilistic.
- Public hosting requires authentication, authorization, abuse controls, TLS, persistent storage, operational safeguards and a deployment-specific security review.
- CI and clean-clone verification are planned, not claimed completed.

See [security and publication checklist](docs/repository-readiness.md).

## Author

Ajay Varma Boya — [GitHub profile](https://github.com/ajayvarmaboya).

License: not yet selected. No open-source license is asserted by this README.
