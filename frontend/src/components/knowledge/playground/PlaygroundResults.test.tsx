// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PlaygroundResults } from './PlaygroundResults';
import type { PlaygroundChunk, PlaygroundResponse } from '@/services/knowledge/insightsApi';

const chunk = (id: string, score: number, title = id): PlaygroundChunk => ({ chunk_id: id, score, text: `text ${id}`, source: 'KS', title });
const response = (results: PlaygroundChunk[], excluded: PlaygroundChunk[]): PlaygroundResponse => ({
  results,
  excluded,
  diagnostics: [],
  stats: { latency_ms: 10, per_source: [{ source: 'KS', hits: 3, skipped: null, latency_ms: 10, mode_applied: 'hybrid', mode_note: null }], dropped_by_min_score: excluded.length, dropped_by_filter: 0, skip_labels: {}, not_available: 'Not available for this source' },
  modes: { KS: ['hybrid'] },
  token_preview: null,
});
const base = { running: false, error: null, mode: 'hybrid', marks: {}, onMark: vi.fn(), showSource: false };

describe('PlaygroundResults', () => {
  it('draws the min-score line between kept and excluded chunks', () => {
    render(<PlaygroundResults {...base} minScore={0.65} run={response([chunk('a', 0.9), chunk('b', 0.7)], [chunk('c', 0.4)])} />);
    expect(screen.getAllByTestId('chunk')).toHaveLength(2);
    expect(screen.getAllByTestId('chunk-excluded')).toHaveLength(1);
    expect(screen.getByTestId('threshold-line')).toHaveTextContent('Min score 0.65');
    expect(screen.getByText(/1 below threshold/)).toBeInTheDocument();
  });

  it('labels the ordering honestly for one source versus several', () => {
    const { rerender } = render(<PlaygroundResults {...base} minScore={null} run={response([chunk('a', 0.9)], [])} />);
    expect(screen.getByText(/ranked by score/)).toBeInTheDocument();
    rerender(<PlaygroundResults {...base} showSource minScore={null} run={response([chunk('a', 0.9)], [])} />);
    expect(screen.getByText(/ranked across sources/)).toBeInTheDocument();
  });

  it('shows no line without a threshold', () => {
    render(<PlaygroundResults {...base} minScore={null} run={response([chunk('a', 0.9)], [])} />);
    expect(screen.queryByTestId('threshold-line')).toBeNull();
  });

  it('points to diagnostics when nothing came back', () => {
    render(<PlaygroundResults {...base} minScore={null} run={response([], [])} />);
    expect(screen.getByTestId('no-results')).toBeInTheDocument();
  });

  it('shows the error instead of stale results', () => {
    render(<PlaygroundResults {...base} minScore={null} error="boom" run={null} />);
    expect(screen.getByRole('alert')).toHaveTextContent('boom');
  });

  it('mixed sources: per-row source with the score, note and also-in', () => {
    const rows = [{ ...chunk('a', 0.65), source: 'Vec', also_in: ['Kw'] }, { ...chunk('b', 8.28), source: 'Kw' }, { ...chunk('c', 0.03), source: 'Hyb' }];
    render(<PlaygroundResults {...base} showSource minScore={null} run={response(rows, [])} />);
    expect(screen.getByText(/scores differ by source/)).toBeInTheDocument();
    expect(screen.queryByText(/ranked by score/)).toBeNull();
    expect(screen.getAllByTestId('chunk')[1]).toHaveTextContent('Kw8.28');
    expect(screen.getByTestId('also-in')).toHaveTextContent('Also in: Kw');
  });

  it('a 0.5973 score is not displayed as 0.60', () => {
    render(<PlaygroundResults {...base} minScore={null} run={response([chunk('a', 0.5973)], [])} />);
    expect(screen.getByText('0.597')).toBeInTheDocument();
  });

  it('says the source could not be searched instead of showing the empty state', () => {
    const run = { ...response([], []), errors: [{ source: 'KS', reason: 'the search server could not be reached' }] };
    render(<PlaygroundResults {...base} minScore={null} run={run} />);
    expect(screen.getByTestId('search-error')).toHaveTextContent('This source could not be searched (the search server could not be reached). Nothing matched.');
    expect(screen.queryByTestId('no-results')).toBeNull();
  });
});

describe('PlaygroundResults mutation gaps', () => {
  const mixedRows = () => ({
    kept: [{ ...chunk('k', 8.28), source: 'Kw' }, { ...chunk('v', 0.65), source: 'Vec' }],
    out: [{ ...chunk('x', 0.4), source: 'Vec' }],
  });
  const bars = (c: HTMLElement) => [...c.querySelectorAll('li')].map((li) => li.querySelectorAll('rect')[1]?.getAttribute('width'));

  it('shows the heading it is given', () => {
    render(<PlaygroundResults {...base} label="Variant B" minScore={null} run={response([chunk('a', 0.9)], [])} />);
    expect(screen.getByText('Variant B')).toBeInTheDocument();
    expect(screen.queryByText('Results')).toBeNull();
  });
  it('detects several sources from the rows even when showSource is off', () => {
    const { kept, out } = mixedRows();
    render(<PlaygroundResults {...base} minScore={0.5} run={response(kept, out)} />);
    expect(screen.getByText(/scores differ by source/)).toBeInTheDocument();
    expect(screen.queryByText('Hybrid')).toBeNull();
    for (const li of [...screen.getAllByTestId('chunk'), ...screen.getAllByTestId('chunk-excluded')]) {
      expect(li.querySelector('[title^="Raw score"]')?.textContent).toMatch(/^(Kw|Vec)/);
    }
  });
  it('drops the applied-mode prefix when sources are mixed', () => {
    const { kept } = mixedRows();
    render(<PlaygroundResults {...base} showSource minScore={null} run={response(kept, [])} />);
    expect(screen.getByText(/ranked across sources/).textContent).not.toMatch(/Hybrid/);
  });
  it('reads every row against its own source scale, kept and excluded', () => {
    const { kept, out } = mixedRows();
    const { container } = render(<PlaygroundResults {...base} minScore={0.5} run={response(kept, out)} />);
    const widths = bars(container).filter(Boolean);
    expect(widths).toEqual(['100%', '65%', '40%']);
  });
  it('prints the threshold exactly, not rounded to two decimals', () => {
    render(<PlaygroundResults {...base} minScore={0.025} run={response([chunk('a', 0.9)], [chunk('c', 0.01)])} />);
    expect(screen.getByTestId('threshold-line')).toHaveTextContent('MIN SCORE 0.025');
    expect(screen.getByLabelText('Min score 0.025')).toBeInTheDocument();
  });
});
