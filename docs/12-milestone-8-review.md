# 12 - Milestone 8 Review

Milestone 8 delivers statutory payment processing on top of the M1-M7 UK
payroll and RTI foundation. The implementation is deliberately additive:
approved statutory amounts are represented as existing payroll earning line
items, while statutory claim and calculation evidence has its own tenant-scoped
tables and API.

## Delivered scope

| Area | Delivery |
|---|---|
| Rates | Versioned 2026/27 SSP, SMP and SPP reference rows with source and rule version |
| SSP | Absence episode, qualifying weekdays, first-full-day rule from 6 April 2026, 80% AWE/£123.25 cap and 28-week cap |
| SMP | Due date, Sunday-to-Saturday qualifying week, 26-week service test, £129 AWE threshold, six-week 90% period and 33-week statutory period |
| SPP | Event/relationship data, qualifying week, 26-week service test and one/two-week schedule |
| Controls | Draft, eligibility, approval and rejection lifecycle with RBAC permissions and immutable audit events |
| Payroll | Approved allocations contribute to gross, taxable and NI-able pay, replace contractual pay by policy, and appear as SSP/SMP/SPP line items |
| Evidence | Allocation hashes, evidence JSON, pay-run linkage and FPS statutory breakdown |
| EPS | Automatic YTD SMP/SPP recovery and compensation values, with explicit M7 values preserved when supplied |
| UI | Claim intake, eligibility assessment, approval/rejection, tax-year selection, SPP due/event capture, absence evidence and schedule review at `/statutory-payments` |

## Acceptance trace

1. `alembic upgrade head` applies `20261101_0008` and `20261103_0009` after the
   M7 migration.
2. M8 rates are seeded for tax year 2026/27.
3. Statutory endpoints are tenant-scoped and permission-protected.
4. A claim cannot be approved unless its statutory eligibility checks pass.
5. An approved claim is allocated once to each matching pay run period.
6. SSP/SMP/SPP amounts are visible in employee line-item evidence and linked by
   allocation hash.
7. SMP/SPP recovery evidence is available to EPS YTD generation.
8. Claims carry their tax year, SPP enforces the £129 AWE threshold, SMP first-six-week schedules use 90% AWE
   without the flat-rate cap, low-AWE later weeks use the lower of 90% AWE and the flat rate, transitional SSP
   absences can cross 6 April 2026, and Small Employers' Relief is tenant-configurable.
9. Pay runs without approved claims retain the M1-M7 calculation path and
   totals.
10. Existing M1-M7 regression tests and the frontend production build pass.

## Operational note

Before live HMRC submission, payroll SMEs must review the annual rate reference
rows and validate the generated FPS/EPS XML against the applicable HMRC schema.
The local dry-run gateway remains the supported submission mode until live
credentials and production configuration are explicitly enabled.
