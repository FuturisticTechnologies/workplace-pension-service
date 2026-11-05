# 10 - Milestone 6 Review

## 1. Delivery Summary

Milestone 6 delivers the first HMRC RTI integration slice: Full Payment
Submission readiness, FPS XML/GovTalk draft generation, dry-run Transaction
Engine submission evidence, tenant HMRC connection metadata and Angular
operator workflows.

## 2. Requirement Trace

| Area | Implementation |
|---|---|
| HMRC connection setup | `hmrc_connections` with sandbox/production environments, auth mode, sender mask and vault/KMS secret reference |
| Employee RTI data | `employee_rti_profiles` for FPS identity, address, payroll ID, starter, hours and leaver fields |
| FPS readiness | `/api/v1/rti/readiness/pay-runs/{pay_run_id}` checks tenant PAYE setup, calculated pay run, ledger evidence and profile completeness |
| FPS envelope | `app/core/rti_fps.py` builds XML/GovTalk-style FPS payloads from calculated pay-run evidence |
| Submission evidence | `rti_submissions` stores payload hash, XML hash, IRmark-style hash and redacted XML preview |
| Transmission audit | `rti_submission_attempts` and `rti_submission_events` track dry-run/live attempts and status transitions |
| Safety guard | Non-dry-run submissions require configured HMRC metadata and live HMRC submissions require explicit `HMRC_LIVE_SUBMISSIONS_ENABLED=true` |
| UI | Angular `/rti` page for gateway metadata, profile completion, readiness, drafts, dry-run submission and evidence review |

## 3. Deliberate Boundaries

- M6 implements FPS only. EPS, corrections, retry/backoff orchestration and poll
  reconciliation are M7.
- The generated XML is well-formed and deterministic, but full official XSD and
  business-rule validation remains a recommended M7 hardening step.
- Credentials are not stored directly; deployment must wire
  `credential_secret_ref` to the approved vault/KMS mechanism before live use.

## 4. Verification Notes

- Backend Python syntax was checked with a bytecode-disabled AST parse across
  70 application and test files.
- Full backend tests passed with the project dependencies installed in a
  temporary local virtual environment.
- Backend runtime smoke check passed against a temporary SQLite database:
  health, milestone metadata and local admin login all responded successfully.
- Frontend lint passed and the Angular production build completed successfully.
- The built frontend bundle was served locally and returned HTTP 200.
- Docker Compose configuration validates, but a containerized build/run could
  not be completed on this workstation because the Docker daemon was not
  running.
