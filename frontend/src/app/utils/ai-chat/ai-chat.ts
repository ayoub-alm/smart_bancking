import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, computed, inject, signal, viewChild } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';
import { AgentBlockDto, ConfirmationCardDto } from '../../../dtos/response/agent.response.dto';
import { ChatHistoryItemDto } from '../../../dtos/request/request.request.dto';
import { AgentService } from '../../../services/agent.service';
import { NotifyService } from '../../../services/notify.service';
import { RequestEventsService } from '../../../services/request-events.service';
import { RequestsService } from '../../../services/requests.service';
import { ChatEntry, ChatHistoryService } from '../../../services/chat-history.service';
import { Typewriter } from '../typewriter/typewriter';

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
  imports: [MatButtonModule, MatIconModule, MatTooltipModule, DecimalPipe, DatePipe, Typewriter],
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

  protected readonly store = inject(ChatHistoryService);
  protected readonly entries = computed<ChatEntry[]>(() => this.store.active()?.entries ?? []);
  protected readonly view = signal<'chat' | 'history'>('chat');
  /** Confirmation cards received in this page session; restored ones are shown as expired. */
  private readonly sessionCards = signal<ReadonlySet<string>>(new Set());
  protected readonly input = signal('');
  protected readonly sending = signal(false);
  protected readonly available = signal(true);
  protected readonly provider = signal('');
  protected readonly usedCards = signal<ReadonlySet<string>>(new Set());

  /** Messages received after this moment are typed out; older ones (history) appear instantly. */
  private readonly sessionStart = new Date().toISOString();
  private readonly typed = signal<ReadonlySet<string>>(new Set());
  /** Waiting indicator: elapsed seconds drive a short status line. */
  private readonly waitingSeconds = signal(0);
  private ticker: ReturnType<typeof setInterval> | null = null;
  protected readonly waitingLabel = computed(() => {
    const s = this.waitingSeconds();
    if (s < 1) return '';
    if (s < 3) return 'Analyse de votre demande…';
    if (s < 7) return 'Consultation de vos informations…';
    return 'Rédaction de la réponse…';
  });
  protected readonly suggestions = [
    'Quel est mon plafond actuel ?',
    'Quelles sont les règles ?',
    'Je veux 25 000 DH pour 3 jours, motif : achat d’un véhicule',
    'Où en est ma demande ?',
  ];

  constructor() {
    inject(DestroyRef).onDestroy(() => this.stopTicker());
    this.agent.health().subscribe({
      next: (h) => {
        this.available.set(h.available);
        this.provider.set(h.model ?? h.provider);
      },
      error: () => this.available.set(false),
    });
  }

  private startTicker(): void {
    this.stopTicker();
    this.waitingSeconds.set(0);
    this.ticker = setInterval(() => this.waitingSeconds.update((n) => n + 1), 1000);
  }

  private stopTicker(): void {
    if (this.ticker) clearInterval(this.ticker);
    this.ticker = null;
  }

  /** Type out only fresh answers, once (re-opening a conversation shows them instantly). */
  protected shouldType(entry: ChatEntry, index: number): boolean {
    return entry.at > this.sessionStart && !this.typed().has(`${entry.at}#${index}`);
  }

  protected markTyped(entry: ChatEntry, index: number): void {
    this.typed.update((s) => new Set([...s, `${entry.at}#${index}`]));
  }

  /** Follow the text while it is typed, unless the user scrolled up to read something. */
  protected follow(): void {
    const el = this.scroller()?.nativeElement;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 120) el.scrollTop = el.scrollHeight;
  }

  private push(entry: Omit<ChatEntry, 'at'>): void {
    for (const b of entry.blocks ?? []) {
      if (b.type === 'confirmation_required') this.sessionCards.update((s) => new Set([...s, b.data.confirmation_id]));
    }
    this.store.append(entry);
    this.scroll();
  }

  protected cardState(id: string): 'live' | 'used' | 'expired' {
    if (this.usedCards().has(id)) return 'used';
    return this.sessionCards().has(id) ? 'live' : 'expired';
  }

  protected newConversation(): void {
    this.store.startNew();
    this.view.set('chat');
  }

  protected openConversation(id: string): void {
    this.store.select(id);
    this.view.set('chat');
    this.scroll();
  }

  protected deleteConversation(id: string, event: Event): void {
    event.stopPropagation();
    this.store.remove(id);
  }

  protected clearHistory(): void {
    if (confirm('Effacer tout l’historique des conversations sur ce navigateur ?')) {
      this.store.clearAll();
      this.view.set('chat');
    }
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
    this.startTicker();
    this.scroll();
    try {
      // a short minimum keeps the typing indicator from flashing on very fast answers
      const [res] = await Promise.all([firstValueFrom(this.agent.chat(message, history)), new Promise((r) => setTimeout(r, 650))]);
      this.push({ from: 'assistant', blocks: res.blocks });
      if (res.blocks.some((b) => b.type === 'action_done')) this.events.notify();
    } catch (err) {
      const problem = NotifyService.problem(err);
      if (problem?.code === 'AI_UNAVAILABLE') this.available.set(false);
      this.push({ from: 'assistant', blocks: [{ type: 'error', title: 'Assistant indisponible', text: problem?.detail ?? 'Erreur réseau.' }] });
    } finally {
      this.stopTicker();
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
