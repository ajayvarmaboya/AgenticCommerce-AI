# Demonstration guide

Use the local demo configuration in the README and synthetic catalogue only. The initial seed contains Wireless headphones (₹2,499, stock 5), Premium headphones (₹3,999, stock 2), Budget headphones (₹1,499, stock 0), USB keyboard (₹899, stock 8). Existing databases may differ.

## Suggested demonstration (3–5 minutes)

1. Ask for a headphone and keyboard combination within ₹4,000. Show the actual model answer and trace.
2. Open the catalogue, filter by category or budget, compare products, add one headphone and one keyboard. Original seed total: ₹3,398.
3. Review a quote, explain expiration and explicit approval. Cancel first; optionally approve a separate simulated quote if stock permits.
4. Show orders and audit history. Explain that the modern AI tools cannot create orders.
5. Demonstrate responsive layout and explain version conflict recovery.

## Recovery scenarios

- Invalid session: use a disposable incognito tab, intentionally replace the stored checkout key with a synthetic invalid value, refresh, observe rejection, then explicitly recover. The AI conversation should remain available. Do not expose actual keys.
- Stale cart: use one frontend tab and Swagger with the same session credentials. Update the server cart externally at its current version, then attempt a frontend update without refreshing. Expect HTTP 409 followed by three reads. Review synchronized cart and retry explicitly.

## Screenshot checklist

Capture real screenshots in `docs/screenshots/`: `01-assistant.png`, `02-catalogue.png`, `03-comparison.png`, `04-checkout.png`, `05-orders-audit.png`, `06-agent-trace.png`, `07-conflict-recovery.png`, `08-mobile.png`. Review for credentials, private conversations, browser storage, identifiers and personal information before publication. No screenshots are included in this documentation package; add links to README only after files exist.
