import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { ApiService } from '../../core/services/api.service';
import { MfaSetupComponent } from './mfa-setup.component';

describe('MfaSetupComponent', () => {
  let api: jasmine.SpyObj<ApiService>;
  let component: MfaSetupComponent;

  beforeEach(() => {
    api = jasmine.createSpyObj<ApiService>('ApiService', ['getMfaStatus', 'setupMfa', 'verifyMfa']);
    api.getMfaStatus.and.returnValue(of({ enabled: false }));
    api.setupMfa.and.returnValue(of({ secret: 'ABCDEFGH', otpauth_uri: 'otpauth://totp/test?secret=ABCDEFGH' }));
    api.verifyMfa.and.returnValue(of({ enabled: true, recovery_codes: ['AAAA111111'] }));
    TestBed.configureTestingModule({ providers: [{ provide: ApiService, useValue: api }] });
    component = TestBed.createComponent(MfaSetupComponent).componentInstance;
  });

  it('enables MFA after the first code and discards the recovery codes when done', () => {
    component.start();
    expect(component.step()).toBe('enrol');

    component.verify();
    expect(api.verifyMfa).not.toHaveBeenCalled();

    component.code.setValue('123456');
    component.verify();
    expect(api.verifyMfa).toHaveBeenCalledWith('123456');
    expect(component.recoveryCodes()).toEqual(['AAAA111111']);

    component.finish();
    expect(component.step()).toBe('on');
    expect(component.recoveryCodes()).toEqual([]);
  });

  it('never restarts setup when MFA is already on', () => {
    api.getMfaStatus.and.returnValue(of({ enabled: true }));

    component.start();

    expect(api.setupMfa).not.toHaveBeenCalled();
    expect(component.step()).toBe('on');
  });
});
