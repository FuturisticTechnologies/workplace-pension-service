import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../../environments/environment';

export interface HealthStatus {
  status: string;
  version: string;
  environment: string;
}

export interface MilestoneInfo {
  milestone: string;
  title: string;
  period: string;
  status: string;
}

export interface Employee {
  id: string;
  tenant_id: string;
  employee_number: string;
  first_name: string;
  last_name: string;
  email: string;
  national_insurance_number: string;
  tax_code: string;
  ni_category: string;
  is_director: boolean;
  director_ni_method: string;
  director_appointment_date: string | null;
  employment_start_date: string;
  employment_status: string;
  job_title: string | null;
  created_at: string;
  updated_at: string;
}

export interface Tenant {
  id: string;
  name: string;
  legal_name: string;
  slug: string;
  company_registration_number: string | null;
  paye_reference: string | null;
  accounts_office_reference: string | null;
  default_pay_frequency: string;
  small_employer_relief_claimed: boolean;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface TenantUpdate {
  name?: string;
  legal_name?: string;
  slug?: string;
  company_registration_number?: string | null;
  paye_reference?: string | null;
  accounts_office_reference?: string | null;
  default_pay_frequency?: string;
  small_employer_relief_claimed?: boolean;
  status?: string;
}

export interface MfaStatus {
  enabled: boolean;
}

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
}

export interface MfaVerifyResult {
  enabled: boolean;
  recovery_codes: string[];
}

