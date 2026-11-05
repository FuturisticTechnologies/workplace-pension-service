# 03 - Data Model

Milestone 2 establishes the core employer, employee, RBAC and payroll framework
models needed before the payroll calculation engine begins.

## 1. Entity Overview

```text
tenants
  |-- employees
  |     |-- employment_contracts
  |     `-- tax_code_history
  |-- pay_periods
  |     `-- pay_runs
  |          |-- payroll_run_lines
  |          |    `-- payroll_line_items
  |          `-- payroll_ledger_entries
  |-- hmrc_connections
  |-- employee_rti_profiles
  |-- rti_submissions
  |     |-- rti_submission_attempts
  |     `-- rti_submission_events
  |-- user_tenant_roles -- users
  |
roles -- role_permissions -- permissions

paye_tax_year_references provide global PAYE bands and rates.
national_insurance_tax_year_references provide global NI thresholds and rates.
idempotency_keys store safe create responses per route.
audit_logs remain append-only for operational evidence.
```

## 2. `tenants`

Employer organisations. Tenant IDs are the isolation boundary for employee,
contract and future payroll data.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `name` | `varchar(200)` | Display name |
| `legal_name` | `varchar(255)` | Registered employer name |
| `slug` | `varchar(80)` | Unique stable slug |
| `company_registration_number` | `varchar(32)` | Nullable |
| `paye_reference` | `varchar(32)` | HMRC PAYE reference |
| `accounts_office_reference` | `varchar(32)` | HMRC accounts office reference |
| `default_pay_frequency` | `varchar(20)` | `weekly`, `fortnightly`, `four_weekly`, `monthly` |
| `status` | `varchar(20)` | `active` by default |
| `created_at` / `updated_at` | `timestamptz` | Server-managed timestamps |

Seeded default tenant: `snovasys-futuristic`.

## 3. `users`

Application users: Snovasys operators, payroll officers, employer admins and
future employee self-service accounts.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `email` | `citext` | Unique, case-insensitive in Postgres |
| `full_name` | `varchar(255)` | |
| `hashed_password` | `varchar(255)` | bcrypt |
| `role` | `varchar(32)` | Coarse legacy field retained for compatibility |
| `is_active` | `boolean` | |
| `is_superuser` | `boolean` | |
| `created_at` / `updated_at` | `timestamptz` | Server-managed timestamps |

RBAC authorization now uses `user_tenant_roles` rather than relying only on the
legacy `users.role` value.

## 4. RBAC Tables

### `roles`

System roles: `tenant_owner`, `payroll_admin`, `payroll_viewer`,
`employee_self_service`.

### `permissions`

System permissions include `tenants:manage`, `rbac:manage`, `employees:read`,
`employees:write`, `contracts:manage`, `payroll:read`, `payroll:run`,
`rti:read`, `rti:submit` and `hmrc:manage`.

### `role_permissions`

Many-to-many mapping between roles and permissions.

### `user_tenant_roles`

Tenant-scoped role assignment.

| Column | Type | Notes |
|---|---|---|
| `user_id` | `uuid` | FK to users |
| `tenant_id` | `uuid` | FK to tenants |
| `role_id` | `uuid` | FK to roles |
| `is_active` | `boolean` | Supports deactivation without deletion |

## 5. `employees`

The payroll record for a person paid by an employer.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `tenant_id` | `uuid` | FK to tenants, required |
| `employee_number` | `varchar(40)` | Unique per tenant |
| `first_name` / `last_name` | `varchar` | Employee identity |
| `email` | `citext` / `varchar(255)` | Unique per tenant |
| `national_insurance_number` | `varchar(9)` | Unique per tenant |
| `tax_code` | `varchar(10)` | Default `1257L` |
| `ni_category` | `varchar(1)` | Default `A` |
| `is_director` | `boolean` | Enables director NI rules |
| `director_ni_method` | `varchar(20)` | `annual` or `alternative`, default `annual` |
| `director_appointment_date` | `date` | Nullable, defaults to start date for directors |
| `employment_start_date` | `date` | Required |
| `employment_status` | `varchar(20)` | Default `active` |
| `job_title` | `varchar(150)` | Nullable |
| `created_at` / `updated_at` | `timestamptz` | Server-managed timestamps |

Validation at the schema layer:

- NI number matches `^[A-CEGHJ-PR-TW-Z]{2}\d{6}[A-D]$`.
- Tax code matches common UK patterns: `1257L`, `BR`, `D0`, `D1`, `NT`,
  K-codes and numeric suffix codes.
- NI category is one of the supported HMRC category codes exposed by
  `/api/v1/framework`.

## 6. `employment_contracts`

Contracts are the bridge from employee records into payroll calculation.

| Column | Type | Notes |
|---|---|---|
| `tenant_id` | `uuid` | FK to tenants |
| `employee_id` | `uuid` | FK to employees |
| `contract_type` | `varchar(32)` | `permanent`, `fixed_term`, `apprentice`, `casual` |
| `pay_frequency` | `varchar(20)` | Weekly/monthly framework code |
| `annual_salary` | `numeric(14,2)` | Nullable for hourly/casual arrangements |
| `weekly_hours` | `numeric(5,2)` | Nullable |
| `effective_from` / `effective_to` | `date` | Contract date range |
| `currency` | `varchar(3)` | `GBP` by default |
| `is_primary` | `boolean` | Primary contract flag |

Unique constraint: one contract per employee per `effective_from` date.

## 7. `idempotency_keys`

Stores create responses by `(key, method, path)` to make retries safe.
Create endpoints reserve this row before writing the target resource and update
the stored response before committing, so concurrent same-key retries replay
the original response instead of racing the resource uniqueness checks.

| Column | Type | Notes |
|---|---|---|
| `key` | `varchar(128)` | Client-supplied `Idempotency-Key` |
| `method` / `path` | `varchar` | Route identity |
| `request_hash` | `varchar(64)` | SHA-256 over method, path and payload |
| `status_code` | `integer` | Original status |
| `response_body` | `json/jsonb` | Original response |
| `tenant_id` | `uuid` | Nullable tenant context |
| `created_at` / `expires_at` | `timestamptz` | Expiry is reserved for retention cleanup |

Reusing the same key with a different payload returns `409 Conflict`.

## 8. Row-Level Security

Migration `20260501_0002` enables Postgres RLS policies for:

- `tenants`
- `employees`
- `employment_contracts`
- `user_tenant_roles`
- `idempotency_keys`

Tenant-scoped policies use `current_setting('app.tenant_id', true)` as the
runtime tenant context. Auth dependencies set the tenant and superuser database
settings before tenant-scoped ORM work runs.

## 9. Milestone 3 Payroll Engine

### `pay_periods`

Tenant payroll cycles by tax year, pay frequency and period number.

### `pay_runs`

Calculated payroll run aggregate for a pay period.

| Column | Type | Notes |
|---|---|---|
| `tenant_id` | `uuid` | Tenant isolation boundary |
| `pay_period_id` | `uuid` | FK to `pay_periods` |
| `status` | `varchar(20)` | `calculated` in M3 |
| `employee_count` | `integer` | Number of calculated employee lines |
| `gross_earnings` | `numeric(14,2)` | Base salary plus manual earnings |
| `total_deductions` | `numeric(14,2)` | Manual deductions |
| `net_pay` | `numeric(14,2)` | Gross less deductions |
| `ledger_entry_hash` | `varchar(64)` | Hash of the latest ledger entry for this run |

### `payroll_run_lines`

Employee-level calculation results for a pay run. M5 stores base salary,
additional earnings, taxable pay, PAYE tax, tax code, tax basis, tax allowance,
tax due to date, tax paid to date, NIable pay, employee NI, employer NI,
deductions and net pay.

### `payroll_line_items`

Evidence rows for base salary, manual earnings and manual deductions.

### `payroll_ledger_entries`

Append-only hash-chain evidence for calculated pay runs. Each entry stores a
canonical payload hash, previous hash and entry hash. The M3 Postgres migration
adds a trigger that rejects updates and deletes against ledger entries.

## 10. Milestone 4 PAYE

### `paye_tax_year_references`

Global reference table for UK PAYE rates and bands. M4 seeds the 2026 to 2027
tax year with the standard personal allowance, basic/higher/additional rates
and the emergency tax code.

### `tax_code_history`

Tenant-scoped employee tax-code state. Each row records tax code, tax basis
(`cumulative` or `non_cumulative`), state (`active`, `pending`, `superseded`),
source, optional HMRC notice reference and effective date range. Creating a new
tax-code row closes overlapping prior rows, giving payroll runs an auditable
point-in-time tax-code lookup for the payment date.

### M4 payroll tax columns

`pay_runs.total_paye_tax` stores the aggregate PAYE deduction. Each
`payroll_run_lines` row stores `taxable_pay`, `paye_tax`, `tax_code`,
`tax_basis`, `tax_allowance`, `tax_due_to_date` and `tax_paid_to_date`. The
PAYE deduction is also written as a `PAYE` line item so immutable ledger payloads
carry employee-level tax evidence.

## 11. Milestone 5 National Insurance

### `national_insurance_tax_year_references`

Global reference table for UK Class 1 National Insurance thresholds and rates.
M5 seeds the 2026 to 2027 tax year with lower earnings, primary, secondary,
upper secondary and upper earnings thresholds plus employee and employer rates.

### M5 payroll NI columns

`pay_runs.total_employee_ni`, `pay_runs.total_employer_ni` and
`pay_runs.employer_payroll_cost` store run-level NI and employer-cost totals.
Each `payroll_run_lines` row stores `ni_category`, `niable_pay`, `employee_ni`,
`employer_ni`, `ni_calculation_basis`, primary/secondary/upper thresholds and
employee/employer due-to-date and paid-to-date evidence.

`payroll_line_items.niable` records whether a manual earning contributes to
NIable pay. Employee NI is written as `EE_NI` and employer NI as `ER_NI`, so the
ledger payload carries both employee deduction evidence and employer liability
evidence.

## 12. Milestone 6 RTI/FPS

### `hmrc_connections`

Tenant-scoped metadata for HMRC gateway connectivity.

| Column | Type | Notes |
|---|---|---|
| `tenant_id` | `uuid` | FK to tenants |
| `environment` | `varchar(20)` | `sandbox` or `production` |
| `auth_mode` | `varchar(32)` | `transaction_engine` or `oauth` |
| `status` | `varchar(32)` | `not_configured` or `configured` |
| `sender_id_mask` | `varchar(64)` | Redacted sender identifier |
| `credential_secret_ref` | `varchar(255)` | External vault/KMS reference |
| `vendor_id` / `product_id` | `varchar(80)` | Optional HMRC product identity |

Unique constraint: one connection per tenant per environment. Credentials are
not persisted in the application database.

### `employee_rti_profiles`

Employee RTI fields that are required for FPS submissions but do not belong in
the core employee table.

| Column | Type | Notes |
|---|---|---|
| `employee_id` | `uuid` | Unique FK to employees |
| `title`, `date_of_birth`, `gender` | mixed | FPS identity fields |
| `address_line_1`, `address_line_2`, `city`, `county`, `postcode`, `country` | mixed | FPS address |
| `payroll_id`, `old_payroll_id`, `payroll_id_changed` | mixed | HMRC payroll identity |
| `irregular_payment_pattern` | `boolean` | FPS employment flag |
| `hours_normally_worked` | `varchar(1)` | HMRC A-E hours band |
| `starter_declaration` | `varchar(1)` | HMRC A-C starter declaration |
| `workplace_postcode` | `varchar(12)` | Required for special NI relief categories |
| `leaving_date`, `payment_after_leaving` | mixed | Leaver/payment-after-leaving evidence |

Unique constraints: one profile per employee and one payroll ID per tenant.

### `rti_submissions`

One row per outbound FPS, EPS or correction envelope. FPS submissions link to a
calculated pay run. EPS submissions are employer-period summaries and therefore
leave `pay_run_id` empty.

| Column | Type | Notes |
|---|---|---|
| `pay_run_id` | `uuid` | Source calculated pay run for FPS; nullable for EPS |
| `submission_type` | `varchar(10)` | `FPS` or `EPS` |
| `environment` | `varchar(20)` | `sandbox` or `production` |
| `status` | `varchar(32)` | Draft/submission/retry/poll/reconciled lifecycle |
| `tax_year`, `period_number`, `tax_month` | `integer` | Source pay period or EPS tax month |
| `period_start`, `period_end` | `date` | EPS employer period dates |
| `correction_of_submission_id` | `uuid` | Original submission for corrections |
| `correlation_id`, `conversation_id` | `varchar` | Transaction Engine tracking |
| `payload_hash`, `xml_hash`, `irmark` | `varchar(64)` | Deterministic evidence hashes |
| `redacted_xml_preview` | `text` | API-visible payload evidence |
| `xml_payload` | `text` | Encrypted full outbound XML for controlled submission |
| `validation_errors` | `jsonb` | Readiness/schema validation result |
| `hmrc_response_code`, `hmrc_response_message` | `varchar` | Latest response summary |
| `submitted_at`, `accepted_at`, `rejected_at` | `timestamptz` | Lifecycle timestamps |
| `retry_after_at`, `reconciled_at` | `timestamptz` | M7 retry/reconciliation timestamps |

The API never exposes `xml_payload`; callers receive only the redacted preview
and hashes.

### `rti_submission_attempts`

Append-only transmission attempts with endpoint URL, request XML hash, HTTP
status, response code/message and redacted response body.

### `rti_submission_events`

Append-only status events for draft creation, validation, submission and HMRC
outcomes. Postgres migration `20260901_0006` protects events from update/delete
and enables tenant row-level security on all RTI tables.

## 13. Milestone 7 RTI/EPS Hardening

### `rti_eps_details`

Employer Payment Summary values linked one-to-one with an EPS submission.
Captured values include no-payment period, inactivity period, employment
allowance claim, CIS deductions suffered, apprenticeship levy due and statutory
payment recovery/compensation year-to-date totals. EPS rows contain no employee
identity or employee payment records.

### `rti_retry_jobs`

Tenant-scoped retry queue for transient RTI failures. Each job records the
submission, reason, retry status, attempt counters, next attempt timestamp,
lock timestamp, last error and creator.

### `rti_reconciliation_items`

Expected-versus-HMRC reconciliation records for FPS and EPS submissions. Each
item stores expected amount, HMRC amount, difference, HMRC reference, status,
resolution timestamp, resolver and resolution note.

## 14. Milestone 8 Entities

Milestone 8 expands statutory payments into four tenant-safe concepts:

- `statutory_payment_rate_references` stores tax-year rates, thresholds,
  recovery assumptions, source references and rule versions.
- `statutory_payment_claims` stores SSP/SMP/SPP lifecycle, tax year, employee
  event data, evidence references, qualifying weekdays, contract-pay replacement
  policy and approval metadata.
- `sickness_absence_episodes` stores SSP absence continuity and fit-note
  evidence, including the transitional pre-6-April-2026 rule marker.
- `statutory_payment_allocations` stores period-level amount, recoverable and
  compensation values, calculation evidence and hash linkage to the payroll
  run line.

The tenant policy field `small_employer_relief_claimed` controls whether SMP/SPP
recoveries use the standard 92% policy or the 109% Small Employers' Relief
policy. SSP is always non-recoverable.

## 15. Milestone 9 Entities

Milestone 9 adds tenant-scoped workplace-pension evidence and enterprise
authentication entities:

- `pension_rate_references` stores effective thresholds, minimum rates, source
  references and rule versions.
- `pension_schemes` and `pension_memberships` store provider configuration,
  worker enrolment state and contribution rates.
- `pension_assessments` and `pension_postponements` store worker category,
  qualifying-earnings evidence and statutory deferral notices.
- `pension_contributions`, `pension_submission_batches` and
  `pension_submission_events` store payroll-linked contribution hashes,
  idempotent provider batches and append-only submission evidence.
- `oidc_providers` and `external_identities` store tenant SSO configuration and
  subject mappings; `mfa_credentials` and `mfa_recovery_codes` store encrypted
  TOTP secrets and one-time recovery-code hashes.

## 16. Milestone 10+ Upcoming Entities

- `payslips`

All monetary columns will use `NUMERIC(14,2)`. Rate columns will use fixed
precision decimal types; float arithmetic is not allowed for payroll money.
