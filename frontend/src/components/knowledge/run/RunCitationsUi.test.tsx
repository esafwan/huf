// @vitest-environment jsdom
import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { SourcesDrawer } from './SourcesDrawer';
import { RunKnowledgeCard } from './RunKnowledgeCard';
import { CitationPill } from './CitationPill';
import { MessageContentWithArtifacts } from '@/components/chat/MessageContentWithArtifacts';

const c = (n: number, extra = {}) => ({ n, source: 'S', title: `doc-${n}.pdf`, ref: null, score: 0.5, snippet: 's', ...extra });
const many = [c(1, { cited: false }), c(2, { cited: true, cited_via: 'marker' }), c(3, { cited: true, cited_via: 'filename' }), c(4, { cited: false })];

describe('SourcesDrawer cited-first', () => {
  it('counts cited, shows cited first and collapses the rest', () => {
    render(<SourcesDrawer open onOpenChange={() => {}} citations={many} />);
    expect(screen.getByText('Sources (2)')).toBeInTheDocument();
    const group = screen.getByTestId('also-retrieved') as HTMLDetailsElement;
    expect(group.open).toBe(false);
    expect(within(group).getByText('Also retrieved (2)')).toBeInTheDocument();
    expect(screen.getAllByTestId('cited-by-filename')).toHaveLength(1);
  });
  it('falls back to markers when cited is absent', () => {
    render(<SourcesDrawer open onOpenChange={() => {}} citations={[c(1), c(2)]} response="yes [2]" />);
    expect(screen.getByText('Sources (1)')).toBeInTheDocument();
  });
});

describe('RunKnowledgeCard', () => {
  const k = { citations: many, sourcesUsed: ['S'], skipped: [], chunksInjected: 0, response: 'nothing' };
  it('uses cited flags, filename note, and a focusable labelled scroller', () => {
    render(<MemoryRouter><RunKnowledgeCard knowledge={k} /></MemoryRouter>);
    expect(screen.getByText('2 of 4')).toBeInTheDocument();
    expect(screen.getByText('cited by file name')).toBeInTheDocument();
    const region = screen.getByRole('region', { name: 'Retrieved passages table' });
    expect(region).toHaveAttribute('tabindex', '0');
  });
});

describe('CitationPill', () => {
  it('is a button with an accessible name', () => {
    render(<MemoryRouter><CitationPill n={1} citation={c(1) as never} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Citation 1: doc-1.pdf' })).toBeInTheDocument();
  });
});

describe('chat rendering', () => {
  it('hides a flagged Sources tail and pills filename citations', () => {
    const text = 'Per doc-3.pdf the answer is 5.\n\nSources:\n1. doc-3.pdf';
    render(<MemoryRouter><MessageContentWithArtifacts content={text} messageId="m" citations={many as never} metadata={{ answer_sources_tail: true }} /></MemoryRouter>);
    expect(screen.queryByText(/Sources:/)).toBeNull();
    expect(screen.getByRole('button', { name: 'Citation 3: doc-3.pdf' })).toBeInTheDocument();
  });
  it('leaves the tail alone without the flag', () => {
    render(<MemoryRouter><MessageContentWithArtifacts content={'A.\n\nSources:\n1. x'} messageId="m" citations={many as never} /></MemoryRouter>);
    expect(screen.getByText(/Sources:/)).toBeInTheDocument();
  });
});

describe('citations UI mutation gaps', () => {
  it('a pill without its citation is disabled', () => {
    render(<MemoryRouter><CitationPill n={7} /></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Citation 7' })).toBeDisabled();
  });
  it('drawer: cited passages once up top, the rest only inside the collapsed group, with its own count', () => {
    const cs = [c(1, { cited: true }), c(2, { cited: false }), c(3, { cited: false }), c(4, { cited: false })];
    render(<SourcesDrawer open onOpenChange={() => {}} citations={cs} />);
    const group = screen.getByTestId('also-retrieved') as HTMLDetailsElement;
    expect(within(group).getByText('Also retrieved (3)')).toBeInTheDocument();
    expect(screen.getAllByText('doc-1.pdf')).toHaveLength(1);
    expect(within(group).queryByText('doc-1.pdf')).toBeNull();
    expect(screen.getAllByText('doc-2.pdf')).toHaveLength(1);
    expect(within(group).getAllByText(/doc-[234]\.pdf/)).toHaveLength(3);
  });
  it('drawer: opens the group and highlights the active passage; anchors by number', () => {
    const cs = [c(1, { cited: true }), c(2, { cited: false })];
    const { rerender } = render(<SourcesDrawer open onOpenChange={() => {}} citations={cs} activeN={2} />);
    expect((screen.getByTestId('also-retrieved') as HTMLDetailsElement).open).toBe(true);
    expect(document.getElementById('source-2')?.className).toContain('bg-muted');
    expect(document.getElementById('source-1')?.className).not.toContain('bg-muted');
    rerender(<SourcesDrawer open onOpenChange={() => {}} citations={cs} activeN={1} />);
    expect((screen.getByTestId('also-retrieved') as HTMLDetailsElement).open).toBe(false);
  });
  it('drawer: shows the snippet and a percentage or a raw score', () => {
    const cs = [c(1, { cited: true, score: 0.85, snippet: 'the matched words' }), c(2, { cited: true, score: 8.5, snippet: '' })];
    render(<SourcesDrawer open onOpenChange={() => {}} citations={cs} />);
    expect(screen.getByText('the matched words')).toBeInTheDocument();
    expect(screen.getByText('Match 85%')).toBeInTheDocument();
    expect(screen.getByText('Score 8.50')).toBeInTheDocument();
  });
  it('card: the drawer it opens counts markers in the answer when citations carry no flag', () => {
    const k = { citations: [c(1), c(2)], sourcesUsed: ['S'], skipped: [], chunksInjected: 0, response: 'so [2]' };
    render(<MemoryRouter><RunKnowledgeCard knowledge={k} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: /View sources/ }));
    expect(screen.getByText('Sources (1)')).toBeInTheDocument();
  });
});
