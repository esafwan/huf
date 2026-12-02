// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { PlaygroundResponse } from '@/services/knowledge/insightsApi';
import { PlaygroundResults } from '../playground/PlaygroundResults';
import { Diagnostics } from '../playground/PlaygroundRail';
import { sourceMeta } from '../playground/scoreScale';
import { conforms, undeclaredKeys } from './shape';
import { fixture } from './fixtures';

const run = fixture<PlaygroundResponse>('playground');
const chunk = { chunk_id: 'string', score: 'number', text: 'string', source: 'string', title: 'string?', ref: 'string?' } as const;

describe('playground payload (backend playground_search -> PlaygroundResponse)', () => {
  it('satisfies the TS type', () => {
    const problems = conforms(run, {
      results: [chunk],
      excluded: [chunk],
      errors: [{ source: 'string', reason: 'string' }],
      diagnostics: [{ source: 'string', status: 'string?', reason: 'string' }],
      stats: {
        latency_ms: 'number', dropped_by_min_score: 'number', dropped_by_filter: 'number', not_available: 'string', skip_labels: 'any',
        per_source: [{ source: 'string', hits: 'number', skipped: 'string?', latency_ms: 'number', mode_applied: 'string?', mode_note: 'string?' }],
      },
      modes: 'any',
      token_preview: { budget: 'number', used: 'number', estimated: 'boolean', segments: [{ rank: 'number', tokens: 'number', included: 'boolean', text: 'string' }] },
    });
    expect(problems).toEqual([]);
    for (const [src, m] of Object.entries(run.modes)) expect(m.every((x) => ['keyword', 'vector', 'hybrid'].includes(x)), src).toBe(true);
  });

  it('per-source stats carry score_kind, suggested_min_score and supported_modes that the UI reads', () => {
    for (const stat of run.stats.per_source) {
      const meta = sourceMeta(run, stat.source);
      const kind = (stat as unknown as { score_kind: string }).score_kind;
      expect(meta.kind, stat.source).toBe(kind === 'unknown' ? null : kind);
      expect(meta.supportedModes ?? [], stat.source).toEqual(run.modes[stat.source] ?? []);
    }
  });

  it('the TS SourceStat type declares every per-source key the backend sends (DEFECT if not)', () => {
    const declared = ['source', 'hits', 'skipped', 'latency_ms', 'mode_applied', 'mode_note', 'score_kind', 'suggested_min_score', 'supported_modes'];
    // knowledge_type, kept, error and metric (zvec, L16) are backend extras the UI never reads.
    const extra = undeclaredKeys(run.stats.per_source[0] as unknown as Record<string, unknown>, [...declared, 'knowledge_type', 'kept', 'error', 'metric']);
    expect(extra).toEqual([]);
  });

  it('renders results, excluded chunks, errors and diagnostics without throwing', () => {
    render(<PlaygroundResults run={run} running={false} error={null} minScore={0.02} mode="hybrid" marks={{}} onMark={vi.fn()} showSource />);
    expect(screen.getAllByTestId('chunk').length).toBeGreaterThan(0);
    expect(screen.getByText(/could not be searched/)).toBeInTheDocument();
    render(<Diagnostics run={run} />);
    expect(screen.getByTestId('diagnostics')).toBeInTheDocument();
  });

  it('the empty-query detailed payload still has the keys the UI dereferences (stats.per_source)', () => {
    const empty = fixture<PlaygroundResponse>('playground_empty_query');
    expect(Array.isArray(empty.stats?.per_source), 'stats.per_source is missing: Diagnostics/PlaygroundResults would throw').toBe(true);
  });
});
