import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Subject, debounceTime } from 'rxjs';
import { ClientSummaryResponseDto } from '../../../dtos/response/request.response.dto';
import { AppRole } from '../../../enums/request-status.enum';
import { LayoutService } from '../../../services/layout.service';
import { NotifyService } from '../../../services/notify.service';
import { RequestsService } from '../../../services/requests.service';
import { StatusChip } from '../../utils/status-chip/status-chip';

type DossierFilter = 'all' | 'incomplete' | 'open';

/** Advisor portfolio / supervisor team clients (MA_CRM list page pattern). Scope is computed by the API. */
@Component({
  selector: 'app-client-list',
  imports: [DatePipe, DecimalPipe, MatButtonModule, MatButtonToggleModule, MatIconModule, MatTableModule, MatTooltipModule, StatusChip],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './client-list.html',
})
export class ClientList {
  private readonly api = inject(RequestsService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  private readonly layout = inject(LayoutService);

  protected readonly view: AppRole = inject(ActivatedRoute).snapshot.data['view'];
  protected readonly title = this.view === AppRole.ADVISOR ? 'Mes clients' : "Clients de l'équipe";

  protected readonly all = signal<ClientSummaryResponseDto[]>([]);
  protected readonly q = signal('');
  protected readonly filter = signal<DossierFilter>('all');
  private readonly search$ = new Subject<void>();

  protected readonly rows = computed(() => {
    const f = this.filter();
    return this.all().filter((c) => (f === 'incomplete' ? !c.dossier_complete : f === 'open' ? !!c.open_request_status : true));
  });
  protected readonly stats = computed(() => ({
    total: this.all().length,
    incomplete: this.all().filter((c) => !c.dossier_complete).length,
    open: this.all().filter((c) => !!c.open_request_status).length,
  }));
  protected readonly columns = computed(() => {
    if (this.layout.isPhone()) return ['name', 'request'];
    const cols = ['name', 'account', 'limit', 'dossier', 'request', 'activity'];
    if (this.view === AppRole.SUPERVISOR && !this.layout.isCompact()) cols.splice(1, 0, 'advisor');
    return this.layout.isCompact() ? cols.filter((c) => c !== 'activity' && c !== 'account') : cols;
  });

  constructor() {
    this.search$.pipe(debounceTime(300), takeUntilDestroyed()).subscribe(() => this.load());
    this.load();
  }

  protected load(): void {
    this.api.clients(this.view, { q: this.q().trim() || undefined }).subscribe({
      next: (page) => this.all.set(page.items),
      error: (err) => this.notify.error(err),
    });
  }

  protected onSearch(value: string): void {
    this.q.set(value);
    this.search$.next();
  }

  protected open(row: ClientSummaryResponseDto): void {
    this.router.navigate([`/${this.view}/clients`, row.id]);
  }
}
