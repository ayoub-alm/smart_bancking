import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideTranslateService } from '@ngx-translate/core';
import { StatusChip } from './status-chip';

describe('StatusChip', () => {
  let fixture: ComponentFixture<StatusChip>;

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [StatusChip], providers: [provideTranslateService()] });
    fixture = TestBed.createComponent(StatusChip);
  });

  it('uses the MA_CRM pastel class for the business status', async () => {
    fixture.componentRef.setInput('status', 'ACTIVE');
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.status-qualified')).not.toBeNull();
  });

  it('shows the execution state separately from an approved decision', async () => {
    fixture.componentRef.setInput('status', 'APPROVED');
    fixture.componentRef.setInput('activationState', 'RETRY_SCHEDULED');
    await fixture.whenStable();
    const chips = fixture.nativeElement.querySelectorAll('.status-chip');
    expect(chips.length).toBe(2);
    expect(chips[0].classList).toContain('status-pending');
  });

  it('shows a single chip when there is no activation in progress', async () => {
    fixture.componentRef.setInput('status', 'REJECTED');
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelectorAll('.status-chip').length).toBe(1);
  });
});
