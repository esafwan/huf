import { describe, expect, it } from 'vitest';
import type { PlaygroundResponse } from '@/services/knowledge/insightsApi';
import { fmtScore, fmtThreshold, sliderScale, sourceMeta } from './scoreScale';

const run = (per: Record<string, unknown>): PlaygroundResponse =>
  ({ results: [], excluded: [], diagnostics: [], stats: { per_source: [{ source: 'KS', ...per }] }, modes: {}, token_preview: null }) as unknown as PlaygroundResponse;

describe('scoreScale', () => {
  it('rank_fusion gets 0.005 steps over a 0.05 range', () => {
    expect(sliderScale('rank_fusion', 0.033)).toEqual({ max: 0.05, step: 0.005, decimals: 3 });
  });
  it('falls back to the old behaviour when the kind is absent', () => {
    expect(sliderScale(null, 1)).toEqual({ max: 1, step: 0.05, decimals: 2 });
    expect(sliderScale(null, 8)).toEqual({ max: 8, step: 0.5, decimals: 1 });
  });
  it('reads meta defensively', () => {
    expect(sourceMeta(null, 'KS')).toEqual({ kind: null, suggestedMin: null, supportedModes: null });
    expect(sourceMeta(run({ score_kind: 'rank_fusion', suggested_min_score: 0.02, supported_modes: ['hybrid'] }), 'KS'))
      .toEqual({ kind: 'rank_fusion', suggestedMin: 0.02, supportedModes: ['hybrid'] });
    expect(sourceMeta(run({ score_kind: 'bogus', suggested_min_score: 'x' }), 'KS').kind).toBeNull();
  });
  it('shows enough decimals that 0.5973 does not read as 0.60', () => {
    expect(fmtScore(0.5973)).toBe('0.597');
    expect(fmtScore(8.281)).toBe('8.28');
    expect(fmtThreshold(0.6)).toBe('0.60');
    expect(fmtThreshold(0.025)).toBe('0.025');
  });
});

describe('scoreScale mutation gaps', () => {
  it('bm25 keeps the observed range, never below 1', () => {
    expect(sliderScale('bm25', 8)).toEqual({ max: 8, step: 0.5, decimals: 1 });
    expect(sliderScale('bm25', 0.3)).toEqual({ max: 1, step: 0.5, decimals: 1 });
  });
  it('cosine and distance_inverse are 0..1 whatever the observed top score', () => {
    expect(sliderScale('cosine', 8)).toEqual({ max: 1, step: 0.05, decimals: 2 });
    expect(sliderScale('distance_inverse', 8)).toEqual({ max: 1, step: 0.05, decimals: 2 });
  });
  it('maps the earlier backend names', () => {
    expect(sourceMeta(run({ score_kind: 'rrf' }), 'KS').kind).toBe('rank_fusion');
    expect(sourceMeta(run({ score_kind: 'inverse_l2' }), 'KS').kind).toBe('distance_inverse');
    expect(sourceMeta(run({ score_kind: 'cosine' }), 'KS').kind).toBe('cosine');
    expect(sourceMeta(run({ score_kind: 'bm25' }), 'KS').kind).toBe('bm25');
  });
  it('ignores non-finite thresholds and empty mode lists', () => {
    expect(sourceMeta(run({ suggested_min_score: Infinity }), 'KS').suggestedMin).toBeNull();
    expect(sourceMeta(run({ suggested_min_score: NaN }), 'KS').suggestedMin).toBeNull();
    expect(sourceMeta(run({ supported_modes: [] }), 'KS').supportedModes).toBeNull();
    expect(sourceMeta(run({ supported_modes: 'keyword' }), 'KS').supportedModes).toBeNull();
  });
  it('falls back to the per-source score_scales block', () => {
    const r = { ...run({}), score_scales: { KS: { kind: 'bm25', suggested_min_score: 0.4, supported_modes: ['keyword'] } } } as unknown as PlaygroundResponse;
    expect(sourceMeta(r, 'KS')).toEqual({ kind: 'bm25', suggestedMin: 0.4, supportedModes: ['keyword'] });
    const alias = { ...run({}), score_scales: { KS: { suggested_min: 0.7 } } } as unknown as PlaygroundResponse;
    expect(sourceMeta(alias, 'KS').suggestedMin).toBe(0.7);
  });
  it('per_source stats win over score_scales', () => {
    const r = { ...run({ score_kind: 'cosine', suggested_min_score: 0.5, supported_modes: ['vector'] }), score_scales: { KS: { kind: 'bm25', suggested_min_score: 0.4, supported_modes: ['keyword'] } } } as unknown as PlaygroundResponse;
    expect(sourceMeta(r, 'KS')).toEqual({ kind: 'cosine', suggestedMin: 0.5, supportedModes: ['vector'] });
  });
});
