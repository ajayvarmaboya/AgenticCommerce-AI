# Testing and evidence

## Final local release results

| Suite | Result | Evidence status |
| --- | --- | --- |
| Backend pytest | 184 passed | Developer confirmed combined total; final raw HTML not reviewed here |
| Frontend Node tests | 40 passed | Developer confirmed; archived preparation run also passed |
| Manual acceptance | 41 passed | Developer confirmed all scenarios, including recovery retests |
| Isolated HTTP recovery | Passed | Supplied terminal log: 14 expected responses and successful database assertions |
| Production frontend build | Passed | Developer confirmed during Phase 6.1 |

224 automated passes plus 41 manual acceptance passes = 265 reported test cases. The isolated HTTP check is additional, not counted as 14 separate test cases. No CI status or coverage percentage is claimed.

## Coverage by feature

| Scope | Cases / behavior |
| --- | --- |
| Manual 1–10 | AI assistant, catalogue, inventory, comparison, budget, context and unauthorized order prevention |
| Manual 11–26 | Catalogue filters, cart, quote expiry/cancellation, approval, persistence |
| Manual 27–30 | Order details, audit sequence, session isolation, graph trace |
| Manual 31–36 | Tool arguments, multi-tool execution, disconnect/reconnect, stale version, provider errors |
| Manual 37–39 | Desktop, tablet and mobile browser emulation |
| Manual 40–41 | Invalid checkout session recovery and frontend stale-cart synchronization |
| Frontend automated | 20 domain, 10 API, 10 recovery tests |
| Backend automated | Ten test modules, including tools, graph, memory, checkout, quality, reliability and catalogue |

## HTTP recovery integration

The supplied local log records 1 HTTP 201, 11 HTTP 200, 1 expected HTTP 409 and 1 expected HTTP 404. Assertions confirmed preservation of the cart after conflict, read synchronization without retry, explicit retry with current version, no replacement session on rejected credentials, one session, zero proposals/orders and unchanged inventory. The temporary fixture uses a real FastAPI router and Node client, not a browser or live model.

## Reproduce

Use the README regression commands. Optional HTML report: `pytest -v --html=reports/phase5_final_backend.html --self-contained-html` (requires pytest-html). Save frontend and HTTP logs under ignored `reports/`. Never publish unreviewed raw logs. Re-run after source or dependency changes.

## Limits

- Live browser rate-limit behavior was not directly exercised; simulated tests cover the retry policy.
- Physical mobile devices, public deployment, CI and clean-clone verification remain outstanding.
- The earlier live evaluation passed 12 of 13 deterministic checks in one reported run, with one provider connection failure. This is not a model accuracy statistic or a guaranteed availability rate.
- Local integration timings are not production latency/load benchmarks.
