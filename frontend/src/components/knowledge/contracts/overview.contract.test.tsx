// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { OverviewData } from '@/services/knowledge/insightsApi';
import { HealthPanel, IngestionPanel } from '../overview/HealthIngestion';
import { CitationsPanel, MissedPanel, RetrievalPanel, UsagePanel } from '../overview/RetrievalUsage';
import { conforms, undeclaredKeys } from './shape';
import { fixture } from './fixtures';

const data = fixture<OverviewData>('overview');
const summary = { searches: 'number', avg_top_score: 'number?', zero_result_rate: 'number?', low_score_rate: 'number?', p95_latency_ms: 'number?' } as const;

describe('overview payload (get_overview -> OverviewData)', () => {
  it('satisfies the TS type', () => {
    expect(conforms(data, {
      days: 'number',
      health: { sources: 'number', working: 'number', not_working: 'number', indexing: 'number', paused: 'number', problems: [{ source: 'string', label: 'string', pill: 'string', reason: 'string' }] },
      ingestion: { counts: { running: 'number', failed: 'number' }, rows: [{ name: 'string', document: 'string', source: 'string', status: 'string', error: 'string?' }] },
      retrieval: { available: 'boolean', current: summary, prior: summary, series: [{ day: 'string', searches: 'number', avg_top_score: 'number?', zero_result_rate: 'number?' }], low_score_threshold: 'number' },
      usage: { available: 'boolean', agents: [{ agent: 'string', searches: 'number', cost: 'number' }], total_searches: 'number', total_cost: 'number', cost_note: 'string' },
      missed: { available: 'boolean', rows: [{ query: 'string', source: 'string', count: 'number', top_score: 'number?' }] },
      citations: { available: 'boolean', runs: 'number', retrieved: 'number', cited: 'number', hit_rate: 'number?', by_source: [{ source: 'string', retrieved: 'number', cited: 'number', hit_rate: 'number' }], never_cited: [{ source: 'string', title: 'string', retrieved: 'number' }] },
    })).toEqual([]);
  });

  it('top_missed rows: the TS type declares sources and kind (DEFECT if not)', () => {
    const row = (data.missed as { rows: Array<Record<string, unknown>> }).rows[0];
    expect(undeclaredKeys(row, ['query', 'source', 'count', 'top_score', 'sources', 'kind'])).toEqual([]);
    expect(row.kind).toMatch(/^(no_results|low_score)$/);
    expect(Array.isArray(row.sources)).toBe(true);
  });

  it('renders every panel from the backend payload', () => {
    render(
      <MemoryRouter>
        <HealthPanel health={data.health} />
        <IngestionPanel ingestion={data.ingestion} onRetry={() => {}} retrying={false} />
        <RetrievalPanel retrieval={data.retrieval} />
        <UsagePanel usage={data.usage} />
        <CitationsPanel citations={data.citations} />
        <MissedPanel missed={data.missed} />
      </MemoryRouter>,
    );
    expect(screen.getByText('Top missed queries')).toBeInTheDocument();
    expect(screen.getByText(/refund timing/)).toBeInTheDocument();
  });
});