export interface PensionScheme {
  id: string;
  tenant_id: string;
  provider_code: string;
  name: string;
  scheme_reference: string;
  contribution_basis: string;
  tax_relief_method: string;
  employee_rate: string;
  employer_rate: string;
  credential_secret_ref: string | null;
  sandbox: boolean;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface PensionAssessment {
  id: string;
  employee_id: string;
  pay_period_id: string;
  assessment_date: string;
  worker_category: string;
  status: string;
  trigger_met: boolean;
  qualifying_earnings: string;
  reason: string;
}

export interface PensionMembership {
  id: string;
  employee_id: string;
  scheme_id: string;
  status: string;
  enrolment_date: string;
  opt_out_deadline: string | null;
  opt_out_date: string | null;
  employee_rate: string;
  employer_rate: string;
}

export interface PensionPostponement {
  id: string;
  tenant_id: string;
  employee_id: string;
  scheme_id: string;
  start_date: string;
  deferral_date: string;
  reason: string;
  notice_sent_at: string | null;
  status: string;
  created_at: string;
}

export interface PensionContribution {
  id: string;
  employee_id: string;
  scheme_id: string;
  pay_run_id: string;
  qualifying_earnings: string;
  employee_amount: string;
  employer_amount: string;
  total_amount: string;
  calculation_hash: string;
}

export interface PensionSubmission {
  id: string;
  scheme_id: string;
  pay_run_id: string;
  status: string;
  provider_reference: string | null;
  payload_hash: string;
  created_at: string;
}

export interface PensionSchemeUpdate {
  name: string;
  employee_rate: string;
  employer_rate: string;
}

export interface PensionHistoryFilter {
  employee_id?: string;
  pay_run_id?: string;
}

export interface PayFrequency {
  code: string;
  label: string;
  periods_per_tax_year: number;
  hmrc_payment_frequency: string;
}

export interface CatalogItem {
  code: string;
  label: string;
}

export interface TaxCodeTreatment {
  code: string;
  label: string;
  description: string;
}

export interface RoleCatalogItem {
  code: string;
  name: string;
  description: string;
}

export interface PermissionCatalogItem {
  code: string;
  description: string;
}

export interface PayrollFramework {
  pay_frequencies: PayFrequency[];
  contract_types: CatalogItem[];
  ni_categories: CatalogItem[];
  tax_code_treatments: TaxCodeTreatment[];
  hmrc_environments: CatalogItem[];
  rti_hours_bands: CatalogItem[];
  rti_starter_declarations: CatalogItem[];
  rti_late_reporting_reasons: CatalogItem[];
  roles: RoleCatalogItem[];
  permissions: PermissionCatalogItem[];
}

export interface PayrollAdjustment {
  employee_id: string;
  item_type: 'earning' | 'deduction';
  code: string;
  description: string;
  amount: string;
  taxable?: boolean;
  pensionable?: boolean;
  niable?: boolean;
}

export interface TaxCodeHistoryCreate {
  employee_id: string;
  tax_code: string;
  tax_basis?: 'cumulative' | 'non_cumulative';
  source?: 'manual' | 'hmrc_notice' | 'employee_create' | 'p45' | 'p46';
  notice_reference?: string | null;
  effective_from: string;
}

export interface TaxCodeHistory {
  id: string;
  tenant_id: string;
  employee_id: string;
  tax_code: string;
  tax_basis: 'cumulative' | 'non_cumulative';
  status: string;
  source: string;
  notice_reference: string | null;
  effective_from: string;
  effective_to: string | null;
  created_by_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface PayRunCreate {
  tax_year: number;
  period_number: number;
  pay_frequency: string;
  period_start: string;
  period_end: string;
  payment_date: string;
  employee_ids?: string[];
  adjustments?: PayrollAdjustment[];
}

export interface PayPeriod {
  id: string;
  tenant_id: string;
  tax_year: number;
  period_number: number;
  pay_frequency: string;
  period_start: string;
  period_end: string;
  payment_date: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface PayrollLineItem {
  id: string;
  item_type: string;
  code: string;
  description: string;
  amount: string;
  taxable: boolean;
  pensionable: boolean;
  niable: boolean;
  source: string;
}

export interface PayRunLine {
  id: string;
  employee_id: string;
  contract_id: string;
  employee_number: string;
  employee_name: string;
  base_salary: string;
  additional_earnings: string;
  gross_pay: string;
  taxable_pay: string;
  paye_tax: string;
  tax_code: string;
  tax_basis: string;
  tax_allowance: string;
  tax_due_to_date: string;
  tax_paid_to_date: string;
  ni_category: string;
  niable_pay: string;
  employee_ni: string;
  employer_ni: string;
  ni_calculation_basis: string;
  ni_primary_threshold: string;
  ni_secondary_threshold: string;
  ni_upper_earnings_limit: string;
  employee_ni_due_to_date: string;
  employee_ni_paid_to_date: string;
  employer_ni_due_to_date: string;
  employer_ni_paid_to_date: string;
  qualifying_earnings: string;
  employee_pension: string;
  employer_pension: string;
  pension_scheme_id: string | null;
  total_deductions: string;
  net_pay: string;
  currency: string;
  items: PayrollLineItem[];
}

export interface PayrollLedgerEntry {
  id: string;
  pay_run_id: string;
  sequence_number: number;
  entry_type: string;
  payload_hash: string;
  previous_hash: string | null;
  entry_hash: string;
  created_at: string;
}

export interface PayRunSummary {
  id: string;
  tenant_id: string;
  pay_period_id: string;
  status: string;
  employee_count: number;
  gross_earnings: string;
  total_paye_tax: string;
  total_employee_ni: string;
  total_employer_ni: string;
  employer_payroll_cost: string;
  total_employee_pension: string;
  total_employer_pension: string;
  total_deductions: string;
  net_pay: string;
  currency: string;
  calculation_version: string;
  calculated_at: string;
  ledger_entry_hash: string | null;
  created_at: string;
  updated_at: string;
}

export interface PayRun extends PayRunSummary {
  pay_period: PayPeriod;
  lines: PayRunLine[];
  ledger_entries: PayrollLedgerEntry[];
}

export type StatutoryPaymentType = 'SSP' | 'SMP' | 'SPP';

export interface StatutoryPaymentClaimCreate {
  employee_id: string;
  tax_year?: number;
  payment_type: StatutoryPaymentType;
  claim_start_date: string;
  claim_end_date?: string | null;
  due_date?: string | null;
  event_date?: string | null;
  intended_start_date?: string | null;
  requested_weeks?: number;
  replaces_contract_pay?: boolean;
  relationship_type?: string | null;
  qualifying_weekdays?: number[];
  evidence_reference?: string | null;
  no_evidence_required?: boolean;
}

export interface StatutoryPaymentClaimUpdate {
  claim_end_date?: string | null;
  intended_start_date?: string | null;
  requested_weeks?: number;
  replaces_contract_pay?: boolean;
  evidence_reference?: string | null;
  no_evidence_required?: boolean;
}

export interface StatutoryPaymentClaim {
  id: string;
  tenant_id: string;
  employee_id: string;
  tax_year: number;
  payment_type: StatutoryPaymentType;
  status: string;
  claim_start_date: string;
  claim_end_date: string | null;
  due_date: string | null;
  event_date: string | null;
  intended_start_date: string | null;
  qualifying_week: string | null;
  requested_weeks: number;
  replaces_contract_pay: boolean;
  relationship_type: string | null;
  qualifying_weekdays: number[];
  evidence_reference: string | null;
  no_evidence_required: boolean;
  eligibility_result: Record<string, unknown>;
  eligibility_reason: string | null;
  rule_version: string;
  approved_by_user_id: string | null;
  approved_at: string | null;
  created_by_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface StatutoryPaymentEligibility {
  claim: StatutoryPaymentClaim;
  eligible: boolean;
  reason: string;
  evidence: Record<string, unknown>;
}

export interface SicknessAbsenceCreate {
  first_sick_date: string;
  last_sick_date?: string | null;
  qualifying_weekdays?: number[];
  linked_episode_id?: string | null;
  fit_note_reference?: string | null;
  evidence_received_date?: string | null;
}

export interface SicknessAbsenceEpisode {
  id: string;
  tenant_id: string;
  claim_id: string;
  employee_id: string;
  first_sick_date: string;
  last_sick_date: string | null;
  qualifying_weekdays: number[];
  linked_episode_id: string | null;
  started_before_2026_04_06: boolean;
  fit_note_reference: string | null;
  evidence_received_date: string | null;
  created_at: string;
  updated_at: string;
}

export interface StatutoryPaymentSchedule {
  claim_id: string;
  payment_type: StatutoryPaymentType;
  eligible: boolean;
  reason: string;
  weeks: Record<string, string | number>[];
  total_amount: string;
  total_recoverable: string;
  total_compensation: string;
}

export interface StatutoryPaymentAllocation {
  id: string;
  claim_id: string;
  employee_id: string;
  pay_run_id: string;
  payment_type: StatutoryPaymentType;
  amount: string;
  recoverable_amount: string;
  compensation_amount: string;
  eligible_days: number;
  calculation_hash: string;
  calculation_evidence: Record<string, unknown>;
  payment_period_start: string;
  payment_period_end: string;
}

export interface HmrcConnection {
  id: string;
  tenant_id: string;
  environment: string;
  auth_mode: string;
  status: string;
  sender_id_mask: string | null;
  credential_secret_ref: string | null;
  vendor_id: string | null;
  product_id: string | null;
  last_tested_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface HmrcConnectionUpsert {
  environment: 'sandbox' | 'production';
  auth_mode: 'transaction_engine' | 'oauth';
  status: 'not_configured' | 'configured';
  sender_id_mask?: string | null;
  credential_secret_ref?: string | null;
  vendor_id?: string | null;
  product_id?: string | null;
}

export interface EmployeeRtiProfile {
  id: string;
  tenant_id: string;
  employee_id: string;
  title: string | null;
  date_of_birth: string | null;
  gender: string | null;
  address_line_1: string | null;
  address_line_2: string | null;
  city: string | null;
  county: string | null;
  postcode: string | null;
  country: string;
  payroll_id: string;
  old_payroll_id: string | null;
  payroll_id_changed: boolean;
  irregular_payment_pattern: boolean;
  hours_normally_worked: string | null;
  starter_declaration: string | null;
  workplace_postcode: string | null;
  leaving_date: string | null;
  payment_after_leaving: boolean;
  created_at: string;
  updated_at: string;
}

export interface EmployeeRtiProfileUpsert {
  title?: string | null;
  date_of_birth?: string | null;
  gender?: 'M' | 'F' | 'U' | null;
  address_line_1?: string | null;
  address_line_2?: string | null;
  city?: string | null;
  county?: string | null;
  postcode?: string | null;
  country?: string;
  payroll_id?: string | null;
  old_payroll_id?: string | null;
  payroll_id_changed?: boolean;
  irregular_payment_pattern?: boolean;
  hours_normally_worked?: 'A' | 'B' | 'C' | 'D' | 'E' | null;
  starter_declaration?: 'A' | 'B' | 'C' | null;
  workplace_postcode?: string | null;
  leaving_date?: string | null;
  payment_after_leaving?: boolean;
}

export interface EmployeeRtiProfileRow {
  employee_id: string;
  employee_number: string;
  employee_name: string;
  national_insurance_number_mask: string;
  profile: EmployeeRtiProfile | null;
}

export interface RtiReadinessIssue {
  severity: 'error' | 'warning';
  code: string;
  message: string;
  employee_id: string | null;
  employee_name: string | null;
}

export interface RtiReadiness {
  ready: boolean;
  pay_run_id: string;
  tenant_id: string;
  issue_count: number;
  warning_count: number;
  employee_count: number;
  issues: RtiReadinessIssue[];
}

export interface EpsReadiness {
  ready: boolean;
  tenant_id: string;
  tax_year: number;
  tax_month: number;
  issue_count: number;
  warning_count: number;
  issues: RtiReadinessIssue[];
}

export interface FpsDraftCreate {
  environment: 'sandbox' | 'production';
  final_submission_for_year?: boolean;
  late_reporting_reason?: 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G' | 'H' | null;
  force_replace_draft?: boolean;
}

export interface EpsDraftCreate {
  environment: 'sandbox' | 'production';
  tax_year: number;
  tax_month: number;
  period_start: string;
  period_end: string;
  no_payment_for_period?: boolean;
  period_of_inactivity_from?: string | null;
  period_of_inactivity_to?: string | null;
  employment_allowance_claim?: boolean;
  apprenticeship_levy_due_ytd?: string;
  cis_deductions_suffered_ytd?: string;
  smp_recovered_ytd?: string;
  smp_compensation_ytd?: string;
  spp_recovered_ytd?: string;
  spp_compensation_ytd?: string;
  sap_recovered_ytd?: string;
  sap_compensation_ytd?: string;
  shpp_recovered_ytd?: string;
  shpp_compensation_ytd?: string;
  spbp_recovered_ytd?: string;
  spbp_compensation_ytd?: string;
  correction_of_submission_id?: string | null;
  force_replace_draft?: boolean;
}

export interface RtiSubmission {
  id: string;
  tenant_id: string;
  pay_run_id: string | null;
  submission_type: string;
  environment: string;
  status: string;
  tax_year: number;
  period_number: number;
  tax_month: number | null;
  period_start: string | null;
  period_end: string | null;
  correction_of_submission_id: string | null;
  correlation_id: string;
  conversation_id: string | null;
  message_class: string;
  gateway_test: boolean;
  final_submission_for_year: boolean;
  late_reporting_reason: string | null;
  payload_hash: string;
  xml_hash: string;
  irmark: string;
  redacted_xml_preview: string;
  validation_errors: Record<string, unknown>[];
  hmrc_response_code: string | null;
  hmrc_response_message: string | null;
  hmrc_correlation_id: string | null;
  submitted_at: string | null;
  accepted_at: string | null;
  rejected_at: string | null;
  retry_after_at: string | null;
  reconciled_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RtiEpsDetail {
  id: string;
  tenant_id: string;
  submission_id: string;
  tax_year: number;
  tax_month: number;
  period_start: string;
  period_end: string;
  no_payment_for_period: boolean;
  period_of_inactivity_from: string | null;
  period_of_inactivity_to: string | null;
  employment_allowance_claim: boolean;
  apprenticeship_levy_due_ytd: string;
  cis_deductions_suffered_ytd: string;
  smp_recovered_ytd: string;
  smp_compensation_ytd: string;
  spp_recovered_ytd: string;
  spp_compensation_ytd: string;
  sap_recovered_ytd: string;
  sap_compensation_ytd: string;
  shpp_recovered_ytd: string;
  shpp_compensation_ytd: string;
  spbp_recovered_ytd: string;
  spbp_compensation_ytd: string;
  created_at: string;
  updated_at: string;
}

export interface RtiCorrectionDraftCreate {
  reason?: string;
  late_reporting_reason?: 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G' | 'H';
  force_replace_draft?: boolean;
  eps?: EpsDraftCreate | null;
}

export interface RtiSubmissionAttempt {
  id: string;
  tenant_id: string;
  submission_id: string;
  attempt_number: number;
  endpoint_url: string;
  request_xml_hash: string;
  http_status: number | null;
  response_code: string | null;
  response_message: string | null;
  redacted_response_body: string | null;
  error_type: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface RtiSubmissionEvent {
  id: string;
  tenant_id: string;
  submission_id: string;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  payload: Record<string, unknown>;
  created_by_user_id: string | null;
  created_at: string;
}

export interface RtiRetryJob {
  id: string;
  tenant_id: string;
  submission_id: string;
  status: string;
  reason: string;
  attempts_count: number;
  max_attempts: number;
  next_attempt_at: string;
  locked_at: string | null;
  last_error: string | null;
  created_by_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface RtiRetryProcessResult {
  processed: number;
  accepted: number;
  failed: number;
  queued_remaining: number;
}

export interface RtiReconciliationItem {
  id: string;
  tenant_id: string;
  submission_id: string;
  tax_year: number;
  tax_month: number | null;
  period_number: number;
  item_type: string;
  status: string;
  expected_amount: string;
  hmrc_amount: string | null;
  difference_amount: string;
  hmrc_reference: string | null;
  description: string;
  resolved_at: string | null;
  resolved_by_user_id: string | null;
  resolution_note: string | null;
  created_at: string;
  updated_at: string;
}

/**
 * Thin wrapper around HttpClient for the backend API.
 *
 * Feature modules keep state locally for now; the service gives the Angular
 * shell a typed contract over the FastAPI BFF surface.
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly base = environment.apiBaseUrl;

  health(): Observable<HealthStatus> {
    return this.http.get<HealthStatus>(`${this.base}/health`);
  }

  milestone(): Observable<MilestoneInfo> {
    return this.http.get<MilestoneInfo>(`${this.base}/meta/milestone`);
  }

  listEmployees(): Observable<Employee[]> {
    return this.http.get<Employee[]>(`${this.base}/employees`);
  }

  getEmployee(id: string): Observable<Employee> {
    return this.http.get<Employee>(`${this.base}/employees/${id}`);
  }

  listTenants(): Observable<Tenant[]> {
    return this.http.get<Tenant[]>(`${this.base}/tenants`);
  }

  updateTenant(id: string, payload: TenantUpdate): Observable<Tenant> {
    return this.http.put<Tenant>(`${this.base}/tenants/${id}`, payload);
  }

  framework(): Observable<PayrollFramework> {
    return this.http.get<PayrollFramework>(`${this.base}/framework`);
  }

  listPayRuns(): Observable<PayRunSummary[]> {
    return this.http.get<PayRunSummary[]>(`${this.base}/pay-runs`);
  }

  listPensionSchemes(): Observable<PensionScheme[]> {
    return this.http.get<PensionScheme[]>(`${this.base}/pension/schemes`);
  }

  createPensionScheme(payload: Partial<PensionScheme>, idempotencyKey: string): Observable<PensionScheme> {
    return this.http.post<PensionScheme>(`${this.base}/pension/schemes`, payload, { headers: { 'Idempotency-Key': idempotencyKey } });
  }

  updatePensionScheme(id: string, payload: PensionSchemeUpdate): Observable<PensionScheme> {
    return this.http.put<PensionScheme>(`${this.base}/pension/schemes/${id}`, payload);
  }

  closePensionScheme(id: string): Observable<PensionScheme> {
    return this.http.post<PensionScheme>(`${this.base}/pension/schemes/${id}/close`, {});
  }

  listPensionAssessments(employeeId?: string): Observable<PensionAssessment[]> {
    return this.http.get<PensionAssessment[]>(`${this.base}/pension/assessments`, {
      params: employeeId ? { employee_id: employeeId } : {},
    });
  }

  listPensionMemberships(employeeId?: string): Observable<PensionMembership[]> {
    return this.http.get<PensionMembership[]>(`${this.base}/pension/memberships`, {
      params: employeeId ? { employee_id: employeeId } : {},
    });
  }

  getContributionSchedule(schemeId: string, payRunId: string): Observable<Blob> {
    return this.http.get(
      `${this.base}/pension/schemes/${schemeId}/pay-runs/${payRunId}/contribution-schedule`,
      { responseType: 'blob' },
    );
  }

  listPensionContributions(filter: PensionHistoryFilter = {}): Observable<PensionContribution[]> {
    return this.http.get<PensionContribution[]>(`${this.base}/pension/contributions`, {
      params: { ...filter },
    });
  }

  listPensionSubmissions(filter: PensionHistoryFilter = {}): Observable<PensionSubmission[]> {
    return this.http.get<PensionSubmission[]>(`${this.base}/pension/submissions`, {
      params: { ...filter },
    });
  }

  optOutPension(employeeId: string): Observable<PensionMembership> {
    return this.http.post<PensionMembership>(`${this.base}/pension/memberships/${employeeId}/opt-out`, {});
  }

  optInPension(employeeId: string): Observable<PensionMembership> {
    return this.http.post<PensionMembership>(`${this.base}/pension/memberships/${employeeId}/opt-in`, {});
  }

  listPensionPostponements(filter: PensionHistoryFilter = {}): Observable<PensionPostponement[]> {
    return this.http.get<PensionPostponement[]>(`${this.base}/pension/postponements`, {
      params: filter.employee_id ? { employee_id: filter.employee_id } : {},
    });
  }

  reEnrolPension(employeeId: string): Observable<PensionMembership> {
    return this.http.post<PensionMembership>(`${this.base}/pension/memberships/${employeeId}/re-enrol`, {});
  }

  createPensionPostponement(payload: { employee_id: string; scheme_id: string; start_date: string; deferral_date: string; reason: string }): Observable<PensionPostponement> {
    return this.http.post<PensionPostponement>(`${this.base}/pension/postponements`, payload);
  }

  submitPension(payload: { scheme_id: string; pay_run_id: string; dry_run: boolean }, idempotencyKey: string): Observable<PensionSubmission> {
    return this.http.post<PensionSubmission>(`${this.base}/pension/submissions`, payload, { headers: { 'Idempotency-Key': idempotencyKey } });
  }

  getPayRun(id: string): Observable<PayRun> {
    return this.http.get<PayRun>(`${this.base}/pay-runs/${id}`);
  }

  listTaxCodeHistory(employeeId?: string): Observable<TaxCodeHistory[]> {
    const suffix = employeeId ? `?employee_id=${employeeId}` : '';
    return this.http.get<TaxCodeHistory[]>(`${this.base}/tax-code-history${suffix}`);
  }

  createTaxCodeHistory(
    payload: TaxCodeHistoryCreate,
    idempotencyKey: string,
  ): Observable<TaxCodeHistory> {
    return this.http.post<TaxCodeHistory>(`${this.base}/tax-code-history`, payload, {
      headers: { 'Idempotency-Key': idempotencyKey },
    });
  }

  createPayRun(payload: PayRunCreate, idempotencyKey: string): Observable<PayRun> {
    return this.http.post<PayRun>(`${this.base}/pay-runs`, payload, {
      headers: { 'Idempotency-Key': idempotencyKey },
    });
  }

  listStatutoryPaymentClaims(employeeId?: string): Observable<StatutoryPaymentClaim[]> {
    const suffix = employeeId ? `?employee_id=${encodeURIComponent(employeeId)}` : '';
    return this.http.get<StatutoryPaymentClaim[]>(`${this.base}/statutory-payments/claims${suffix}`);
  }

  createStatutoryPaymentClaim(
    payload: StatutoryPaymentClaimCreate,
    idempotencyKey: string,
  ): Observable<StatutoryPaymentClaim> {
    return this.http.post<StatutoryPaymentClaim>(`${this.base}/statutory-payments/claims`, payload, {
      headers: { 'Idempotency-Key': idempotencyKey },
    });
  }

  assessStatutoryPaymentClaim(id: string): Observable<StatutoryPaymentEligibility> {
    return this.http.post<StatutoryPaymentEligibility>(
      `${this.base}/statutory-payments/claims/${id}/eligibility`,
      {},
    );
  }

  updateStatutoryPaymentClaim(
    id: string,
    payload: StatutoryPaymentClaimUpdate,
  ): Observable<StatutoryPaymentClaim> {
    return this.http.put<StatutoryPaymentClaim>(
      `${this.base}/statutory-payments/claims/${id}`,
      payload,
    );
  }

  approveStatutoryPaymentClaim(id: string): Observable<StatutoryPaymentClaim> {
    return this.http.post<StatutoryPaymentClaim>(
      `${this.base}/statutory-payments/claims/${id}/approve`,
      {},
    );
  }

  rejectStatutoryPaymentClaim(id: string): Observable<StatutoryPaymentClaim> {
    return this.http.post<StatutoryPaymentClaim>(
      `${this.base}/statutory-payments/claims/${id}/reject`,
      {},
    );
  }

  listSicknessAbsenceEpisodes(id: string): Observable<SicknessAbsenceEpisode[]> {
    return this.http.get<SicknessAbsenceEpisode[]>(
      `${this.base}/statutory-payments/claims/${id}/absence`,
    );
  }

  addSicknessAbsenceEpisode(
    id: string,
    payload: SicknessAbsenceCreate,
  ): Observable<SicknessAbsenceEpisode> {
    return this.http.post<SicknessAbsenceEpisode>(
      `${this.base}/statutory-payments/claims/${id}/absence`,
      payload,
    );
  }

  getStatutoryPaymentSchedule(id: string): Observable<StatutoryPaymentSchedule> {
    return this.http.get<StatutoryPaymentSchedule>(
      `${this.base}/statutory-payments/claims/${id}/schedule`,
    );
  }

  listPayRunStatutoryAllocations(payRunId: string): Observable<StatutoryPaymentAllocation[]> {
    return this.http.get<StatutoryPaymentAllocation[]>(
      `${this.base}/statutory-payments/pay-runs/${payRunId}/allocations`,
    );
  }

  getHmrcConnection(environment = 'sandbox'): Observable<HmrcConnection | null> {
    return this.http.get<HmrcConnection | null>(
      `${this.base}/rti/hmrc-connection?environment=${environment}`,
    );
  }

  upsertHmrcConnection(payload: HmrcConnectionUpsert): Observable<HmrcConnection> {
    return this.http.put<HmrcConnection>(`${this.base}/rti/hmrc-connection`, payload);
  }

  listEmployeeRtiProfiles(): Observable<EmployeeRtiProfileRow[]> {
    return this.http.get<EmployeeRtiProfileRow[]>(`${this.base}/rti/employee-profiles`);
  }

  upsertEmployeeRtiProfile(
    employeeId: string,
    payload: EmployeeRtiProfileUpsert,
  ): Observable<EmployeeRtiProfile> {
    return this.http.put<EmployeeRtiProfile>(
      `${this.base}/rti/employee-profiles/${employeeId}`,
      payload,
    );
  }

  fpsReadiness(payRunId: string, lateReportingReason?: string | null): Observable<RtiReadiness> {
    const query = lateReportingReason ? `?late_reporting_reason=${lateReportingReason}` : '';
    return this.http.get<RtiReadiness>(`${this.base}/rti/readiness/pay-runs/${payRunId}${query}`);
  }

  createFpsDraft(
    payRunId: string,
    payload: FpsDraftCreate,
    idempotencyKey: string,
  ): Observable<RtiSubmission> {
    return this.http.post<RtiSubmission>(`${this.base}/rti/fps/pay-runs/${payRunId}/draft`, payload, {
      headers: { 'Idempotency-Key': idempotencyKey },
    });
  }

  epsReadiness(payload: EpsDraftCreate): Observable<EpsReadiness> {
    return this.http.post<EpsReadiness>(`${this.base}/rti/eps/readiness`, payload);
  }

  createEpsDraft(payload: EpsDraftCreate, idempotencyKey: string): Observable<RtiSubmission> {
    return this.http.post<RtiSubmission>(`${this.base}/rti/eps/draft`, payload, {
      headers: { 'Idempotency-Key': idempotencyKey },
    });
  }

  validateRtiSubmission(submissionId: string): Observable<RtiSubmission> {
    return this.http.post<RtiSubmission>(`${this.base}/rti/submissions/${submissionId}/validate`, {});
  }

  submitRtiSubmission(submissionId: string, dryRun = true): Observable<RtiSubmission> {
    return this.http.post<RtiSubmission>(`${this.base}/rti/submissions/${submissionId}/submit`, {
      dry_run: dryRun,
    });
  }

  createRtiCorrectionDraft(
    submissionId: string,
    payload: RtiCorrectionDraftCreate = {
      reason: 'UI correction draft',
      late_reporting_reason: 'H',
      force_replace_draft: true,
    },
  ): Observable<RtiSubmission> {
    return this.http.post<RtiSubmission>(
      `${this.base}/rti/submissions/${submissionId}/correction-draft`,
      payload,
    );
  }

  pollRtiSubmission(submissionId: string, dryRun = true): Observable<RtiSubmission> {
    return this.http.post<RtiSubmission>(`${this.base}/rti/submissions/${submissionId}/poll`, {
      dry_run: dryRun,
    });
  }

  queueRtiRetry(submissionId: string): Observable<RtiRetryJob> {
    return this.http.post<RtiRetryJob>(`${this.base}/rti/submissions/${submissionId}/retry`, {
      reason: 'Manual retry from RTI workspace',
      max_attempts: 3,
    });
  }

  listRtiRetryJobs(): Observable<RtiRetryJob[]> {
    return this.http.get<RtiRetryJob[]>(`${this.base}/rti/retry-jobs`);
  }

  processRtiRetryJobs(dryRun = true): Observable<RtiRetryProcessResult> {
    return this.http.post<RtiRetryProcessResult>(`${this.base}/rti/retry-jobs/process`, {
      dry_run: dryRun,
      limit: 10,
    });
  }

  listRtiReconciliation(): Observable<RtiReconciliationItem[]> {
    return this.http.get<RtiReconciliationItem[]>(`${this.base}/rti/reconciliation`);
  }

  resolveRtiReconciliation(itemId: string, note: string): Observable<RtiReconciliationItem> {
    return this.http.post<RtiReconciliationItem>(`${this.base}/rti/reconciliation/${itemId}/resolve`, {
      resolution_note: note,
    });
  }

  listRtiSubmissions(): Observable<RtiSubmission[]> {
    return this.http.get<RtiSubmission[]>(`${this.base}/rti/submissions`);
  }

  getRtiSubmission(submissionId: string): Observable<RtiSubmission> {
    return this.http.get<RtiSubmission>(`${this.base}/rti/submissions/${submissionId}`);
  }

  getRtiEpsDetail(submissionId: string): Observable<RtiEpsDetail> {
    return this.http.get<RtiEpsDetail>(`${this.base}/rti/submissions/${submissionId}/eps-detail`);
  }

  listRtiSubmissionAttempts(submissionId: string): Observable<RtiSubmissionAttempt[]> {
    return this.http.get<RtiSubmissionAttempt[]>(
      `${this.base}/rti/submissions/${submissionId}/attempts`,
    );
  }

  listRtiSubmissionEvents(submissionId: string): Observable<RtiSubmissionEvent[]> {
    return this.http.get<RtiSubmissionEvent[]>(
      `${this.base}/rti/submissions/${submissionId}/events`,
    );
  }

  getMfaStatus(): Observable<MfaStatus> {
    return this.http.get<MfaStatus>(`${this.base}/auth/mfa/status`);
  }

  setupMfa(): Observable<MfaSetup> {
    return this.http.post<MfaSetup>(`${this.base}/auth/mfa/setup`, {});
  }

  verifyMfa(code: string): Observable<MfaVerifyResult> {
    return this.http.post<MfaVerifyResult>(`${this.base}/auth/mfa/verify`, { code });
  }
}
