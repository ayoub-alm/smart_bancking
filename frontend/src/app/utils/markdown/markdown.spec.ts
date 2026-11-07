import { closeOpenMarkers, renderMarkdown } from './markdown';

describe('renderMarkdown', () => {
  it('formats bold, italic and inline code', () => {
    expect(renderMarkdown('Plafond **25 000 DH** pour *3 jours*, ref `PLF-1`')).toBe(
      '<p>Plafond <strong>25 000 DH</strong> pour <em>3 jours</em>, ref <code>PLF-1</code></p>',
    );
  });

  it('builds bullet and numbered lists and paragraphs', () => {
    const html = renderMarkdown('Voici :\n- **Montant** : 25 000 DH\n- Durée : 3 jours\n\n1. Vérifiez\n2. Confirmez');
    expect(html).toBe(
      '<p>Voici :</p><ul><li><strong>Montant</strong> : 25 000 DH</li><li>Durée : 3 jours</li></ul>' +
        '<ol><li>Vérifiez</li><li>Confirmez</li></ol>',
    );
  });

  it('keeps line breaks inside a paragraph', () => {
    expect(renderMarkdown('Ligne 1\nLigne 2')).toBe('<p>Ligne 1<br>Ligne 2</p>');
  });

  it('escapes any HTML coming from the model', () => {
    const html = renderMarkdown('<img src=x onerror="alert(1)"> **ok**');
    expect(html).not.toContain('<img');
    expect(html).toContain('&lt;img');
    expect(html).toContain('<strong>ok</strong>');
  });

  it('does not render links', () => {
    expect(renderMarkdown('[clic](https://evil.example)')).not.toContain('<a');
  });

  it('does not turn multiplication or snake_case into emphasis', () => {
    expect(renderMarkdown('2 * 3 * 4 et mon_compte_courant')).toBe('<p>2 * 3 * 4 et mon_compte_courant</p>');
  });
});

describe('closeOpenMarkers', () => {
  it('closes a half-typed bold marker', () => {
    expect(closeOpenMarkers('Montant **25 0')).toBe('Montant **25 0**');
    expect(closeOpenMarkers('**ok** fini')).toBe('**ok** fini');
  });
});
