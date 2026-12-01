export interface FlowVersionSummary {
  name: string;
  version_no: number;
  status: 'Published' | 'Superseded' | 'Archived';
  fingerprint: string;
  schema_version?: string;
  published_by?: string | null;
  published_at?: string | null;
  release_note?: string | null;
  source_version?: number | null;
}

export interface FlowVersionListResponse {
  flow_id: string;
  current_status: string;
  total: number;
  versions: FlowVersionSummary[];
}

export interface FlowVersionDetail extends FlowVersionSummary {
  flow_id: string;
  definition_json: Record<string, unknown>;
}

export interface FlowVersionNodeRef {
  id: string;
  type: string;
  label: string;
}

export interface FlowVersionFieldChange {
  field: string;
  before: unknown;
  after: unknown;
}

export interface FlowVersionNodeMod extends FlowVersionNodeRef {
  changes: FlowVersionFieldChange[];
}

export interface FlowVersionEdgeRef {
  from_id: string;
  pointer: string;
  to_id: string;
}

export interface FlowVersionDiff {
  summary: {
    nodes_added: number;
    nodes_removed: number;
    nodes_modified: number;
    edges_added: number;
    edges_removed: number;
    metadata_changed: number;
    layout_only_changes: number;
    identical: boolean;
  };
  nodes_added: FlowVersionNodeRef[];
  nodes_removed: FlowVersionNodeRef[];
  nodes_modified: FlowVersionNodeMod[];
  edges_added: FlowVersionEdgeRef[];
  edges_removed: FlowVersionEdgeRef[];
  metadata_changes: FlowVersionFieldChange[];
  truncated: boolean;
}

export interface CompareFlowVersionsResponse {
  flow_id: string;
  from_version: number;
  to_version: number | 'draft';
  diff: FlowVersionDiff;
}

export interface RestoreFlowVersionResponse {
  flow_id: string;
  status: string;
  version: number;
  restored_from_version: number;
  definition_json: Record<string, unknown>;
}
