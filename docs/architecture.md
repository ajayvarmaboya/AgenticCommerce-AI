# Architecture — AgenticCommerce AI

Local full-stack portfolio prototype. All purchase records are simulated; no real payments.

```mermaid
flowchart TD
    UI[React + TypeScript shopping workspace] --> P[Vite local API proxy]
    P --> API[FastAPI]
    API --> CAT[Read-only catalogue endpoint]
    API --> MEM[Conversation / memory agent]
    API --> CH[Human-approved checkout router]
    MEM --> LG[LangGraph orchestrator]
    LG --> REL[Process-local pacing and bounded 429 retries]
    REL --> LLM[Groq model]
    LG --> T[8 commerce tools]
    T --> DB[(Commerce SQLite)]
    CAT --> DB
    CH --> DB
    LG --> M[(SQLite conversation checkpoints)]
```

## Graph execution

```mermaid
flowchart TD
    A[User request + retained context] --> B[call_model]
    B --> C{Tool calls?}
    C -->|Relevant tool requests| D[Validate allowlist and arguments]
    D --> E[Execute read-only commerce tools]
    E --> B
    C -->|Final answer| F[finalize]
    B -->|Provider failure| G[handle_error]
    D -->|Execution limit| H[handle_limit]
    F --> I[Response envelope checks]
    I --> J[Answer + tool and node trace]
```

Modern registry names: `search_products`, `check_inventory`, `recommend_product`, `compare_products`, `optimize_budget`, `rank_products`, `suggest_alternatives`, `calculate_cart_total`. Tool traces show observed tool arguments/results and graph nodes, not hidden reasoning. Max model rounds 5 and tool calls 10; the provider retry budget operates within a logical model call.

## Checkout sequence

```mermaid
sequenceDiagram
    participant U as User / React
    participant A as Checkout API
    participant DB as SQLite
    U->>A: PUT cart (expected_version, writable items)
    A->>DB: Validate version; store new cart
    DB-->>A: New version
    A-->>U: Cart quote
    U->>A: POST proposal
    A-->>U: Exact quote with expiry
    U->>A: POST decision (explicit boolean)
    A->>DB: Validate session, quote, version, price and stock
    alt Valid approval
        DB-->>A: Atomic inventory/order/audit updates
        A-->>U: Simulated order
    else Cancelled or invalid
        A-->>U: Cancel result or controlled error
    end
```

The quote has a five-minute validity period, not a stock reservation. The backend checks the approved quote again and uses a unique proposal ID for order idempotency. Checkout and conversation are distinct namespaces; no AI tool is authorized to call the checkout decision route. Cart version checks protect against lost updates. The frontend synchronizes after conflicts without replaying writes. All three reads must succeed before publishing the refreshed UI snapshot; these separate requests are not a single atomic database snapshot.

## Storage

- `products`: ID, category, price in INR, current inventory.
- Legacy `proposals`/`orders`: original demonstration flow, not the modern checkout session flow.
- `checkout_sessions`: hashed session key, cart JSON and version.
- `checkout_proposals`: session, quote, version, expiry and status.
- `checkout_orders`: unique proposal, quote and timestamp.
- `checkout_audit`: session-scoped event history (not tamper-proof).
- Separate SQLite conversation checkpoints for retained LangGraph context.

The local service uses one process for reliability pacing and memory coordination. It is not distributed, publicly authenticated or production-ready.
