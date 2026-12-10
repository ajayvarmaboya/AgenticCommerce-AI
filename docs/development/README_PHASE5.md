# AgenticCommerce AI — Phase 5

Local React + TypeScript shopping workspace, using the existing FastAPI / LangGraph backend. All orders are simulated. No actual payments, public deployment, user authentication or production security certification are included.

## Install on Windows CMD

Stop Uvicorn. In the existing backend directory, back up app.py (`copy app.py app_phase4_6_8.bak`). Extract this ZIP into that directory. It adds `catalog.py`, `test_catalog.py`, `frontend/`, and this README. It does not replace any existing Python modules. If you already have a frontend folder, back it up first. Add these lines once at the very bottom of app.py (zero indentation):

```python
from catalog import create_catalog_router
app.include_router(create_catalog_router(connect))
```

The original /search creates legacy proposals, so the new catalogue route reads product rows only. The existing `connect()` initializes the schema and seed data; the catalogue SELECT itself is read-only and no proposals/orders are created.

Verify and run backend regressions with legacy confirmation enabled (default) for compatibility:

```cmd
set "COMMERCE_DB="
set "COMMERCE_DISABLE_LEGACY_CONFIRM="
.venv\Scripts\python -m pytest test_catalog.py -v
.venv\Scripts\python -m pytest --collect-only -q
.venv\Scripts\python -m pytest -v --html=reports\phase5_backend_report.html --self-contained-html
```

Expected: one additional test, 184 total if the prior 183 are present. Before manual browser testing, use a disposable copy of the commerce database. Stop other processes accessing it before copying. The conversation-memory file remains the existing local memory database (separate conversation IDs); do not use real personal data in the demo.

```cmd
copy commerce.db commerce_phase5_demo.db
set "COMMERCE_DB=commerce_phase5_demo.db"
set "COMMERCE_DISABLE_LEGACY_CONFIRM=1"
set "GROQ_MODEL=openai/gpt-oss-20b"
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log
```

If commerce.db does not exist, skip copy; the demo DB will seed on initialization. Ensure Groq key is configured in this backend CMD only. Never put it in frontend `.env` or any `VITE_` variable. Open http://127.0.0.1:8000/docs and test GET /catalog.

In a second CMD:

```cmd
cd C:\Users\User1\Desktop\AgenticCommerce_AI_Starter\frontend
node -v
npm -v
npm install
npm test
npm run build
npm run dev
```

Node 22 LTS is recommended. Dependencies are pinned to known versions, not asserted to be latest. `npm install` creates the package-lock; commit that lockfile after verifying the build. Open http://127.0.0.1:5173. Vite proxies /api to FastAPI on 127.0.0.1:8000, stripping /api. No CORS changes needed for this local development topology. Preview uses the same local proxy, but a deployed static build requires a real same-origin reverse proxy and additional security work.

## Architecture

- `src/App.tsx`: React workspace, view navigation, persistent tab session, explicit user interactions, asynchronous state and errors.
- `src/domain.ts`: typed response contracts, filters, cart quantity updates and quote eligibility.
- `src/api.ts`: same-origin API transport with safe error metadata; no automatic mutation retries.
- `src/styles.css`: responsive navy/teal UI; locally drawn SVG category illustrations (not actual product photos).
- `tests/*.test.mjs`: Node test runner with compiled TypeScript domain and client tests, mocked fetch.
- `catalog.py`: read-only catalogue router; `test_catalog.py`: isolated SQLite/FastAPI contract and no-mutation test.

Conversation session and checkout session are separate. The checkout key is held in sessionStorage for local tab continuity, only sent in X-Checkout-Key on checkout requests, never sent to the model. This is not production authentication; browser scripts in the origin can access sessionStorage. Refresh reconstructs the current cart and order history, but not the last AI execution trace or pending quote. Use a new quote after refresh. Do not expose this service publicly. All approval checks in the UI are convenience checks; the backend remains authoritative. Chat retry is explicit, never automatic; a retried chat may result in another conversation turn. AI text is rendered as escaped plain text, not raw HTML. The catalogue comparison uses live names, prices and stock, not invented specifications. Budget optimization is provided by existing AI tools; no duplicate frontend optimizer. No test claims about browser UI or production readiness.

## Manual acceptance checks (local demo database)

1. Load workspace: backend ready and live products appear; no legacy proposals created by catalogue browsing.
2. Filter by category, name, budget and stock; compare 2–3 products; verify displayed data against GET /catalog.
3. Ask for headphones and a keyboard under ₹4,000 (assuming original seed inventory); verify ₹3,398 and ₹602 remaining. If stock has changed, compare to actual tool results instead.
4. Ask a follow-up referring to prior question; inspect memory behavior and Agent trace; check real node/tool counts and results.
5. New chat separates context; clear memory empties current history after confirmation; refresh restores the current conversation.
6. Add one wireless headphone and one keyboard (if in stock); verify server total ₹3,398 with original prices. Change quantities, remove item; verify no overselling and cart version increment.
7. Out-of-stock add disabled; ask for unavailable quantities; server remains authoritative.
8. Review checkout: quote and expiry shown, no order before approval. Cancel quote; cart remains and no order added.
9. Create another quote; change cart; old quote disappears and cannot be approved through UI.
10. Create quote and allow its five-minute TTL to expire; approval disabled; request fresh quote.
11. Explicitly approve a fresh quote once; verify order history, cleared cart, stock decrement and audit order_confirmed. Rapid double-click must not duplicate the order.
12. Test stale version via Swagger using the same demo session/key locally: change cart externally, then attempt UI edit; conflict displayed and cart refreshed. Never publish the key.
13. Stop backend before a read or chat request; verify error appears and reconnect works after restart. For uncertain checkout outcome, synchronize orders/cart before making a new approval. No automatic purchase retry.
14. Verify a 503 provider error shows request ID and Retry-After when present; do not deliberately exhaust quota to force it.
15. Resize to mobile (390px) and tablet (768px); verify buttons, navigation, scroll, cart and trace remain usable; keyboard navigation and focus states.
16. Restart app/refresh browser; verify session continuity in the same tab. Start new checkout session only after warning; previous records remain on server.

After demo, stop Uvicorn, reset `set "COMMERCE_DB="` and `set "COMMERCE_DISABLE_LEGACY_CONFIRM="`. Do not copy the demo DB over the original. Clear local tab storage when switching databases or use a fresh tab (not a duplicate) to avoid stale session IDs. Do not share keys or databases in screenshots/reports.

## Verification performed during preparation

28 TypeScript domain/API tests passed with global TypeScript and Node 22; one new isolated Python catalogue test passed. Registry DNS was unavailable, so npm dependency installation, full React type-check/build, browser rendering and full backend integration were not executed. The expected backend regression count is 184, not independently verified. Preserve prior reports and record local results. The previous live evaluation run contained a transient connection error; do not claim perfect AI reliability.
