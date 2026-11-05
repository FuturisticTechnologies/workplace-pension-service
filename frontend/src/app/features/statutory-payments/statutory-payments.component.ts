import { CommonModule, DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';

import {
  ApiService,
  Employee,
  SicknessAbsenceCreate,
  SicknessAbsenceEpisode,
  StatutoryPaymentClaim,
  StatutoryPaymentClaimCreate,
  StatutoryPaymentEligibility,
  StatutoryPaymentSchedule,
  StatutoryPaymentType,
} from '../../core/services/api.service';

@Component({
  selector: 'pf-statutory-payments',
  standalone: true,
  imports: [CommonModule, DatePipe, ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="pf-page">
      <header class="pf-page__header">
        <div>
          <p class="pf-eyebrow">Milestone 8</p>
          <h1>Statutory payments</h1>
          <p class="pf-muted">Manage SSP, SMP and SPP claims with eligibility evidence and approval control.</p>
        </div>
        <button type="button" class="pf-secondary-button" (click)="loadClaims()" [disabled]="loading()">
          Refresh
        </button>
      </header>

      @if (error()) { <p class="pf-error">{{ error() }}</p> }
      @if (message()) { <p class="pf-success">{{ message() }}</p> }

      <div class="pf-grid">
        <article class="pf-panel">
          <h2>New claim</h2>
          <form class="pf-form" [formGroup]="form" (ngSubmit)="createClaim()">
            <label>Employee
              <select formControlName="employee_id">
                <option value="">Select employee</option>
                @for (employee of employees(); track employee.id) {
                  <option [value]="employee.id">{{ employee.employee_number }} - {{ employee.first_name }} {{ employee.last_name }}</option>
                }
              </select>
            </label>
            <label>Payment type
              <select formControlName="payment_type">
                <option value="SSP">SSP - sickness</option>
                <option value="SMP">SMP - maternity</option>
                <option value="SPP">SPP - paternity/partner</option>
              </select>
            </label>
            <label>Tax year <input type="number" min="2026" formControlName="tax_year" /></label>
            <div class="pf-form__grid">
              <label>Claim/event start <input type="date" formControlName="claim_start_date" /></label>
              <label>End date <input type="date" formControlName="claim_end_date" /></label>
              <label>Expected due date <input type="date" formControlName="due_date" /></label>
            </div>
            <div class="pf-form__grid">
              <label>Event date (SPP) <input type="date" formControlName="event_date" /></label>
              <label>Intended payment start <input type="date" formControlName="intended_start_date" /></label>
              <label>Weeks <input type="number" min="1" max="2" formControlName="requested_weeks" /></label>
            </div>
            <label>Relationship <input type="text" formControlName="relationship_type" placeholder="father, partner, adopter" /></label>
            <label>Evidence reference <input type="text" formControlName="evidence_reference" placeholder="fit note or notice reference" /></label>
            <label class="pf-checkbox"><input type="checkbox" formControlName="replaces_contract_pay" /> <span>Replace contractual pay for eligible leave days</span></label>
            <button type="submit" [disabled]="form.invalid || saving()">{{ saving() ? 'Saving...' : 'Create claim' }}</button>
          </form>
        </article>

        <article class="pf-panel">
          <h2>Rule reference</h2>
          <dl>
            <dt>SSP</dt><dd>Lower of 80% AWE or £123.25/week, first full sick day, up to 28 weeks.</dd>
            <dt>SMP</dt><dd>90% AWE for 6 weeks, then lower of £194.32 or 90% AWE for 33 weeks.</dd>
            <dt>SPP</dt><dd>Lower of £194.32 or 90% AWE for 1 or 2 weeks.</dd>
            <dt>Recovery</dt><dd>SMP/SPP allocations feed EPS recovery evidence; SSP is not recoverable.</dd>
          </dl>
        </article>
      </div>

      <article class="pf-panel">
        <div class="pf-section-title"><h2>Claims and evidence</h2><span class="pf-muted">{{ claims().length }} records</span></div>
        @if (loading()) { <p class="pf-muted">Loading claims...</p> }
        @if (!loading() && claims().length === 0) { <p class="pf-muted">No statutory payment claims yet.</p> }
        @if (claims().length > 0) {
          <div class="pf-table-wrap"><table class="pf-table">
            <thead><tr><th>Employee</th><th>Type</th><th>Start</th><th>Status</th><th>Eligibility</th><th>Schedule</th><th>Actions</th></tr></thead>
            <tbody>
              @for (claim of claims(); track claim.id) {
                <tr>
                  <td>{{ employeeName(claim.employee_id) }}</td>
                  <td><strong>{{ claim.payment_type }}</strong></td>
                  <td>{{ claim.claim_start_date | date: 'mediumDate' }}</td>
                  <td><span class="pf-status" [class.pf-status--good]="claim.status === 'approved'">{{ claim.status }}</span></td>
                  <td>{{ eligibilityFor(claim.id) || claim.eligibility_reason || 'Not assessed' }}</td>
                  <td>{{ scheduleFor(claim.id)?.total_amount ? money(scheduleFor(claim.id)!.total_amount) : '-' }}</td>
                  <td class="pf-actions">
                    <button type="button" class="pf-table-button" (click)="assess(claim)" [disabled]="busyId() === claim.id">Assess</button>
                    <button type="button" class="pf-table-button" (click)="approve(claim)" [disabled]="claim.status === 'approved' || busyId() === claim.id">Approve</button>
                    <button type="button" class="pf-table-button" (click)="reject(claim)" [disabled]="claim.status === 'approved' || claim.status === 'rejected' || busyId() === claim.id">Reject</button>
                    @if (claim.payment_type === 'SSP') { <button type="button" class="pf-table-button" (click)="showAbsences(claim)" [disabled]="busyId() === claim.id">Absences</button> }
                    <button type="button" class="pf-table-button" (click)="loadSchedule(claim)" [disabled]="busyId() === claim.id">Schedule</button>
                  </td>
                </tr>
              }
            </tbody>
          </table></div>
        }
      </article>

      @if (selectedAbsenceClaim()) {
        <article class="pf-panel">
          <div class="pf-section-title"><div><h2>SSP absence evidence</h2><p class="pf-muted">{{ employeeName(selectedAbsenceClaim()!.employee_id) }}</p></div><button type="button" class="pf-secondary-button" (click)="selectedAbsenceClaim.set(null)">Close</button></div>
          <form class="pf-form" [formGroup]="absenceForm" (ngSubmit)="addAbsence()">
            <div class="pf-form__grid">
              <label>First sick date <input type="date" formControlName="first_sick_date" /></label>
              <label>Last sick date <input type="date" formControlName="last_sick_date" /></label>
              <label>Fit note reference <input type="text" formControlName="fit_note_reference" /></label>
            </div>
            <button type="submit" [disabled]="absenceForm.invalid || busyId() === selectedAbsenceClaim()!.id">{{ busyId() === selectedAbsenceClaim()!.id ? 'Saving...' : 'Add absence episode' }}</button>
          </form>
          @if (absenceFor(selectedAbsenceClaim()!.id).length > 0) {
            <div class="pf-table-wrap"><table class="pf-table pf-table--compact"><thead><tr><th>First sick date</th><th>Last sick date</th><th>Weekdays</th><th>Evidence</th></tr></thead><tbody>@for (episode of absenceFor(selectedAbsenceClaim()!.id); track episode.id) { <tr><td>{{ episode.first_sick_date }}</td><td>{{ episode.last_sick_date || '-' }}</td><td>{{ episode.qualifying_weekdays.join(', ') }}</td><td>{{ episode.fit_note_reference || '-' }}</td></tr> }</tbody></table></div>
          }
        </article>
      }

      @if (selectedSchedule()) {
        <article class="pf-panel">
          <h2>{{ selectedSchedule()!.payment_type }} schedule</h2>
          <p class="pf-muted">{{ selectedSchedule()!.reason }}</p>
          <div class="pf-table-wrap"><table class="pf-table pf-table--compact">
            <thead><tr><th>Week</th><th>Start</th><th>End</th><th>Weekly rate</th></tr></thead>
            <tbody>@for (week of selectedSchedule()!.weeks; track week['week_number']) { <tr><td>{{ week['week_number'] }}</td><td>{{ week['period_start'] }}</td><td>{{ week['period_end'] }}</td><td>{{ money(String(week['weekly_rate'])) }}</td></tr> }</tbody>
          </table></div>
          <p><strong>Total:</strong> {{ money(selectedSchedule()!.total_amount) }}; <strong>recoverable:</strong> {{ money(selectedSchedule()!.total_recoverable) }}</p>
        </article>
      }
    </section>
  `,
  styles: [`
    .pf-page { max-width: 1180px; }
    .pf-page__header, .pf-section-title { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
    h1 { margin: 0 0 4px; } h2 { margin: 0 0 14px; font-size: 15px; }
    .pf-eyebrow { margin: 0 0 5px; color: var(--pf-color-primary); font-size: 12px; font-weight: 700; text-transform: uppercase; }
    .pf-muted { color: var(--pf-color-ink-muted); margin: 0; } .pf-error { color: var(--pf-color-danger); } .pf-success { color: #08745f; }
    .pf-grid { display: grid; grid-template-columns: minmax(320px, 1fr) minmax(280px, .8fr); gap: 16px; margin-top: 22px; }
    .pf-panel { margin-top: 22px; background: var(--pf-color-surface); border: 1px solid var(--pf-color-border); border-radius: var(--pf-radius); padding: 18px 20px; box-shadow: var(--pf-shadow); }
    .pf-grid .pf-panel { margin-top: 0; } .pf-form { display: grid; gap: 13px; } .pf-form__grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    label { display: grid; gap: 6px; font-size: 12px; color: var(--pf-color-ink-muted); } .pf-checkbox { display: flex; align-items: center; gap: 8px; } .pf-checkbox input { width: auto; } input, select { border: 1px solid var(--pf-color-border); border-radius: var(--pf-radius); padding: 9px 10px; font: inherit; color: var(--pf-color-ink); background: #fff; }
    button { width: fit-content; border: 0; border-radius: var(--pf-radius); background: var(--pf-color-primary); color: #fff; padding: 10px 14px; font-weight: 600; cursor: pointer; } button:disabled { opacity: .6; cursor: default; }
    .pf-secondary-button, .pf-table-button { border: 1px solid var(--pf-color-border); background: #fff; color: var(--pf-color-ink); padding: 8px 10px; } .pf-table-button { color: var(--pf-color-primary); padding: 6px 9px; font-size: 12px; }
    dl { display: grid; grid-template-columns: 90px 1fr; gap: 10px 12px; margin: 0; font-size: 13px; } dt { color: var(--pf-color-ink-muted); } dd { margin: 0; }
    .pf-table-wrap { overflow-x: auto; } .pf-table { min-width: 900px; width: 100%; border-collapse: collapse; } .pf-table th, .pf-table td { padding: 10px 11px; text-align: left; border-bottom: 1px solid var(--pf-color-border); font-size: 13px; white-space: nowrap; } .pf-table th { background: #f1f5f9; font-size: 11px; text-transform: uppercase; color: var(--pf-color-ink-muted); } .pf-table--compact { min-width: 600px; }
    .pf-actions { display: flex; gap: 6px; } .pf-status { padding: 3px 7px; border-radius: 999px; background: #f1f5f9; } .pf-status--good { background: #ecfdf5; color: #08745f; }
    @media (max-width: 900px) { .pf-grid, .pf-form__grid { grid-template-columns: 1fr; } }
  `],
})
export class StatutoryPaymentsComponent implements OnInit {
  private readonly api = inject(ApiService);
  readonly employees = signal<Employee[]>([]);
  readonly claims = signal<StatutoryPaymentClaim[]>([]);
  readonly selectedSchedule = signal<StatutoryPaymentSchedule | null>(null);
  readonly schedules = signal<Record<string, StatutoryPaymentSchedule>>({});
  readonly eligibilities = signal<Record<string, StatutoryPaymentEligibility>>({});
  readonly absenceRows = signal<Record<string, SicknessAbsenceEpisode[]>>({});
  readonly selectedAbsenceClaim = signal<StatutoryPaymentClaim | null>(null);
  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly busyId = signal<string | null>(null);
  readonly error = signal<string | null>(null);
  readonly message = signal<string | null>(null);
  readonly absenceForm = new FormGroup({
    first_sick_date: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    last_sick_date: new FormControl('', { nonNullable: true }),
    fit_note_reference: new FormControl('', { nonNullable: true }),
  });
  readonly form = new FormGroup({
    employee_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    tax_year: new FormControl(currentTaxYear(), { nonNullable: true, validators: [Validators.required] }),
    payment_type: new FormControl<StatutoryPaymentType>('SSP', { nonNullable: true }),
    claim_start_date: new FormControl(todayIso(), { nonNullable: true, validators: [Validators.required] }),
    claim_end_date: new FormControl('', { nonNullable: true }),
    due_date: new FormControl('', { nonNullable: true }),
    event_date: new FormControl('', { nonNullable: true }),
    intended_start_date: new FormControl('', { nonNullable: true }),
    requested_weeks: new FormControl(1, { nonNullable: true, validators: [Validators.min(1), Validators.max(2)] }),
    relationship_type: new FormControl('', { nonNullable: true }),
    evidence_reference: new FormControl('', { nonNullable: true }),
    replaces_contract_pay: new FormControl(true, { nonNullable: true }),
  });

  ngOnInit(): void { this.loadClaims(); this.api.listEmployees().subscribe({ next: (rows) => this.employees.set(rows) }); }
  loadClaims(): void { this.loading.set(true); this.api.listStatutoryPaymentClaims().subscribe({ next: (rows) => { this.claims.set(rows); this.loading.set(false); }, error: (err) => { this.fail(err, 'Could not load statutory claims'); this.loading.set(false); } }); }
  createClaim(): void {
    if (this.form.invalid) return;
    const raw = this.form.getRawValue();
    const payload: StatutoryPaymentClaimCreate = { employee_id: raw.employee_id, tax_year: raw.tax_year, payment_type: raw.payment_type, claim_start_date: raw.claim_start_date, claim_end_date: raw.claim_end_date || null, intended_start_date: raw.intended_start_date || null, requested_weeks: raw.requested_weeks, relationship_type: raw.relationship_type || null, evidence_reference: raw.evidence_reference || null, replaces_contract_pay: raw.replaces_contract_pay };
    if (raw.payment_type === 'SMP' || raw.payment_type === 'SPP') payload.due_date = raw.due_date || null;
    if (raw.payment_type === 'SPP') payload.event_date = raw.event_date || null;
    this.saving.set(true); this.clearNotice();
    this.api.createStatutoryPaymentClaim(payload, `ui-statutory-${crypto.randomUUID()}`).subscribe({ next: () => { this.saving.set(false); this.message.set('Claim created. Assess it before approval.'); this.loadClaims(); }, error: (err) => { this.saving.set(false); this.fail(err, 'Could not create statutory claim'); } });
  }
  assess(claim: StatutoryPaymentClaim): void { this.busyId.set(claim.id); this.clearNotice(); this.api.assessStatutoryPaymentClaim(claim.id).subscribe({ next: (result) => { this.eligibilities.update((current) => ({ ...current, [claim.id]: result })); this.busyId.set(null); this.message.set(result.reason); this.loadClaims(); }, error: (err) => { this.busyId.set(null); this.fail(err, 'Could not assess claim'); } }); }
  approve(claim: StatutoryPaymentClaim): void { this.busyId.set(claim.id); this.clearNotice(); this.api.approveStatutoryPaymentClaim(claim.id).subscribe({ next: () => { this.busyId.set(null); this.message.set('Claim approved for the next matching pay run.'); this.loadClaims(); }, error: (err) => { this.busyId.set(null); this.fail(err, 'Could not approve claim'); } }); }
  reject(claim: StatutoryPaymentClaim): void { this.busyId.set(claim.id); this.clearNotice(); this.api.rejectStatutoryPaymentClaim(claim.id).subscribe({ next: () => { this.busyId.set(null); this.message.set('Claim rejected and recorded in the audit trail.'); this.loadClaims(); }, error: (err) => { this.busyId.set(null); this.fail(err, 'Could not reject claim'); } }); }
  showAbsences(claim: StatutoryPaymentClaim): void { this.selectedAbsenceClaim.set(claim); this.busyId.set(claim.id); this.api.listSicknessAbsenceEpisodes(claim.id).subscribe({ next: (rows) => { this.absenceRows.update((current) => ({ ...current, [claim.id]: rows })); this.busyId.set(null); }, error: (err) => { this.busyId.set(null); this.fail(err, 'Could not load absence evidence'); } }); }
  addAbsence(): void { const claim = this.selectedAbsenceClaim(); if (!claim || this.absenceForm.invalid) return; const raw = this.absenceForm.getRawValue(); const payload: SicknessAbsenceCreate = { first_sick_date: raw.first_sick_date, last_sick_date: raw.last_sick_date || null, fit_note_reference: raw.fit_note_reference || null }; this.busyId.set(claim.id); this.api.addSicknessAbsenceEpisode(claim.id, payload).subscribe({ next: (row) => { this.absenceRows.update((current) => ({ ...current, [claim.id]: [...(current[claim.id] ?? []), row] })); this.absenceForm.reset({ first_sick_date: '', last_sick_date: '', fit_note_reference: '' }); this.busyId.set(null); this.message.set('Absence episode added.'); this.loadClaims(); }, error: (err) => { this.busyId.set(null); this.fail(err, 'Could not add absence episode'); } }); }
  loadSchedule(claim: StatutoryPaymentClaim): void { this.busyId.set(claim.id); this.api.getStatutoryPaymentSchedule(claim.id).subscribe({ next: (schedule) => { this.selectedSchedule.set(schedule); this.schedules.update((current) => ({ ...current, [claim.id]: schedule })); this.busyId.set(null); }, error: (err) => { this.busyId.set(null); this.fail(err, 'Could not load schedule'); } }); }
  employeeName(id: string): string { const row = this.employees().find((employee) => employee.id === id); return row ? `${row.first_name} ${row.last_name}` : id.slice(0, 8); }
  eligibilityFor(id: string): string { return this.eligibilities()[id]?.eligible ? 'Eligible' : this.eligibilities()[id] ? 'Not eligible' : ''; }
  scheduleFor(id: string): StatutoryPaymentSchedule | null { return this.schedules()[id] ?? null; }
  absenceFor(id: string): SicknessAbsenceEpisode[] { return this.absenceRows()[id] ?? []; }
  money(value: string): string { return new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' }).format(Number(value)); }
  String(value: string | number): string { return String(value); }
  private clearNotice(): void { this.error.set(null); this.message.set(null); }
  private fail(err: { error?: { detail?: string }; message?: string }, fallback: string): void { this.error.set(err?.error?.detail ?? err?.message ?? fallback); }
}

function currentTaxYear(): number {
  const today = new Date();
  const taxYearStart = new Date(today.getFullYear(), 3, 6);
  return today >= taxYearStart ? today.getFullYear() : today.getFullYear() - 1;
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}
