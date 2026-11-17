# Webhooks

Build Signals supports an event-delivery foundation for customer integrations that need push-based updates instead
of polling the Public API.

## Current Capability

Organization admins can configure webhook subscriptions with:

- A customer-owned HTTPS target URL.
- A validated event type allowlist.
- An optional secret reference, such as `vercel:BUILD_SIGNALS_WEBHOOK_SECRET`.
- Active or disabled status.

Safety rules enforced by the API and again at delivery time:

- Target URLs must be `https`, carry no embedded credentials, and resolve only to public addresses. The worker
  connects to the address it validated and does not follow redirects.
- Secret references must be `env:BUILD_SIGNALS_WEBHOOK_<NAME>` or `vercel:BUILD_SIGNALS_WEBHOOK_<NAME>`. References
  to any other environment variable are rejected and never resolved.
- If a subscription has a secret reference that cannot be resolved, the delivery is not sent. It records an error,
  retries on the normal schedule and dead-letters after the attempt limit. Payloads are never sent unsigned in
  place of signed.

Supported event types:

- `deal.created`
- `deal.updated`
- `signal.created`
- `assessment.revision.created`
- `assessment.review.created`
- `assessment.publication.created`
- `eval.run.completed`
- `eval.run.failed`

Product request handlers only queue delivery records. Outbound HTTP delivery runs through an explicit worker path,
which preserves user-facing latency and avoids turning customer endpoint downtime into application failures.

## Admin API

- `GET /v1/organizations/{org_id}/webhook-subscriptions`
- `POST /v1/organizations/{org_id}/webhook-subscriptions`
- `PATCH /v1/organizations/{org_id}/webhook-subscriptions/{subscription_id}`
- `GET /v1/organizations/{org_id}/webhook-deliveries`
- `GET /v1/organizations/{org_id}/webhook-delivery-summary`
- `GET /v1/organizations/{org_id}/webhook-dead-letters`
- `POST /v1/organizations/{org_id}/webhook-test-events`
- `POST /v1/organizations/{org_id}/webhook-deliveries/{delivery_id}/attempt`
- `POST /v1/organizations/{org_id}/webhook-deliveries/{delivery_id}/replay`
- `POST /v1/organizations/{org_id}/webhook-dead-letters/{delivery_id}/acknowledge`

Only organization admins can manage subscriptions or inspect deliveries. All records are organization-scoped and
covered by Postgres row-level security in production. Delivery listing supports operational filters for
`subscription_id`, `status`, worker `queue_status` (`due`, `scheduled`, `exhausted`), `event_type`, partial
`event_id`, `skip`, and bounded `limit` so support teams can
isolate one customer integration incident without exporting the full tenant history.

## Delivery Queue

`webhook_deliveries` stores one queued row per matching active subscription and event id. The idempotency key is
`organization_id + subscription_id + event_type + event_id`, so producers can safely retry enqueue calls without
duplicating customer notifications. When a matching delivery already exists, the enqueue service returns the existing
row and preserves the original payload evidence. Each row includes:

- Event type and event id.
- Delivery payload.
- Pending, delivered, or failed status.
- Optional worker lease owner and lease expiration for safe concurrent processing.
- Attempt count and next retry time.
- Last response code, response excerpt, and error message.

The queue is processed by a tenant-scoped worker that signs payloads using the configured secret reference, performs
bounded retries, and records success or failure without blocking the originating workflow.

`GET /v1/organizations/{org_id}/webhook-delivery-summary` provides an admin health rollup with total, pending,
delivered, failed, and dead-lettered deliveries, active/disabled subscription counts, failure rate, latest timestamps,
and the most recent error message. Use it as the dashboard source before drilling into individual delivery rows.
`GET /v1/organizations/{org_id}/webhook-queue` provides a read-only worker queue snapshot with pending, due-now,
scheduled, exhausted retry, and active lease counts plus the next scheduled retry and oldest due delivery timestamp.
The Settings console can also filter recent deliveries by subscription, status, event type, and event id so
operators can verify a specific customer endpoint after sending a test event or troubleshooting a failure. Each
delivery row exposes an expandable debug view with the delivery id, next retry timestamp, canonical payload, and
response excerpt when available.

### Queue Triage Runbook

Use the Settings queue snapshot as the first-line diagnostic before replaying deliveries or changing customer
subscriptions:

- `Due now > 0` and `In flight = 0`: deliveries are eligible but no worker has claimed them. Check whether the
  scheduler or worker process is running for the organization, then run `scripts/process_webhooks.py` for that tenant.
- `Due now > 0` and `In flight > 0`: workers have claimed deliveries. Wait for the current lease window or inspect
  recent delivery attempts before replaying, so support does not double-send customer notifications.
- `Scheduled retry > 0`: failures are backing off normally. Use the next retry timestamp to decide whether to wait or
  manually attempt a fixed receiver.
