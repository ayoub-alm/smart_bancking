/**
 * Minimal, safe Markdown -> HTML for assistant messages.
 *
 * Security: the source is HTML-escaped *first*, so the model can never inject markup; only the
 * tags produced here can appear (and Angular's [innerHTML] sanitizer runs on top). Links are
 * intentionally not rendered: model output must not be able to plant a clickable URL.
 *
 * Supported: **bold**, *italic* / _italic_, `code`, # headings, - / * / • bullet lists,
 * 1. numbered lists, paragraphs and line breaks.
 */

const ESCAPES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ESCAPES[c]);
}

function inline(text: string): string {
  return escapeHtml(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*(?=\S)(.+?)(?<=\S)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*(?=\S)([^*]+?)(?<=\S)\*(?!\w)/g, '$1<em>$2</em>')
    .replace(/(^|[^_\w])_(?=\S)([^_]+?)(?<=\S)_(?!\w)/g, '$1<em>$2</em>');
}

export function renderMarkdown(source: string): string {
  const lines = (source ?? '').replace(/\r\n?/g, '\n').split('\n');
  const html: string[] = [];
  let list: 'ul' | 'ol' | null = null;
  let paragraph: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length) html.push(`<p>${paragraph.map(inline).join('<br>')}</p>`);
    paragraph = [];
  };
  const closeList = () => {
    if (list) html.push(`</${list}>`);
    list = null;
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    const bullet = /^\s*(?:[-*•])\s+(.*)$/.exec(line);
    const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    const heading = /^\s*#{1,6}\s+(.*)$/.exec(line);

    if (bullet || numbered) {
      flushParagraph();
      const kind = bullet ? 'ul' : 'ol';
      if (list !== kind) {
        closeList();
        html.push(`<${kind}>`);
        list = kind;
      }
      html.push(`<li>${inline((bullet ?? numbered)![1])}</li>`);
    } else if (heading) {
      flushParagraph();
      closeList();
      html.push(`<p class="md-heading">${inline(heading[1])}</p>`);
    } else if (!line.trim()) {
      flushParagraph();
      closeList();
    } else {
      closeList();
      paragraph.push(line.trim());
    }
  }
  flushParagraph();
  closeList();
  return html.join('');
}

/**
 * While a message is being typed, an emphasis may be cut in half ("**25 0").
 * Close dangling markers so the partial text still renders cleanly.
 */
export function closeOpenMarkers(partial: string): string {
  let out = partial;
  if ((out.match(/\*\*/g)?.length ?? 0) % 2 === 1) out += '**';
  if ((out.match(/`/g)?.length ?? 0) % 2 === 1) out += '`';
  return out;
}
