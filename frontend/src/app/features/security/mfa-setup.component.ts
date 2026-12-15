import { ChangeDetectionStrategy, Component, HostListener, OnInit, computed, inject, signal } from '@angular/core';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { of, switchMap } from 'rxjs';

import { ApiService, MfaSetup } from '../../core/services/api.service';
import { qrMatrix } from '../../core/utils/qr-code';

type Step = 'loading' | 'off' | 'enrol' | 'recovery' | 'on' | 'unavailable';

const QUIET_ZONE = 4;

@Component({
  selector: 'pf-mfa-setup',
  standalone: true,
  imports: [ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h1>Two-step verification</h1>
    @if (error()) { <p class="pf-error" role="alert">{{ error() }}</p> }

    <article class="pf-panel">
      @switch (step()) {
        @case ('loading') { <p>Checking your security settings...</p> }
        @case ('unavailable') { <button type="button" (click)="loadStatus()">Try again</button> }
        @case ('off') {
          <p>Protect your account with a code from an authenticator app each time you sign in.</p>
          <button type="button" (click)="start()" [disabled]="busy()">Set up</button>
        }
        @case ('enrol') {
          <h2>1. Scan the QR code</h2>
          @if (qr(); as code) {
            <svg [attr.viewBox]="code.viewBox" role="img" aria-label="QR code for your authenticator app">
              <path [attr.d]="code.path" />
            </svg>
          }
          <p>Can't scan it? Enter this key manually (time-based):</p>
          <code class="pf-secret">{{ secret() }}</code>
          <h2>2. Enter the 6-digit code from the app</h2>
          <form (submit)="$event.preventDefault(); verify()">
            <input
              [formControl]="code"
              aria-label="Verification code"
              inputmode="numeric"
              autocomplete="one-time-code"
              maxlength="6"
            />
            <button type="submit" [disabled]="code.invalid || busy()">
              {{ busy() ? 'Verifying...' : 'Verify and turn on' }}
            </button>
          </form>
        }
        @case ('recovery') {
          <h2>Save your recovery codes</h2>
          <p>Each code signs you in once if you lose your device. They will not be shown again.</p>
          <ul>
            @for (item of recoveryCodes(); track item) { <li><code>{{ item }}</code></li> }
          </ul>
          <button type="button" (click)="download()">Download codes</button>
          <label>
            <input type="checkbox" [formControl]="saved" />
            I have saved these codes
          </label>
          <button type="button" (click)="finish()" [disabled]="!saved.value">Done</button>
        }
        @case ('on') {
          <p><strong>Two-step verification is on.</strong></p>
          <p>Recovery codes were shown once during setup and cannot be viewed again.</p>
          @if (justEnabled()) { <p>Sign out and sign in again to verify this session.</p> }
        }
      }
    </article>
  `,
  styles: [`
    h1 { margin:0 0 16px; } h2 { font-size:15px; margin:0 0 10px; }
    .pf-panel { max-width:480px; background:var(--pf-color-surface); border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:18px 20px; box-shadow:var(--pf-shadow); }
    .pf-error { color:var(--pf-color-danger); }
    svg { width:220px; height:220px; background:#fff; fill:#000; shape-rendering:crispEdges; }
    .pf-secret { display:block; margin-bottom:18px; word-break:break-all; }
    form { display:flex; gap:10px; }
    ul { columns:2; padding-left:18px; }
    label { display:block; margin:14px 0; }
    input:not([type=checkbox]) { border:1px solid var(--pf-color-border); border-radius:var(--pf-radius); padding:9px 10px; font:inherit; width:120px; }
    button { border:0; border-radius:var(--pf-radius); background:var(--pf-color-primary); color:#fff; padding:10px 14px; font-weight:600; cursor:pointer; } button:disabled { opacity:.6; cursor:default; }
  `],
})
export class MfaSetupComponent implements OnInit {
  private readonly api = inject(ApiService);

  readonly step = signal<Step>('loading');
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly setup = signal<MfaSetup | null>(null);
  // Held only in memory, and dropped as soon as the user confirms they saved them.
  readonly recoveryCodes = signal<string[]>([]);
  readonly justEnabled = signal(false);

  readonly code = new FormControl('', {
    nonNullable: true,
    validators: [Validators.required, Validators.pattern(/^\d{6}$/)],
  });
  readonly saved = new FormControl(false, { nonNullable: true });

  readonly secret = computed(() => this.setup()?.secret.match(/.{1,4}/g)?.join(' ') ?? '');
  readonly qr = computed(() => {
    const uri = this.setup()?.otpauth_uri;
    if (!uri) return null;
    let matrix: boolean[][];
    try {
      matrix = qrMatrix(uri);
    } catch {
      return null; // The manual key still works.
    }
    const size = matrix.length + QUIET_ZONE * 2;
    const path = matrix
      .flatMap((row, y) => row.map((dark, x) => (dark ? `M${x + QUIET_ZONE} ${y + QUIET_ZONE}h1v1h-1z` : '')))
      .join('');
    return { viewBox: `0 0 ${size} ${size}`, path };
  });

  ngOnInit(): void {
    this.loadStatus();
  }

  loadStatus(): void {
    this.step.set('loading');
    this.error.set(null);
    this.api.getMfaStatus().subscribe({
      next: ({ enabled }) => this.step.set(enabled ? 'on' : 'off'),
      error: (err) => {
        this.error.set(err?.error?.detail ?? 'Could not check two-step verification');
        this.step.set('unavailable');
      },
    });
  }

  start(): void {
    this.busy.set(true);
    this.error.set(null);
    // Setup replaces any existing secret, so re-check in case MFA was enabled elsewhere.
    this.api
      .getMfaStatus()
      .pipe(switchMap(({ enabled }) => (enabled ? of(null) : this.api.setupMfa())))
      .subscribe({
        next: (setup) => {
          this.setup.set(setup);
          this.step.set(setup ? 'enrol' : 'on');
          this.busy.set(false);
        },
        error: (err) => {
          this.error.set(err?.error?.detail ?? 'Could not start setup');
          this.busy.set(false);
        },
      });
  }

  verify(): void {
    if (this.code.invalid || this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    this.api.verifyMfa(this.code.value).subscribe({
      next: ({ recovery_codes }) => {
        this.recoveryCodes.set(recovery_codes);
        this.setup.set(null);
        this.code.reset();
        this.step.set('recovery');
        this.busy.set(false);
      },
      error: (err) => {
        this.error.set(err?.error?.detail ?? 'Could not verify the code');
        this.busy.set(false);
      },
    });
  }

  download(): void {
    const text = `PayrollFuturistic recovery codes\nEach code can be used once.\n\n${this.recoveryCodes().join('\n')}\n`;
    this.save(new Blob([text], { type: 'text/plain' }), 'payrollfuturistic-recovery-codes.txt');
  }

  finish(): void {
    this.recoveryCodes.set([]);
    this.justEnabled.set(true);
    this.step.set('on');
  }

  save(file: Blob, name: string): void {
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
  }

  canLeave(): boolean {
    return this.step() !== 'recovery' || confirm('Your recovery codes will not be shown again. Leave this page?');
  }

  @HostListener('window:beforeunload', ['$event'])
  warnBeforeUnload(event: BeforeUnloadEvent): void {
    if (this.step() === 'recovery') event.preventDefault();
  }
}
