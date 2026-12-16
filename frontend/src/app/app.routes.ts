import { Routes } from '@angular/router';

import { authGuard } from './core/guards/auth.guard';

export const appRoutes: Routes = [
  {
    path: 'login',
    loadComponent: () =>
      import('./features/login/login.component').then((m) => m.LoginComponent),
  },
  {
    path: '',
    pathMatch: 'full',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/dashboard/dashboard.component').then((m) => m.DashboardComponent),
  },
  {
    path: 'employees',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/employees/employees.component').then((m) => m.EmployeesComponent),
  },
  {
    path: 'employees/:id',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/employees/employee-record.component').then((m) => m.EmployeeRecordComponent),
  },
  {
    path: 'framework',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/framework/framework.component').then((m) => m.FrameworkComponent),
  },
  {
    path: 'pay-runs',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/pay-runs/pay-runs.component').then((m) => m.PayRunsComponent),
  },
  {
    path: 'rti',
    canActivate: [authGuard],
    loadComponent: () => import('./features/rti/rti.component').then((m) => m.RtiComponent),
  },
  {
    path: 'statutory-payments',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/statutory-payments/statutory-payments.component').then(
        (m) => m.StatutoryPaymentsComponent,
      ),
  },
  {
    path: 'pension',
    canActivate: [authGuard],
    loadComponent: () => import('./features/pension/pension.component').then((m) => m.PensionComponent),
  },
  {
    path: 'security/mfa',
    canActivate: [authGuard],
    canDeactivate: [(component: { canLeave(): boolean }) => component.canLeave()],
    loadComponent: () =>
      import('./features/security/mfa-setup.component').then((m) => m.MfaSetupComponent),
  },
  {
    path: 'health',
    loadComponent: () =>
      import('./features/health/health.component').then((m) => m.HealthComponent),
  },
  { path: '**', redirectTo: '' },
];
