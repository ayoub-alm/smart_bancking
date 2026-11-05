import { DecimalPipe } from '@angular/common';
import { Injectable, inject } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { RequestDetailResponseDto } from '../dtos/response/request.response.dto';
import { ConfirmationDialog, ConfirmationDialogData, ConfirmationResult } from '../app/utils/confirmation-dialog/confirmation-dialog';
import { NotifyService } from './notify.service';
import { RequestsService } from './requests.service';

/**
 * Two-step submission used by the form flow:
 *  1. the server validates and returns the exact parameters + a confirmation id,
 *  2. the client reads them and explicitly confirms -> submit (If-Match + Idempotency-Key).
 */
@Injectable({ providedIn: 'root' })
export class SubmitFlowService {
  private readonly api = inject(RequestsService);
  private readonly dialog = inject(MatDialog);
  private readonly notify = inject(NotifyService);
  private readonly number = new DecimalPipe('fr-FR');

  async submit(req: RequestDetailResponseDto): Promise<boolean> {
    let confirmation;
    try {
      confirmation = await firstValueFrom(this.api.prepareConfirmation(req.id));
    } catch (err) {
      this.notify.error(err);
      return false;
    }
    const p = confirmation.params;
    const resubmission = req.status === 'INFO_REQUESTED';
    const data: ConfirmationDialogData = {
      title: resubmission ? 'Confirmer la nouvelle soumission' : 'Confirmer la soumission',
      icon: 'fact_check',
      message: 'Vérifiez les informations exactes qui seront transmises. Elles ne pourront plus être modifiées sans nouveau cycle.',
      details: [
        { label: 'Compte', value: p.account_number },
        { label: 'Plafond temporaire demandé', value: `${this.number.transform(p.amount)} DH` },
        { label: 'Durée', value: `${p.duration_days} jour(s) à compter de l'activation` },
        { label: 'Motif', value: p.reason },
        { label: 'Justificatifs', value: p.document_ids.length },
        { label: 'Version', value: p.next_revision },
      ],
      confirmText: 'Je confirme et je soumets',
      inputLabel: resubmission ? 'Votre réponse au conseiller' : undefined,
      inputRequired: resubmission,
    };
    const ref = this.dialog.open<ConfirmationDialog, ConfirmationDialogData, ConfirmationResult>(ConfirmationDialog, { width: '520px', data });
    const result = await firstValueFrom(ref.afterClosed());
    if (!result?.confirmed) return false;
    try {
      const out = await firstValueFrom(
        this.api.submit(
          req.id,
          p.lock_version,
          { confirmation_id: confirmation.confirmation_id, client_note: result.text || null },
          RequestsService.newIdempotencyKey(),
        ),
      );
      this.notify.success(`Demande ${out.reference} soumise (version ${out.revision}).`);
      return true;
    } catch (err) {
      this.notify.error(err);
      return false;
    }
  }
}
