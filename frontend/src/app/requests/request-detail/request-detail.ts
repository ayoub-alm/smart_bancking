import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import { DatePipe, DecimalPipe, Location } from '@angular/common';
import { HttpErrorResponse, httpResource } from '@angular/common/http';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatTabsModule } from '@angular/material/tabs';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslatePipe } from '@ngx-translate/core';
import { Observable, filter, firstValueFrom, interval } from 'rxjs';
import { environment } from '../../../environments/environment';
import { RequestDetailResponseDto, RulesResponseDto } from '../../../dtos/response/request.response.dto';
import { NotifyService } from '../../../services/notify.service';
import { RequestEventsService } from '../../../services/request-events.service';
import { RequestsService } from '../../../services/requests.service';
import { SubmitFlowService } from '../../../services/submit-flow.service';
import { ConfirmationDialog, ConfirmationDialogData, ConfirmationResult } from '../../utils/confirmation-dialog/confirmation-dialog';
import { DecisionDialog, DecisionDialogData } from '../../utils/decision-dialog/decision-dialog';
import { RequestFormData, RequestFormDialog } from '../../utils/request-form-dialog/request-form-dialog';
import { StatusChip } from '../../utils/status-chip/status-chip';

const DECISIONS = ['REQUEST_INFO', 'APPROVE', 'REJECT', 'RECOMMEND_APPROVE', 'RECOMMEND_REJECT'];
const OUTCOME_CLASS: Record<string, string> = {
  SUCCESS: 'status-qualified',
  FAILED: 'status-disqualified',
  UNKNOWN: 'status-interested',
  PENDING: 'status-new',
};

@Component({
  selector: 'app-request-detail',
  imports: [DatePipe, DecimalPipe, TranslatePipe, MatButtonModule, MatIconModule, MatTabsModule, MatTooltipModule, StatusChip],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './request-detail.html',
})
export class RequestDetail {
  /** Route parameter (withComponentInputBinding). */
  readonly id = input.required<string>();

  private readonly api = inject(RequestsService);
  private readonly dialog = inject(MatDialog);
  private readonly notify = inject(NotifyService);
  private readonly submitFlow = inject(SubmitFlowService);
  private readonly location = inject(Location);

  /** Signal-based HTTP resource: re-fetched when the id changes or on reload(). */
  protected readonly detail = httpResource<RequestDetailResponseDto>(() => `${environment.baseUrl}/api/v1/requests/${this.id()}`);
  protected readonly rules = httpResource<RulesResponseDto>(() => `${environment.baseUrl}/api/v1/rules`);
  protected readonly busy = signal(false);

  protected readonly req = computed(() => (this.detail.hasValue() ? this.detail.value() : undefined));
  protected readonly notFound = computed(() => (this.detail.error() as HttpErrorResponse | undefined)?.status === 404);
  protected readonly decisionActions = computed(() => (this.req()?.allowed_actions ?? []).filter((a) => DECISIONS.includes(a)));
  protected readonly isClientView = computed(() => this.req()?.my_roles_on_request.includes('client') ?? false);
  protected readonly isStaffView = computed(() =>
    (this.req()?.my_roles_on_request ?? []).some((r) => r === 'advisor' || r === 'supervisor'),
  );
  protected readonly lastInfoRequest = computed(() => [...(this.req()?.decisions ?? [])].reverse().find((d) => d.kind === 'REQUEST_INFO'));

  constructor() {
    inject(RequestEventsService).changed$.pipe(takeUntilDestroyed()).subscribe(() => this.detail.reload());
    // While the bank activation is pending, refresh so the user sees the exact execution state.
    interval(3000)
      .pipe(takeUntilDestroyed(), filter(() => this.req()?.status === 'APPROVED' && !this.busy()))
      .subscribe(() => this.detail.reload());
  }

  protected can(action: string): boolean {
    return this.req()?.allowed_actions.includes(action) ?? false;
  }

  protected back(): void {
    this.location.back();
  }

  /** Runs a mutation; a 409 STALE_VERSION means someone else acted: reload instead of guessing. */
  private async run<T>(call: Observable<T>, success: string): Promise<void> {
    this.busy.set(true);
    try {
      await firstValueFrom(call);
      this.notify.success(success);
    } catch (err) {
      const problem = this.notify.error(err);
      if (problem?.code === 'STALE_VERSION') this.notify.warning('Le dossier a changé : affichage mis à jour, vérifiez avant d’agir.');
    } finally {
      this.busy.set(false);
      this.detail.reload();
    }
  }

  protected edit(): void {
    const req = this.req();
    const rules = this.rules.value();
    if (!req || !rules) return;
    this.dialog
      .open<RequestFormDialog, RequestFormData, string | null>(RequestFormDialog, { width: '720px', data: { rules, request: req } })
      .afterClosed()
      .subscribe((id) => id && this.detail.reload());
  }

  protected async submit(): Promise<void> {
    const req = this.req();
    if (!req) return;
    this.busy.set(true);
    await this.submitFlow.submit(req);
    this.busy.set(false);
    this.detail.reload();
  }

  protected async cancel(): Promise<void> {
    const req = this.req();
    if (!req) return;
    const result = await firstValueFrom(
      this.dialog
        .open<ConfirmationDialog, ConfirmationDialogData, ConfirmationResult>(ConfirmationDialog, {
          width: '480px',
          data: {
            title: 'Annuler la demande',
            icon: 'block',
            message: 'Une demande annulée ne pourra plus être activée.',
            inputLabel: 'Motif (facultatif)',
            confirmText: 'Annuler la demande',
            cancelText: 'Retour',
            confirmButtonColor: 'warn',
          },
        })
        .afterClosed(),
    );
    if (result?.confirmed) await this.run(this.api.cancel(req.id, req.lock_version, result.text || null), 'Demande annulée.');
  }

  protected async decide(kind: string): Promise<void> {
    const req = this.req();
    if (!req) return;
    const reason = await firstValueFrom(
      this.dialog.open<DecisionDialog, DecisionDialogData, string | null>(DecisionDialog, { width: '560px', data: { kind, request: req } }).afterClosed(),
    );
    if (reason) await this.run(this.api.decide(req.id, req.lock_version, { kind, reason }), 'Décision enregistrée.');
  }

  protected async retryActivation(): Promise<void> {
    const req = this.req();
    if (req) await this.run(this.api.retryActivation(req.id, req.lock_version), 'Activation relancée.');
  }

  protected async expireNow(): Promise<void> {
    const req = this.req();
    if (req) await this.run(this.api.demoExpireNow(req.id), 'Expiration programmée (le worker rétablit le plafond).');
  }

  protected isReject(kind: string): boolean {
    return kind.includes('REJECT');
  }

  protected outcomeClass(outcome: string): string {
    return OUTCOME_CLASS[outcome] ?? 'status-lost';
  }
}
