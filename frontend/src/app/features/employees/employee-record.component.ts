import { CommonModule } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';

import {
  ApiService,
  Employee,
  PensionAssessment,
  PensionMembership,
  PensionScheme,
} from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';

@Component({
  selector: 'pf-employee-record',
  standalone: true,
  imports: [CommonModule, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="pf-page">
      <a routerLink="/employees">Back to employees</a>
      @if (error()) { <p class="pf-error">{{ error() }}</p> }
      @if (employee(); as e) {
        <h1>{{ e.first_name }} {{ e.last_name }}</h1>
        <p class="pf-muted">{{ e.employee_number }} - {{ e.job_title ?? 'No role recorded' }} - {{ e.employment_status }}</p>
      }

      @if (!canReadPension) {
        <p class="pf-muted">You do not have permission to view pension status.</p>
      } @else {
        <article class="pf-panel">
          <h2>Pension membership</h2>
          <div class="pf-table-wrap"><table class="pf-table">
            <thead><tr><th>Scheme</th><th>Status</th><th>Enrolled</th><th>Opt-out deadline</th><th>Opted out</th><th>Rates</th></tr></thead>
            <tbody>
              @for (m of memberships(); track m.id) {
                <tr><td>{{ schemeName(m.scheme_id) }}</td><td>{{ m.status }}</td><td>{{ m.enrolment_date }}</td><td>{{ m.opt_out_deadline ?? '-' }}</td><td>{{ m.opt_out_date ?? '-' }}</td><td>{{ m.employee_rate }} / {{ m.employer_rate }}</td></tr>
              } @empty { <tr><td colspan="6">{{ loading() ? 'Loading...' : 'No pension membership recorded.' }}</td></tr> }
            </tbody>
          </table></div>
        </article>
        <article class="pf-panel">
          <h2>Assessment history</h2>
          <div class="pf-table-wrap"><table class="pf-table">
            <thead><tr><th>Date</th><th>Category</th><th>Status</th><th>Qualifying earnings</th><th>Reason</th></tr></thead>
            <tbody>
              @for (a of assessments(); track a.id) {
                <tr><td>{{ a.assessment_date }}</td><td>{{ a.worker_category }}</td><td>{{ a.status }}</td><td>{{ a.qualifying_earnings }}</td><td>{{ a.reason }}</td></tr>
              } @empty { <tr><td colspan="5">{{ loading() ? 'Loading...' : 'No assessments recorded.' }}</td></tr> }
            </tbody>
          </table></div>
        </article>
      }
    </section>
  `,
  styles: [`
    .pf-page { max-width: 1180px; } h1 { margin:12px 0 4px; } h2 { margin:0 0 14px; font-size:15px; } .pf-muted { color:var(--pf-color-ink-muted); margin:0; } .pf-error { color:var(--pf-color-danger); }
    .pf-panel { margin-top:22px; background:var(--pf-color-surface); border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:18px 20px; box-shadow:var(--pf-shadow); }
    .pf-table-wrap { overflow-x:auto; } .pf-table { min-width:700px; width:100%; border-collapse:collapse; }
    .pf-table th,.pf-table td { padding:10px 11px; text-align:left; border-bottom:1px solid var(--pf-color-border); font-size:13px; }
    .pf-table th { background:#f1f5f9; font-size:11px; text-transform:uppercase; color:var(--pf-color-ink-muted); }
  `],
})
export class EmployeeRecordComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly employeeId = inject(ActivatedRoute).snapshot.paramMap.get('id') ?? '';
  readonly canReadPension = inject(AuthService).hasPermission('pension:read');

  readonly employee = signal<Employee | null>(null);
  readonly memberships = signal<PensionMembership[]>([]);
  readonly assessments = signal<PensionAssessment[]>([]);
  readonly schemes = signal<PensionScheme[]>([]);
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.api.getEmployee(this.employeeId).subscribe({
      next: (employee) => this.employee.set(employee),
      error: (err) => this.error.set(err?.error?.detail ?? 'Could not load employee'),
    });
    if (!this.canReadPension) return;
    forkJoin({
      memberships: this.api.listPensionMemberships(this.employeeId),
      assessments: this.api.listPensionAssessments(this.employeeId),
      schemes: this.api.listPensionSchemes(),
    }).subscribe({
      next: ({ memberships, assessments, schemes }) => {
        this.memberships.set(memberships);
        this.assessments.set(assessments);
        this.schemes.set(schemes);
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(err?.error?.detail ?? 'Could not load pension status');
        this.loading.set(false);
      },
    });
  }

  schemeName(id: string): string {
    return this.schemes().find((item) => item.id === id)?.name ?? id.slice(0, 8);
  }
}
