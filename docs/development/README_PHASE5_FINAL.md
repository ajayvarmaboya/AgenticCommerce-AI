# Phase 5.11 — Frontend hardening and release readiness

This is a patch against the archived Phase 5 source, incorporating the two cart serialization regression fixes described during Test 16. No backend module, database, package version or stylesheet is replaced. If you have additional local edits, compare and merge the replacement files instead of overwriting them blindly.

## Install (Windows CMD)

Stop the frontend dev server. Back up `frontend/src`, `frontend/tests` and `frontend/tsconfig.test.json` outside the project folder (copy them using File Explorer). This preserves your current changes without copying node_modules. The ZIP itself is a small patch, not a replacement of the entire project. Alternatively copy just the six existing replacement files to a safe location. Extract it into the existing project root. It replaces `frontend/src/App.tsx`, `api.ts`, `domain.ts`, `frontend/tests/api.test.mjs`, `domain.test.mjs`, and `frontend/tsconfig.test.json`, and adds `frontend/src/recovery.ts`, `frontend/tests/recovery.test.mjs`, two isolated HTTP smoke-check scripts, this guide and Phase 6 draft documentation. It does not replace your npm lockfile, CSS, Vite config, app.py, checkout.py, quality_runner.py, reports or databases.

```cmd
cd frontend
npm test
npm run build
cd ..
.venv\Scripts\python scripts\verify_checkout_recovery.py
```

Expected: 40 Node tests and a separate successful isolated HTTP integration check. The latter requires Node, the compiled `.test-build` from npm test, FastAPI, Uvicorn, and your existing checkout.py/backend_quality.py/llm_reliability.py. It binds an ephemeral localhost port and uses a temporary SQLite fixture; no Groq key or running real application server is needed, and it neither calls a model nor creates an order. Do not count it as an extra pytest or Node unit test.

## Behaviour changes

- Exact 404 `Checkout session not found` and malformed stored checkout credentials trigger a checkout recovery banner. Neither a missing product nor a missing proposal is misclassified. Fresh tabs without a stored session still create an initial checkout session normally.
- A rejected saved session is not silently replaced. User can reconnect or explicitly confirm a new checkout session. Old server records remain; the old checkout credentials are replaced in this tab only after successful new session creation. The AI conversation uses independent storage and is restored even if checkout initialization fails. A new session does not recover inaccessible historical orders.
- The cart update sends only product_id and quantity. After a failed update the API helper fetches current cart, orders and audit history; it publishes a client snapshot only if all three reads succeed. These are separate reads, not a transactionally atomic backend snapshot. A stale request is not replayed automatically. After a network failure, a write's outcome may be unknown; review synchronized state.
- On failed checkout synchronization, controls are blocked and the pending quote is cleared. Unknown approval outcome requires a deliberate review of orders/cart before a fresh checkout. No automated purchase retries are introduced. A local UI is not a complete distributed exactly-once protocol.

## H1: invalid session recovery (use a disposable Incognito tab + demo databases)

1. Open the app in a fresh Incognito window while both servers run. Ask a harmless shopping question so this tab has its own conversation. Add an in-stock item, but do not approve an order. Note cart and conversation. In DevTools > Application > Session Storage, select the app origin.
2. In the Console type the following yourself. This changes ONLY the disposable tab's checkout credential; it does not change the database, existing order records, or the conversation entry. It does not print any credential.

```js
const saved = JSON.parse(sessionStorage.getItem('ac.checkout.v1') || 'null');
if (saved) sessionStorage.setItem('ac.checkout.v1', JSON.stringify({...saved, checkout_key: 'synthetic-invalid-key'}));
```

3. Reload. Verify the actual checkout GET requests return 404, recovery banner appears, cart changes/approval disabled, and catalogue/chat still usable. No replacement POST /checkout/sessions should occur just because of the rejected credential.
4. Click Recover with new checkout session, cancel the confirmation first, and verify no replacement session. Click again and confirm. Expect POST /checkout/sessions 201 and three successful GETs, empty valid cart, old conversation retained. Add an item. Do not approve an order. Close the disposable tab.
5. Optionally repeat in a fresh disposable tab with malformed stored data (`sessionStorage.setItem('ac.checkout.v1', 'malformed-test-data')`); after reload confirm the banner and explicit recovery, not silent replacement. Never paste storage values into chat or publish them.

## H2: frontend stale-version handling (one browser tab + Swagger)

This avoids the previous two-tab session mismatch.

1. Use a fresh disposable app tab and demo database, empty cart. Do not refresh it during steps 2–4. Open Swagger separately. In app DevTools > Application > Session Storage > app origin, locate `ac.checkout.v1`. Use its session_id and checkout_key privately in Swagger; never show/copy them into chat or screenshots. Do not create a new Swagger checkout session.
2. In Swagger GET /checkout/{sid}/cart using those credentials, confirm version N and empty items. The browser cart should also be empty. In Swagger PUT /checkout/{sid}/cart with the same credentials, set expected_version=N and items=[{"product_id":1,"quantity":1}]. Expect version N+1 and total 2499 (original prices, in-stock products).
3. Return to the original app tab without refreshing, open Network > Fetch/XHR, then click Add to cart for USB keyboard. The UI should send N, return 409 and make three GET requests to synchronize. Verify the existing headphones are displayed, cart total 2499, and error text includes `Cart version changed` and latest-cart guidance. It must not automatically replay the keyboard update.
4. Click Add to cart for USB keyboard once more. Expect version N+2, total 3398, both products. Verify no order or stock deduction. If the UI unexpectedly sends N+1 on the first attempt, the stale request was not reproduced; inspect Payload. If it sends N and receives 200, investigate backend. Do not label a browser test passed merely because the standalone smoke check passed.

## Final regression and evidence

Stop the normal backend before full pytest. Use a dedicated CMD and temporary regression database filenames (not original or demo data). Keep legacy confirmation enabled for the original tests. Inspect your current tests to confirm they use disposable paths and do not make paid provider calls. Preserve existing reports.

```cmd
if not exist reports mkdir reports
set "COMMERCE_DB=commerce_phase5_regression.db"
set "COMMERCE_MEMORY_DB=conversation_phase5_regression.db"
set "COMMERCE_DISABLE_LEGACY_CONFIRM=0"
.venv\Scripts\python -m pytest -v --html=reports\phase5_final_backend.html --self-contained-html
cd frontend
npm test > ..\reports\phase5_final_frontend.txt 2>&1
npm run build
cd ..
.venv\Scripts\python scripts\verify_checkout_recovery.py > reports\phase5_final_recovery_http.txt 2>&1
```

Expected counts if prior suites are unchanged: 184 backend + 40 frontend = 224 automated tests across two runners. The HTTP integration check is additional. No new Python pytest test was added. Re-enable COMMERCE_DISABLE_LEGACY_CONFIRM=1 and demo DB paths when restarting for manual acceptance. Do not copy the regression DB over an existing DB. Review and retain reports privately; publish only sanitized summaries.

## Phase 6 gate

Complete H1/H2, full regression, build, and confirm earlier Stage 1 and Tests 27–30 outcomes (not all individually reported). Live browser rate-limit behaviour is explicitly not tested; don't exhaust a quota to force it. Record it as simulated coverage only. See docs/testing.md for evidence distinctions, docs/architecture.md for diagrams, and docs/repository-readiness.md for local safety review. Merge `.gitignore.phase6` into the existing root `.gitignore`; do not overwrite unrelated rules. `README_PHASE6_DRAFT.md` can become README.md after actual clean-clone verification. No repository has been created, pushed or deployed by this patch.
