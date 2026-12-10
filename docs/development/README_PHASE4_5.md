# Phase 4.5 — Human-approved simulated checkout

Copy checkout.py and test_checkout.py into the existing project root. Back up app.py and commerce.db with the server stopped. No extra dependencies. At the end of app.py (module scope, after connect is defined), add:

```python
from checkout import create_checkout_router
app.include_router(create_checkout_router(connect))
```

Do not register checkout operations as AI tools or put checkout keys in LLM messages. The original /confirm remains a legacy single-item simulated checkout; the new endpoints use separate checkout_* tables and share the products table. Use new checkout endpoints for new UI work. Checkout sessions are separate from conversation sessions, with a random secret provided once. This is local prototype access control, not identity authentication.

Windows CMD:

```cmd
.venv\Scripts\python -m pytest test_checkout.py -v
.venv\Scripts\python -m pytest -v
if not exist reports mkdir reports
.venv\Scripts\python -m pytest -v --html=reports\phase4_5_report.html --self-contained-html
.venv\Scripts\python -m uvicorn app:app --reload
```

28 isolated tests passed in the authoring environment; expected full suite 125 if 97 existing tests remain. No live Groq calls in the new tests. Visit http://127.0.0.1:8000/docs. Create POST /checkout/sessions; retain session_id and checkout_key locally. For each other checkout endpoint enter sid and X-Checkout-Key header separately. PUT /checkout/{sid}/cart replaces the cart; use current expected_version from GET cart. Example body:

```json
{"expected_version":0,"items":[{"product_id":1,"quantity":2},{"product_id":4,"quantity":1}]}
```

POST /checkout/{sid}/proposals creates a 300-second quote, superseding any prior pending quote. No stock reserved. POST /checkout/{sid}/proposals/{pid}/decision with {"approved":true} confirms the exact quoted basket if price, cart version and stock still match. {"approved":false} cancels. Successful approval clears the cart and increments its version. Repeating approval returns the same order. GET orders and audit use the same session key. Each new session starts at version 0. Manual confirmations change local inventory; use a disposable test database when testing.

Limitations: simulated orders only; no payment, account identity, rate limiting, production deployment, or LangGraph interrupt/resume. A holder of the checkout key can approve programmatically; the frontend must present the quote and obtain explicit human action. No guarantee of physical human presence. Audit records successful events, not all denied attempts; not tamper-proof. SQLite serializes writers, and current implementation also locks reads via BEGIN IMMEDIATE for simplicity. Legacy checkout is not upgraded. No stock reservation. Do not expose publicly as-is.
