// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { VariableInspectorDrawer } from './VariableInspectorDrawer';

const getTestRunVariables = vi.fn();
const resumeTestRunWithVariables = vi.fn();
const isEmbedPath = vi.fn(() => false);
const toastError = vi.fn();
const toastSuccess = vi.fn();

vi.mock('@/services/flowDebugApi', () => ({
  getTestRunVariables: (...a: unknown[]) => getTestRunVariables(...a),
  resumeTestRunWithVariables: (...a: unknown[]) => resumeTestRunWithVariables(...a),
}));
vi.mock('@/embed/bridge', () => ({
  isEmbedPath: () => isEmbedPath(),
}));
vi.mock('@/lib/toast', () => ({
  toast: {
    error: (...a: unknown[]) => toastError(...a),
    success: (...a: unknown[]) => toastSuccess(...a),
  },
}));

const BASE_VARS = {
  flow_run_id: 'RUN-TEST-1',
  flow_id: 'FLOW-1',
  run_mode: 'Test',
  status: 'Waiting Timer',
  current_node_id: 'step_a',
  waiting: { type: 'timer', node_id: 'step_a', reason: 'breakpoint' },
  input: { order_id: 'ORD-1', api_key: '***REDACTED***' },
  vars: { counter: 3 },
  steps: { step_a: { result: 'ok' } },
  breakpoints: ['step_a'],
  node_labels: { step_a: 'Step A', step_b: 'Step B' },
};

afterEach(cleanup);

beforeEach(() => {
  getTestRunVariables.mockReset();
  resumeTestRunWithVariables.mockReset();
  isEmbedPath.mockReturnValue(false);
  toastError.mockReset();
  toastSuccess.mockReset();
});

describe('VariableInspectorDrawer', () => {
  it('renders nothing for Real runs or embed paths', () => {
    const { container: realContainer } = render(
      <VariableInspectorDrawer open runId="RUN-1" runMode="Real" onOpenChange={() => {}} />,
    );
    expect(realContainer.innerHTML).toBe('');
    expect(getTestRunVariables).not.toHaveBeenCalled();

    isEmbedPath.mockReturnValue(true);
    const { container: embedContainer } = render(
      <VariableInspectorDrawer open runId="RUN-1" runMode="Test" onOpenChange={() => {}} />,
    );
    expect(embedContainer.innerHTML).toBe('');
  });

  it('loads and displays input, vars, and step outputs with pinning', async () => {
    getTestRunVariables.mockResolvedValue(BASE_VARS);
    const onPin = vi.fn();
    render(
      <VariableInspectorDrawer
        open
        runId="RUN-TEST-1"
        runMode="Test"
        onOpenChange={() => {}}
        onPinStepOutput={onPin}
      />,
    );

    await screen.findByTestId('var-inspector-entry-order_id');
    expect(screen.getByTestId('var-inspector-entry-api_key')).toHaveTextContent('***REDACTED***');

    fireEvent.click(screen.getByTestId('var-inspector-tab-vars'));
    expect(screen.getByTestId('var-inspector-entry-counter')).toHaveTextContent('3');

    fireEvent.click(screen.getByTestId('var-inspector-tab-steps'));
    fireEvent.click(screen.getByTestId('var-inspector-pin-step_a'));
    expect(onPin).toHaveBeenCalledWith('step_a', { result: 'ok' });
  });

  it('rejects redacted sentinels in overrides and resumes breakpoint run', async () => {
    getTestRunVariables.mockResolvedValue(BASE_VARS);
    resumeTestRunWithVariables.mockResolvedValue({
      flow_run_id: 'RUN-TEST-1',
      status: 'Success',
      current_node_id: 'step_b',
    });
    const onResumed = vi.fn();

    render(
      <VariableInspectorDrawer
        open
        runId="RUN-TEST-1"
        runMode="Test"
        onOpenChange={() => {}}
        onResumed={onResumed}
      />,
    );

    await screen.findByTestId('var-inspector-resume-btn');
    expect(screen.getByTestId('var-inspector-resume-btn')).toHaveTextContent('Resume Run');

    fireEvent.click(screen.getByTestId('var-inspector-toggle-edit'));
    // Attempt submit while input still has ***REDACTED***
    fireEvent.click(screen.getByTestId('var-inspector-resume-btn'));
    expect(toastError).toHaveBeenCalled();
    expect(resumeTestRunWithVariables).not.toHaveBeenCalled();

    // Replace input JSON with clean value
    fireEvent.change(screen.getByTestId('var-inspector-json-textarea'), {
      target: { value: JSON.stringify({ order_id: 'ORD-2' }) },
    });
    fireEvent.click(screen.getByTestId('var-inspector-resume-btn'));

    await waitFor(() =>
      expect(resumeTestRunWithVariables).toHaveBeenCalledWith('RUN-TEST-1', {
        resumeNodeId: undefined,
        overrides: {
          input: { order_id: 'ORD-2' },
          vars: { counter: 3 },
          steps: { step_a: { result: 'ok' } },
        },
      }),
    );
    expect(onResumed).toHaveBeenCalled();
  });

  it('shows Fork & Re-run Test for terminal runs', async () => {
    getTestRunVariables.mockResolvedValue({
      ...BASE_VARS,
      status: 'Success',
      waiting: null,
    });
    resumeTestRunWithVariables.mockResolvedValue({
      flow_run_id: 'RUN-TEST-2',
      forked_from: 'RUN-TEST-1',
      status: 'Success',
      current_node_id: 'step_b',
    });

    render(<VariableInspectorDrawer open runId="RUN-TEST-1" runMode="Test" onOpenChange={() => {}} />);

    const btn = await screen.findByTestId('var-inspector-resume-btn');
    expect(btn).toHaveTextContent('Fork & Re-run Test');
    fireEvent.click(btn);
    await waitFor(() => expect(resumeTestRunWithVariables).toHaveBeenCalled());
  });
});
