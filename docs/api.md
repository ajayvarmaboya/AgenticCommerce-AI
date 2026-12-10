# API reference

Local base URL: `http://127.0.0.1:8000`. Interactive OpenAPI reference: `/docs`. Browser requests use the Vite `/api` prefix, which is stripped by the proxy. The local runtime OpenAPI schema is authoritative if it differs from this guide.

## Modern endpoints

| Method | Path | Input / purpose |
| --- | --- | --- |
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | Database readiness; not provider authentication |
| GET | `/catalog` | Product list and currency |
| POST | `/sessions` | Create conversation session |
| POST | `/memory-agent` | `session_id`, `message`; answer and trace |
| GET | `/sessions/{session_id}/history` | Read conversation history |
| DELETE | `/sessions/{session_id}` | Clear conversation session |
| POST | `/tool-agent` | `message`; native tool calling |
| POST | `/graph-agent` | `message`; graph orchestration |
| POST | `/checkout/sessions` | Create independent checkout session (201) |
| GET | `/checkout/{sid}/cart` | Current cart/version |
| PUT | `/checkout/{sid}/cart` | `expected_version`, `items` |
| POST | `/checkout/{sid}/proposals` | Generate quote (201) |
| POST | `/checkout/{sid}/proposals/{pid}/decision` | Explicit `approved` boolean |
| GET | `/checkout/{sid}/orders` | Session order history |
| GET | `/checkout/{sid}/audit` | Session audit events |

All checkout routes containing `{sid}` require the matching `X-Checkout-Key` header. Conversation and checkout credentials are separate. Do not paste real keys into documentation or logs.

## Example requests (Swagger)

Create a conversation using `POST /sessions`, then use the returned ID:

```json
{"session_id":"<conversation-id>","message":"Compare available headphones under 4000 rupees"}
```

Agent replies include `answer`, `tool_trace`, `node_trace`, `tool_call_count`, `rounds`, `order_created` and `orchestrator`. Trace data describes observed execution, not private model reasoning.

Create a checkout session with `POST /checkout/sessions`. Retain its returned ID and key privately. Read the current cart before updating it. For a new session at version zero:

```json
{"expected_version":0,"items":[{"product_id":1,"quantity":1},{"product_id":4,"quantity":1}]}
```

Only `product_id` and `quantity` are writable item fields. Maximum 20 input entries, quantity 1–10 per product (including aggregated duplicate entries). A successful write returns the next version and server-calculated quote, including `total` and `currency`.

Create a proposal, then submit a decision to its ID:

```json
{"approved":false}
```

This cancels the proposal. `true` explicitly requests simulated confirmation. Quote expiry is 300 seconds. Approval checks quote validity, cart version, price and stock inside a transaction; repeated confirmation of an already confirmed proposal returns the existing order.

## Error handling

| Status | Typical meaning |
| --- | --- |
| 404 | Unknown product/proposal or missing/rejected checkout session |
| 409 | Stale cart, invalid quote or inventory conflict |
| 422 | Invalid request schema |
| 502 | Controlled upstream failure |
| 503 | Provider rate-limit exhaustion or readiness failure |

Example stale version response:

```json
{"detail":"Cart version changed","code":"http_409","request_id":"example-request-id"}
```

Request IDs correlate with structured logs. A rate-limit response can include `Retry-After`. The frontend reads current state following rejected or uncertain cart writes; it does not replay the mutation automatically.

## Legacy compatibility

`POST /search`, `/chat`, `/agent`, `/confirm` are retained for original demonstrations/tests. Legacy search may create a proposal. Set `COMMERCE_DISABLE_LEGACY_CONFIRM=1` during the modern demo. The legacy planner is not covered by the modern SDK pacing layer. Do not treat legacy endpoints as a public production API.
