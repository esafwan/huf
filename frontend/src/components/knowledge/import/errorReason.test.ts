import { describe, expect, it } from 'vitest';
import { errorReason, itemReason, MODEL_NOT_FOUND_REASON } from './ingestionLabels';

const GEMINI = 'litellm.NotFoundError: GeminiException - models/x is not found for API version v1beta, or is not supported for embedContent';

describe('errorReason', () => {
  it('maps model-not-found consistently, never "not supported" or "address"', () => {
    expect(errorReason(GEMINI)).toBe(MODEL_NOT_FOUND_REASON);
    expect(itemReason({ status: 'Error', error_message: GEMINI })).toBe(MODEL_NOT_FOUND_REASON);
  });
  it('keeps both sizes of a dimension mismatch', () => {
    const m = 'The embedding model does not match this source: it gives 3072 values but the source expects 1536. Switch back to the original model, or rebuild the source in Settings.';
    expect(errorReason(m)).toBe(m);
  });
  it('maps a bare AssertionError to the size message', () => {
    expect(errorReason('AssertionError')).toContain('embedding model');
  });
  it('maps auth, rate limit, quota, timeout', () => {
    expect(errorReason('API key not valid')).toBe('The API key was rejected. Check it in the AI provider settings.');
    expect(errorReason('RateLimitError 429')).toContain('limiting requests');
    expect(errorReason('RESOURCE_EXHAUSTED')).toContain('limiting requests');
    expect(errorReason('Request timed out')).toContain('interrupted');
  });
  it('keeps the sizes from the older stored wording', () => {
    const old = 'The embedding size (3072) does not match this source (1536). Change the dimension in Settings and rebuild.';
    expect(errorReason(old)).toBe(
      'The embedding model does not match this source: it gives 3072 values but the source expects 1536. Switch back to the original model, or rebuild the source in Settings.',
    );
  });
  it('never echoes raw text', () => {
    expect(errorReason('litellm.APIConnectionError: boom')).toBe('We could not read this file.');
  });
});
