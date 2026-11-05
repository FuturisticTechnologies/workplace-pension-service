import { CommonModule } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';

import {
  ApiService,
  CatalogItem,
  EmployeeRtiProfileRow,
  EmployeeRtiProfileUpsert,
  EpsDraftCreate,
  EpsReadiness,
  FpsDraftCreate,
  HmrcConnection,
  HmrcConnectionUpsert,
  PayRunSummary,
  PayrollFramework,
  RtiEpsDetail,
  RtiReadiness,
  RtiReconciliationItem,
  RtiRetryJob,
  RtiSubmission,
  RtiSubmissionAttempt,
  RtiSubmissionEvent,
} from '../../core/services/api.service';

@Component({
  selector: 'pf-rti',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="pf-page">
      <header class="pf-page__header">
        <div>
          <h1>RTI submissions</h1>
          <p class="pf-muted">HMRC FPS/EPS readiness, corrections, retry queue and reconciliation audit.</p>
        </div>
      </header>

      @if (error()) {
        <div class="pf-panel pf-panel--error">
          <strong>RTI unavailable</strong>
          <p>{{ error() }}</p>
        </div>
      }
      @if (message()) {
        <div class="pf-panel pf-panel--success">{{ message() }}</div>
      }

      <div class="pf-grid pf-grid--top">
        <form class="pf-panel pf-form" [formGroup]="connectionForm" (ngSubmit)="saveConnection()">
          <h2>HMRC gateway</h2>
          <div class="pf-form__grid">
            <label>
              Environment
              <select formControlName="environment" (change)="loadConnection()">
                @for (environment of framework()?.hmrc_environments ?? fallbackEnvironments; track environment.code) {
                  <option [value]="environment.code">{{ environment.label }}</option>
                }
              </select>
            </label>
            <label>
              Auth mode
              <select formControlName="auth_mode">
                <option value="transaction_engine">Transaction Engine</option>
                <option value="oauth">OAuth</option>
              </select>
            </label>
            <label>
              Status
              <select formControlName="status">
                <option value="not_configured">Not configured</option>
                <option value="configured">Configured</option>
              </select>
            </label>
            <label>
              Sender ID mask
              <input type="text" formControlName="sender_id_mask" placeholder="****5678" />
            </label>
            <label class="pf-form__wide">
              Secret reference
              <input type="text" formControlName="credential_secret_ref" placeholder="vault://hmrc/sender" />
            </label>
            <label>
              Vendor ID
              <input type="text" formControlName="vendor_id" />
            </label>
            <label>
              Product ID
              <input type="text" formControlName="product_id" />
            </label>
          </div>
          @if (connection(); as currentConnection) {
            <p class="pf-muted">
              Saved {{ currentConnection.environment }} connection, updated
              {{ currentConnection.updated_at | date: 'medium' }}.
            </p>
          }
          <button type="submit" [disabled]="savingConnection()">
            {{ savingConnection() ? 'Saving...' : 'Save gateway' }}
          </button>
        </form>

        <form class="pf-panel pf-form" [formGroup]="workflowForm" (ngSubmit)="createDraft()">
          <h2>FPS workflow</h2>
          <div class="pf-form__grid">
            <label class="pf-form__wide">
              Pay run
              <select formControlName="pay_run_id">
                <option value="">Select pay run</option>
                @for (run of payRuns(); track run.id) {
                  <option [value]="run.id">
                    {{ run.calculated_at | date: 'mediumDate' }} -
                    {{ run.employee_count }} employees -
                    {{ money(run.net_pay, run.currency) }}
                  </option>
                }
              </select>
            </label>
            <label>
              Environment
              <select formControlName="environment">
                @for (environment of framework()?.hmrc_environments ?? fallbackEnvironments; track environment.code) {
                  <option [value]="environment.code">{{ environment.label }}</option>
                }
              </select>
            </label>
            <label>
              Late reason
              <select formControlName="late_reporting_reason">
                <option value="">None</option>
                @for (reason of framework()?.rti_late_reporting_reasons ?? []; track reason.code) {
                  <option [value]="reason.code">{{ reason.code }} - {{ reason.label }}</option>
                }
              </select>
            </label>
          </div>

          <div class="pf-check-row">
            <label class="pf-check">
              <input type="checkbox" formControlName="final_submission_for_year" />
              Final submission for tax year
            </label>
            <label class="pf-check">
              <input type="checkbox" formControlName="force_replace_draft" />
              Replace existing draft
            </label>
            <label class="pf-check">
              <input type="checkbox" formControlName="dry_run" />
              Dry run
            </label>
          </div>

          <div class="pf-button-row">
            <button
              type="button"
              class="pf-secondary-button"
              [disabled]="!selectedPayRunId()"
              (click)="checkReadiness()"
            >
              Check readiness
            </button>
            <button type="submit" [disabled]="workflowForm.controls.pay_run_id.invalid || drafting()">
              {{ drafting() ? 'Creating...' : 'Create FPS draft' }}
            </button>
            <button
              type="button"
              class="pf-secondary-button"
              [disabled]="!selectedSubmission() || submitting()"
              (click)="submitSelected()"
            >
              {{ submitting() ? 'Submitting...' : 'Submit selected' }}
            </button>
          </div>
        </form>

        <form class="pf-panel pf-form" [formGroup]="epsForm" (ngSubmit)="createEpsDraft()">
          <h2>EPS workflow</h2>
          @if (epsCorrectionOriginalId(); as correctionId) {
            <div class="pf-inline-notice">
              <span>EPS correction for <code>{{ shortHash(correctionId) }}</code></span>
              <button type="button" class="pf-table-button" (click)="clearEpsCorrectionMode()">Clear</button>
            </div>
          }
          <div class="pf-form__grid">
            <label>
              Tax year
              <input type="number" formControlName="tax_year" />
            </label>
            <label>
              Tax month
              <input type="number" min="1" max="12" formControlName="tax_month" />
            </label>
            <label>
              Period start
              <input type="date" formControlName="period_start" />
            </label>
            <label>
              Period end
              <input type="date" formControlName="period_end" />
            </label>
            <label>
              Environment
              <select formControlName="environment">
                @for (environment of framework()?.hmrc_environments ?? fallbackEnvironments; track environment.code) {
                  <option [value]="environment.code">{{ environment.label }}</option>
                }
              </select>
            </label>
            <label>
              CIS suffered YTD
              <input type="number" min="0" step="0.01" formControlName="cis_deductions_suffered_ytd" />
            </label>
            <label>
              Apprenticeship levy YTD
              <input type="number" min="0" step="0.01" formControlName="apprenticeship_levy_due_ytd" />
            </label>
            <label>
              SMP recovered YTD
              <input type="number" min="0" step="0.01" formControlName="smp_recovered_ytd" />
            </label>
            <label>
              SMP compensation YTD
              <input type="number" min="0" step="0.01" formControlName="smp_compensation_ytd" />
            </label>
            <label>
              SPP recovered YTD
              <input type="number" min="0" step="0.01" formControlName="spp_recovered_ytd" />
            </label>
            <label>
              SPP compensation YTD
              <input type="number" min="0" step="0.01" formControlName="spp_compensation_ytd" />
            </label>
            <label>
              SAP recovered YTD
              <input type="number" min="0" step="0.01" formControlName="sap_recovered_ytd" />
            </label>
            <label>
              SAP compensation YTD
              <input type="number" min="0" step="0.01" formControlName="sap_compensation_ytd" />
            </label>
            <label>
              ShPP recovered YTD
              <input type="number" min="0" step="0.01" formControlName="shpp_recovered_ytd" />
            </label>
            <label>
              ShPP compensation YTD
              <input type="number" min="0" step="0.01" formControlName="shpp_compensation_ytd" />
            </label>
            <label>
              SPBP recovered YTD
              <input type="number" min="0" step="0.01" formControlName="spbp_recovered_ytd" />
            </label>
            <label>
              SPBP compensation YTD
              <input type="number" min="0" step="0.01" formControlName="spbp_compensation_ytd" />
            </label>
            <label>
              Inactive from
              <input type="date" formControlName="period_of_inactivity_from" />
            </label>
            <label>
              Inactive to
              <input type="date" formControlName="period_of_inactivity_to" />
            </label>
          </div>
          <div class="pf-check-row">
            <label class="pf-check">
              <input type="checkbox" formControlName="no_payment_for_period" />
              No payment period
            </label>
            <label class="pf-check">
              <input type="checkbox" formControlName="employment_allowance_claim" />
              Employment allowance
            </label>
            <label class="pf-check">
              <input type="checkbox" formControlName="force_replace_draft" />
              Replace existing draft
            </label>
          </div>
          <div class="pf-button-row">
            <button type="button" class="pf-secondary-button" [disabled]="epsForm.invalid" (click)="checkEpsReadiness()">
              Check EPS
            </button>
            <button type="submit" [disabled]="epsForm.invalid || epsDrafting()">
              {{
                epsDrafting()
                  ? 'Creating...'
                  : epsCorrectionOriginalId()
                    ? 'Create EPS correction'
                    : 'Create EPS draft'
              }}
            </button>
          </div>
        </form>
      </div>

      @if (readiness(); as state) {
        <article class="pf-panel">
          <div class="pf-section-title">
            <h2>Readiness</h2>
            <span class="pf-status" [class.pf-status--ready]="state.ready">
              {{ state.ready ? 'Ready' : state.issue_count + ' blocker(s)' }}
            </span>
          </div>
          <div class="pf-summary-row">
            <span>{{ state.employee_count }} employees</span>
            <span>{{ state.issue_count }} errors</span>
            <span>{{ state.warning_count }} warnings</span>
          </div>
          @if (state.issues.length > 0) {
            <div class="pf-issue-list">
              @for (issue of state.issues; track issue.code + issue.employee_id) {
                <div class="pf-issue" [class.pf-issue--warning]="issue.severity === 'warning'">
                  <strong>{{ issue.code }}</strong>
                  <span>{{ issue.employee_name ? issue.employee_name + ': ' : '' }}{{ issue.message }}</span>
                </div>
              }
            </div>
          }
        </article>
      }

      @if (epsReadiness(); as state) {
        <article class="pf-panel">
          <div class="pf-section-title">
            <h2>EPS readiness</h2>
            <span class="pf-status" [class.pf-status--ready]="state.ready">
              {{ state.ready ? 'Ready' : state.issue_count + ' blocker(s)' }}
            </span>
          </div>
          <div class="pf-summary-row">
            <span>Tax year {{ state.tax_year }}</span>
            <span>Month {{ state.tax_month }}</span>
            <span>{{ state.issue_count }} errors</span>
            <span>{{ state.warning_count }} warnings</span>
          </div>
          @if (state.issues.length > 0) {
            <div class="pf-issue-list">
              @for (issue of state.issues; track issue.code + issue.message) {
                <div class="pf-issue" [class.pf-issue--warning]="issue.severity === 'warning'">
                  <strong>{{ issue.code }}</strong>
                  <span>{{ issue.message }}</span>
                </div>
              }
            </div>
          }
        </article>
      }

      <div class="pf-grid pf-grid--profiles">
        <article class="pf-panel">
          <div class="pf-section-title">
            <h2>Employee RTI profiles</h2>
            <span class="pf-muted">{{ completedProfiles() }} / {{ profileRows().length }} complete</span>
          </div>
          <div class="pf-table-wrap">
            <table class="pf-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Payroll ID</th>
                  <th>NINO</th>
                  <th>Hours</th>
                  <th>Starter</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                @for (row of profileRows(); track row.employee_id) {
                  <tr
                    class="pf-click-row"
                    [class.pf-click-row--active]="selectedProfileRow()?.employee_id === row.employee_id"
                    (click)="selectProfile(row)"
                  >
                    <td>{{ row.employee_name }} <code>{{ row.employee_number }}</code></td>
                    <td>{{ row.profile?.payroll_id ?? row.employee_number }}</td>
                    <td>{{ row.national_insurance_number_mask }}</td>
                    <td>{{ row.profile?.hours_normally_worked ?? '-' }}</td>
                    <td>{{ row.profile?.starter_declaration ?? '-' }}</td>
                    <td>
                      <span class="pf-status" [class.pf-status--ready]="isProfileComplete(row)">
                        {{ isProfileComplete(row) ? 'Complete' : 'Missing' }}
                      </span>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </article>

        <form class="pf-panel pf-form" [formGroup]="profileForm" (ngSubmit)="saveProfile()">
          <h2>Profile detail</h2>
          @if (selectedProfileRow(); as row) {
            <p class="pf-muted">{{ row.employee_name }} - {{ row.employee_number }}</p>
          } @else {
            <p class="pf-muted">Select an employee profile.</p>
          }
          <div class="pf-form__grid">
            <label>
              Title
              <input type="text" formControlName="title" />
            </label>
            <label>
              Date of birth
              <input type="date" formControlName="date_of_birth" />
            </label>
            <label>
              Gender
              <select formControlName="gender">
                <option value="">Select</option>
                <option value="M">Male</option>
                <option value="F">Female</option>
                <option value="U">Unspecified</option>
              </select>
            </label>
            <label>
              Payroll ID
              <input type="text" formControlName="payroll_id" />
            </label>
            <label>
              Hours band
              <select formControlName="hours_normally_worked">
                <option value="">Select</option>
                @for (band of framework()?.rti_hours_bands ?? []; track band.code) {
                  <option [value]="band.code">{{ band.code }} - {{ band.label }}</option>
                }
              </select>
            </label>
            <label>
              Starter declaration
              <select formControlName="starter_declaration">
                <option value="">Select</option>
                @for (declaration of framework()?.rti_starter_declarations ?? []; track declaration.code) {
                  <option [value]="declaration.code">{{ declaration.code }} - {{ declaration.label }}</option>
                }
              </select>
            </label>
            <label class="pf-form__wide">
              Address line 1
              <input type="text" formControlName="address_line_1" />
            </label>
            <label>
              Address line 2
              <input type="text" formControlName="address_line_2" />
            </label>
            <label>
              Town/city
              <input type="text" formControlName="city" />
            </label>
            <label>
              County
              <input type="text" formControlName="county" />
            </label>
            <label>
              Postcode
              <input type="text" formControlName="postcode" />
            </label>
            <label>
              Country
              <input type="text" maxlength="2" formControlName="country" />
            </label>
            <label>
              Workplace postcode
              <input type="text" formControlName="workplace_postcode" />
            </label>
            <label>
              Old payroll ID
              <input type="text" formControlName="old_payroll_id" />
            </label>
            <label>
              Leaving date
              <input type="date" formControlName="leaving_date" />
            </label>
          </div>

          <div class="pf-check-row">
            <label class="pf-check">
              <input type="checkbox" formControlName="payroll_id_changed" />
              Payroll ID changed
            </label>
            <label class="pf-check">
              <input type="checkbox" formControlName="irregular_payment_pattern" />
              Irregular payment
            </label>
            <label class="pf-check">
              <input type="checkbox" formControlName="payment_after_leaving" />
              Payment after leaving
            </label>
          </div>

          <button type="submit" [disabled]="!selectedProfileRow() || profileForm.invalid || savingProfile()">
            {{ savingProfile() ? 'Saving...' : 'Save profile' }}
          </button>
        </form>
      </div>

      <article class="pf-panel">
        <div class="pf-section-title">
          <h2>Submission evidence</h2>
          <button type="button" class="pf-secondary-button" (click)="loadSubmissions()">Refresh</button>
        </div>
        @if (submissions().length === 0) {
          <p class="pf-muted">No RTI submissions have been drafted yet.</p>
        } @else {
          <div class="pf-table-wrap">
            <table class="pf-table">
              <thead>
                <tr>
                  <th>Created</th>
                  <th>Type</th>
                  <th>Environment</th>
                  <th>Status</th>
                  <th>Tax year</th>
                  <th>Period</th>
                  <th>XML hash</th>
                  <th>IRmark</th>
                  <th>HMRC response</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                @for (submission of submissions(); track submission.id) {
                  <tr>
                    <td>{{ submission.created_at | date: 'medium' }}</td>
                    <td>{{ submission.submission_type }}</td>
                    <td>{{ submission.environment }}</td>
                    <td>{{ submission.status }}</td>
                    <td>{{ submission.tax_year }}</td>
                    <td>{{ submission.period_number }}</td>
                    <td><code>{{ shortHash(submission.xml_hash) }}</code></td>
                    <td><code>{{ shortHash(submission.irmark) }}</code></td>
                    <td>{{ submission.hmrc_response_code ?? '-' }}</td>
                    <td>
                      <button type="button" class="pf-table-button" (click)="selectSubmission(submission)">
                        Open
                      </button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </article>

      @if (selectedSubmission(); as submission) {
        <div class="pf-grid pf-grid--detail">
          <article class="pf-panel">
            <div class="pf-section-title">
              <h2>Selected submission</h2>
              <div class="pf-button-row">
                <button type="button" class="pf-secondary-button" (click)="validateSelected()">
                  Validate
                </button>
                <button
                  type="button"
                  class="pf-secondary-button"
                  [disabled]="polling() || !canPoll(submission)"
                  (click)="pollSelected()"
                >
                  {{ polling() ? 'Polling...' : 'Poll HMRC' }}
                </button>
                <button
                  type="button"
                  class="pf-secondary-button"
                  [disabled]="retrying() || !canRetry(submission)"
                  (click)="queueRetrySelected()"
                >
                  {{ retrying() ? 'Queueing...' : 'Queue retry' }}
                </button>
                <button
                  type="button"
                  class="pf-secondary-button"
                  [disabled]="!canCorrect(submission)"
                  (click)="createCorrectionForSelected()"
                >
                  Correction
                </button>
              </div>
            </div>
            <dl>
              <dt>Type</dt>
              <dd>{{ submission.submission_type }}</dd>
              <dt>Correlation</dt>
              <dd><code>{{ submission.correlation_id }}</code></dd>
              <dt>Correction of</dt>
              <dd>{{ submission.correction_of_submission_id ?? '-' }}</dd>
              <dt>Payload hash</dt>
              <dd><code>{{ submission.payload_hash }}</code></dd>
              <dt>XML hash</dt>
              <dd><code>{{ submission.xml_hash }}</code></dd>
              <dt>IRmark</dt>
              <dd><code>{{ submission.irmark }}</code></dd>
              <dt>Response</dt>
              <dd>{{ submission.hmrc_response_message ?? '-' }}</dd>
              <dt>Reconciled</dt>
              <dd>{{ submission.reconciled_at ? (submission.reconciled_at | date: 'medium') : '-' }}</dd>
            </dl>
            <pre>{{ submission.redacted_xml_preview }}</pre>
          </article>

          <article class="pf-panel">
            <h2>Attempts and events</h2>
            <div class="pf-mini-list">
              @for (attempt of attempts(); track attempt.id) {
                <div>
                  <strong>
                    #{{ attempt.attempt_number }}
                    {{ attempt.response_code ?? attempt.error_type ?? 'pending' }}
                  </strong>
                  <span>{{ attempt.endpoint_url }}</span>
                </div>
              }
              @if (attempts().length === 0) {
                <p class="pf-muted">No transmission attempts.</p>
              }
            </div>
            <div class="pf-event-list">
              @for (event of events(); track event.id) {
                <div>
                  <strong>{{ event.created_at | date: 'medium' }}</strong>
                  <span>{{ event.event_type }} {{ event.from_status ?? '-' }} -> {{ event.to_status ?? '-' }}</span>
                </div>
              }
            </div>
          </article>
        </div>
      }

      <div class="pf-grid pf-grid--detail">
        <article class="pf-panel">
          <div class="pf-section-title">
            <h2>Retry queue</h2>
            <div class="pf-button-row">
              <button type="button" class="pf-secondary-button" (click)="loadRetryJobs()">Refresh</button>
              <button type="button" class="pf-secondary-button" (click)="processRetryJobs()">Process dry run</button>
            </div>
          </div>
          @if (retryJobs().length === 0) {
            <p class="pf-muted">No retry jobs are queued.</p>
          } @else {
            <div class="pf-table-wrap">
              <table class="pf-table">
                <thead>
                  <tr>
                    <th>Status</th>
                    <th>Next attempt</th>
                    <th>Attempts</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  @for (job of retryJobs(); track job.id) {
                    <tr>
                      <td>{{ job.status }}</td>
                      <td>{{ job.next_attempt_at | date: 'medium' }}</td>
                      <td>{{ job.attempts_count }} / {{ job.max_attempts }}</td>
                      <td>{{ job.last_error ?? job.reason }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </article>

        <article class="pf-panel">
          <div class="pf-section-title">
            <h2>Reconciliation</h2>
            <button type="button" class="pf-secondary-button" (click)="loadReconciliation()">Refresh</button>
          </div>
          @if (reconciliationItems().length === 0) {
            <p class="pf-muted">No HMRC reconciliation records yet.</p>
          } @else {
            <div class="pf-table-wrap">
              <table class="pf-table">
                <thead>
                  <tr>
                    <th>Status</th>
                    <th>Type</th>
                    <th>Expected</th>
                    <th>HMRC</th>
                    <th>Difference</th>
                    <th>Resolve</th>
                  </tr>
                </thead>
                <tbody>
                  @for (item of reconciliationItems(); track item.id) {
                    <tr>
                      <td>{{ item.status }}</td>
                      <td>{{ item.item_type }}</td>
                      <td>{{ money(item.expected_amount, 'GBP') }}</td>
                      <td>{{ item.hmrc_amount ? money(item.hmrc_amount, 'GBP') : '-' }}</td>
                      <td>{{ money(item.difference_amount, 'GBP') }}</td>
                      <td>
                        <button
                          type="button"
                          class="pf-table-button"
                          [disabled]="item.status === 'resolved'"
                          (click)="resolveReconciliation(item)"
                        >
                          Resolve
                        </button>
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </article>
      </div>
    </section>
  `,
  styles: [
    `
      .pf-page {
        max-width: 1220px;
      }

      .pf-page__header {
        display: flex;
        justify-content: space-between;
        gap: 16px;
        align-items: flex-start;
      }

      h1 {
        margin: 0 0 4px;
      }

      h2 {
        margin: 0 0 14px;
        font-size: 15px;
      }

      .pf-muted {
        color: var(--pf-color-ink-muted);
        margin: 0;
      }

      .pf-inline-notice {
        align-items: center;
        background: #f8fafc;
        border: 1px solid var(--pf-color-border);
        border-radius: 8px;
        display: flex;
        gap: 10px;
        justify-content: space-between;
        margin-bottom: 14px;
        padding: 10px 12px;
      }

      .pf-panel {
        margin-top: 22px;
        background: var(--pf-color-surface);
        border: 1px solid var(--pf-color-border);
        border-radius: var(--pf-radius);
        padding: 18px 20px;
        box-shadow: var(--pf-shadow);
      }

      .pf-panel--error {
        border-left: 4px solid var(--pf-color-danger);
        color: var(--pf-color-danger);
      }

      .pf-panel--success {
        border-left: 4px solid var(--pf-color-accent);
        color: #08745f;
      }

      .pf-grid {
        display: grid;
        gap: 16px;
      }

      .pf-grid--top,
      .pf-grid--detail {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        margin-top: 22px;
      }

      .pf-grid--top .pf-panel,
      .pf-grid--detail .pf-panel,
      .pf-grid--profiles .pf-panel {
        margin-top: 0;
      }

      .pf-grid--profiles {
        grid-template-columns: minmax(520px, 1.1fr) minmax(360px, 0.9fr);
        margin-top: 22px;
      }

      .pf-form {
        display: grid;
        gap: 14px;
      }

      .pf-form__grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
      }

      .pf-form__wide {
        grid-column: 1 / -1;
      }

      label {
        display: grid;
        gap: 6px;
        font-size: 12px;
        color: var(--pf-color-ink-muted);
      }

      input,
      select {
        border: 1px solid var(--pf-color-border);
        border-radius: var(--pf-radius);
        padding: 9px 10px;
        font: inherit;
        color: var(--pf-color-ink);
        background: #fff;
        min-width: 0;
      }

      button {
        width: fit-content;
        border: 0;
        border-radius: var(--pf-radius);
        background: var(--pf-color-primary);
        color: #fff;
        padding: 10px 14px;
        font-weight: 600;
        cursor: pointer;

        &:disabled {
          opacity: 0.6;
          cursor: default;
        }
      }

      .pf-secondary-button,
      .pf-table-button {
        border: 1px solid var(--pf-color-border);
        background: #fff;
        color: var(--pf-color-primary);
      }

      .pf-table-button {
        padding: 6px 10px;
        font-size: 12px;
      }

      .pf-check-row,
      .pf-button-row,
      .pf-summary-row {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        align-items: center;
      }

      .pf-check {
        display: inline-flex;
        gap: 6px;
        align-items: center;
        color: var(--pf-color-ink);
      }

      .pf-check input {
        width: auto;
      }

      .pf-section-title {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
      }

      .pf-status {
        display: inline-flex;
        width: fit-content;
        border: 1px solid rgba(185, 28, 28, 0.22);
        border-radius: 999px;
        background: #fef2f2;
        color: #b91c1c;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
      }

      .pf-status--ready {
        border-color: rgba(8, 116, 95, 0.25);
        background: #ecfdf5;
        color: #08745f;
      }

      .pf-issue-list {
        display: grid;
        gap: 8px;
        margin-top: 14px;
      }

      .pf-issue {
        display: grid;
        gap: 4px;
        border-left: 3px solid var(--pf-color-danger);
        background: #fef2f2;
        padding: 10px 12px;
        font-size: 13px;
      }

      .pf-issue--warning {
        border-left-color: #ca8a04;
        background: #fefce8;
      }

      .pf-table-wrap {
        overflow-x: auto;
      }

      .pf-table {
        min-width: 780px;
        width: 100%;
        border-collapse: collapse;

        th,
        td {
          padding: 11px 12px;
          text-align: left;
          border-bottom: 1px solid var(--pf-color-border);
          font-size: 13px;
          white-space: nowrap;
        }

        th {
          background: #f1f5f9;
          color: var(--pf-color-ink-muted);
          font-size: 11px;
          text-transform: uppercase;
          letter-spacing: 0.04em;
        }
      }

      .pf-click-row {
        cursor: pointer;
      }

      .pf-click-row--active {
        background: #f8fafc;
      }

      dl {
        display: grid;
        grid-template-columns: 120px 1fr;
        gap: 8px 12px;
        margin: 0;
        font-size: 13px;
      }

      dt {
        color: var(--pf-color-ink-muted);
      }

      dd {
        margin: 0;
        min-width: 0;
        overflow-wrap: anywhere;
      }

      pre {
        max-height: 380px;
        overflow: auto;
        margin: 16px 0 0;
        border: 1px solid var(--pf-color-border);
        border-radius: var(--pf-radius);
        background: #0f172a;
        color: #e2e8f0;
        padding: 14px;
        font-size: 12px;
        white-space: pre-wrap;
      }

      .pf-mini-list,
      .pf-event-list {
        display: grid;
        gap: 10px;
        margin-bottom: 16px;
      }

      .pf-mini-list div,
      .pf-event-list div {
        display: grid;
        gap: 3px;
        border-bottom: 1px solid var(--pf-color-border);
        padding-bottom: 10px;
        font-size: 13px;
      }

      .pf-mini-list span,
      .pf-event-list span {
        color: var(--pf-color-ink-muted);
        overflow-wrap: anywhere;
      }

      @media (max-width: 980px) {
        .pf-grid--top,
        .pf-grid--profiles,
        .pf-grid--detail,
        .pf-form__grid {
          grid-template-columns: 1fr;
        }
      }
    `,
  ],
})
export class RtiComponent implements OnInit {
  private readonly api = inject(ApiService);

  readonly fallbackEnvironments: CatalogItem[] = [
    { code: 'sandbox', label: 'HMRC test service' },
    { code: 'production', label: 'HMRC live service' },
  ];
  readonly framework = signal<PayrollFramework | null>(null);
  readonly payRuns = signal<PayRunSummary[]>([]);
  readonly profileRows = signal<EmployeeRtiProfileRow[]>([]);
  readonly selectedProfileRow = signal<EmployeeRtiProfileRow | null>(null);
  readonly connection = signal<HmrcConnection | null>(null);
  readonly readiness = signal<RtiReadiness | null>(null);
  readonly epsReadiness = signal<EpsReadiness | null>(null);
  readonly submissions = signal<RtiSubmission[]>([]);
  readonly selectedSubmission = signal<RtiSubmission | null>(null);
  readonly epsCorrectionOriginalId = signal<string | null>(null);
  readonly attempts = signal<RtiSubmissionAttempt[]>([]);
  readonly events = signal<RtiSubmissionEvent[]>([]);
  readonly retryJobs = signal<RtiRetryJob[]>([]);
  readonly reconciliationItems = signal<RtiReconciliationItem[]>([]);
  readonly error = signal<string | null>(null);
  readonly message = signal<string | null>(null);
  readonly savingConnection = signal(false);
  readonly savingProfile = signal(false);
  readonly drafting = signal(false);
  readonly epsDrafting = signal(false);
  readonly submitting = signal(false);
  readonly polling = signal(false);
  readonly retrying = signal(false);

  readonly connectionForm = new FormGroup({
    environment: new FormControl('sandbox', { nonNullable: true }),
    auth_mode: new FormControl('transaction_engine', { nonNullable: true }),
    status: new FormControl('configured', { nonNullable: true }),
    sender_id_mask: new FormControl('', { nonNullable: true }),
    credential_secret_ref: new FormControl('', { nonNullable: true }),
    vendor_id: new FormControl('', { nonNullable: true }),
    product_id: new FormControl('', { nonNullable: true }),
  });

  readonly workflowForm = new FormGroup({
    pay_run_id: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required],
    }),
    environment: new FormControl('sandbox', { nonNullable: true }),
    late_reporting_reason: new FormControl('', { nonNullable: true }),
    final_submission_for_year: new FormControl(false, { nonNullable: true }),
    force_replace_draft: new FormControl(false, { nonNullable: true }),
    dry_run: new FormControl(true, { nonNullable: true }),
  });

  readonly epsForm = new FormGroup({
    environment: new FormControl('sandbox', { nonNullable: true }),
    tax_year: new FormControl(new Date().getFullYear(), {
      nonNullable: true,
      validators: [Validators.required, Validators.min(2026)],
    }),
    tax_month: new FormControl(1, {
      nonNullable: true,
      validators: [Validators.required, Validators.min(1), Validators.max(12)],
    }),
    period_start: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    period_end: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    no_payment_for_period: new FormControl(false, { nonNullable: true }),
    period_of_inactivity_from: new FormControl('', { nonNullable: true }),
    period_of_inactivity_to: new FormControl('', { nonNullable: true }),
    employment_allowance_claim: new FormControl(false, { nonNullable: true }),
    apprenticeship_levy_due_ytd: new FormControl('0.00', { nonNullable: true }),
    cis_deductions_suffered_ytd: new FormControl('0.00', { nonNullable: true }),
    smp_recovered_ytd: new FormControl('0.00', { nonNullable: true }),
    smp_compensation_ytd: new FormControl('0.00', { nonNullable: true }),
    spp_recovered_ytd: new FormControl('0.00', { nonNullable: true }),
    spp_compensation_ytd: new FormControl('0.00', { nonNullable: true }),
    sap_recovered_ytd: new FormControl('0.00', { nonNullable: true }),
    sap_compensation_ytd: new FormControl('0.00', { nonNullable: true }),
    shpp_recovered_ytd: new FormControl('0.00', { nonNullable: true }),
    shpp_compensation_ytd: new FormControl('0.00', { nonNullable: true }),
    spbp_recovered_ytd: new FormControl('0.00', { nonNullable: true }),
    spbp_compensation_ytd: new FormControl('0.00', { nonNullable: true }),
    force_replace_draft: new FormControl(false, { nonNullable: true }),
  });

  readonly profileForm = new FormGroup({
    title: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    date_of_birth: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    gender: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    address_line_1: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    address_line_2: new FormControl('', { nonNullable: true }),
    city: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    county: new FormControl('', { nonNullable: true }),
    postcode: new FormControl('', { nonNullable: true }),
    country: new FormControl('GB', {
      nonNullable: true,
      validators: [Validators.required, Validators.minLength(2), Validators.maxLength(2)],
    }),
    payroll_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    old_payroll_id: new FormControl('', { nonNullable: true }),
    payroll_id_changed: new FormControl(false, { nonNullable: true }),
    irregular_payment_pattern: new FormControl(false, { nonNullable: true }),
    hours_normally_worked: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required],
    }),
    starter_declaration: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required],
    }),
    workplace_postcode: new FormControl('', { nonNullable: true }),
    leaving_date: new FormControl('', { nonNullable: true }),
    payment_after_leaving: new FormControl(false, { nonNullable: true }),
  });

  ngOnInit(): void {
    this.loadFramework();
    this.loadPayRuns();
    this.loadProfiles();
    this.loadConnection();
    this.loadSubmissions();
    this.loadRetryJobs();
    this.loadReconciliation();
  }

  selectedPayRunId(): string {
    return this.workflowForm.controls.pay_run_id.value;
  }

  completedProfiles(): number {
    return this.profileRows().filter((row) => this.isProfileComplete(row)).length;
  }

  isProfileComplete(row: EmployeeRtiProfileRow): boolean {
    const profile = row.profile;
    return Boolean(
      profile?.title &&
        profile.date_of_birth &&
        profile.gender &&
        profile.address_line_1 &&
        profile.city &&
        profile.country &&
        profile.payroll_id &&
        profile.hours_normally_worked &&
        profile.starter_declaration,
    );
  }

  loadConnection(): void {
    const environment = this.connectionForm.controls.environment.value;
    this.api.getHmrcConnection(environment).subscribe({
      next: (connection) => {
        this.connection.set(connection);
        if (connection) {
          this.connectionForm.patchValue({
            auth_mode: connection.auth_mode,
            status: connection.status,
            sender_id_mask: connection.sender_id_mask ?? '',
            credential_secret_ref: connection.credential_secret_ref ?? '',
            vendor_id: connection.vendor_id ?? '',
            product_id: connection.product_id ?? '',
          });
        }
      },
      error: (err) => this.setError(err, 'Could not load HMRC connection'),
    });
  }

  saveConnection(): void {
    const raw = this.connectionForm.getRawValue();
    const payload = {
      environment: raw.environment,
      auth_mode: raw.auth_mode,
      status: raw.status,
      sender_id_mask: this.emptyToNull(raw.sender_id_mask),
      credential_secret_ref: this.emptyToNull(raw.credential_secret_ref),
      vendor_id: this.emptyToNull(raw.vendor_id),
      product_id: this.emptyToNull(raw.product_id),
    } as HmrcConnectionUpsert;
    this.savingConnection.set(true);
    this.clearNotices();
    this.api.upsertHmrcConnection(payload).subscribe({
      next: (connection) => {
        this.connection.set(connection);
        this.message.set('HMRC gateway metadata saved.');
        this.savingConnection.set(false);
      },
      error: (err) => {
        this.setError(err, 'Could not save HMRC connection');
        this.savingConnection.set(false);
      },
    });
  }

  selectProfile(row: EmployeeRtiProfileRow): void {
    this.selectedProfileRow.set(row);
    const profile = row.profile;
    this.profileForm.patchValue({
      title: profile?.title ?? '',
      date_of_birth: profile?.date_of_birth ?? '',
      gender: profile?.gender ?? '',
      address_line_1: profile?.address_line_1 ?? '',
      address_line_2: profile?.address_line_2 ?? '',
      city: profile?.city ?? '',
      county: profile?.county ?? '',
      postcode: profile?.postcode ?? '',
      country: profile?.country ?? 'GB',
      payroll_id: profile?.payroll_id ?? row.employee_number,
      old_payroll_id: profile?.old_payroll_id ?? '',
      payroll_id_changed: profile?.payroll_id_changed ?? false,
      irregular_payment_pattern: profile?.irregular_payment_pattern ?? false,
      hours_normally_worked: profile?.hours_normally_worked ?? '',
      starter_declaration: profile?.starter_declaration ?? '',
      workplace_postcode: profile?.workplace_postcode ?? '',
      leaving_date: profile?.leaving_date ?? '',
      payment_after_leaving: profile?.payment_after_leaving ?? false,
    });
  }

  saveProfile(): void {
    const row = this.selectedProfileRow();
    if (!row || this.profileForm.invalid) {
      return;
    }
    const raw = this.profileForm.getRawValue();
    const payload = {
      title: this.emptyToNull(raw.title),
      date_of_birth: this.emptyToNull(raw.date_of_birth),
      gender: this.emptyToNull(raw.gender),
      address_line_1: this.emptyToNull(raw.address_line_1),
      address_line_2: this.emptyToNull(raw.address_line_2),
      city: this.emptyToNull(raw.city),
      county: this.emptyToNull(raw.county),
      postcode: this.emptyToNull(raw.postcode),
      country: raw.country.toUpperCase(),
      payroll_id: this.emptyToNull(raw.payroll_id),
      old_payroll_id: this.emptyToNull(raw.old_payroll_id),
      payroll_id_changed: raw.payroll_id_changed,
      irregular_payment_pattern: raw.irregular_payment_pattern,
      hours_normally_worked: this.emptyToNull(raw.hours_normally_worked),
      starter_declaration: this.emptyToNull(raw.starter_declaration),
      workplace_postcode: this.emptyToNull(raw.workplace_postcode),
      leaving_date: this.emptyToNull(raw.leaving_date),
      payment_after_leaving: raw.payment_after_leaving,
    } as EmployeeRtiProfileUpsert;
    this.savingProfile.set(true);
    this.clearNotices();
    this.api.upsertEmployeeRtiProfile(row.employee_id, payload).subscribe({
      next: (profile) => {
        this.message.set('Employee RTI profile saved.');
        this.savingProfile.set(false);
        const updatedRow = { ...row, profile };
        this.selectedProfileRow.set(updatedRow);
        this.loadProfiles(updatedRow.employee_id);
      },
      error: (err) => {
        this.setError(err, 'Could not save employee RTI profile');
        this.savingProfile.set(false);
      },
    });
  }

  checkReadiness(): void {
    const payRunId = this.selectedPayRunId();
    if (!payRunId) {
      return;
    }
    this.clearNotices();
    this.api.fpsReadiness(payRunId, this.workflowForm.controls.late_reporting_reason.value).subscribe({
      next: (readiness) => this.readiness.set(readiness),
      error: (err) => this.setError(err, 'Could not assess RTI readiness'),
    });
  }

  createDraft(): void {
    const payRunId = this.selectedPayRunId();
    if (!payRunId || this.workflowForm.invalid) {
      return;
    }
    const raw = this.workflowForm.getRawValue();
    const payload = {
      environment: raw.environment,
      final_submission_for_year: raw.final_submission_for_year,
      late_reporting_reason: this.emptyToNull(raw.late_reporting_reason),
      force_replace_draft: raw.force_replace_draft,
    } as FpsDraftCreate;
    this.drafting.set(true);
    this.clearNotices();
    this.api.createFpsDraft(payRunId, payload, `ui-rti-fps-${crypto.randomUUID()}`).subscribe({
      next: (submission) => {
        this.selectedSubmission.set(submission);
        this.message.set('FPS draft created and validated.');
        this.drafting.set(false);
        this.loadSubmissions();
        this.selectSubmission(submission);
      },
      error: (err) => {
        this.setError(err, 'Could not create FPS draft');
        this.drafting.set(false);
      },
    });
  }

  checkEpsReadiness(): void {
    if (this.epsForm.invalid) {
      return;
    }
    this.clearNotices();
    this.api.epsReadiness(this.epsPayload()).subscribe({
      next: (readiness) => this.epsReadiness.set(readiness),
      error: (err) => this.setError(err, 'Could not assess EPS readiness'),
    });
  }

  createEpsDraft(): void {
    if (this.epsForm.invalid) {
      return;
    }
    const correctionId = this.epsCorrectionOriginalId();
    this.epsDrafting.set(true);
    this.clearNotices();
    this.api.createEpsDraft(this.epsPayload(), `ui-rti-eps-${crypto.randomUUID()}`).subscribe({
      next: (submission) => {
        this.selectedSubmission.set(submission);
        this.message.set(
          correctionId ? 'EPS correction draft created and validated.' : 'EPS draft created and validated.',
        );
        this.clearEpsCorrectionMode();
        this.epsDrafting.set(false);
        this.loadSubmissions();
        this.selectSubmission(submission);
      },
      error: (err) => {
        this.setError(err, 'Could not create EPS draft');
        this.epsDrafting.set(false);
      },
    });
  }

  validateSelected(): void {
    const submission = this.selectedSubmission();
    if (!submission) {
      return;
    }
    this.clearNotices();
    this.api.validateRtiSubmission(submission.id).subscribe({
      next: (updated) => {
        this.selectedSubmission.set(updated);
        this.message.set('Submission validation refreshed.');
        this.loadSubmissions();
        this.selectSubmission(updated);
      },
      error: (err) => this.setError(err, 'Could not validate RTI submission'),
    });
  }

  pollSelected(): void {
    const submission = this.selectedSubmission();
    if (!submission || !this.canPoll(submission)) {
      return;
    }
    this.polling.set(true);
    this.clearNotices();
    this.api.pollRtiSubmission(submission.id, this.workflowForm.controls.dry_run.value).subscribe({
      next: (updated) => {
        this.selectedSubmission.set(updated);
        this.message.set('HMRC poll result recorded.');
        this.polling.set(false);
        this.loadSubmissions();
        this.loadReconciliation();
        this.selectSubmission(updated);
      },
      error: (err) => {
        this.setError(err, 'Could not poll HMRC status');
        this.polling.set(false);
      },
    });
  }

  queueRetrySelected(): void {
    const submission = this.selectedSubmission();
    if (!submission) {
      return;
    }
    this.retrying.set(true);
    this.clearNotices();
    this.api.queueRtiRetry(submission.id).subscribe({
      next: () => {
        this.message.set('Submission retry queued.');
        this.retrying.set(false);
        this.loadSubmissions();
        this.loadRetryJobs();
      },
      error: (err) => {
        this.setError(err, 'Could not queue RTI retry');
        this.retrying.set(false);
      },
    });
  }

  createCorrectionForSelected(): void {
    const submission = this.selectedSubmission();
    if (!submission) {
      return;
    }
    if (submission.submission_type === 'EPS') {
      this.loadEpsCorrection(submission);
      return;
    }
    this.clearNotices();
    this.api.createRtiCorrectionDraft(submission.id).subscribe({
      next: (correction) => {
        this.selectedSubmission.set(correction);
        this.message.set('Correction draft created.');
        this.loadSubmissions();
        this.selectSubmission(correction);
      },
      error: (err) => this.setError(err, 'Could not create correction draft'),
    });
  }

  submitSelected(): void {
    const submission = this.selectedSubmission();
    if (!submission) {
      return;
    }
    this.submitting.set(true);
    this.clearNotices();
    this.api.submitRtiSubmission(submission.id, this.workflowForm.controls.dry_run.value).subscribe({
      next: (updated) => {
        this.selectedSubmission.set(updated);
        this.message.set(
          updated.status === 'accepted' ? 'Submission accepted.' : 'Submission response recorded.',
        );
        this.submitting.set(false);
        this.loadSubmissions();
        this.selectSubmission(updated);
      },
      error: (err) => {
        this.setError(err, 'Could not submit RTI submission');
        this.submitting.set(false);
      },
    });
  }

  selectSubmission(submission: RtiSubmission): void {
    this.selectedSubmission.set(submission);
    this.api.listRtiSubmissionAttempts(submission.id).subscribe({
      next: (attempts) => this.attempts.set(attempts),
      error: (err) => this.setError(err, 'Could not load RTI attempts'),
    });
    this.api.listRtiSubmissionEvents(submission.id).subscribe({
      next: (events) => this.events.set(events),
      error: (err) => this.setError(err, 'Could not load RTI events'),
    });
  }

  loadSubmissions(): void {
    this.api.listRtiSubmissions().subscribe({
      next: (submissions) => {
        this.submissions.set(submissions);
        if (!this.selectedSubmission() && submissions.length > 0) {
          this.selectSubmission(submissions[0]);
        }
      },
      error: (err) => this.setError(err, 'Could not load RTI submissions'),
    });
  }

  loadRetryJobs(): void {
    this.api.listRtiRetryJobs().subscribe({
      next: (jobs) => this.retryJobs.set(jobs),
      error: (err) => this.setError(err, 'Could not load RTI retry jobs'),
    });
  }

  processRetryJobs(): void {
    this.clearNotices();
    this.api.processRtiRetryJobs(true).subscribe({
      next: (result) => {
        this.message.set(
          `Retry processing complete: ${result.processed} processed, ${result.accepted} accepted.`,
        );
        this.loadSubmissions();
        this.loadRetryJobs();
        this.loadReconciliation();
      },
      error: (err) => this.setError(err, 'Could not process RTI retry jobs'),
    });
  }

  loadReconciliation(): void {
    this.api.listRtiReconciliation().subscribe({
      next: (items) => this.reconciliationItems.set(items),
      error: (err) => this.setError(err, 'Could not load RTI reconciliation'),
    });
  }

  resolveReconciliation(item: RtiReconciliationItem): void {
    this.clearNotices();
    this.api.resolveRtiReconciliation(item.id, 'Resolved after payroll review.').subscribe({
      next: () => {
        this.message.set('Reconciliation item resolved.');
        this.loadSubmissions();
        this.loadReconciliation();
      },
      error: (err) => this.setError(err, 'Could not resolve reconciliation item'),
    });
  }

  money(value: string, currency: string): string {
    return new Intl.NumberFormat('en-GB', {
      style: 'currency',
      currency,
    }).format(Number(value));
  }

  shortHash(value: string | null): string {
    return value ? `${value.slice(0, 10)}...` : '-';
  }

  canRetry(submission: RtiSubmission): boolean {
    return !['accepted', 'reconciled', 'correction_required'].includes(submission.status);
  }

  canPoll(submission: RtiSubmission): boolean {
    return ['submitted', 'accepted', 'rejected', 'errored', 'retry_pending', 'polling'].includes(
      submission.status,
    );
  }

  canCorrect(submission: RtiSubmission): boolean {
    return ['accepted', 'rejected', 'errored', 'reconciled', 'correction_required'].includes(
      submission.status,
    );
  }

  clearEpsCorrectionMode(): void {
    this.epsCorrectionOriginalId.set(null);
  }

  private epsPayload(): EpsDraftCreate {
    const raw = this.epsForm.getRawValue();
    return {
      environment: raw.environment as 'sandbox' | 'production',
      tax_year: Number(raw.tax_year),
      tax_month: Number(raw.tax_month),
      period_start: raw.period_start,
      period_end: raw.period_end,
      no_payment_for_period: raw.no_payment_for_period,
      period_of_inactivity_from: this.emptyToNull(raw.period_of_inactivity_from),
      period_of_inactivity_to: this.emptyToNull(raw.period_of_inactivity_to),
      employment_allowance_claim: raw.employment_allowance_claim,
      apprenticeship_levy_due_ytd: this.moneyInput(raw.apprenticeship_levy_due_ytd),
      cis_deductions_suffered_ytd: this.moneyInput(raw.cis_deductions_suffered_ytd),
      smp_recovered_ytd: this.moneyInput(raw.smp_recovered_ytd),
      smp_compensation_ytd: this.moneyInput(raw.smp_compensation_ytd),
      spp_recovered_ytd: this.moneyInput(raw.spp_recovered_ytd),
      spp_compensation_ytd: this.moneyInput(raw.spp_compensation_ytd),
      sap_recovered_ytd: this.moneyInput(raw.sap_recovered_ytd),
      sap_compensation_ytd: this.moneyInput(raw.sap_compensation_ytd),
      shpp_recovered_ytd: this.moneyInput(raw.shpp_recovered_ytd),
      shpp_compensation_ytd: this.moneyInput(raw.shpp_compensation_ytd),
      spbp_recovered_ytd: this.moneyInput(raw.spbp_recovered_ytd),
      spbp_compensation_ytd: this.moneyInput(raw.spbp_compensation_ytd),
      correction_of_submission_id: this.epsCorrectionOriginalId(),
      force_replace_draft: raw.force_replace_draft,
    };
  }

  private loadEpsCorrection(submission: RtiSubmission): void {
    this.clearNotices();
    this.api.getRtiEpsDetail(submission.id).subscribe({
      next: (detail) => {
        this.patchEpsFormFromDetail(detail, submission.environment as 'sandbox' | 'production');
        this.epsCorrectionOriginalId.set(submission.id);
        this.message.set('EPS correction values loaded.');
      },
      error: (err) => this.setError(err, 'Could not load EPS detail for correction'),
    });
  }

  private patchEpsFormFromDetail(
    detail: RtiEpsDetail,
    environment: 'sandbox' | 'production',
  ): void {
    this.epsForm.patchValue({
      environment,
      tax_year: detail.tax_year,
      tax_month: detail.tax_month,
      period_start: detail.period_start,
      period_end: detail.period_end,
      no_payment_for_period: detail.no_payment_for_period,
      period_of_inactivity_from: detail.period_of_inactivity_from ?? '',
      period_of_inactivity_to: detail.period_of_inactivity_to ?? '',
      employment_allowance_claim: detail.employment_allowance_claim,
      apprenticeship_levy_due_ytd: detail.apprenticeship_levy_due_ytd,
      cis_deductions_suffered_ytd: detail.cis_deductions_suffered_ytd,
      smp_recovered_ytd: detail.smp_recovered_ytd,
      smp_compensation_ytd: detail.smp_compensation_ytd,
      spp_recovered_ytd: detail.spp_recovered_ytd,
      spp_compensation_ytd: detail.spp_compensation_ytd,
      sap_recovered_ytd: detail.sap_recovered_ytd,
      sap_compensation_ytd: detail.sap_compensation_ytd,
      shpp_recovered_ytd: detail.shpp_recovered_ytd,
      shpp_compensation_ytd: detail.shpp_compensation_ytd,
      spbp_recovered_ytd: detail.spbp_recovered_ytd,
      spbp_compensation_ytd: detail.spbp_compensation_ytd,
      force_replace_draft: true,
    });
  }

  private loadFramework(): void {
    this.api.framework().subscribe({
      next: (framework) => this.framework.set(framework),
      error: (err) => this.setError(err, 'Could not load payroll framework'),
    });
  }

  private loadPayRuns(): void {
    this.api.listPayRuns().subscribe({
      next: (payRuns) => {
        this.payRuns.set(payRuns);
        if (!this.workflowForm.controls.pay_run_id.value && payRuns.length > 0) {
          this.workflowForm.patchValue({ pay_run_id: payRuns[0].id });
        }
      },
      error: (err) => this.setError(err, 'Could not load pay runs'),
    });
  }

  private loadProfiles(selectedEmployeeId?: string): void {
    this.api.listEmployeeRtiProfiles().subscribe({
      next: (rows) => {
        this.profileRows.set(rows);
        const currentId = selectedEmployeeId ?? this.selectedProfileRow()?.employee_id;
        const selected = rows.find((row) => row.employee_id === currentId) ?? rows[0] ?? null;
        if (selected) {
          this.selectProfile(selected);
        }
      },
      error: (err) => this.setError(err, 'Could not load employee RTI profiles'),
    });
  }

  private clearNotices(): void {
    this.error.set(null);
    this.message.set(null);
  }

  private setError(err: unknown, fallback: string): void {
    const maybeError = err as { error?: { detail?: unknown }; message?: string };
    const detail = maybeError.error?.detail;
    if (typeof detail === 'string') {
      this.error.set(detail);
      return;
    }
    if (detail && typeof detail === 'object' && 'message' in detail) {
      this.error.set(String((detail as { message: unknown }).message));
      return;
    }
    this.error.set(maybeError.message ?? fallback);
  }

  private moneyInput(value: string | number | null | undefined): string {
    const parsed = Number(value ?? 0);
    if (!Number.isFinite(parsed) || parsed < 0) {
      return '0.00';
    }
    return parsed.toFixed(2);
  }

  private emptyToNull(value: string | null | undefined): string | null {
    if (value === null || value === undefined) {
      return null;
    }
    const trimmed = value.trim();
    return trimmed.length > 0 ? trimmed : null;
  }
}
