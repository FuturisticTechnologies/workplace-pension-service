# PayrollFuturistic

A UK-compliant, API-first Payroll SaaS platform by **Snovasys Software Solutions Ltd**.

Aligned with HMRC regulations for PAYE, National Insurance, RTI, statutory
payments, pension auto-enrolment and UK GDPR.

## Status

**Milestone 9 - Workplace Pensions and Enterprise Authentication**
(1 Nov 2026 - 30 Nov 2026)

Milestone 9 extends the tenant, employee, payroll ledger, PAYE, NI, RTI and
statutory-payment foundations with pension auto-enrolment, contribution
evidence, provider-neutral pension submissions, OIDC SSO and privileged MFA.
Milestone 8 extended the tenant, employee, payroll ledger, PAYE, NI and RTI
foundation with:

- Employer tenants with seeded Snovasys/Futuristic default tenant.
- Tenant-scoped employees with employee numbers, NI category and employment status.
- RBAC tables and bearer-token permission enforcement for M2 tenant, employee,
  contract and framework endpoints.
- Employment contracts with contract type, pay frequency, salary, hours and dates.
- Payroll framework catalog endpoint for pay frequencies, contract types, NI categories and roles.
- Transactional idempotency support for create endpoints through `Idempotency-Key`.
- Pay periods and calculated pay runs for weekly, fortnightly, four-weekly and
  monthly payroll cycles.
- Basic payroll engine for contract salary, manual earnings, manual deductions,
  gross pay, total deductions and net pay.
- Employee-level payroll run lines, line items and immutable hash-chain ledger
  evidence for each calculated run.
- PAYE tax-year reference data for the 2026 to 2027 UK tax year.
- Tax-code history with active, pending and superseded states for HMRC notices.
- PAYE calculations for standard allowance codes, BR, D0, D1, NT, 0T, emergency
  W1/M1/X basis and K-codes with the 50% pre-tax pay cap.
- Cumulative year-to-date PAYE calculation using previous run taxable pay and tax
  already deducted in the same tax year.
- Payroll run evidence now includes taxable pay, tax code, tax basis, PAYE tax,
  tax allowance, tax due to date and tax paid to date.
- National Insurance reference data for the 2026 to 2027 UK tax year, including
  Class 1 employee and employer thresholds.
- Expanded HMRC NI category catalog covering standard, reduced, deferred,
  under-21, apprentice, veteran, Freeport, Investment Zone, pension-age and
  exempt categories.
- Employee primary NI and employer secondary NI calculations with employee-level
  evidence, NIable pay, thresholds, due-to-date and paid-to-date values.
- Director NI support for annual and alternative methods, including final-period
  true-up evidence.
- Payroll run totals for employee NI, employer NI and employer payroll cost.
- Angular payroll run evidence views for historical runs, PAYE and NI detail,
  ledger entries and employer cost.
- Tenant HMRC gateway connection metadata with secret references rather than
  stored credentials.
- Employee RTI profile records for FPS identity, address, payroll ID, starter,
  hours and leaver/payment-after-leaving data.
- RTI readiness checks for tenant PAYE setup, calculated pay runs, ledger
  evidence, employee profiles, late reporting reasons and workplace postcode
  requirements for special NI categories.
- FPS XML/GovTalk envelope draft generation with deterministic payload hash,
  XML hash, IRmark-style evidence hash and redacted XML preview.
- EPS XML/GovTalk envelope draft generation for employer-period summaries,
  including no-payment periods, inactivity, employment allowance, CIS suffered,
  apprenticeship levy and statutory recovery/compensation YTD values.
- RTI correction drafts linked to the original FPS/EPS submission without
  overwriting the original evidence trail.
- Dry-run Transaction Engine submission flow, production submission guard,
  transmission attempts and append-only RTI status event history.
- RTI retry queue for transient submission failures, HMRC polling support and
  reconciliation records for expected-versus-confirmed liabilities.
