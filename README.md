# BuildSignal

Real-estate acquisition intelligence — a multi-tenant platform for sourcing,
underwriting, and tracking commercial real-estate deals. FastAPI backend,
React/Vite frontend, Postgres.

> **Status:** pilot. Security, auth, and CI are production-grade; track
> readiness in [docs/enterprise_readiness.md](docs/enterprise_readiness.md).
> Automated frontend gates (lint, typecheck, test, build, E2E) are green;
> manual QA in [VALIDATION.md](VALIDATION.md) §2 remains before user-facing release.

---

## Stack

| Layer | Tech |
|---|---|
| Backend | FastAPI (Python 3.11), SQLAlchemy 2, Alembic |
| Frontend | React 18 + Vite + TypeScript, shadcn/ui, TanStack Query |
| Database | Postgres in production; SQLite for local dev |
| Auth | JWT access + rotating refresh cookie, TOTP 2FA |
| Hosting | AWS App Runner + RDS + CloudFront, or Render |
| Errors | Sentry (backend + frontend) |

---

## Quickstart

Switching coding agents? Start with [AGENTS.md](AGENTS.md) and the
[current handoff](docs/agent-handoff.md). Run `make agent-status` for a read-only
local checkpoint. [Agent onboarding](docs/agent-onboarding.md) covers Codex,
Claude Code, Antigravity, Copilot, and a resume prompt for other tools.

Prerequisites: **Python 3.11**, a supported **Node.js** version matching
`package.json` (`^22.22.2 || ^24.15.0 || >=26.0.0`), and (optionally) a local Postgres.
Without `DATABASE_URL` the backend uses a SQLite file, so you can run entirely
locally with zero infra.

```bash
git clone <repo-url> && cd DealSignal
cp .env.example .env          # then edit — see notes below
```

### Backend (API on :8000)

The PostgreSQL driver builds from source and links to the system `libpq` and
OpenSSL libraries. Install a C compiler, PostgreSQL client headers, and `pg_config`
before installing Python dependencies, including when using SQLite locally:

```bash
# Ubuntu/Debian
sudo apt-get update
sudo apt-get install -y --no-install-recommends build-essential libpq-dev

# macOS with Homebrew (requires Xcode Command Line Tools for the compiler)
brew install libpq
export PATH="$(brew --prefix libpq)/bin:$PATH"
```

The production Docker build supplies these prerequisites and retains the managed
runtime libraries; no local PostgreSQL server is required just to build the driver.

```bash
python -m venv venv && source venv/bin/activate
python -m pip install --upgrade pip==26.3.1 setuptools==84.2.1 wheel==0.48.0
pip install -r requirements-runtime-constraints.txt -r requirements.txt

# Generate a dev signing secret and drop it into .env as SECRET_KEY:
python -c 'import secrets; print(secrets.token_urlsafe(32))'

alembic upgrade head          # create the schema (SQLite by default)
python seed.py                # optional: sample data
uvicorn app.main:app --reload --port 8000
```

API docs: <http://localhost:8000/docs> · health: <http://localhost:8000/health>

### Frontend (app on :8080)

```bash
npm install
npm run dev
```

The frontend talks to `http://localhost:8000` by default
(`VITE_API_BASE_URL`). All API routes are versioned under `/v1`. Production on
Vercel uses the checked-in same-origin `/v1` proxy so refresh cookies remain
first-party; set `VITE_API_SAME_ORIGIN=false` only on a host without that proxy.
Public authentication pages render immediately while session restoration runs,
so an API cold start cannot trap new users behind a loading screen.

### Production frontend (Vercel)

This repository is the canonical source for both the Build Signals frontend and
backend. Vercel builds the React/Vite application from the repository root
using `vercel.json` and publishes `dist/`. The same file proxies `/v1` to the
production FastAPI service, preventing the refresh token from becoming a
third-party cookie. The separate `deal-signal-terminal` repository is
superseded and receives no new product work. See
[`docs/adr/003-unified-product-repository.md`](docs/adr/003-unified-product-repository.md).

---

## Environment

`.env.example` is the source of truth and documents every variable. The ones
you actually need locally:

| Variable | Local default | Notes |
|---|---|---|
| `SECRET_KEY` | *(required)* | JWT signing key. Generate one; must be ≥32 chars in prod. |
| `DATABASE_URL` | unset → SQLite | `postgresql://…` in prod. |
| `ENVIRONMENT` | `development` | `production` turns on fail-fast config guards. |
| `SENTRY_DSN` | unset → off | Leave unset locally; Sentry is a no-op without it. |

