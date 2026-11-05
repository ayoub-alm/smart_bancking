import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { RequestDetailResponseDto, RulesResponseDto } from '../../../dtos/response/request.response.dto';
import { NotifyService } from '../../../services/notify.service';
import { RequestsService } from '../../../services/requests.service';

export interface RequestFormData {
  rules: RulesResponseDto;
  accountId?: string;
  request?: RequestDetailResponseDto; // edit mode (DRAFT or INFO_REQUESTED)
}

/** Create / edit a draft (MA_CRM dialog form pattern). Nothing is submitted here. */
@Component({
  selector: 'app-request-form-dialog',
  imports: [
    ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatInputModule,
    MatProgressBarModule, DecimalPipe,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './request-form-dialog.html',
})
export class RequestFormDialog {
  private readonly ref = inject<MatDialogRef<RequestFormDialog, string | null>>(MatDialogRef);
  private readonly api = inject(RequestsService);
  private readonly notify = inject(NotifyService);
  protected readonly data = inject<RequestFormData>(MAT_DIALOG_DATA);
  protected readonly r = this.data.rules;

  protected readonly form = inject(FormBuilder).group({
    amount: [this.data.request?.amount ?? null, [Validators.required, Validators.min(this.r.initial_limit + 1), Validators.max(this.r.max_limit)]],
    duration_days: [this.data.request?.duration_days ?? null, [Validators.required, Validators.min(this.r.min_days), Validators.max(this.r.max_days)]],
    reason: [this.data.request?.reason ?? '', [Validators.required, Validators.minLength(5), Validators.maxLength(500)]],
  });

  private readonly value = toSignal(this.form.valueChanges, { initialValue: this.form.value });
  private readonly status = toSignal(this.form.statusChanges, { initialValue: this.form.status });
  protected readonly file = signal<File | null>(null);
  protected readonly saving = signal(false);

  // Live rule hints (the server re-checks everything at submission).
  protected readonly amount = computed(() => Number(this.value().amount) || 0);
  protected readonly needsSupervisor = computed(() => this.amount() > this.r.advisor_decision_max);
  protected readonly needsDocument = computed(() => this.amount() > this.r.document_required_above);
  protected readonly hasDocument = computed(() => !!this.file() || (this.data.request?.documents.length ?? 0) > 0);
  protected readonly invalid = computed(() => this.status() !== 'VALID');

  // One key per dialog: a double click or a retry of "Enregistrer" never creates two drafts.
  private readonly idempotencyKey = RequestsService.newIdempotencyKey();

  protected onFile(event: Event): void {
    this.file.set((event.target as HTMLInputElement).files?.[0] ?? null);
  }

  protected async save(): Promise<void> {
    if (this.saving()) return;
    this.saving.set(true);
    const v = this.form.getRawValue();
    const body = { amount: v.amount, duration_days: v.duration_days, reason: (v.reason ?? '').trim() };
    try {
      const saved = this.data.request
        ? await firstValueFrom(this.api.update(this.data.request.id, this.data.request.lock_version, body))
        : await firstValueFrom(this.api.createDraft({ ...body, account_id: this.data.accountId }, this.idempotencyKey));
      const file = this.file();
      if (file) {
        await firstValueFrom(this.api.uploadDocument(saved.id, saved.lock_version, file));
      }
      this.notify.success('Brouillon enregistré. Vérifiez puis soumettez-le.');
      this.ref.close(saved.id);
    } catch (err) {
      const problem = this.notify.error(err);
      if (problem?.code === 'DRAFT_EXISTS' && problem.request_id) {
        this.ref.close(problem.request_id);
      }
    } finally {
      this.saving.set(false);
    }
  }

  protected close(): void {
    this.ref.close(null);
  }
}
