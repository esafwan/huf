import { describe, expect, it } from 'vitest';
import { citedSet, hasSourcesTail, linkFilenameCitations, splitCited, stripSourcesTail } from './citedState';
import { parseCitations } from './citations';

const c = (n: number, extra = {}) => ({ n, source: 'S', title: `doc-${n}.pdf`, ref: null, score: 0.5, snippet: '', ...extra });

describe('citedState', () => {
  it('uses the server cited flag when present', () => {
    expect([...citedSet([c(1, { cited: true }), c(2, { cited: false })], 'see [2]')]).toEqual([1]);
  });
  it('falls back to markers when cited is absent', () => {
    expect([...citedSet([c(1), c(2)], 'see [2]')]).toEqual([2]);
  });
  it('orders cited first', () => {
    const r = splitCited([c(1), c(2), c(3)], 'x [3]');
    expect(r.cited.map((x) => x.n)).toEqual([3]);
    expect(r.rest.map((x) => x.n)).toEqual([1, 2]);
  });
  it('parses cited and cited_via from the stored JSON (reload parity)', () => {
    const [a] = parseCitations(JSON.stringify([{ n: 1, cited: true, cited_via: 'filename' }]));
    expect(a.cited).toBe(true);
    expect(a.cited_via).toBe('filename');
    expect(parseCitations([{ n: 1 }])[0].cited).toBeUndefined();
  });
  it('strips a trailing Sources list only', () => {
    expect(stripSourcesTail('Answer [1].\n\nSources:\n1. a.pdf\n2. b.pdf\n')).toBe('Answer [1].');
    expect(stripSourcesTail('Sources: are great.\nMore text')).toBe('Sources: are great.\nMore text');
  });
  it('reads the metadata flag', () => {
    expect(hasSourcesTail({ answer_sources_tail: true })).toBe(true);
    expect(hasSourcesTail('{"answer_sources_tail":true}')).toBe(true);
    expect(hasSourcesTail(undefined)).toBe(false);
    expect(hasSourcesTail('bad')).toBe(false);
  });
  it('links filename mentions to pills', () => {
    const cs = [c(1, { cited: true, cited_via: 'filename' }), c(2, { cited: true, cited_via: 'marker' })];
    expect(linkFilenameCitations('See doc-1.pdf and doc-2.pdf.', cs)).toBe('See doc-1.pdf [1](#huf-cite-1) and doc-2.pdf.');
  });
});

describe('citedState mutation gaps', () => {
  it('filename citation needs the cited flag and the filename route', async () => {
    const { isCitedByFilename } = await import('./citedState');
    expect(isCitedByFilename(c(1, { cited: true, cited_via: 'filename' }))).toBe(true);
    expect(isCitedByFilename(c(1, { cited: false, cited_via: 'filename' }))).toBe(false);
    expect(isCitedByFilename(c(1, { cited: true, cited_via: 'marker' }))).toBe(false);
  });
  it('parseCitations drops an unknown cited_via', () => {
    expect(parseCitations([{ n: 1, cited_via: 'weird' }])[0].cited_via).toBeUndefined();
    expect(parseCitations([{ n: 1, cited: 'yes' }])[0].cited).toBeUndefined();
  });
  it('only the literal true flag hides the tail', () => {
    expect(hasSourcesTail({ answer_sources_tail: 'yes' })).toBe(false);
    expect(hasSourcesTail({ answer_sources_tail: false })).toBe(false);
    expect(hasSourcesTail({})).toBe(false);
    expect(hasSourcesTail(null)).toBe(false);
  });
  it('stripSourcesTail needs a line break before, list items after, and the end of the text', () => {
    expect(stripSourcesTail('Primary Sources:\n- a')).toBe('Primary Sources:\n- a');
    expect(stripSourcesTail('Answer.\n\nSources:')).toBe('Answer.\n\nSources:');
    expect(stripSourcesTail('A.\n\nSources:\n1. a\n\nMore text.')).toBe('A.\n\nSources:\n1. a\n\nMore text.');
    expect(stripSourcesTail('Answer.  \n\nSources:\n1. a')).toBe('Answer.');
  });
  it('stripSourcesTail accepts heading, bold and bullet variants', () => {
    expect(stripSourcesTail('A.\n\n## Sources\n- a\n- b')).toBe('A.');
    expect(stripSourcesTail('A.\n\n**Sources:**\n* a')).toBe('A.');
    expect(stripSourcesTail('A.\n\nSources\n[1] a.pdf')).toBe('A.');
    expect(stripSourcesTail('A.\n\nSOURCES:\n2) a')).toBe('A.');
  });
  it('linkFilenameCitations links the first prose mention only, across code spans', () => {
    const cs = [c(1, { cited: true, cited_via: 'filename' })];
    expect(linkFilenameCitations('doc-1.pdf and `doc-1.pdf` and doc-1.pdf', cs)).toBe('doc-1.pdf [1](#huf-cite-1) and `doc-1.pdf` and doc-1.pdf');
  });
  it('linkFilenameCitations leaves code, links and existing markers alone', () => {
    const cs = [c(1, { cited: true, cited_via: 'filename' })];
    expect(linkFilenameCitations('run `doc-1.pdf` now', cs)).toBe('run `doc-1.pdf` now');
    expect(linkFilenameCitations('[doc-1.pdf](http://x)', cs)).toBe('[doc-1.pdf](http://x)');
    expect(linkFilenameCitations('see doc-1.pdf [1] here', cs)).toBe('see doc-1.pdf [1] here');
  });
  it('linkFilenameCitations matches whole titles only', () => {
    const cs = [c(1, { cited: true, cited_via: 'filename' })];
    expect(linkFilenameCitations('xdoc-1.pdf', cs)).toBe('xdoc-1.pdf');
    expect(linkFilenameCitations('doc-1.pdfx', cs)).toBe('doc-1.pdfx');
    expect(linkFilenameCitations('[doc-1.pdf', cs)).toBe('[doc-1.pdf');
    expect(linkFilenameCitations('doc-1.pdf]', cs)).toBe('doc-1.pdf]');
  });
  it('linkFilenameCitations treats the title literally', () => {
    const cs = [c(1, { title: 'notes (v2).pdf', cited: true, cited_via: 'filename' }), c(2, { title: 'a.b', cited: true, cited_via: 'filename' })];
    expect(linkFilenameCitations('See notes (v2).pdf', cs)).toBe('See notes (v2).pdf [1](#huf-cite-1)');
    expect(linkFilenameCitations('axb', cs)).toBe('axb');
  });
  it('linkFilenameCitations returns the text untouched with no filename citations', () => {
    expect(linkFilenameCitations('doc-1.pdf', [c(1, { cited: true, cited_via: 'marker' })])).toBe('doc-1.pdf');
  });
});
