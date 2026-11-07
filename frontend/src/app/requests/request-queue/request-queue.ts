import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Subject, debounceTime } from 'rxjs';
import { RequestSummaryResponseDto } from '../../../dtos/response/request.response.dto';
import { AppRole } from '../../../enums/request-status.enum';
import { NotifyService } from '../../../services/notify.service';
import { RequestsService } from '../../../services/requests.service';
import { LayoutService } from '../../../services/layout.service';
import { StatusChip } from '../../utils/status-chip/status-chip';

interface QueueFilter {
  key: string;
  label: string;
  statuses: string[];
}

const FILTERS: Record<string, QueueFilter[]> = {
  [AppRole.ADVISOR]: [
    { key: 'todo', label: 'À traiter', statuses: ['SUBMITTED'] },
    { key: 'waiting', label: 'En attente', statuses: ['INFO_REQUESTED', 'RECOMMENDED', 'APPROVED'] },
    { key: 'all', label: 'Tous', statuses: [] },
  ],
  [AppRole.SUPERVISOR]: [
    { key: 'todo', label: 'À valider', statuses: ['RECOMMENDED'] },
    { key: 'all', label: 'Historique', statuses: [] },
  ],
};

/** Advisor portfolio / supervisor validations (MA_CRM list page pattern). Scope is computed by the API. */
@Component({
  selector: 'app-request-queue',
  imports: [
    DatePipe, DecimalPipe, MatButtonModule, MatButtonToggleModule, MatIconModule, MatPaginatorModule, MatTableModule,
    MatTooltipModule, StatusChip,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './request-queue.html',
})
export class RequestQueue {
  private readonly api = inject(RequestsService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);

  protected readonly view: AppRole = inject(ActivatedRoute).snapshot.data['view'];
  protected readonly title = this.view === AppRole.ADVISOR ? 'Portefeuille – demandes de plafond' : 'Validations superviseur';
  protected readonly filters = FILTERS[this.view];
  private readonly layout = inject(LayoutService);
  protected readonly columns = computed(() => {
    if (this.layout.isPhone()) return ['reference', 'amount', 'status'];
    if (this.layout.isCompact()) return ['reference', 'client', 'amount', 'status'];
    return ['reference', 'client', 'amount', 'duration', 'level', 'status', 'submitted'];
  });

  protected readonly rows = signal<RequestSummaryResponseDto[]>([]);
  protected readonly total = signal(0);
  protected readonly pageSize = signal(25);
  protected readonly pageIndex = signal(0);
  protected readonly q = signal('');
  protected readonly filterKey = signal('todo');
  private readonly search$ = new Subject<void>();

  constructor() {
    this.search$.pipe(debounceTime(300), takeUntilDestroyed()).subscribe(() => this.load());
    this.load();
  }

  protected load(): void {
    const statuses = this.filters.find((f) => f.key === this.filterKey())?.statuses ?? [];
    this.api
      .list(this.view, {
        status: statuses,
        q: this.q().trim() || undefined,
        limit: this.pageSize(),
        offset: this.pageIndex() * this.pageSize(),
      })
      .subscribe({
        next: (page) => {
          this.rows.set(page.items);
          this.total.set(page.total);
        },
        error: (err) => this.notify.error(err),
      });
  }

  protected onSearch(value: string): void {
    this.q.set(value);
    this.pageIndex.set(0);
    this.search$.next();
  }

  protected onFilter(key: string): void {
    this.filterKey.set(key);
    this.pageIndex.set(0);
    this.load();
  }

  protected onPage(e: PageEvent): void {
    this.pageIndex.set(e.pageIndex);
    this.pageSize.set(e.pageSize);
    this.load();
  }

  protected open(row: RequestSummaryResponseDto): void {
    this.router.navigate(['/requests', row.id]);
  }
}