- Encrypted database storage for full RTI XML envelopes, with redacted previews
  remaining the only API-visible XML evidence.
- Angular RTI submissions screen for gateway setup, profile completion,
  readiness checks, FPS/EPS drafts, dry-run submission, corrections, retry
  queue processing, HMRC polling and reconciliation evidence inspection.
- Versioned 2026/27 statutory payment rates for SSP, SMP and SPP with source,
  tax-year and rule-version evidence.
- Tenant-scoped statutory payment claims with SSP absence episodes, qualifying
  weekdays, SMP/SPP event data, evidence references and approval workflow.
- Eligibility checks for the 2026/27 SSP, SMP and SPP service, earnings, event
  and maximum-duration rules, with persisted calculation evidence.
- Approved statutory payments automatically flow into payroll gross, taxable
  and NI-able pay as SSP/SMP/SPP line items; by default they replace the
  corresponding contractual pay days with an auditable payroll offset.
- Tenant-configurable Small Employers' Relief applies the standard 92% or
  109% SMP/SPP recovery policy; SSP remains unrecoverable.
- Immutable statutory allocation hashes linking statutory calculations to the
  employee payroll line and pay-run ledger evidence.
- FPS statutory payment evidence and automatic SMP/SPP YTD recovery values for
  EPS drafts, while explicit M7 EPS values remain supported.
- Angular statutory payment claim, eligibility, approval and schedule workflow.
- Security headers for CSP, HSTS in production, frame protection, content sniffing
  protection and CSRF bootstrap/guard.
- Alembic migration `20260501_0002` with strict Postgres row-level security
  policies and forced tenant isolation, migration `20260601_0003` for M3 payroll
  tables and append-only ledger protection, and migration `20260701_0004` for
  PAYE reference data, tax-code history and M4 payroll tax fields, plus
  migration `20260801_0005` for M5 National Insurance references and evidence,
  migration `20260901_0006` for HMRC RTI/FPS data and audit evidence, and
  migration `20261001_0007` for EPS, corrections, retries and reconciliation,
  migrations `20261101_0008`, `20261103_0009` and `20261104_0010` for statutory
  rates, tax-year claims, absence episodes, payroll allocations, recovery policy
  and immutable allocation evidence.

See [`docs/`](./docs) for requirements, architecture, data model, HMRC compliance
notes, security/GDPR posture, API design and deployment guidance.

## Release Verification

The backend CI and Docker verification gate run against PostgreSQL rather than
silently using SQLite:

```bash
docker compose config --quiet
make backend-verify
```

See [`docs/13-release-readiness.md`](./docs/13-release-readiness.md) for the
HMRC, security, operational and client handover gates. Live HMRC transmission
remains disabled until production credentials, schema validation and UAT
evidence are approved.

Runtime settings are managed through the TOML templates in
[`backend/config`](./backend/config) and documented in
[`docs/15-configuration.md`](./docs/15-configuration.md). Copy a template to an
ignored TOML file and set `APP_CONFIG_FILE`; environment variables override TOML
values and should carry production secrets.

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Backend API | Python 3.12 + FastAPI | Async, typed, API-first, strong integration DX |
| ORM | SQLAlchemy 2.x + Alembic | Typed models and migration-driven schema |
| Frontend | Angular 21 standalone | Enterprise-grade, typed, component-driven UI |
| Database | PostgreSQL 16 | Strict types, numeric precision, RLS, JSONB audit/context |
| Cache / Jobs | Redis 7 | Session store, rate limit and background job foundation |
| Auth | OAuth2 + JWT | Standard, stateless, SSO-ready |
| Runtime | Docker Compose | One command brings up the local stack |
| CI | GitHub Actions | Backend, frontend and security pipelines |

## Quick Start

### Prerequisites

- Docker Desktop or Docker Engine + Compose v2
- Git
- Optional native development: Python 3.12, Node 20+, npm

### Run the Whole Stack