In **production** the app *refuses to boot* on insecure config — a dev
`SECRET_KEY`, a SQLite `DATABASE_URL`, empty/`*` CORS, or `ALLOW_ANONYMOUS=true`.
That turns a misconfiguration into a loud crash instead of a silent breach.

---

## Testing

```bash
# Backend (test counts vary by checkout and PostgreSQL availability)
pytest -q

# Frontend unit (vitest)
npm run test

# Type-check the frontend (vite's build does NOT type-check)
npm run typecheck

# Load test (needs a running API; see loadtest/README.md)
pip install locust && locust -f loadtest/locustfile.py --host http://localhost:8000

# Browser E2E (use the supported Node version above; see e2e/README.md)
npm run e2e:install && npm run e2e
```

CI runs backend tests (incl. RLS + migration reversibility on real Postgres),
lint (ruff), an Alembic migration-drift check, a `pip-audit` CVE scan, and a
gitleaks secret scan on every push. See `.github/workflows/`.

Catch the lint/secret checks locally before you push:

```bash
pip install pre-commit && pre-commit install   # one time
pre-commit run --all-files                      # on demand
```

---

## Project layout

```
app/
  main.py            FastAPI app: middleware chain + router registration
  config.py          Env parsing + production fail-fast guards
  middleware/        auth context, rate limit, versioning, request-id, headers
  routes/            API endpoints (mounted under /v1)
  models/            SQLAlchemy models
  schemas/           Pydantic request/response models
  services/          business logic (security, audit, rate limiter, …)
  utils/             auth deps, org scoping, feature flags
alembic/versions/    database migrations (reversible; enforced in CI)
src/                 React frontend
scripts/             admin CLI, OpenAPI export
loadtest/  e2e/      load + browser test harnesses
docs/                runbooks and operational docs — see below
```

---

## Documentation

Workspace admins can use **AI Evaluations** at `/admin/evals` to create evidence-based
test datasets, run checks, compare versions, and enforce regression gates. See
[AI evaluation platform](docs/ai-evaluation-platform.md) for supported live workflows,
captured-output evaluation, metric limitations, and deployment instructions.

| Doc | What |
|---|---|
| [docs/runbooks/first-deploy.md](docs/runbooks/first-deploy.md) | One-time Render provisioning from scratch |
| [docs/runbooks/deploy-aws.md](docs/runbooks/deploy-aws.md) | AWS deploy (App Runner + RDS + CloudFront) |
| [docs/runbooks/deploy.md](docs/runbooks/deploy.md) | Routine deploy, smoke test, rollback |
| [docs/runbooks/incident-response.md](docs/runbooks/incident-response.md) | Sev levels, on-call, comms, postmortem |
| [docs/runbooks/password-recovery.md](docs/runbooks/password-recovery.md) | Private account recovery, email configuration and delivery verification |
| [docs/backups.md](docs/backups.md) | Backup & restore, RPO/RTO, DR drills |
| [docs/data-retention.md](docs/data-retention.md) | What we store, retention, right-to-erasure |
| [docs/rbac.md](docs/rbac.md) | Role matrix + per-endpoint access |
| [docs/secrets.md](docs/secrets.md) | Secret inventory, rotation, leaked-secret playbook |
| [docs/operations.md](docs/operations.md) | Env vars, CI overview |
| [docs/slo.md](docs/slo.md) | Service level objectives + error budget |
| [docs/enterprise_readiness.md](docs/enterprise_readiness.md) | Production readiness checklist (living tracker) |
| [docs/monitoring.md](docs/monitoring.md) | Dashboards, alerts, uptime setup |
| [docs/prompt-registry.md](docs/prompt-registry.md) | Tenant-scoped prompt versioning, preview, and activation boundaries |
| [docs/staging.md](docs/staging.md) | Staging environment policy |
| [docs/runbooks/staging-deploy.md](docs/runbooks/staging-deploy.md) | One-time Render staging blueprint setup |
| [infra/README.md](infra/README.md) | Uptime URL config + staging env hints |
| [docs/ops-log.md](docs/ops-log.md) | Ops drill and incident log |
| [docs/templates/postmortem.md](docs/templates/postmortem.md) | Postmortem template |
| [docs/accessibility.md](docs/accessibility.md) | Accessibility statement |
| [VALIDATION.md](VALIDATION.md) | Frontend release gate (automated + manual QA) |
| [CHANGELOG.md](CHANGELOG.md) | Release notes |
| [SECURITY.md](SECURITY.md) | Vulnerability disclosure |

