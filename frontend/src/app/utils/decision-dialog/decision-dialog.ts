import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { TranslatePipe } from '@ngx-translate/core';
import { RequestDetailResponseDto } from '../../../dtos/response/request.response.dto';

export interface DecisionDialogData {
  kind: string;
  request: RequestDetailResponseDto;
}

/** Every human decision carries a reason (mandatory, server-checked). */
@Component({
  selector: 'app-decision-dialog',
  imports: [MatDialogModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatInputModule, TranslatePipe, DecimalPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="dialog-title-bar shadow-sm bg-light">
      <mat-icon [class]="danger ? 'text-danger' : 'primary-blue-color'">{{ danger ? 'gpp_bad' : 'gavel' }}</mat-icon>
      <span class="fw-medium">{{ 'ACTION.' + data.kind | translate }} — {{ data.request.reference }}</span>
    </div>
    <mat-dialog-content class="pt-3">
      <p class="small text-secondary mb-2">
        Décision prise sur la version {{ data.request.revision }} :
        <b>{{ data.request.amount | number }} DH</b> pendant <b>{{ data.request.duration_days }} jour(s)</b>.
        Si le dossier a changé entre-temps, la décision sera refusée et la page rechargée.
      </p>
      <mat-form-field class="w-100">
        <mat-label>Motif de la décision</mat-label>
        <textarea matInput rows="4" maxlength="2000" required [value]="reason()" (input)="reason.set($any($event.target).value)"></textarea>
        <mat-hint>Obligatoire : il sera visible dans l'historique du dossier.</mat-hint>
      </mat-form-field>
    </mat-dialog-content>
    <mat-dialog-actions align="end" class="dialog-actions">
      <button mat-button (click)="ref.close(null)">Annuler</button>
      <button mat-flat-button [class.mat-warn-btn]="danger" [disabled]="!valid()" (click)="ref.close(reason().trim())">Confirmer</button>
    </mat-dialog-actions>
  `,
})
export class DecisionDialog {
  protected readonly ref = inject<MatDialogRef<DecisionDialog, string | null>>(MatDialogRef);
  protected readonly data = inject<DecisionDialogData>(MAT_DIALOG_DATA);
  protected readonly reason = signal('');
  protected readonly valid = computed(() => this.reason().trim().length >= 3);
  protected readonly danger = this.data.kind.includes('REJECT');
}
