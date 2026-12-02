// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { parseCitations } from '@/lib/knowledge/citations';
import { SourcesDrawer } from '../run/SourcesDrawer';
import { RunKnowledgeCard } from '../run/RunKnowledgeCard';
import { conforms } from './shape';
import { fixture } from './fixtures';

const raw = fixture<unknown[]>('run_citations');

describe('persisted run citations (reserve_citations + mark_run_citations -> Citation)', () => {
  it('has every contract key with the right type', () => {
    expect(conforms(raw, [{ n: 'number', source: 'string', title: 'string', ref: 'string?', score: 'number', snippet: 'string', cited: 'boolean', cited_via: 'string?' }])).toEqual([]);
  });

  it('parseCitations keeps every field (nothing silently dropped)', () => {
    const parsed = parseCitations(JSON.stringify(raw));
    expect(parsed).toHaveLength(raw.length);
    expect(parsed.map((c) => [c.n, c.cited, c.cited_via ?? null])).toEqual((raw as Array<Record<string, unknown>>).map((c) => [c.n, c.cited, c.cited_via]));
  });

  it('renders the drawer and the run card from the persisted shape', () => {
    const citations = parseCitations(JSON.stringify(raw));
    render(<SourcesDrawer open onOpenChange={() => {}} citations={citations} />);
    expect(screen.getByText('Sources (1)')).toBeInTheDocument();
    render(<MemoryRouter><RunKnowledgeCard knowledge={{ citations, sourcesUsed: ['KS-hybrid'], skipped: [], chunksInjected: 0, response: 'Refunds take 14 days [1].' }} /></MemoryRouter>);
    expect(screen.getByText('1 of 2')).toBeInTheDocument();
  });
});
