import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { PensionComponent } from './pension.component';

describe('PensionComponent', () => {
  const scheme = { id: 's1', name: 'Main', status: 'active' };
  let api: jasmine.SpyObj<ApiService>;

  function render(permissions: string[]): HTMLElement {
    api = jasmine.createSpyObj<ApiService>('ApiService', [
      'listEmployees',
      'listPensionSchemes',
      'listPensionAssessments',
      'listPensionMemberships',
      'listPensionContributions',
      'listPensionPostponements',
      'listPensionSubmissions',
      'listPayRuns',
    ]);
    for (const method of Object.values(api)) {
      (method as jasmine.Spy).and.returnValue(of([]));
    }
    api.listPensionSchemes.and.returnValue(of([scheme as never]));
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: api },
        { provide: AuthService, useValue: { hasPermission: (code: string) => permissions.includes(code) } },
      ],
    });
    const fixture = TestBed.createComponent(PensionComponent);
    fixture.detectChanges();
    return fixture.nativeElement;
  }

  it('loads nothing without pension:read', () => {
    const el = render([]);
    expect(el.textContent).toContain('do not have permission');
    expect(api.listPensionSchemes).not.toHaveBeenCalled();
  });

  it('gives read-only users history without management actions', () => {
    const el = render(['pension:read']);
    expect(el.textContent).toContain('Postponements');
    expect(el.textContent).not.toContain('Configure scheme');
    expect(el.textContent).not.toContain('Edit');
  });

  it('offers edit and close to scheme managers', () => {
    const el = render(['pension:read', 'pension:manage']);
    const actions = Array.from(el.querySelectorAll('button'), (button) => button.textContent?.trim());
    expect(actions).toContain('Edit');
    expect(actions).toContain('Close');
  });
});
