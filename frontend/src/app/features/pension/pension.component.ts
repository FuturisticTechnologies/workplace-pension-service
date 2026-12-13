import { CommonModule } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal, viewChild } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';

import {
  ApiService,
  Employee,
  PensionAssessment,
  PensionContribution,
  PensionMembership,
  PensionScheme,
} from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { PensionHistoryComponent } from './pension-history.component';
import { ScheduleExportComponent } from './schedule-export.component';

@Component({
  selector: 'pf-pension',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, PensionHistoryComponent, ScheduleExportComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="pf-page">
      <header class="pf-page__header"><div><p class="pf-eyebrow">Milestone 9</p><h1>Workplace pensions</h1><p class="pf-muted">Assess workers, calculate qualifying-earnings contributions and review provider evidence.</p></div><button type="button" class="pf-secondary-button" (click)="refresh()">Refresh</button></header>
      @if (error()) { <p class="pf-error">{{ error() }}</p> } @if (message()) { <p class="pf-success">{{ message() }}</p> }
      @if (!canRead) { <p class="pf-error">You do not have permission to view workplace pensions.</p> } @else {
      <div class="pf-grid">
        @if (canManage) {
        <article class="pf-panel"><h2>{{ editingId() ? 'Edit scheme' : 'Configure scheme' }}</h2><form class="pf-form" [formGroup]="form" (ngSubmit)="saveScheme()">
          <label>Provider <select formControlName="provider_code"><option value="nest">NEST</option><option value="peoples_pension">The People's Pension</option><option value="dry_run">Dry-run adapter</option></select></label>
          <label>Scheme name <input formControlName="name" /></label><label>Scheme reference <input formControlName="scheme_reference" /></label>
          <div class="pf-form__grid"><label>Employee rate <input type="number" step="0.01" formControlName="employee_rate" /></label><label>Employer rate <input type="number" step="0.01" formControlName="employer_rate" /></label></div>
          <button type="submit" [disabled]="form.invalid || saving()">{{ saving() ? 'Saving...' : editingId() ? 'Save changes' : 'Add scheme' }}</button>
          @if (editingId()) { <p class="pf-muted">New rates apply to new enrolments; existing members keep their current rates.</p> <button type="button" class="pf-secondary-button" (click)="cancelEdit()">Cancel</button> }
        </form></article>
        }
        <article class="pf-panel"><h2>Rules in force</h2><dl><dt>Trigger</dt><dd>£10,000 annual equivalent</dd><dt>Band</dt><dd>£6,240 to £50,270 qualifying earnings</dd><dt>Minimum</dt><dd>8% total, including 3% employer</dd><dt>Submission</dt><dd>Dry-run only until provider credentials are approved</dd></dl></article>
      </div>
      <article class="pf-panel"><div class="pf-section-title"><h2>Schemes</h2><span class="pf-muted">{{ schemes().length }} configured</span></div><div class="pf-table-wrap"><table class="pf-table"><thead><tr><th>Name</th><th>Provider</th><th>Reference</th><th>Rates</th><th>Status</th><th>Action</th></tr></thead><tbody>@for (scheme of schemes(); track scheme.id) { <tr><td>{{ scheme.name }}</td><td>{{ scheme.provider_code }}</td><td>{{ scheme.scheme_reference }}</td><td>{{ scheme.employee_rate }} / {{ scheme.employer_rate }}</td><td>{{ scheme.status }}</td><td>@if (canManage && scheme.status !== 'closed') { <button type="button" class="pf-table-button" (click)="editScheme(scheme)">Edit</button> <button type="button" class="pf-table-button" (click)="closeScheme(scheme)">Close</button> }</td></tr> } @empty { <tr><td colspan="6">No pension scheme configured.</td></tr> }</tbody></table></div></article>
      <article class="pf-panel"><div class="pf-section-title"><h2>Assessment and membership evidence</h2><span class="pf-muted">{{ assessments().length }} assessments</span></div><div class="pf-table-wrap"><table class="pf-table"><thead><tr><th>Employee</th><th>Date</th><th>Category</th><th>Status</th><th>Qualifying earnings</th><th>Membership</th><th>Action</th></tr></thead><tbody>@for (assessment of assessments(); track assessment.id) { <tr><td>{{ employeeName(assessment.employee_id) }}</td><td>{{ assessment.assessment_date }}</td><td>{{ assessment.worker_category }}</td><td>{{ assessment.status }}</td><td>{{ assessment.qualifying_earnings }}</td><td>{{ membershipFor(assessment.employee_id)?.status || '-' }}</td><td>@if (canManage && membershipFor(assessment.employee_id)?.status === 'active') { <button type="button" class="pf-table-button" (click)="optOut(assessment.employee_id)">Opt out</button> } @else if (canManage && membershipFor(assessment.employee_id)?.status === 'opted_out') { <button type="button" class="pf-table-button" (click)="optIn(assessment.employee_id)">Opt in</button> <button type="button" class="pf-table-button" (click)="reEnrol(assessment.employee_id)">Re-enrol</button> }</td></tr> } @empty { <tr><td colspan="7">Assessments appear after a pay run for a configured scheme.</td></tr> }</tbody></table></div></article>
      <div class="pf-grid">
        @if (canManage) {
        <article class="pf-panel"><h2>Postponement</h2><form class="pf-form" [formGroup]="postponementForm" (ngSubmit)="createPostponement()">
          <label>Employee <select formControlName="employee_id">@for (employee of employees(); track employee.id) { <option [value]="employee.id">{{ employee.employee_number }} - {{ employee.first_name }} {{ employee.last_name }}</option> }</select></label>
          <label>Scheme <select formControlName="scheme_id">@for (scheme of activeSchemes(); track scheme.id) { <option [value]="scheme.id">{{ scheme.name }}</option> }</select></label>
          <div class="pf-form__grid"><label>Start date <input type="date" formControlName="start_date" /></label><label>Deferral date <input type="date" formControlName="deferral_date" /></label></div>
          <label>Reason <input formControlName="reason" /></label>
          <button type="submit" [disabled]="postponementForm.invalid || postponing()">{{ postponing() ? 'Saving...' : 'Record postponement' }}</button>
        </form></article>
        }
        @if (canSubmit) {
        <article class="pf-panel"><h2>Provider submission</h2><form class="pf-form" [formGroup]="submissionForm" (ngSubmit)="submitContributions()">
          <label>Scheme <select formControlName="scheme_id">@for (scheme of schemes(); track scheme.id) { <option [value]="scheme.id">{{ scheme.name }}</option> }</select></label>
          <label>Pay run <select formControlName="pay_run_id">@for (payRunId of payRunIds(); track payRunId) { <option [value]="payRunId">{{ payRunId | slice:0:8 }}</option> }</select></label>
          <p class="pf-muted">Only the provider dry-run adapter is enabled. Live transmission stays blocked until credentials and UAT are approved.</p>
          <button type="submit" [disabled]="submissionForm.invalid || submitting() || !payRunIds().length">{{ submitting() ? 'Submitting...' : 'Submit dry run' }}</button>
        </form></article>
        }
      </div>
      <pf-schedule-export [schemes]="schemes()" />
      <pf-pension-history [employees]="employees()" [schemes]="schemes()" />
      }
    </section>
  `,
  styles: [`
    .pf-page { max-width: 1180px; } .pf-page__header, .pf-section-title { display:flex; justify-content:space-between; gap:16px; align-items:flex-start; } h1 { margin:0 0 4px; } h2 { margin:0 0 14px; font-size:15px; } .pf-eyebrow { margin:0 0 5px; color:var(--pf-color-primary); font-size:12px; font-weight:700; text-transform:uppercase; } .pf-muted { color:var(--pf-color-ink-muted); margin:0; } .pf-error { color:var(--pf-color-danger); } .pf-success { color:#08745f; } .pf-grid { display:grid; grid-template-columns:minmax(320px,1fr) minmax(280px,.8fr); gap:16px; margin-top:22px; } .pf-panel { margin-top:22px; background:var(--pf-color-surface); border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:18px 20px; box-shadow:var(--pf-shadow); } .pf-grid .pf-panel { margin-top:0; } .pf-form { display:grid; gap:13px; } .pf-form__grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; } label { display:grid; gap:6px; font-size:12px; color:var(--pf-color-ink-muted); } input,select { border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:9px 10px; font:inherit; color:var(--pf-color-ink); background:#fff; } button { width:fit-content; border:0; border-radius:var(--pf-radius); background:var(--pf-color-primary); color:#fff; padding:10px 14px; font-weight:600; cursor:pointer; } button:disabled { opacity:.6; cursor:default; } .pf-secondary-button,.pf-table-button { border:1px solid var(--pf-color-border); background:#fff; color:var(--pf-color-ink); padding:8px 10px; } .pf-table-button { color:var(--pf-color-primary); padding:6px 9px; font-size:12px; } dl { display:grid; grid-template-columns:100px 1fr; gap:10px 12px; margin:0; font-size:13px; } dt { color:var(--pf-color-ink-muted); } dd { margin:0; } .pf-table-wrap { overflow-x:auto; } .pf-table { min-width:850px; width:100%; border-collapse:collapse; } .pf-table th,.pf-table td { padding:10px 11px; text-align:left; border-bottom:1px solid var(--pf-color-border); font-size:13px; white-space:nowrap; } .pf-table th { background:#f1f5f9; font-size:11px; text-transform:uppercase; color:var(--pf-color-ink-muted); }
  `],
})
export class PensionComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly history = viewChild(PensionHistoryComponent);
  readonly canRead = this.auth.hasPermission('pension:read'); readonly canManage = this.auth.hasPermission('pension:manage'); readonly canSubmit = this.auth.hasPermission('pension:submit');
  readonly editingId = signal<string | null>(null);
  readonly schemes = signal<PensionScheme[]>([]); readonly assessments = signal<PensionAssessment[]>([]); readonly memberships = signal<PensionMembership[]>([]); readonly contributions = signal<PensionContribution[]>([]); readonly employees = signal<Employee[]>([]); readonly saving = signal(false); readonly error = signal<string | null>(null); readonly message = signal<string | null>(null);
  readonly form = new FormGroup({ provider_code: new FormControl('nest', { nonNullable: true }), name: new FormControl('Primary workplace pension', { nonNullable: true, validators: [Validators.required] }), scheme_reference: new FormControl('', { nonNullable: true, validators: [Validators.required] }), employee_rate: new FormControl('0.05', { nonNullable: true, validators: [Validators.required] }), employer_rate: new FormControl('0.03', { nonNullable: true, validators: [Validators.required] }) });
  readonly postponementForm = new FormGroup({ employee_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }), scheme_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }), start_date: new FormControl(new Date().toISOString().slice(0, 10), { nonNullable: true, validators: [Validators.required] }), deferral_date: new FormControl('', { nonNullable: true, validators: [Validators.required] }), reason: new FormControl('New starter postponement', { nonNullable: true, validators: [Validators.required] }) });
  readonly submissionForm = new FormGroup({ scheme_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }), pay_run_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }) });
  readonly postponing = signal(false); readonly submitting = signal(false);
  ngOnInit(): void { if (this.canRead) this.load(); }
  refresh(): void { if (!this.canRead) return; this.load(); this.history()?.load(); }
  load(): void { this.error.set(null); this.api.listEmployees().subscribe({ next: (value) => { this.employees.set(value); if (!this.postponementForm.controls.employee_id.value && value.length) this.postponementForm.controls.employee_id.setValue(value[0].id); }, error: (err) => this.error.set(err?.error?.detail ?? 'Could not load employees') }); this.api.listPensionSchemes().subscribe({ next: (value) => { this.schemes.set(value); this.postponementForm.controls.scheme_id.setValue(this.activeSchemes()[0]?.id ?? ''); if (value.length) this.submissionForm.controls.scheme_id.setValue(value[0].id); }, error: (err) => this.error.set(err?.error?.detail ?? 'Could not load schemes') }); this.api.listPensionAssessments().subscribe({ next: (value) => this.assessments.set(value), error: (err) => this.error.set(err?.error?.detail ?? 'Could not load assessments') }); this.api.listPensionMemberships().subscribe({ next: (value) => this.memberships.set(value), error: (err) => this.error.set(err?.error?.detail ?? 'Could not load memberships') }); this.api.listPensionContributions().subscribe({ next: (value) => { this.contributions.set(value); if (value.length) this.submissionForm.controls.pay_run_id.setValue(value[0].pay_run_id); }, error: (err) => this.error.set(err?.error?.detail ?? 'Could not load contributions') }); }
  activeSchemes(): PensionScheme[] { return this.schemes().filter((item) => item.status !== 'closed'); }
  saveScheme(): void {
    if (this.form.invalid) return;
    const id = this.editingId();
    const value = this.form.getRawValue();
    const request = id
      ? this.api.updatePensionScheme(id, { name: value.name, employee_rate: value.employee_rate, employer_rate: value.employer_rate })
      : this.api.createPensionScheme(value, crypto.randomUUID());
    this.saving.set(true);
    this.error.set(null);
    request.subscribe({
      next: (scheme) => {
        this.replaceScheme(scheme);
        this.message.set(id ? 'Pension scheme updated.' : 'Pension scheme configured.');
        this.saving.set(false);
        this.cancelEdit();
      },
      error: (err) => {
        this.error.set(err?.error?.detail?.[0]?.msg ?? err?.error?.detail ?? 'Could not save scheme');
        this.saving.set(false);
      },
    });
  }
  editScheme(scheme: PensionScheme): void {
    this.editingId.set(scheme.id);
    this.form.setValue({ provider_code: scheme.provider_code, name: scheme.name, scheme_reference: scheme.scheme_reference, employee_rate: scheme.employee_rate, employer_rate: scheme.employer_rate });
    this.form.controls.provider_code.disable();
    this.form.controls.scheme_reference.disable();
  }
  cancelEdit(): void {
    if (!this.editingId()) return;
    this.editingId.set(null);
    this.form.enable();
    this.form.reset();
  }
  closeScheme(scheme: PensionScheme): void {
    if (!window.confirm(`Close ${scheme.name}? Closed schemes cannot be edited or reopened.`)) return;
    this.api.closePensionScheme(scheme.id).subscribe({
      next: (value) => {
        if (this.editingId() === value.id) this.cancelEdit();
        this.replaceScheme(value);
        this.postponementForm.controls.scheme_id.setValue(this.activeSchemes()[0]?.id ?? '');
        this.message.set('Pension scheme closed.');
      },
      error: (err) => this.error.set(err?.error?.detail ?? 'Could not close scheme'),
    });
  }
  private replaceScheme(scheme: PensionScheme): void {
    this.schemes.update((items) => items.some((item) => item.id === scheme.id) ? items.map((item) => item.id === scheme.id ? scheme : item) : [...items, scheme]);
  }
  employeeName(id: string): string { const employee = this.employees().find((item) => item.id === id); return employee ? `${employee.employee_number} - ${employee.first_name} ${employee.last_name}` : id.slice(0, 8); }
  membershipFor(employeeId: string): PensionMembership | undefined { return this.memberships().find((item) => item.employee_id === employeeId); }
  optOut(employeeId: string): void { this.api.optOutPension(employeeId).subscribe({ next: (value) => { this.memberships.update((items) => items.map((item) => item.id === value.id ? value : item)); }, error: (err) => this.error.set(err?.error?.detail ?? 'Could not opt out') }); }
  optIn(employeeId: string): void { this.api.optInPension(employeeId).subscribe({ next: (value) => { this.memberships.update((items) => items.map((item) => item.id === value.id ? value : item)); }, error: (err) => this.error.set(err?.error?.detail ?? 'Could not opt in') }); }
  reEnrol(employeeId: string): void { this.api.reEnrolPension(employeeId).subscribe({ next: (value) => { this.memberships.update((items) => items.map((item) => item.id === value.id ? value : item)); this.message.set('Worker re-enrolled.'); }, error: (err) => this.error.set(err?.error?.detail ?? 'Could not re-enrol') }); }
  createPostponement(): void { if (this.postponementForm.invalid) return; this.postponing.set(true); this.api.createPensionPostponement(this.postponementForm.getRawValue()).subscribe({ next: () => { this.message.set('Postponement recorded and notice evidence created.'); this.postponing.set(false); this.history()?.load(); }, error: (err) => { this.error.set(err?.error?.detail ?? 'Could not record postponement'); this.postponing.set(false); } }); }
  submitContributions(): void { if (this.submissionForm.invalid) return; this.submitting.set(true); this.api.submitPension({ ...this.submissionForm.getRawValue(), dry_run: true }, crypto.randomUUID()).subscribe({ next: (value) => { this.message.set(`Dry-run ${value.status}: ${value.provider_reference ?? 'no provider reference'}`); this.submitting.set(false); this.history()?.load(); }, error: (err) => { this.error.set(err?.error?.detail ?? 'Could not submit contributions'); this.submitting.set(false); } }); }
  payRunIds(): string[] { return [...new Set(this.contributions().map((item) => item.pay_run_id))]; }
}
