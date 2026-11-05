# 05 - HMRC Compliance

PayrollFuturistic is a UK-only payroll product. Every calculation, submission
and statutory payment is anchored to HMRC rules for the relevant tax year.

## 1. Scope of HMRC Obligations

| Area | Capability | Landing milestone |
|---|---|---|
| PAYE income tax | Tax code handling, weekly/monthly and cumulative/non-cumulative logic | M4 |
| National Insurance | Class 1 primary/secondary, categories and director rules | M5 |
| RTI FPS | Full Payment Submission per pay run | M6 |
| RTI EPS | Employer Payment Summary, including no-pay periods | M7 |
| RTI corrections | Year-to-date adjustments and reconciliation | M7 |
| Statutory payments | SSP, SMP and SPP eligibility and payment | M8 |
| Pension auto-enrolment | Assessment and contribution calculation | M9 |
| Year-end | P60 for active employees, P45 for leavers | M10 |
| Tax table refresh | Annual effective-dated reference update | Continuous |

## 2. Tax Codes Handled

| Code pattern | Meaning | Treatment |
|---|---|---|
| `1257L`, `####L` | Standard personal allowance | Apply allowance, cumulative by default |
| `BR` | Basic rate on all income | Flat 20% |
| `D0` / `D1` | Higher / additional rate on all income | Flat 40% / 45% |
| `NT` | No tax | No PAYE deducted |
| `0T` | No allowance | All income taxed from first pound |
| `K####` | Negative allowance | Reverse adjustment, capped by HMRC rules |
| `####L M1/W1/X` | Non-cumulative emergency treatment | Period-only calculation |

Milestone 4 stores tax-code history and applies PAYE behaviour in the payroll
engine for the common UK codes above. The engine resolves the active code on the
payment date, records the tax basis, and writes PAYE evidence to the pay-run
line items and immutable ledger payload.

M4 uses the 2026 to 2027 GOV.UK UK-wide rates and bands for the seeded PAYE
reference data. Scottish and Welsh-specific prefixes remain out of scope until
a later devolved reference-data expansion.

## 3. NI Categories

Milestone 5 stores `ni_category` on employees, exposes category reference data
through `/api/v1/framework`, and calculates Class 1 employee and employer
National Insurance for the supported categories.

| Category | Description |
|---|---|
| A | Standard employee |
| B | Married women and widows reduced rate |
| C | Employees over State Pension age |
| D | Investment Zone deferment category |
| E | Investment Zone married women/widows reduced rate |
| F | Freeport standard category |
| H | Apprentice under 25 |
| I | Freeport married women/widows reduced rate |
| J | Employee can defer National Insurance |
| K | Investment Zone state pension age category |
| L | Freeport deferment category |
| M | Employee under 21 |
| N | Investment Zone standard category |
| S | Freeport state pension age category |
| V | Veteran in first civilian job |
| X | No employee or employer NI due |
| Z | Employee under 21 can defer National Insurance |

M5 seeds the 2026 to 2027 annual reference data from GOV.UK Class 1 thresholds:
lower earnings limit, primary threshold, secondary threshold, upper earnings
limit, upper secondary thresholds and the relevant employee and employer rates.

Calculation behavior:

- NIable pay is the base salary plus manual earnings marked `niable`.
- Employee primary NI is deducted from net pay and persisted as an `EE_NI` line
  item.
- Employer secondary NI is persisted as an `ER_NI` employer-contribution line
  item and included in employer payroll cost.
- Category C, K and S employees have no employee NI, but employer NI still
  applies when the category has an employer basis.
- Under-21, apprentice, veteran, Freeport and Investment Zone categories use the
  applicable upper secondary threshold before employer NI starts.
- Directors can use annual or alternative NI methods. The annual method
  calculates against year-to-date annual thresholds each period; the alternative
  method calculates period-by-period and true-ups in the final period.

Every pay-run line records the NI category, calculation basis, NIable pay,
thresholds, employee/employer due-to-date and paid-to-date values. The same
evidence is copied to the immutable payroll ledger payload.

## 4. Pay Frequencies

Milestone 2 supports payroll framework setup for:

- Weekly, 52 periods per tax year.
- Fortnightly, 26 periods per tax year.
- Four-weekly, 13 periods per tax year.
- Monthly, 12 periods per tax year.

These frequencies are stored on tenants as a default and on employment
contracts as the calculation basis for later pay runs.

## 5. RTI Submission Envelope

Milestone 7 implements FPS and EPS draft generation, dry-run submission
evidence, correction drafts, retry queueing and HMRC poll reconciliation. RTI
uses HMRC XML/GovTalk Transaction Engine integration semantics; the OAuth client
helper is available for HMRC API Platform integrations that require it.

Design rules:

- One `rti_submissions` row per outbound envelope.
- Status lifecycle: draft, validated, submitted, accepted, rejected, errored,
  retry pending, polling, correction required and reconciled.
- Every status transition is audit-logged.
- EPS submissions are employer-period summaries and do not include individual
  employee payment data.
- Correction drafts link back to the original submission and preserve the
  original envelope, attempts and events.
- Retry jobs and reconciliation items are tenant-scoped operational records.
- Production outbound calls are disabled unless explicitly enabled by runtime
  configuration.
- HMRC credentials live in a vault/KMS reference, never in source control or
  application logs.
- PII in RTI payload previews and responses is redacted before API exposure.

## 6. Statutory Payments

Milestone 8 delivers versioned 2026/27 rates and persisted eligibility evidence:

- SSP: from 6 April 2026, the first full sick day is payable, there is no lower
  earnings limit and the weekly amount is the lower of 80% of average weekly
  earnings or £123.25, subject to the 28-week maximum. Older absences retain
  their transitional waiting-day evidence.
- SMP: 26 weeks' continuous employment into the qualifying week and average
  weekly earnings of at least £129 are assessed; the first six weeks are 90%
  of average weekly earnings and the following 33 weeks use the lower of
  £194.32 or 90% of average weekly earnings.
- SPP: the qualifying relationship/event and 26-week service test are recorded;
  the £129 average weekly earnings threshold is enforced, and one or two weeks
  are paid at the lower of £194.32 or 90% of average weekly earnings.
- Approved claims are allocated to payroll lines with a calculation hash. By
  default statutory pay replaces the corresponding contractual pay days; the
  allocation evidence records the policy and payroll shows an offset line.
  Standard employers recover 92% of SMP/SPP; tenants claiming Small Employers'
  Relief recover 100% plus the 9% compensation rate (109% total). These
  recovery and compensation values are available to EPS on a YTD basis; SSP is
  not treated as recoverable statutory pay.

## 7. Year-End Deliverables

| Artefact | Trigger |
|---|---|
| P60 | Employee active at 5 April |
| P45 | Employee leaver event |
| FPS final | Final submission for tax year |

## 8. Tax Year and Period Handling

- UK tax year: 6 April to 5 April.
- Every calculation records tax year, period type and period number.
- Monetary outputs use decimal fixed precision and are reconciliation-friendly.

## 9. Testing Strategy for HMRC Logic

- Golden-path tests from HMRC examples.
- Property-based tests for invariants such as gross pay >= net pay.
- Regression pack per tax year.
- RTI sandbox dry-run before production submission support is enabled.
