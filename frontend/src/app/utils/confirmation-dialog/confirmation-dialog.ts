import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';

export interface ConfirmationDialogData {
  title: string;
  message?: string;
  /** Exact values the user is confirming (shown as a recap table). */
  details?: { label: string; value: string | number }[];
  confirmText?: string;
  cancelText?: string;
  confirmButtonColor?: 'primary' | 'warn';
  icon?: string;
  /** Ask for a free text (e.g. answer to a complement request). */
  inputLabel?: string;
  inputRequired?: boolean;
}

export type ConfirmationResult = { confirmed: boolean; text: string } | null;

/** MA_CRM confirmation-dialog, extended with an explicit recap of the data being confirmed. */
@Component({
  selector: 'app-confirmation-dialog',
  imports: [MatDialogModule, MatButtonModule, MatIconModule, MatFormFieldModule, MatInputModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="dialog-title-bar shadow-sm bg-light">
      <mat-icon class="primary-blue-color">{{ data.icon ?? 'help_outline' }}</mat-icon>
      <span class="fw-medium">{{ data.title }}</span>
    </div>
    <mat-dialog-content class="pt-3">
      @if (data.message) {
        <p class="text-secondary">{{ data.message }}</p>
      }
      @if (data.details?.length) {
        <div class="bg-spider-light rounded-3 border p-2 mb-2">
          @for (d of data.details; track d.label) {
            <div class="d-flex justify-content-between py-1 border-bottom">
              <span class="kv-label">{{ d.label }}</span>
              <span class="kv-value text-end ms-3">{{ d.value }}</span>
            </div>
          }
        </div>
      }
      @if (data.inputLabel) {
        <mat-form-field class="w-100 mt-2">
          <mat-label>{{ data.inputLabel }}</mat-label>
          <textarea matInput rows="3" maxlength="2000" [value]="text()" (input)="text.set($any($event.target).value)"></textarea>
        </mat-form-field>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end" class="dialog-actions">
      <button mat-button (click)="ref.close(null)">{{ data.cancelText ?? 'Annuler' }}</button>
      <button
        mat-flat-button
        [class.mat-warn-btn]="data.confirmButtonColor === 'warn'"
        [disabled]="data.inputRequired && !text().trim()"
        (click)="ref.close({ confirmed: true, text: text().trim() })"
      >
        {{ data.confirmText ?? 'Confirmer' }}
      </button>
    </mat-dialog-actions>
  `,
})
export class ConfirmationDialog {
  protected readonly ref = inject<MatDialogRef<ConfirmationDialog, ConfirmationResult>>(MatDialogRef);
  protected readonly data = inject<ConfirmationDialogData>(MAT_DIALOG_DATA);
  protected readonly text = signal('');
}
