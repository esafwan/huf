// @vitest-environment jsdom
// Mutation-audit backfill (Track-Item: AUDIT-MUT-1): the embedding-usage line and the plain
// index-error reason must actually reach the screen, not only exist as helpers.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { EmbeddingUsageLine } from './EmbeddingUsageLine';
import { SourceHistorySheet } from './SourceHistorySheet';
import { CreateTestStep } from '../create/CreateTestStep';

const getSource = vi.hoisted(() => vi.fn());
vi.mock('@/services/knowledgeApi', () => ({ getKnowledgeSource: getSource }));
vi.mock('@/services/knowledge/insightsApi', () => ({ playgroundSearch: vi.fn() }));
vi.mock('../KnowledgeActivityTab', () => ({ KnowledgeActivityTab: () => <div>activity</div> }));

describe('EmbeddingUsageLine', () => {
  beforeEach(() => getSource.mockReset());

  it('shows tokens and cost from the source document', async () => {
    getSource.mockResolvedValue({ embedding_tokens: 5000, embedding_cost: 0.5 });
    render(<EmbeddingUsageLine knowledgeSource="s1" />);
    expect(await screen.findByTestId('embedding-usage')).toHaveTextContent('5,000 tokens used for indexing, about $0.50');
  });

  it('renders nothing when no usage was recorded', async () => {
    getSource.mockResolvedValue({ embedding_tokens: 0, embedding_cost: 0 });
    render(<EmbeddingUsageLine knowledgeSource="s1" />);
    await waitFor(() => expect(getSource).toHaveBeenCalled());
    expect(screen.queryByTestId('embedding-usage')).toBeNull();
  });

  it('reloads when refreshKey changes and clears the line when the reload fails', async () => {
    getSource.mockResolvedValueOnce({ embedding_tokens: 2000, embedding_cost: 0 });
    const { rerender } = render(<EmbeddingUsageLine knowledgeSource="s1" refreshKey={1} />);
    expect(await screen.findByTestId('embedding-usage')).toHaveTextContent('2,000 tokens used for indexing');
    getSource.mockRejectedValueOnce(new Error('offline'));
    rerender(<EmbeddingUsageLine knowledgeSource="s1" refreshKey={2} />);
    await waitFor(() => expect(screen.queryByTestId('embedding-usage')).toBeNull());
    expect(getSource).toHaveBeenCalledTimes(2);
  });
});

describe('SourceHistorySheet', () => {
  it('shows the embedding usage line above the activity', async () => {
    getSource.mockResolvedValue({ embedding_tokens: 1234, embedding_cost: 0 });
    render(<SourceHistorySheet open onOpenChange={() => {}} knowledgeSource="s1" refreshKey={0} />);
    expect(await screen.findByTestId('embedding-usage')).toHaveTextContent('1,234 tokens used for indexing');
    expect(screen.getByText('activity')).toBeTruthy();
  });
});

describe('CreateTestStep readiness', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => vi.useRealTimers());

  const source = (over: Record<string, unknown>) =>
    ({ name: 's1', knowledge_type: 'zvec', embedding_model: 'gemini/x', status: 'Error', total_chunks: 0, ...over }) as never;

  it('turns a raw index error into a plain reason', async () => {
    const raw = 'litellm.NotFoundError: GeminiException - models/x is not found for API version v1beta';
    getSource.mockResolvedValue(source({ error_message: raw }));
    render(<CreateTestStep source={source({ error_message: raw })} onResult={() => {}} />);
    const readiness = await screen.findByTestId('readiness');
    expect(readiness).toHaveTextContent('That embedding model was not found for this provider.');
    expect(readiness.textContent).not.toContain('litellm');
  });

  it('says "Indexing failed" when the error has no message', async () => {
    getSource.mockResolvedValue(source({ error_message: '' }));
    render(<CreateTestStep source={source({ error_message: '' })} onResult={() => {}} />);
    expect(await screen.findByTestId('readiness')).toHaveTextContent('Indexing failed');
  });
});
