import { call } from '@/lib/frappe-sdk';
import { handleFrappeError } from '@/lib/frappe-error';

export type FlowToolExecutionMode = 'sync' | 'async_handle';

export interface ToolEligibleFlow {
  name: string;
  flow_id: string;
  flow_name: string;
  description: string;
  expose_as_tool: boolean;
  tool_name: string;
  full_tool_name: string;
  tool_description: string;
  tool_execution_mode: FlowToolExecutionMode;
  tool_input_schema: Record<string, unknown>;
  tool_output_schema: Record<string, unknown>;
  eligible: boolean;
  ineligible_reasons: string[];
  pinned_fingerprint: string | null;
}

export interface UpdateFlowToolConfigInput {
  flow_id: string;
  expose_as_tool: boolean;
  tool_name?: string;
  tool_description?: string;
  tool_execution_mode?: FlowToolExecutionMode;
  tool_input_schema?: Record<string, unknown> | string;
  tool_output_schema?: Record<string, unknown> | string;
}

export async function listToolEligibleFlows(includeIneligible = false): Promise<ToolEligibleFlow[]> {
  try {
    const res = await call.get('huf.ai.flow.tool_exposure.api.list_tool_eligible_flows', {
      include_ineligible: includeIneligible ? 1 : 0,
    });
    return (res?.message ?? []) as ToolEligibleFlow[];
  } catch (error) {
    handleFrappeError(error, 'Error fetching tool-eligible flows');
    return [];
  }
}

export async function updateFlowToolConfig(
  input: UpdateFlowToolConfigInput
): Promise<ToolEligibleFlow | undefined> {
  try {
    const res = await call.post('huf.ai.flow.tool_exposure.api.update_flow_tool_config', {
      ...input,
      expose_as_tool: input.expose_as_tool ? 1 : 0,
    });
    return res?.message as ToolEligibleFlow | undefined;
  } catch (error) {
    handleFrappeError(error, 'Error updating flow tool configuration');
    throw error;
  }
}
