# 09 - Milestone 5 Review

## 1. Delivery Baseline

| Milestone | Delivered capability |
|---|---|
| M1 | FastAPI, Angular, PostgreSQL, Docker Compose, CI and foundation docs |
| M2 | Tenants, RBAC, row-level security, employees, contracts, framework catalog and idempotency |
| M3 | Payroll periods, pay runs, earnings/deductions, employee line evidence and immutable ledger |
| M4 | PAYE reference data, tax-code history, cumulative/non-cumulative PAYE, K-codes and PAYE evidence |
| M5 | National Insurance reference data, employee/employer NI, director NI and NI ledger evidence |

## 2. Competitor Signals Used

The M5 feature shape was checked against current public payroll-product
positioning:

- Zoho Payroll stresses timely payroll processing, preference carry-forward,
  automated statutory deductions, tax compliance and statutory report/form
  generation.
- Zoho's compliance material highlights configurable contribution rules,
  location/statutory applicability and compliance reports.
- Keka positions payroll around automated payments, taxes and benefits,
  built-in compliance, safeguards, alerts, forecasting, reminders and employee
  self-service visibility.
- greytHR positions payroll around speed, accuracy, reliability and statutory
  compliance.

Source links:

- https://www.zoho.com/in/payroll/free-payroll-software/
- https://www.zoho.com/in/payroll/academy/taxes-and-compliance/compliance-in-zoho-payroll.html
- https://keka.com/us/payroll-software
- https://www.greythr.com/payroll-software/

## 3. M5 Requirements Implemented

- Effective-dated National Insurance reference table seeded for the 2026 to 2027
  UK tax year.
- Expanded HMRC NI category catalog exposed through `/api/v1/framework`.
- Employee primary Class 1 NI and employer secondary Class 1 NI calculations.
- NIable manual earning control on pay-run adjustments and line items.
- Category-specific treatment for reduced, deferred, pension-age, under-21,
  apprentice, veteran, Freeport, Investment Zone and exempt categories.
- Director NI annual method and alternative-method final-period true-up support.
- Pay-run totals for employee NI, employer NI and employer payroll cost.
- Employee-level NI evidence in API responses, historical run views and ledger
  payloads.
- Angular payroll view updates for NI totals, NIable pay, categories, basis and
  historical run inspection.
- Regression coverage for category A, category M, category C and director annual
  NI scenarios.

## 4. Deferred Beyond M5

- HMRC RTI FPS/EPS submission envelopes and API transmission remain M6-M7.
- Pension auto-enrolment and statutory payments remain M8-M9.
- Payslip rendering, employee self-service payslip visibility and reporting
  dashboards remain M10.
- Annual reference-data ingestion remains a later automation; M5 provides the
  schema and seeded 2026 to 2027 baseline.
