# 13 - Release Readiness Gate

This checklist is the release gate for handing the M1-M9 implementation to a
client or enabling a production payroll environment.

## Automated verification

Run from the repository root:

```bash
docker compose config --quiet
make backend-verify
```

On Windows, the equivalent full gate is:

```powershell
.\scripts\verify-release.ps1
```

Use `-SkipFrontend` only when the frontend gate has already been completed in
the same commit.

`backend-verify` runs the complete backend gate against PostgreSQL: migration
upgrade, dependency consistency, Python compilation, Ruff, mypy and pytest.
The M9 gate additionally verifies pension assessment/contribution evidence,
provider-submission idempotency and authentication security controls.
The GitHub Actions backend workflow runs the same checks against an ephemeral
PostgreSQL 16 service and refuses to fall back to SQLite.

Run the frontend gate separately:

```bash
cd frontend
npm ci --legacy-peer-deps
npm test -- --watch=false --browsers=ChromeHeadlessNoSandbox
npm run lint
npm run build -- --configuration production
```

The security workflow blocks on high-severity production dependency findings.
Development-tool advisories are reported separately because they are not shipped
to the browser runtime; they still require periodic maintenance.

## HMRC production gate

Live HMRC transmission remains disabled unless `HMRC_LIVE_SUBMISSIONS_ENABLED`
is explicitly enabled in a production environment. Before enabling it, release
management must record:

- HMRC production client credentials and tenant gateway secret references from
  the approved vault/KMS.
- HMRC production Transaction Engine submission and polling URLs.
- Successful sandbox/UAT submission, polling, rejection and reconciliation
  evidence.
- Payroll SME review of the applicable PAYE, NI and statutory-payment rates.
- Validation of generated FPS/EPS XML against the applicable HMRC schema/rule
  pack.

The application rejects production startup when debug mode, SQLite, wildcard
CORS, the default admin password, missing RTI encryption keys or incomplete live
HMRC configuration are detected.

Runtime configuration is supplied through the TOML templates and secret
references described in [`docs/15-configuration.md`](./15-configuration.md).
Production credentials and provider details must be injected through the
approved deployment configuration and secret store; they must not be committed
to the repository.

## Operational gate

Production approval also requires evidence for the non-functional requirements:

- TLS termination, secrets rotation and least-privilege database access.
- Backup restore and disaster-recovery rehearsal with agreed RTO/RPO.
- Load/performance results for the agreed payroll volume and concurrency.
- Security testing, dependency scanning and accessibility review.
- Centralized logs, metrics, traces and alerting for API, database, jobs and RTI.
- UAT approval and a rollback/runbook owner.

M1-M9 feature acceptance does not claim completion of payslip/P60/P45
document generation, employee self-service, formal penetration testing,
disaster recovery or production go-live unless the corresponding operational
evidence has also been recorded.
