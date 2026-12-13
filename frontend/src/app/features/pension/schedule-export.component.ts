import { CommonModule } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, input, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';

import { ApiService, PayRunSummary, PensionScheme } from '../../core/services/api.service';

@Component({
  selector: 'pf-schedule-export',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <article class="pf-panel">
      <h2>Contribution schedule</h2>
      @if (error()) { <p class="pf-error">{{ error() }}</p> }
      <form [formGroup]="form" (ngSubmit)="download()">
        <label>Scheme
          <select formControlName="scheme_id">
            @for (scheme of schemes(); track scheme.id) { <option [value]="scheme.id">{{ scheme.name }}</option> }
          </select>
        </label>
        <label>Pay run
          <select formControlName="pay_run_id">
            @for (run of payRuns(); track run.id) {
              <option [value]="run.id">{{ run.calculated_at | date: 'mediumDate' }} - {{ run.id | slice: 0 : 8 }}</option>
            }
          </select>
        </label>
        <button type="submit" [disabled]="form.invalid || downloading()">{{ downloading() ? 'Exporting...' : 'Export CSV' }}</button>
      </form>
    </article>
  `,
  styles: [`
    .pf-panel { margin-top:22px; background:var(--pf-color-surface); border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:18px 20px; box-shadow:var(--pf-shadow); }
    h2 { margin:0 0 14px; font-size:15px; } .pf-error { color:var(--pf-color-danger); }
    form { display:flex; flex-wrap:wrap; gap:12px; align-items:flex-end; } label { display:grid; gap:6px; font-size:12px; color:var(--pf-color-ink-muted); }
    select { border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:9px 10px; font:inherit; color:var(--pf-color-ink); background:#fff; }
    button { border:0; border-radius:var(--pf-radius); background:var(--pf-color-primary); color:#fff; padding:10px 14px; font-weight:600; cursor:pointer; } button:disabled { opacity:.6; cursor:default; }
  `],
})
export class ScheduleExportComponent implements OnInit {
  private readonly api = inject(ApiService);

  readonly schemes = input<PensionScheme[]>([]);
  readonly payRuns = signal<PayRunSummary[]>([]);
  readonly downloading = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = new FormGroup({
    scheme_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    pay_run_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
  });

  ngOnInit(): void {
    this.api.listPayRuns().subscribe({
      next: (runs) => this.payRuns.set(runs),
      error: (err) => this.error.set(err?.error?.detail ?? 'Could not load pay runs'),
    });
  }

  download(): void {
    if (this.form.invalid) return;
    const { scheme_id, pay_run_id } = this.form.getRawValue();
    this.downloading.set(true);
    this.error.set(null);
    this.api.getContributionSchedule(scheme_id, pay_run_id).subscribe({
      next: (file) => {
        this.save(file, `contribution-schedule-${scheme_id.slice(0, 8)}-${pay_run_id.slice(0, 8)}.csv`);
        this.downloading.set(false);
      },
      // Blob responses carry no readable error detail.
      error: () => {
        this.error.set('Could not export the contribution schedule');
        this.downloading.set(false);
      },
    });
  }

  save(file: Blob, name: string): void {
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
  }
}
