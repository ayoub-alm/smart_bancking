import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, ViewEncapsulation, computed, inject, input, output, signal } from '@angular/core';
import { closeOpenMarkers, renderMarkdown } from '../markdown/markdown';

const TICK_MS = 28;
const MAX_DURATION_MS = 2600; // long answers type faster so they never take more than ~2.6 s

/**
 * Renders an assistant message with Markdown formatting and, for new messages, a typing effect
 * (word by word, blinking caret). Click to reveal everything at once. Respects reduced motion.
 */
@Component({
  selector: 'app-typewriter',
  changeDetection: ChangeDetectionStrategy.OnPush,
  encapsulation: ViewEncapsulation.None, // styles must reach the generated [innerHTML] markup
  host: {
    class: 'md',
    '[class.typing]': 'typing()',
    '(click)': 'skip()',
    '[attr.aria-busy]': 'typing()',
  },
  template: `<div [innerHTML]="html()"></div>`,
  styles: `
    .md p { margin: 0 0 0.45em; }
    .md p:last-child { margin-bottom: 0; }
    .md ul, .md ol { margin: 0.2em 0 0.45em; padding-left: 1.25em; }
    .md li { margin: 0.1em 0; }
    .md li::marker { color: #005cbb; }
    .md strong { font-weight: 600; color: #0b2a4a; }
    .md code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 0.85em;
      background: rgba(0, 92, 187, 0.08); color: #00408a; padding: 0.05em 0.35em; border-radius: 4px; }
    .md .md-heading { font-weight: 600; color: #005cbb; margin-top: 0.2em; }
    .md.typing { cursor: pointer; }
    .md .tw-caret { display: inline-block; width: 2px; height: 1em; margin-left: 2px; vertical-align: -0.12em;
      background: #005cbb; animation: tw-blink 0.9s steps(1) infinite; }
    @keyframes tw-blink { 50% { opacity: 0; } }
  `,
})
export class Typewriter implements OnInit {
  readonly text = input.required<string>();
  /** false for messages restored from history: shown immediately. */
  readonly animate = input(true);
  /** Emitted at each step so the conversation can follow the text. */
  readonly progress = output<void>();
  readonly done = output<void>();

  private readonly destroyRef = inject(DestroyRef);
  private readonly shown = signal(0);
  private timer: ReturnType<typeof setInterval> | null = null;

  protected readonly typing = computed(() => this.shown() < this.text().length);
  protected readonly html = computed(() => {
    const full = this.text();
    if (!this.typing()) return renderMarkdown(full);
    const partial = closeOpenMarkers(full.slice(0, this.shown()));
    // the caret is our own markup, appended after the escaped/rendered text
    return renderMarkdown(partial).replace(/<\/(?:p|li)>(?:<\/(?:ul|ol)>)?$/, (end) => `<span class="tw-caret"></span>${end}`);
  });

  ngOnInit(): void {
    const reduceMotion = typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!this.animate() || reduceMotion) {
      this.shown.set(this.text().length);
      return;
    }
    const words = this.text().split(/(\s+)/); // keep whitespace tokens
    const steps = Math.max(1, Math.ceil(MAX_DURATION_MS / TICK_MS));
    const perTick = Math.max(1, Math.ceil(words.length / steps));
    let index = 0;
    this.timer = setInterval(() => {
      index = Math.min(words.length, index + perTick);
      this.shown.set(words.slice(0, index).join('').length);
      this.progress.emit();
      if (index >= words.length) this.finish();
    }, TICK_MS);
    this.destroyRef.onDestroy(() => this.stop());
  }

  protected skip(): void {
    if (!this.typing()) return;
    this.shown.set(this.text().length);
    this.finish();
  }

  private finish(): void {
    this.stop();
    this.progress.emit();
    this.done.emit();
  }

  private stop(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }
}
