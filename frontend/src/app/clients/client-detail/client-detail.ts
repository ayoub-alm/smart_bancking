import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { DatePipe, DecimalPipe, Location } from '@angular/common';
import { HttpErrorResponse, httpResource } from '@angular/common/http';
import { ActivatedRoute, Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { environment } from '../../../environments/environment';
import { ClientDetailResponseDto, RequestSummaryResponseDto } from '../../../dtos/response/request.response.dto';
import { AppRole } from '../../../enums/request-status.enum';
import { LayoutService } from '../../../services/layout.service';
import { StatusChip } from '../../utils/status-chip/status-chip';

/** One client file: identity, dossier status, accounts and the requests visible to this role. */
@Component({
  selector: 'app-client-detail',
  imports: [DatePipe, DecimalPipe, MatButtonModule, MatIconModule, MatTableModule, StatusChip],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './client-detail.html',
})
export class ClientDetail {
  /** Route parameter (withComponentInputBinding). */
  readonly id = input.required<string>();

  private readonly router = inject(Router);
  private readonly location = inject(Location);
  private readonly layout = inject(LayoutService);
  protected readonly view: AppRole = inject(ActivatedRoute).snapshot.data['view'];
  protected readonly listTitle = this.view === AppRole.ADVISOR ? 'Mes clients' : "Clients de l'équipe";

  protected readonly detail = httpResource<ClientDetailResponseDto>(() => ({
    url: `${environment.baseUrl}/api/v1/clients/${this.id()}`,
    params: { view: this.view },
  }));
  protected readonly client = computed(() => (this.detail.hasValue() ? this.detail.value() : undefined));
  protected readonly notFound = computed(() => (this.detail.error() as HttpErrorResponse | undefined)?.status === 404);
  protected readonly columns = computed(() =>
    this.layout.isPhone() ? ['reference', 'amount', 'status'] : ['reference', 'amount', 'duration', 'status', 'updated'],
  );

  protected back(): void {
    this.location.back();
  }

  protected toList(): void {
    this.router.navigate([`/${this.view}/clients`]);
  }

  protected openRequest(row: RequestSummaryResponseDto): void {
    this.router.navigate(['/requests', row.id]);
  }
}
