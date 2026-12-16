import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';

import { AuthService } from '../services/auth.service';

const PROTECTED_API_PATHS = [
  '/tenants',
  '/employees',
  '/employment-contracts',
  '/pay-runs',
  '/rti',
  '/framework',
  '/auth/mfa',
];

export const authTokenInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  const token = auth.token();
  const isAuthEndpoint = req.url.includes('/auth/login') || req.url.includes('/auth/csrf');
  const isProtectedApi = PROTECTED_API_PATHS.some((path) => req.url.includes(path));

  if (isAuthEndpoint || !isProtectedApi) {
    return next(req);
  }

  if (!token) {
    auth.logout();
    void router.navigateByUrl('/login');
    return throwError(
      () =>
        new HttpErrorResponse({
          status: 401,
          statusText: 'Authentication expired',
          url: req.url,
        }),
    );
  }

  const tenantId = auth.tenantId();
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };
  if (tenantId) {
    headers['X-Tenant-ID'] = tenantId;
  }

  return next(req.clone({ setHeaders: headers })).pipe(
    catchError((error: unknown) => {
      // A wrong MFA code is also a 401, but the session is still valid.
      const wrongMfaCode =
        req.url.endsWith('/auth/mfa/verify') &&
        (error as HttpErrorResponse).error?.detail === 'Invalid MFA code';
      if (error instanceof HttpErrorResponse && error.status === 401 && !wrongMfaCode) {
        auth.logout();
        void router.navigateByUrl('/login');
      }
      return throwError(() => error);
    }),
  );
};
