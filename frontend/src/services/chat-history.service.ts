import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { AgentBlockDto } from '../dtos/response/agent.response.dto';
import { AuthService } from './auth.service';

export interface ChatEntry {
  from: 'user' | 'assistant';
  text?: string;
  blocks?: AgentBlockDto[];
  at: string;
}

export interface Conversation {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  entries: ChatEntry[];
}

interface StoredState {
  version: 1;
  activeId: string | null;
  conversations: Conversation[];
}

const MAX_CONVERSATIONS = 20;
const MAX_ENTRIES = 100;

/**
 * Assistant conversations, kept in this browser only (localStorage, one key per Keycloak user).
 * The server keeps no conversation (spec: no full conversations in the logs by default); the API
 * only receives the last exchanges as context with each message.
 */
@Injectable({ providedIn: 'root' })
export class ChatHistoryService {
  private readonly auth = inject(AuthService);
  private readonly storageKey = computed(() => `bank.chat.v1.${this.auth.username() || 'anonymous'}`);

  readonly conversations = signal<Conversation[]>([]);
  readonly activeId = signal<string | null>(null);
  readonly active = computed(() => this.conversations().find((c) => c.id === this.activeId()) ?? null);
  /** Newest first, for the history list. */
  readonly sorted = computed(() => [...this.conversations()].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)));

  constructor() {
    // (re)load when the logged-in user is known / changes
    effect(() => this.load(this.storageKey()));
    // persist every change
    effect(() => this.save(this.storageKey(), { version: 1, activeId: this.activeId(), conversations: this.conversations() }));
  }

  /** Starts a new (empty) conversation; an empty active one is simply reused. */
  startNew(): void {
    const current = this.active();
    if (current && current.entries.length === 0) return;
    const now = new Date().toISOString();
    const conv: Conversation = { id: crypto.randomUUID(), title: 'Nouvelle conversation', createdAt: now, updatedAt: now, entries: [] };
    this.conversations.update((list) => [conv, ...list].slice(0, MAX_CONVERSATIONS));
    this.activeId.set(conv.id);
  }

  select(id: string): void {
    this.activeId.set(id);
  }

  append(entry: Omit<ChatEntry, 'at'>): void {
    if (!this.active()) this.startNew();
    const id = this.activeId();
    const at = new Date().toISOString();
    this.conversations.update((list) =>
      list.map((c) => {
        if (c.id !== id) return c;
        const title = c.entries.length === 0 && entry.from === 'user' && entry.text ? entry.text.slice(0, 60) : c.title;
        return { ...c, title, updatedAt: at, entries: [...c.entries, { ...entry, at }].slice(-MAX_ENTRIES) };
      }),
    );
  }

  remove(id: string): void {
    this.conversations.update((list) => list.filter((c) => c.id !== id));
    if (this.activeId() === id) this.activeId.set(this.sorted()[0]?.id ?? null);
  }

  clearAll(): void {
    this.conversations.set([]);
    this.activeId.set(null);
  }

  private load(key: string): void {
    try {
      const raw = localStorage.getItem(key);
      const state = raw ? (JSON.parse(raw) as StoredState) : null;
      if (state?.version === 1 && Array.isArray(state.conversations)) {
        this.conversations.set(state.conversations);
        this.activeId.set(state.activeId);
        return;
      }
    } catch {
      /* corrupted or unavailable storage: start fresh */
    }
    this.conversations.set([]);
    this.activeId.set(null);
  }

  private save(key: string, state: StoredState): void {
    try {
      localStorage.setItem(key, JSON.stringify(state));
    } catch {
      /* storage full / disabled (private mode): history simply isn't kept */
    }
  }
}
