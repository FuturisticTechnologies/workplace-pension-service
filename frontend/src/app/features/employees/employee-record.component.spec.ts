import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { of } from 'rxjs';

import { ApiService, Employee } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { EmployeeRecordComponent } from './employee-record.component';

describe('EmployeeRecordComponent', () => {
  function setup(canRead: boolean) {
    const api = jasmine.createSpyObj<ApiService>('ApiService', [
      'getEmployee',
      'listPensionMemberships',
      'listPensionAssessments',
      'listPensionSchemes',
    ]);
    api.getEmployee.and.returnValue(of({ first_name: 'Ada', last_name: 'Byron' } as Employee));
    api.listPensionMemberships.and.returnValue(of([{ id: 'm1', scheme_id: 's1', status: 'active' } as never]));
    api.listPensionAssessments.and.returnValue(of([]));
    api.listPensionSchemes.and.returnValue(of([{ id: 's1', name: 'Main scheme' } as never]));
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        { provide: ApiService, useValue: api },
        { provide: AuthService, useValue: { hasPermission: () => canRead } },
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: new Map([['id', 'e1']]) } } },
      ],
    });
    const fixture = TestBed.createComponent(EmployeeRecordComponent);
    fixture.detectChanges();
    return { api, el: fixture.nativeElement as HTMLElement };
  }

  it('shows membership for the employee', () => {
    const { api, el } = setup(true);
    expect(api.listPensionMemberships).toHaveBeenCalledWith('e1');
    expect(api.listPensionAssessments).toHaveBeenCalledWith('e1');
    expect(el.textContent).toContain('Main scheme');
  });

  it('does not request pension data without pension:read', () => {
    const { api, el } = setup(false);
    expect(api.listPensionMemberships).not.toHaveBeenCalled();
    expect(el.textContent).toContain('do not have permission');
  });
});