```bash
cp .env.example .env
docker compose up --build
```

Then open:

| Service | URL |
|---|---|
| Frontend | http://localhost:4200 |
| Backend API | http://localhost:8000 |
| OpenAPI docs | http://localhost:8000/docs |
| Health check | http://localhost:8000/api/v1/health |
| Postgres | localhost:5432, user `payroll` |

Development admin credentials are seeded automatically in non-production
environments after the database is available:

| Email | Password |
|---|---|
| `admin@payrollfuturistic.co.uk` | `Admin12345!` |

Stop with `Ctrl+C` and clean with:

```bash
docker compose down -v
```

### Run Only the Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
alembic upgrade head
uvicorn app.main:app --reload
```

For a lightweight native run without Postgres, set SQLite URLs in `backend/.env`:

```env
DATABASE_URL=sqlite+aiosqlite:///./payrollfuturistic-dev.db
DATABASE_URL_SYNC=sqlite:///./payrollfuturistic-dev.db
```

The app creates local SQLite tables and seeds the development admin in
non-production environments.

### Run Only the Frontend

```bash
cd frontend
npm ci --legacy-peer-deps
npm start
```

## Repository Layout

```text
PayrollFuturistic/
|-- backend/              FastAPI application, models, migrations, tests
|-- frontend/             Angular 21 standalone application
|-- docs/                 Architecture, requirements, compliance, API
|-- infra/                Database init scripts and local dev infra
|-- .github/workflows/    CI pipelines
|-- docker-compose.yml    Local orchestration
|-- Makefile              Developer shortcuts
`-- .env.example          Template environment variables
```

## Useful API Calls

```bash
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/meta/milestone
curl http://localhost:8000/api/v1/tenants
curl http://localhost:8000/api/v1/framework
curl http://localhost:8000/api/v1/pay-runs
curl http://localhost:8000/api/v1/rti/submissions
```

Create endpoints accept idempotency:

```bash
curl -X POST http://localhost:8000/api/v1/employees \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: demo-employee-001" \
  -d "{\"first_name\":\"Jane\",\"last_name\":\"Doe\",\"email\":\"jane@example.com\",\"national_insurance_number\":\"AB123456C\",\"tax_code\":\"1257L\",\"employment_start_date\":\"2026-05-01\"}"
```

Create a basic payroll run after at least one active employee has a matching
primary employment contract:

```bash
curl -X POST http://localhost:8000/api/v1/pay-runs \
  -H "Authorization: Bearer <access_token>" \
  -H "X-Tenant-ID: <tenant_id>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: demo-pay-run-001" \
  -d "{\"tax_year\":2026,\"period_number\":6,\"pay_frequency\":\"monthly\",\"period_start\":\"2026-06-01\",\"period_end\":\"2026-06-30\",\"payment_date\":\"2026-06-30\",\"adjustments\":[]}"
```

Create an FPS draft after the employee RTI profile is complete:

```bash
curl -X POST http://localhost:8000/api/v1/rti/fps/pay-runs/<pay_run_id>/draft \
  -H "Authorization: Bearer <access_token>" \
  -H "X-Tenant-ID: <tenant_id>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: demo-fps-draft-001" \
  -d "{\"environment\":\"sandbox\",\"force_replace_draft\":true}"
```

## Compliance & Security

- HMRC: PAYE, NI, RTI FPS/EPS, P60, P45 and tax-code handling are tracked in
  [`docs/05-hmrc-compliance.md`](./docs/05-hmrc-compliance.md).
- UK GDPR: data minimisation, RBAC, RLS, auditability and security headers are
  tracked in [`docs/04-security-gdpr.md`](./docs/04-security-gdpr.md).
- Payroll framework: tenants, employee structure, contracts and pay frequency
  setup are tracked in [`docs/03-data-model.md`](./docs/03-data-model.md).

## License

Proprietary (c) 2026 Snovasys Software Solutions Ltd. All rights reserved.
