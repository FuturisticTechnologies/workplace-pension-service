import { CommonModule } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { EMPTY, Subject, catchError, forkJoin, switchMap } from 'rxjs';

import {
  ApiService,
  Employee,
  PayRunSummary,
  PensionContribution,
  PensionHistoryFilter,
  PensionPostponement,
  PensionScheme,
  PensionSubmission,
} from '../../core/services/api.service';

@Component({
  selector: 'pf-pension-history',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <form class="pf-filters" [formGroup]="filters">
      <label>Filter by employee
        <select formControlName="employee_id" (change)="load()">
          <option value="">All employees</option>
          @for (employee of employees(); track employee.id) {
            <option [value]="employee.id">{{ employee.employee_number }} - {{ employee.first_name }} {{ employee.last_name }}</option>
          }
        </select>
      </label>
      <label>Filter by pay run
        <select formControlName="pay_run_id" (change)="load()">
          <option value="">All pay runs</option>
          @for (run of payRuns(); track run.id) {
            <option [value]="run.id">{{ run.calculated_at | date: 'mediumDate' }} - {{ run.id | slice: 0 : 8 }}</option>
          }
        </select>
      </label>
    </form>
    @if (error()) { <p class="pf-error">{{ error() }}</p> }

    <article class="pf-panel">
      <div class="pf-section-title"><h2>Postponements</h2><span class="pf-muted">{{ postponements().length }} records</span></div>
      <p class="pf-muted">Postponements are not tied to a pay run, so only the employee filter applies.</p>
      <div class="pf-table-wrap"><table class="pf-table">
        <thead><tr><th>Employee</th><th>Scheme</th><th>Start date</th><th>Deferral date</th><th>Reason</th><th>Status</th></tr></thead>
        <tbody>
          @for (item of postponements(); track item.id) {
            <tr><td>{{ employeeName(item.employee_id) }}</td><td>{{ schemeName(item.scheme_id) }}</td><td>{{ item.start_date }}</td><td>{{ item.deferral_date }}</td><td>{{ item.reason }}</td><td>{{ item.status }}</td></tr>
          } @empty { <tr><td colspan="6">No postponements found.</td></tr> }
        </tbody>
      </table></div>
    </article>

    <article class="pf-panel">
      <div class="pf-section-title"><h2>Contributions</h2><span class="pf-muted">{{ contributions().length }} records</span></div>
      <div class="pf-table-wrap"><table class="pf-table">
        <thead><tr><th>Employee</th><th>Scheme</th><th>Pay run</th><th>Qualifying earnings</th><th>Employee</th><th>Employer</th><th>Total</th><th>Evidence hash</th></tr></thead>
        <tbody>
          @for (item of contributions(); track item.id) {
            <tr><td>{{ employeeName(item.employee_id) }}</td><td>{{ schemeName(item.scheme_id) }}</td><td>{{ item.pay_run_id | slice: 0 : 8 }}</td><td>{{ item.qualifying_earnings }}</td><td>{{ item.employee_amount }}</td><td>{{ item.employer_amount }}</td><td>{{ item.total_amount }}</td><td>{{ item.calculation_hash | slice: 0 : 16 }}</td></tr>
          } @empty { <tr><td colspan="8">No contributions found.</td></tr> }
        </tbody>
      </table></div>
    </article>

    <article class="pf-panel">
      <div class="pf-section-title"><h2>Provider submissions</h2><span class="pf-muted">{{ submissions().length }} records</span></div>
      <div class="pf-table-wrap"><table class="pf-table">
        <thead><tr><th>Submitted</th><th>Scheme</th><th>Pay run</th><th>Status</th><th>Provider reference</th></tr></thead>
        <tbody>
          @for (item of submissions(); track item.id) {
            <tr><td>{{ item.created_at | date: 'medium' }}</td><td>{{ schemeName(item.scheme_id) }}</td><td>{{ item.pay_run_id | slice: 0 : 8 }}</td><td>{{ item.status }}</td><td>{{ item.provider_reference ?? '-' }}</td></tr>
          } @empty { <tr><td colspan="5">No provider submissions found.</td></tr> }
        </tbody>
      </table></div>
    </article>
  `,
  styles: [`
    .pf-filters { display:flex; flex-wrap:wrap; gap:12px; margin-top:22px; } label { display:grid; gap:6px; font-size:12px; color:var(--pf-color-ink-muted); }
    select { border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:9px 10px; font:inherit; color:var(--pf-color-ink); background:#fff; }
    .pf-panel { margin-top:22px; background:var(--pf-color-surface); border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:18px 20px; box-shadow:var(--pf-shadow); }
    .pf-section-title { display:flex; justify-content:space-between; gap:16px; } h2 { margin:0 0 14px; font-size:15px; } .pf-muted { color:var(--pf-color-ink-muted); margin:0; } .pf-error { color:var(--pf-color-danger); }
    .pf-table-wrap { overflow-x:auto; } .pf-table { min-width:850px; width:100%; border-collapse:collapse; }
    .pf-table th,.pf-table td { padding:10px 11px; text-align:left; border-bottom:1px solid var(--pf-color-border); font-size:13px; white-space:nowrap; }
    .pf-table th { background:#f1f5f9; font-size:11px; text-transform:uppercase; color:var(--pf-color-ink-muted); }
  `],
})
export class PensionHistoryComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly reload$ = new Subject<PensionHistoryFilter>();

  readonly employees = input<Employee[]>([]);
  readonly schemes = input<PensionScheme[]>([]);

  readonly payRuns = signal<PayRunSummary[]>([]);
  readonly postponements = signal<PensionPostponement[]>([]);
  readonly contributions = signal<PensionContribution[]>([]);
  readonly submissions = signal<PensionSubmission[]>([]);
  readonly error = signal<string | null>(null);

  readonly filters = new FormGroup({
    employee_id: new FormControl('', { nonNullable: true }),
    pay_run_id: new FormControl('', { nonNullable: true }),
  });

  constructor() {
    // switchMap drops a slower, superseded request so it cannot overwrite newer results.
    this.reload$
      .pipe(
        switchMap((filter) =>
          forkJoin({
            postponements: this.api.listPensionPostponements(filter),
            contributions: this.api.listPensionContributions(filter),
            submissions: this.api.listPensionSubmissions(filter),
          }).pipe(
            catchError((err) => {
              this.postponements.set([]);
              this.contributions.set([]);
              this.submissions.set([]);
              this.error.set(err?.error?.detail ?? 'Could not load pension history');
              return EMPTY;
            }),
          ),
        ),
        takeUntilDestroyed(),
      )
      .subscribe((history) => {
        this.postponements.set(history.postponements);
        this.contributions.set(history.contributions);
        this.submissions.set(history.submissions);
      });
  }

  ngOnInit(): void {
    this.api.listPayRuns().subscribe({
      next: (runs) => this.payRuns.set(runs),
      error: (err) => this.error.set(err?.error?.detail ?? 'Could not load pay runs'),
    });
    this.load();
  }

  load(): void {
    this.error.set(null);
    const { employee_id, pay_run_id } = this.filters.getRawValue();
    this.reload$.next({ ...(employee_id && { employee_id }), ...(pay_run_id && { pay_run_id }) });
  }

  employeeName(id: string): string {
    const employee = this.employees().find((item) => item.id === id);
    return employee ? `${employee.employee_number} - ${employee.first_name} ${employee.last_name}` : id.slice(0, 8);
  }

  schemeName(id: string): string {
    return this.schemes().find((item) => item.id === id)?.name ?? id.slice(0, 8);
  }
}
