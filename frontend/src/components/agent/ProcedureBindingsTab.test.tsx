// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { ProcedureBindingsTab } from './ProcedureBindingsTab';

vi.mock('@/services/agentProcedureApi', () => ({
  getAgentProcedures: vi.fn(async () => ({
    data: [
      {
        name: 'proc-1-v1',
        procedure_name: 'Read Orders',
        tier: 'Read',
        version: 1,
        is_read_only: 1,
      },
    ],
  })),
}));

vi.mock('@/services/agentProcedureBindingApi', () => ({
  getAgentProcedureBindings: vi.fn(async () => [
    {
      name: 'AGPB-00001',
      agent: 'Agent-1',
      target_type: 'Procedure',
      procedure: 'proc-1-v1',
      enabled: 1,
    },
    {
      name: 'AGPB-00002',
      agent: 'Agent-1',
      target_type: 'Flow',
      flow_definition: 'order-lookup',
      execution_contract: 'async_handle',
      pinned_fingerprint: 'abcdef1234567890',
      enabled: 1,
    },
  ]),
  createAgentProcedureBinding: vi.fn(),
  deleteAgentProcedureBinding: vi.fn(),
}));

vi.mock('@/services/flow_tool_exposure/flowToolExposureApi', () => ({
  listToolEligibleFlows: vi.fn(async () => [
    {
      name: 'order-lookup',
      flow_id: 'order-lookup',
      flow_name: 'Order Lookup',
      description: 'Looks up order details',
      expose_as_tool: true,
      tool_name: 'order_lookup',
      full_tool_name: 'flow__order_lookup',
      tool_description: 'Looks up order details',
      tool_execution_mode: 'async_handle',
      tool_input_schema: { type: 'object', properties: {} },
      tool_output_schema: { type: 'object', properties: {} },
      eligible: true,
      ineligible_reasons: [],
      pinned_fingerprint: 'abcdef1234567890',
    },
  ]),
}));

afterEach(cleanup);

describe('ProcedureBindingsTab', () => {
  it('renders both bound Procedure and bound Flow cards with execution contract and pin', async () => {
    render(<ProcedureBindingsTab agentId="Agent-1" />);

    await waitFor(() => {
      expect(screen.getByText('Read Orders')).toBeInTheDocument();
      expect(screen.getByText('Order Lookup')).toBeInTheDocument();
    });

    expect(screen.getAllByText('Procedure').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Flow · async_handle')).toBeInTheDocument();
    expect(screen.getByText(/order-lookup · pin abcdef12/)).toBeInTheDocument();
  });

  it('shows save-first message when agentId is missing', () => {
    render(<ProcedureBindingsTab />);
    expect(
      screen.getByText('Save this agent first, then bind Procedures it can execute.')
    ).toBeInTheDocument();
  });
});
