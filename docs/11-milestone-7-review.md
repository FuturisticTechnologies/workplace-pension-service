# 11 - Milestone 7 Review

Milestone 7 completes the second HMRC RTI delivery slice: Employer Payment
Summary submissions, correction handling, retry queueing, HMRC polling and
reconciliation.

## Delivery Map

| Area | Delivered capability |
|---|---|
| EPS submissions | Employer-period EPS draft creation with no-payment, inactivity, employment allowance, CIS suffered, apprenticeship levy and SMP/SPP/SAP/ShPP/SPBP recovery/compensation YTD values |
| Corrections | FPS/EPS correction drafts linked to the original submission without overwriting original evidence; EPS corrections can carry edited employer-summary values |
| Error handling | Extended RTI lifecycle statuses for retry pending, polling, correction required and reconciled outcomes |
| Retry queue | Tenant-scoped retry jobs with next-attempt scheduling, attempt counters and dry-run processing |
| Polling | Submission polling endpoint supports dry-run/manual outcomes and live Transaction Engine polling from stored conversation IDs |
| Reconciliation | Expected-versus-HMRC reconciliation records with resolution workflow |
| Envelope security | Full RTI XML envelopes are encrypted at rest with key-versioned payloads while redacted previews remain API-visible |
| Frontend | Angular RTI workspace for FPS/EPS drafts, editable EPS corrections, selected-submission actions, retry queue and reconciliation review |
| Regression | Existing M1-M6 payroll, PAYE, NI, ledger and FPS APIs remain in place; M7 adds new routes without removing M6 routes |

## Acceptance Trace

1. `GET /api/v1/meta/milestone` reports milestone `7`.
2. `POST /api/v1/rti/eps/readiness` validates employer-period readiness.
3. `POST /api/v1/rti/eps/draft` creates EPS envelopes with deterministic
   payload/XML/IRmark hashes and redacted previews.
4. `POST /api/v1/rti/submissions/{id}/correction-draft` creates linked FPS or
   EPS correction drafts, and accepts edited EPS values for employer summary
   corrections.
5. `POST /api/v1/rti/submissions/{id}/retry` queues retry work and records an
   append-only event.
6. `POST /api/v1/rti/retry-jobs/process` processes queued retry work.
7. `POST /api/v1/rti/submissions/{id}/poll` records dry-run/manual HMRC poll
   outcomes or calls the configured Transaction Engine poll endpoint when
   `dry_run=false`, then creates reconciliation evidence.
8. `GET /api/v1/rti/reconciliation` and
   `POST /api/v1/rti/reconciliation/{id}/resolve` support reconciliation review.
9. Full RTI XML payloads are encrypted before database storage, include a
   key-version prefix, and remain decryptable for controlled outbound
   transmission. Production requires `RTI_ENVELOPE_ENCRYPTION_KEY`.
10. `POST /api/v1/rti/submissions/encryption/reencrypt-legacy` encrypts legacy
    plaintext RTI envelopes after an M6-to-M7 upgrade.

## Verification Notes

- Python compile checks pass for `backend/app` and `backend/tests`.
- Full backend pytest and frontend Angular build require project dependencies
  (`pytest`, FastAPI/SQLAlchemy/Pydantic, Angular CLI packages) to be installed
  in the local environment.
