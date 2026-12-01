import { call } from '@/lib/frappe-sdk';
import { handleFrappeError } from '@/lib/frappe-error';

const NS = 'huf.ai.flow.debug.api';

export interface TestRunVariables {
  flow_run_id: string;
  flow_id: string;
  run_mode: string;
  status: string;
  current_node_id: string | null;
  waiting: Record<string, unknown> | null;
  input: Record<string, unknown>;
  vars: Record<string, unknown>;
  steps: Record<string, unknown>;
  breakpoints: string[];
  node_labels: Record<string, string>;
}

export interface VariableOverrides {
  input?: Record<string, unknown>;
  vars?: Record<string, unknown>;
  steps?: Record<string, unknown>;
  breakpoints?: string[];
}

export interface ResumeTestRunResult {
  flow_run_id: string;
  forked_from?: string;
  status: string;
  current_node_id: string | null;
}

export async function getTestRunVariables(flowRunId: string): Promise<TestRunVariables> {
  try {
    const res = await call.get(`${NS}.get_test_run_variables`, {
      flow_run_id: flowRunId,
    });
    return res.message as TestRunVariables;
  } catch (error) {
    handleFrappeError(error, `Error loading variables for test run ${flowRunId}`);
  }
}

export async function resumeTestRunWithVariables(
  flowRunId: string,
  options?: {
    resumeNodeId?: string;
    overrides?: VariableOverrides;
  },
): Promise<ResumeTestRunResult> {
  try {
    const res = await call.post(`${NS}.resume_test_run_with_variables`, {
      flow_run_id: flowRunId,
      resume_node_id: options?.resumeNodeId || undefined,
      overrides: options?.overrides ? JSON.stringify(options.overrides) : undefined,
    });
    return res.message as ResumeTestRunResult;
  } catch (error) {
    handleFrappeError(error, `Error resuming test run ${flowRunId}`);
  }
}
