import { call } from '@/lib/frappe-sdk';
import { handleFrappeError } from '@/lib/frappe-error';
import type {
  CompareFlowVersionsResponse,
  FlowVersionDetail,
  FlowVersionListResponse,
  RestoreFlowVersionResponse,
} from '@/types/flowVersion.types';

export async function listFlowVersions(flowId: string, limit = 50, offset = 0): Promise<FlowVersionListResponse> {
  try {
    const result = await call.get('huf.ai.flow.api.list_flow_versions', { flow_id: flowId, limit, offset });
    return result.message as FlowVersionListResponse;
  } catch (error) {
    handleFrappeError(error, `Error loading version history for ${flowId}`);
  }
}

export async function getFlowVersion(flowId: string, version: number | string): Promise<FlowVersionDetail> {
  try {
    const result = await call.get('huf.ai.flow.api.get_flow_version', { flow_id: flowId, version });
    return result.message as FlowVersionDetail;
  } catch (error) {
    handleFrappeError(error, `Error loading version ${version} of ${flowId}`);
  }
}

export async function compareFlowVersions(
  flowId: string,
  fromVersion: number | string,
  toVersion?: number | string,
): Promise<CompareFlowVersionsResponse> {
  try {
    const result = await call.get('huf.ai.flow.api.compare_flow_versions', {
      flow_id: flowId,
      from_version: fromVersion,
      to_version: toVersion ?? 'draft',
    });
    return result.message as CompareFlowVersionsResponse;
  } catch (error) {
    handleFrappeError(error, `Error comparing versions of ${flowId}`);
  }
}

export async function restoreFlowVersion(
  flowId: string,
  version: number | string,
  releaseNote?: string,
): Promise<RestoreFlowVersionResponse> {
  try {
    const result = await call.post('huf.ai.flow.api.restore_flow_version', {
      flow_id: flowId,
      version,
      release_note: releaseNote || undefined,
    });
    return result.message as RestoreFlowVersionResponse;
  } catch (error) {
    handleFrappeError(error, `Error restoring version ${version} of ${flowId}`);
  }
}