---

## Deployment

**AWS (App Runner + RDS + CloudFront):** follow
[`docs/runbooks/deploy-aws.md`](docs/runbooks/deploy-aws.md) — the `Dockerfile`
image supports `serve`, `migrate`, and **`ingest`** (daily permit cron).

**Render:** [`render.yaml`](render.yaml) blueprint —
[`docs/runbooks/first-deploy.md`](docs/runbooks/first-deploy.md).

After deploy, enable daily ingestion — on AWS see
[deploy-aws.md §9](docs/runbooks/deploy-aws.md#9-daily-permit-ingestion-aws)
(ECS scheduled task or GitHub Actions). Read
[docs/runbooks/deploy.md](docs/runbooks/deploy.md) for routine ship, smoke test,
and rollback.

## Model routing

Configured model calls use the OpenAI SDK at `https://openrouter.ai/api/v1`.
Set `OPENROUTER_API_KEY`, `OPENROUTER_PRIMARY_MODEL`, and the ordered
`OPENROUTER_FALLBACK_MODELS` list as documented in `.env.example`.
`OPENROUTER_TIMEOUT_SECONDS` defaults to 30 and `OPENROUTER_MAX_RETRIES` to 2.
Scoring defaults to `SCORING_MODE=deterministic`; `llm` enables model scoring.
Without a key, enrichment and memos retain the existing local behavior.
The pure `evaluate_deal_score` function remains deterministic for evaluation workflows.
Score responses identify deterministic, llm, or deterministic_fallback execution.

Run `make bench` (or `python eval/bench.py`) to benchmark the editable models
in `eval/models.json` against `eval/golden.jsonl`. This spends API credits.
The deterministic score arm makes no API call. Checks use JSON fields and
literal substrings, with no LLM judge. Memo numeric grounding is diagnostic,
not a correctness guarantee. The 15-example sample is small and directional.

Generated `eval/results.csv`, `eval/results_full.jsonl`, and `eval/results.md`
are ignored until a fresh run is reviewed. No post-fix benchmark numbers are
published here. `make fallback-demo` demonstrates a simulated invalid-model
failure and also spends credits. Fallback improves availability, not correctness.

| Task | Primary | Fallback | Accuracy | API error rate | p50 / p95 | Cost / 1k |
|---|---|---|---|---|---|---|
| score | Pending rerun | Pending rerun | Pending | Pending | Pending | Pending |
| enrich | Pending rerun | Pending rerun | Pending | Pending | Pending | Pending |
| memo | Pending rerun | Pending rerun | Pending | Pending | Pending | Pending |

Choose each task's primary from measured accuracy, latency, and cost after the
rerun; no model recommendation is supported yet.

Offline verification (no provider calls):

```bash
OPENROUTER_API_KEY= python -m pytest -q
OPENROUTER_API_KEY= python -m pytest -m "not requires_db" -q
OPENROUTER_API_KEY= python -m pytest tests/test_llm_client.py tests/test_benchmark_harness.py tests/test_scoring_rubric.py tests/test_openrouter_route_failures.py -q
npm run typecheck
npm test
```

## Agent Orchestration

Local, opt-in foundations separate coding-agent task packets from read-only
research over a tenant-scoped saved-deal snapshot. The planner and research
dry-run are offline. The optional Agents SDK runtime has a separate environment
because its OpenAI 3.x dependency conflicts with the app's 1.55.3 pin.
The local dashboard/API now include an explicit research action, an isolated
worker and committed per-workspace attempt/audit controls. Defaults disable it;
staging/production are code-gated off. Attempt limits are not dollar budgets,
and findings are currently session-only. No production feature is enabled by installation. See
[agent orchestration](docs/agent-orchestration.md) for setup, limits, offline
verification and explicit paid-execution gates.

## License

See [LICENSE](LICENSE).

## Local public records verifier results

A synthetic local run passed 434 targeted tests in normal Python and the same 434
in optimized Python, with zero skips. On the same 2,000-record fixture, one and
five verifier processes produced identical reports: 1,398 accepted records, two
rejected source rows, two duplicate occurrences and 598 held candidates. No
production or live municipal data was accessed; monetary cost was not measured.
See [measured results, raw logs and limits](docs/harness-results.md).

The standalone candidate was rechecked against public `main`: the same 434 tests
passed in both Python modes, and an overlapping 154-test run measured 93% coverage
across the three new verifier modules. See the results document's publication
requalification for fresh source hashes and preserved historical receipts.
