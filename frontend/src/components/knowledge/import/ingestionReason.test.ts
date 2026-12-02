import { describe, expect, it } from 'vitest';
import { itemReason } from './ingestionLabels';

describe('itemReason', () => {
  it('maps provider errors to an action', () => {
    expect(itemReason({ status: 'Error', error_message: 'Pinecone returned 401 Unauthorized' })).toBe('The API key was rejected. Check it in the AI provider settings.');
  });
  it('never shows raw text', () => {
    expect(itemReason({ status: 'Error', error_message: 'KeyError: foo' })).toBe('We could not read this file.');
  });
});
