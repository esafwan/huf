// @vitest-environment jsdom
import { render, renderHook, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { LibraryPage } from '@/services/knowledge/libraryApi';
import { evaluateHealth } from '@/components/agent/knowledge/sourceHealth';
import { SourceCard } from '../library/SourceCard';
import { LibrarySummaryBar } from '../library/LibrarySummaryBar';
import { useEmbeddingModels } from '../create/useEmbeddingModels';
import { conforms } from './shape';
import { fixture } from './fixtures';

const lib = fixture<{ items: Array<Record<string, any>>; total: number; has_more: boolean; summary: Record<string, number> }>('library');
const embedding = fixture<{ providers: Array<{ name: string; label: string }>; models: Array<{ model_name: string; provider: string; model_id?: string }> }>('embedding_options');
vi.mock('@/services/knowledge/embeddingApi', () => ({ getEmbeddingOptions: () => Promise.resolve(embedding) }));

describe('library payload (get_library -> LibraryPage)', () => {
  it('satisfies the TS type, including the counts the card reads', () => {
    expect(conforms(lib, {
      total: 'number', has_more: 'boolean',
      summary: { total: 'number', ready: 'number', updating: 'number', attention: 'number', empty: 'number', broken: 'number', paused: 'number' },
      items: [{ name: 'string', source_name: 'string', health: 'string', reason: 'string', counts: { total: 'number', indexed: 'number', pending: 'number', failed: 'number', skipped: 'number' } }],
    })).toEqual([]);
  });

  it('health and reason lines come from the shared vocabulary', () => {
    const known = ['ready', 'updating', 'attention', 'empty', 'broken', 'paused'];
    for (const r of lib.items) expect(known).toContain(r.health);
    for (const r of lib.items) expect(r.health).toBe(evaluateHealth({ disabled: !!r.disabled, status: r.status, total: r.counts.total, ready: r.counts.indexed, failed: r.counts.failed, inProgress: r.counts.pending }));
    expect(lib.items.find((r) => r.health === 'broken')?.reason).not.toBe('');
  });

  it('renders cards and the summary bar', () => {
    const page = { items: lib.items, total: lib.total, hasMore: lib.has_more, summary: lib.summary } as unknown as LibraryPage;
    render(
      <MemoryRouter>
        <LibrarySummaryBar summary={page.summary} health="all" sort="attention" onHealth={() => {}} onSort={() => {}} />
        {page.items.map((s) => <SourceCard key={s.name} source={s} agentCount={0} onOpen={() => {}} onTest={() => {}} onRename={() => {}} onToggleDisabled={() => {}} />)}
      </MemoryRouter>,
    );
    expect(document.body.textContent).toMatch(/\d+ documents?/);
    expect(screen.queryByText(/NaN|undefined/)).toBeNull();
  });
});

describe('embedding options (get_embedding_options -> wizard hook)', () => {
  it('every offered model has a model_id and the hook uses it as the option value', async () => {
    expect(conforms(embedding, { providers: [{ name: 'string', label: 'string' }], models: [{ model_name: 'string', provider: 'string', model_id: 'string' }] })).toEqual([]);
    const { result } = renderHook(() => useEmbeddingModels(true));
    await waitFor(() => expect(result.current.ready).toBe(true));
    expect(result.current.options.map((o) => o.value)).toEqual(embedding.models.map((m) => m.model_id));
    expect(result.current.hasProvider).toBe(true);
  });
});
