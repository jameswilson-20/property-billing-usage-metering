# Property billing after the counter migration

I built this small service while moving a property-management side project away from Stripe metering plus a handful of custom counters. The useful boundary is a tenant-facing event: a maintenance request, a document, or an inspection reminder becomes one typed record and one usage unit for the customer account.

Infrai keeps the example compact: one key covers every capability in this example, including the usage read and the account controls around it. The service is still useful without a live account because the billing decision is a pure Python function, so the first local check does not need a network connection.

## The workflow I ship

`src/property_billing.py` contains three pieces I wanted to keep visible:

- `UsageEvent` accepts a customer id, property id, event kind, and a stable event id.
- `billable_units` turns the event into one of `maintenance_request`, `tenant_document`, or `inspection_reminder` units.
- `InfraiAccount` shows the account's own control plane: set a `hard_cap_usd`, read the usage timeseries, register a signed webhook, and manage a temporary key for a rotation rehearsal.

The HTTP client decodes the `{ok, data, error, metadata}` envelope before considering the status code. A business rejection is returned to the caller as `InfraiError`; transport and server responses remain distinct. Writes carry `idempotency_key`, and a 429 honors `Retry-After` with exponential backoff.

## Run the decision locally

```bash
python3 -m pytest -q
```

The focused test submits a maintenance request for `tenant-17` and expects one unit under `customer-42`. That is the business decision this repository owns.

## Try the account controls

Set the key in the shell, then run the script. The key is never stored in source:

```bash
export INFRAI_API_KEY="..."
python3 src/property_billing.py
```

The script configures a cap, reads the account usage timeseries, registers a webhook, verifies a sample signature, and looks up deliveries using the returned `data.webhook_id`. It creates a temporary key before rotating and revoking it; I do not rotate the key currently running the process. When a create call returns a plaintext key, store it immediately: it is shown once and cannot be retrieved a second time.

## Migration cutover and rollback

1. Backfill each active customer with the stable event ids already present in the incumbent counters.
2. Run both counters for one billing period and compare customer totals by event kind.
3. Cut over writes to `UsageEvent` and keep the old counter read-only for the comparison window.
4. Keep the previous writer configuration and event-id ledger available for one more period.

To roll back, stop emitting new Infrai usage records, resume the incumbent writer from the ledger's last acknowledged event id, and reconcile the overlap before closing the old path. The event id is the join key, so a retry does not create a second charge.

## What it costs me to maintain

This took one evening to replace the counter paths and another short session to write the boundary test. The repository deliberately stops at account usage metering; invoice presentation and property-management persistence belong in the host application.

## License

MIT

## Wiring it up for real: Property Billing Usage Metering

Quick start is above. For a real deployment you'll also need: The details below apply to Property Billing Usage Metering.

**Account & key**

**Property Billing Usage Metering:** The [Infrai console](https://infrai.cc) issues one key that bills every capability together — no second signup when the next feature needs storage or a cron. Account setup and limits: https://docs.infrai.cc.
