// Mutation-audit backfill (Track-Item: AUDIT-MUT-1): rounding and the sub-cent precision switch.
import { describe, expect, it } from 'vitest';
import { formatEmbeddingUsage } from './embeddingUsage';

describe('formatEmbeddingUsage precision', () => {
  it('rounds fractional tokens', () => {
    expect(formatEmbeddingUsage(1234.6, 0)).toBe('1,235 tokens used for indexing');
  });
  it('uses four decimals below one cent and two from one cent', () => {
    expect(formatEmbeddingUsage(1000, 0.005)).toBe('1,000 tokens used for indexing, about $0.0050');
    expect(formatEmbeddingUsage(1000, 0.01)).toBe('1,000 tokens used for indexing, about $0.01');
  });
  it('ignores a negative cost', () => {
    expect(formatEmbeddingUsage(1000, -1)).toBe('1,000 tokens used for indexing');
  });
});
