import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router, RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { forkJoin } from 'rxjs';
import { MeResponseDto, RequestSummaryResponseDto, RulesResponseDto } from '../../../dtos/response/request.response.dto';
import { NotifyService } from '../../../services/notify.service';
import { RequestEventsService } from '../../../services/request-events.service';
import { RequestsService } from '../../../services/requests.service';
import { LayoutService } from '../../../services/layout.service';
import { RequestFormData, RequestFormDialog } from '../../utils/request-form-dialog/request-form-dialog';
import { StatusChip } from '../../utils/status-chip/status-chip';

const OPEN = ['SUBMITTED', 'INFO_REQUESTED', 'RECOMMENDED', 'APPROVED', 'ACTIVE'];

@Component({
  selector: 'app-client-home',
  imports: [RouterLink, DatePipe, DecimalPipe, MatButtonModule, MatIconModule, MatTableModule, MatTooltipModule, StatusChip],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './client-home.html',
})
export class ClientHome {
  private readonly api = inject(RequestsService);
  private readonly dialog = inject(MatDialog);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);

  protected readonly me = signal<MeResponseDto | null>(null);
  protected readonly rules = signal<RulesResponseDto | null>(null);
  protected readonly requests = signal<RequestSummaryResponseDto[]>([]);
  private readonly phone = inject(LayoutService).isPhone;
  protected readonly columns = computed(() =>
    this.phone() ? ['reference', 'amount', 'status'] : ['reference', 'amount', 'duration', 'status', 'updated'],
  );

  protected readonly account = computed(() => this.me()?.accounts[0]);
  protected readonly draft = computed(() => this.requests().find((r) => r.status === 'DRAFT'));
  protected readonly open = computed(() => this.requests().find((r) => OPEN.includes(r.status)));
  protected readonly active = computed(() => this.requests().find((r) => r.status === 'ACTIVE'));
  protected readonly blocked = computed(() => !!this.open() && !this.draft());

  constructor() {
    inject(RequestEventsService).changed$.pipe(takeUntilDestroyed()).subscribe(() => this.load());
    this.load();
  }

  protected load(): void {
    forkJoin({ me: this.api.me(), rules: this.api.rules(), page: this.api.list('client', { limit: 100 }) }).subscribe({
      next: ({ me, rules, page }) => {
        this.me.set(me);
        this.rules.set(rules);
        this.requests.set(page.items);
      },
      error: (err) => this.notify.error(err),
    });
  }

  protected newRequest(): void {
    const draft = this.draft();
    if (draft) {
      this.router.navigate(['/requests', draft.id]);
      return;
    }
    this.dialog
      .open<RequestFormDialog, RequestFormData, string | null>(RequestFormDialog, {
        width: '720px',
        data: { rules: this.rules()!, accountId: this.account()?.id },
      })
      .afterClosed()
      .subscribe((id) => id && this.router.navigate(['/requests', id]));
  }

  protected openRequest(row: RequestSummaryResponseDto): void {
    this.router.navigate(['/requests', row.id]);
  }
}
