import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslatePipe } from '@ngx-translate/core';
import { STATUS_CHIP_CLASS, STATUS_ICON } from '../../../enums/request-status.enum';

/** Business status chip + (separately) the execution state of the activation. */
@Component({
  selector: 'app-status-chip',
  imports: [MatIconModule, MatTooltipModule, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <span class="status-chip {{ chipClass() }}">
      <mat-icon class="chip-icon">{{ icon() }}</mat-icon>
      {{ 'STATUS.' + status() | translate }}
    </span>
    @if (activationState(); as state) {
      <span class="status-chip status-interested ms-1" matTooltip="Exécution côté banque (distincte de la décision)">
        <mat-icon class="chip-icon">sync</mat-icon>
        {{ 'ACTIVATION.' + state | translate }}
      </span>
    }
  `,
  styles: `.chip-icon { font-size: 14px; width: 14px; height: 14px; }`,
})
export class StatusChip {
  readonly status = input.required<string>();
  readonly activationState = input<string | null>(null);

  protected readonly chipClass = computed(() => STATUS_CHIP_CLASS[this.status()] ?? 'status-lost');
  protected readonly icon = computed(() => STATUS_ICON[this.status()] ?? 'info');
}
