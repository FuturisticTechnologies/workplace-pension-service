# 14 - Milestone 9 Review

Milestone 9 adds UK workplace pension auto-enrolment and enterprise-grade
privileged authentication while preserving the M1-M8 payroll, PAYE, NI, RTI and
statutory-payment contracts.

## Delivered scope

- Effective-dated 2026/27 automatic-enrolment thresholds and minimum rates.
- Eligible, non-eligible, entitled, out-of-scope and incomplete worker assessment.
- Qualifying-earnings calculation for weekly, fortnightly, four-weekly and monthly payroll.
- Automatic enrolment, opt-in, opt-out, postponement and cyclical re-enrolment evidence.
- Employee and employer pension contributions in pay-run lines, totals and immutable ledger evidence.
- Tenant-scoped pension schemes, memberships, assessments, contributions and provider batches with Postgres RLS.
- Provider-neutral dry-run adapter boundaries for NEST and The People's Pension.
- Idempotent pension submission evidence, provider references and append-only events.
- OIDC provider configuration and authorization-code login with state, nonce, PKCE, issuer, audience and JWKS validation.
- TOTP MFA, encrypted secrets, hashed one-time recovery codes and privileged-action enforcement.
- Angular pension operations view and MFA-aware login form.

## Safety boundaries

- Live pension provider submissions remain disabled until provider sandbox contracts,
  credentials and reconciliation UAT are approved.
- Tenants without an active pension scheme retain the previous M1-M8 payroll output.
- Existing M1-M8 routes remain available; milestone metadata advances to 9.
- SSO and MFA are configuration-gated so local development and existing test fixtures remain usable.

## Acceptance gate

1. The Alembic migration chain through head `20261203_0013` upgrades a clean
   PostgreSQL database, applies RLS, widens payroll line-item types, and uses a
   PostgreSQL-safe statutory evidence immutability trigger.
2. Pension assessment and contribution tests pass for all supported pay frequencies.
3. Pension evidence is linked to the payroll line and ledger hash.
4. Opt-out, opt-in, postponement and re-enrolment transitions are audit logged.
5. Dry-run provider submission is idempotent and live submission is rejected.
6. OIDC state, nonce, PKCE, issuer, audience and JWKS checks are covered.
7. MFA setup, verification, recovery-code use and privileged-action enforcement are covered.
8. The complete M1-M9 backend and frontend verification gates pass.