- `Exhausted > 0`: deliveries reached the attempt ceiling. Review response excerpts, confirm the customer endpoint is
  healthy, then replay only the deliveries that should be retried.
- `Dead letters > 0`: triage is complete enough to acknowledge evidence, but acknowledgement is not recovery. Replay
  remains the recovery action after the receiving system is fixed.

Escalate to engineering when due deliveries remain unclaimed after a worker run, active leases do not clear after the
configured lease window, or response excerpts indicate signing, payload shape, or tenant-scoping errors.

## Delivery Attempts

The delivery service posts a canonical JSON body containing `event_id`, `event_type`, `delivery_id`,
`organization_id`, and the event `payload`. Delivery attempts send:

- `X-Build-Signals-Delivery`
- `X-Build-Signals-Event`
- `X-Build-Signals-Timestamp`
- `X-Build-Signals-Signature` when the subscription has a resolvable secret reference

The signature is `v1=` plus an HMAC-SHA256 digest over `{timestamp}.{canonical_body}`. Secret references are
resolved from deployment environment variables when they use `env:NAME` or `vercel:NAME`; raw signing secrets are
not stored in the subscription row.

Admins can trigger an immediate attempt for a pending delivery from the Settings drilldown or by calling
`POST /v1/organizations/{org_id}/webhook-deliveries/{delivery_id}/attempt`. 2xx responses mark a delivery as
`delivered`. Non-2xx responses and network errors leave the row `pending` with a bounded response excerpt, error
message, incremented attempt count, and an exponential retry timestamp. Disabled subscriptions fail pending
deliveries instead of posting to stale customer endpoints.

Admins can replay a failed or pending delivery after the customer fixes their receiving endpoint. Replay clears the
current response/error fields and makes the row immediately eligible for the worker while preserving the original
payload and attempt count. Delivered webhooks cannot be replayed.

## Test Events

Admins can queue a synthetic test payload from the Settings console or by calling
`POST /v1/organizations/{org_id}/webhook-test-events`. The request accepts an event type, event id, arbitrary
payload, and optional `subscription_id`. Build Signals creates one pending delivery for each active matching
subscription, or only the targeted active subscription when `subscription_id` is present, then records an audit event
with the queued delivery count.

Use test events immediately after creating a customer endpoint to validate routing, signing headers, receiver
availability, and downstream observability before relying on production events. A zero-delivery response means no
active endpoint currently subscribes to that event type, or the targeted endpoint is disabled or not subscribed to
that event.

## Dead Letters

Failed deliveries are the webhook dead-letter queue. Admins can list them with
`GET /v1/organizations/{org_id}/webhook-dead-letters` and acknowledge triage with
`POST /v1/organizations/{org_id}/webhook-dead-letters/{delivery_id}/acknowledge`. Acknowledgement writes an audit log
with an optional note; it does not mutate the delivery payload, status, response excerpt, or error evidence. Replay is
the recovery action when the customer receiver is ready for another attempt.

## Worker Runner

Run due deliveries for one organization with:

```bash
python scripts/process_webhooks.py --organization-id <org-id> --worker-id webhook-worker-a --limit 25 --max-attempts 8 --timeout-seconds 10
```

The runner prints a JSON summary:

```json
{"attempted": 3, "delivered": 2, "delivery_ids": ["..."], "failed": 0, "pending": 1}
```

The worker is intentionally organization-scoped because production Postgres row-level security is tenant scoped.
Schedulers should run it per enrolled customer workspace. Admins can inspect the read-only worker queue snapshot in
Settings before running the worker; the snapshot does not send customer traffic. Safe defaults:

- `--worker-id` should be stable per runner instance and is stored on short-lived leases.
- `--limit` accepts 1 to 250 deliveries per run.
- `--max-attempts` accepts 1 to 25 attempts before a still-pending delivery is marked failed.
- `--lease-seconds` accepts 30 to 3600 seconds before another worker can reclaim abandoned work.
- `--timeout-seconds` accepts 1 to 60 seconds per target request.

Before posting outbound HTTP, the runner leases due rows using `lease_owner` and `lease_expires_at`. Active leases
prevent another worker from selecting the same delivery, while expired leases are reclaimed automatically. Each
attempt clears the lease whether the delivery succeeds, fails permanently, or schedules a retry.

For Vercel Cron or another scheduler, store signing material in deployment secrets, point subscription
`secret_reference` values at those names, and invoke the runner on the desired cadence.

## Scaling Path

For 1 million opportunities, webhook delivery should move from the tenant-scoped runner to a dedicated worker pool
backed by leased queue reads, dead-letter retention, and per-customer concurrency limits. The current idempotency key,
lease columns, and queue table shape already support those additions without changing customer-facing subscription APIs.
