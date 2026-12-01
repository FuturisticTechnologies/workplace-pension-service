import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { ApiService } from '../../core/services/api.service';
import { ScheduleExportComponent } from './schedule-export.component';

describe('ScheduleExportComponent', () => {
  it('downloads the schedule for the selected scheme and pay run', () => {
    const api = jasmine.createSpyObj<ApiService>('ApiService', ['listPayRuns', 'getContributionSchedule']);
    api.listPayRuns.and.returnValue(of([]));
    api.getContributionSchedule.and.returnValue(of(new Blob(['csv'])));
    TestBed.configureTestingModule({ providers: [{ provide: ApiService, useValue: api }] });
    const component = TestBed.createComponent(ScheduleExportComponent).componentInstance;
    const save = spyOn(component, 'save');

    component.download();
    expect(api.getContributionSchedule).not.toHaveBeenCalled();

    component.form.setValue({ scheme_id: 'scheme-1', pay_run_id: 'run-1' });
    component.download();
    expect(api.getContributionSchedule).toHaveBeenCalledWith('scheme-1', 'run-1');
    expect(save).toHaveBeenCalled();
  });
});
