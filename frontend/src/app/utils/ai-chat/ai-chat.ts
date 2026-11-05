import { ChangeDetectionStrategy, Component, ElementRef, inject, signal, viewChild } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';
import { AgentBlockDto, ConfirmationCardDto } from '../../../dtos/response/agent.response.dto';
import { ChatHistoryItemDto } from '../../../dtos/request/request.request.dto';
import { AgentService } from '../../../services/agent.service';
import { NotifyService } from '../../../services/notify.service';
import { RequestEventsService } from '../../../services/request-events.service';
import { RequestsService } from '../../../services/requests.service';

interface ChatEntry {
  from: 'user' | 'assistant';
  text?: string;
  blocks?: AgentBlockDto[];
}

const LABELS: Record<string, string> = {
  account_number: 'Compte',
  base_limit: 'Plafond initial (DH)',
  current_limit: 'Plafond actuel (DH)',
  dossier_complete: 'Dossier complet',
  reference: 'Référence',
  status_label: 'État',
  amount: 'Plafond demandé (DH)',
  duration_days: 'Durée (jours)',
  reason: 'Motif',
  revision: 'Version',
  expires_at: 'Expire le',
  initial_limit: 'Plafond initial (DH)',
  max_limit: 'Plafond maximum (DH)',
  advisor_decision_max: 'Décision conseiller jusqu’à (DH)',
  document_required_above: 'Justificatif au-delà de (DH)',
  min_days: 'Durée min (jours)',
  max_days: 'Durée max (jours)',
};

/**
 * Assistant drawer. Each answer is rendered by block type so the client can tell apart
 * data read from the system, model explanations, actions actually performed and confirmations.
 */
@Component({
  selector: 'app-ai-chat',
  imports: [MatButtonModule, MatIconModule, MatProgressBarModule, MatTooltipModule, DecimalPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './ai-chat.html',
  styleUrl: './ai-chat.css',
})
export class AiChat {
  private readonly agent = inject(AgentService);
  private readonly api = inject(RequestsService);
  private readonly notify = inject(NotifyService);
  private readonly events = inject(RequestEventsService);
  private readonly router = inject(Router);
  private readonly scroller = viewChild<ElementRef<HTMLDivElement>>('scroller');

  protected readonly entries = signal<ChatEntry[]>([]);
  protected readonly input = signal('');
  protected readonly sending = signal(false);
  protected readonly available = signal(true);
  protected readonly provider = signal('');
  protected readonly usedCards = signal<ReadonlySet<string>>(new Set());
  protected readonly suggestions = [
    'Quel est mon plafond actuel ?',
    'Quelles sont les règles ?',
    'Je veux 25 000 DH pour 3 jours, motif : achat d’un véhicule',
    'Où en est ma demande ?',
  ];

  constructor() {
    this.agent.health().subscribe({
      next: (h) => {
        this.available.set(h.available);
        this.provider.set(h.model ?? h.provider);
      },
      error: () => this.available.set(false),
    });
  }

  private push(entry: ChatEntry): void {
    this.entries.update((list) => [...list, entry]);
    this.scroll();
  }

  private history(): ChatHistoryItemDto[] {
    const items: ChatHistoryItemDto[] = [];
    for (const e of this.entries()) {
      if (e.from === 'user' && e.text) items.push({ role: 'user', text: e.text });
      const explanation = e.blocks?.filter((b) => b.type === 'explanation').map((b) => b.text).join(' ');
      if (e.from === 'assistant' && explanation) items.push({ role: 'assistant', text: explanation.slice(0, 2000) });
    }
    return items.slice(-16);
  }

  protected async send(text?: string): Promise<void> {
    const message = (text ?? this.input()).trim();
    if (!message || this.sending()) return;
    const history = this.history();
    this.push({ from: 'user', text: message });
    this.input.set('');
    this.sending.set(true);
    try {
      const res = await firstValueFrom(this.agent.chat(message, history));
      this.push({ from: 'assistant', blocks: res.blocks });
      if (res.blocks.some((b) => b.type === 'action_done')) this.events.notify();
    } catch (err) {
      const problem = NotifyService.problem(err);
      if (problem?.code === 'AI_UNAVAILABLE') this.available.set(false);
      this.push({ from: 'assistant', blocks: [{ type: 'error', title: 'Assistant indisponible', text: problem?.detail ?? 'Erreur réseau.' }] });
    } finally {
      this.sending.set(false);
    }
  }

  /** The only way a conversation leads to a submission: the client's explicit click on the card. */
  protected async confirm(card: ConfirmationCardDto): Promise<void> {
    this.markUsed(card);
    try {
      const out = await firstValueFrom(
        this.api.submit(card.request_id, card.lock_version, { confirmation_id: card.confirmation_id }, RequestsService.newIdempotencyKey()),
      );
      this.push({
        from: 'assistant',
        blocks: [{ type: 'action_done', title: 'Demande soumise', data: { draft: { reference: out.reference, status_label: 'Soumise', id: out.id } } }],
      });
      this.events.notify(out.id);
    } catch (err) {
      const problem = this.notify.error(err);
      this.push({ from: 'assistant', blocks: [{ type: 'error', title: 'Soumission refusée', text: problem?.detail ?? 'Erreur' }] });
    }
  }

  protected markUsed(card: ConfirmationCardDto): void {
    this.usedCards.update((s) => new Set([...s, card.confirmation_id]));
  }

  protected open(id: string): void {
    this.router.navigate(['/requests', id]);
  }

  protected rows(data: unknown): [string, string][] {
    if (!data || typeof data !== 'object') return [];
    const out: [string, string][] = [];
    const visit = (obj: Record<string, unknown>) => {
      for (const [k, v] of Object.entries(obj)) {
        if (v && typeof v === 'object' && !Array.isArray(v)) visit(v as Record<string, unknown>);
        else if (LABELS[k] && v !== null && v !== undefined) out.push([LABELS[k], typeof v === 'boolean' ? (v ? 'Oui' : 'Non') : String(v)]);
      }
    };
    visit(data as Record<string, unknown>);
    return out;
  }

  private scroll(): void {
    setTimeout(() => this.scroller()?.nativeElement.scrollTo({ top: 1e6, behavior: 'smooth' }), 50);
  }
}
