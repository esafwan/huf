// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockListFlowVersions = vi.fn();
const mockCompareFlowVersions = vi.fn();
const mockRestoreFlowVersion = vi.fn();
const mockUseFlowPermissions = vi.fn();
const mockEmbedPolicy = vi.fn();
const mockSetActiveFlow = vi.fn();
const mockRefreshFlows = vi.fn();
let mockHasUnsaved = false;

vi.mock('@/services/flowVersionApi', () => ({
  listFlowVersions: (...args: unknown[]) => mockListFlowVersions(...args),
  compareFlowVersions: (...args: unknown[]) => mockCompareFlowVersions(...args),
}));

vi.mock('@/services/flowService', () => ({
  flowService: {
    restoreFlowVersion: (...args: unknown[]) => mockRestoreFlowVersion(...args),
  },
}));

vi.mock('@/contexts/FlowContext', () => ({
  useFlowContext: () => ({
    hasUnsavedChanges: mockHasUnsaved,
    setActiveFlow: mockSetActiveFlow,
    refreshFlows: mockRefreshFlows,
  }),
}));

vi.mock('@/hooks/flow/useFlowPermissions', () => ({
  useFlowPermissions: () => mockUseFlowPermissions(),
}));

vi.mock('@/embed/bridge', () => ({
  embedPolicy: () => mockEmbedPolicy(),
}));

vi.mock('@/lib/toast', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

import { FlowVersionHistoryDrawer } from './FlowVersionHistoryDrawer';

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  mockHasUnsaved = false;
});

const versions = [
  {
    name: 'FV-00002',
    version_no: 2,
    status: 'Published',
    fingerprint: 'fp2',
    published_by: 'alice@example.com',
    published_at: '2026-12-01 10:00:00',
    release_note: 'Added retry',
  },
  {
    name: 'FV-00001',
    version_no: 1,
    status: 'Superseded',
    fingerprint: 'fp1',
    published_by: 'bob@example.com',
    published_at: '2026-12-01 09:00:00',
    release_note: 'Initial',
  },
];

describe('FlowVersionHistoryDrawer', () => {
  it('lists versions and renders diff on compare', async () => {
    mockUseFlowPermissions.mockReturnValue({ canManage: true });
    mockEmbedPolicy.mockReturnValue(null);
    mockListFlowVersions.mockResolvedValue({ flow_id: 'f1', current_status: 'Active', total: 2, versions });
    mockCompareFlowVersions.mockResolvedValue({
      flow_id: 'f1',
      from_version: 1,
      to_version: 'draft',
      diff: {
        summary: {
          nodes_added: 1,
          nodes_removed: 0,
          nodes_modified: 0,
          edges_added: 0,
          edges_removed: 0,
          metadata_changed: 0,
          layout_only_changes: 0,
          identical: false,
        },
        nodes_added: [{ id: 'n2', type: 'end', label: 'Done' }],
        nodes_removed: [],
        nodes_modified: [],
        edges_added: [],
        edges_removed: [],
        metadata_changes: [],
        truncated: false,
      },
    });

    render(<FlowVersionHistoryDrawer flowId="f1" open onOpenChange={vi.fn()} />);

    await waitFor(() => expect(screen.getByTestId('flow-version-row-2')).toBeInTheDocument());
    expect(screen.getByText('Added retry')).toBeInTheDocument();

    await userEvent.click(screen.getByTestId('flow-version-compare-draft-1'));
    await waitFor(() => expect(screen.getByTestId('flow-version-diff')).toBeInTheDocument());
    expect(screen.getByText('Done')).toBeInTheDocument();
  });

  it('hides restore button in embed mode and for non-managers', async () => {
    mockListFlowVersions.mockResolvedValue({ flow_id: 'f1', current_status: 'Active', total: 2, versions });

    mockUseFlowPermissions.mockReturnValue({ canManage: false });
    mockEmbedPolicy.mockReturnValue(null);
    const { unmount } = render(<FlowVersionHistoryDrawer flowId="f1" open onOpenChange={vi.fn()} />);
    await waitFor(() => expect(screen.getByTestId('flow-version-row-1')).toBeInTheDocument());
    expect(screen.queryByTestId('flow-version-restore-1')).toBeNull();
    unmount();

    mockUseFlowPermissions.mockReturnValue({ canManage: true });
    mockEmbedPolicy.mockReturnValue({ mode: 'embed' });
    render(<FlowVersionHistoryDrawer flowId="f1" open onOpenChange={vi.fn()} />);
    await waitFor(() => expect(screen.getByTestId('flow-version-row-1')).toBeInTheDocument());
    expect(screen.queryByTestId('flow-version-restore-1')).toBeNull();
  });

  it('requires confirmation when unsaved changes exist before restoring', async () => {
    mockHasUnsaved = true;
    mockUseFlowPermissions.mockReturnValue({ canManage: true });
    mockEmbedPolicy.mockReturnValue(null);
    mockListFlowVersions.mockResolvedValue({ flow_id: 'f1', current_status: 'Active', total: 2, versions });
    mockRestoreFlowVersion.mockResolvedValue({});
    const onOpenChange = vi.fn();

    render(<FlowVersionHistoryDrawer flowId="f1" open onOpenChange={onOpenChange} />);
    await waitFor(() => expect(screen.getByTestId('flow-version-restore-1')).toBeInTheDocument());

    await userEvent.click(screen.getByTestId('flow-version-restore-1'));
    expect(mockRestoreFlowVersion).not.toHaveBeenCalled();
    expect(screen.getByTestId('flow-version-restore-1')).toHaveTextContent('Discard unsaved & restore');

    await userEvent.click(screen.getByTestId('flow-version-restore-1'));
    await waitFor(() => expect(mockRestoreFlowVersion).toHaveBeenCalledWith('f1', 1));
    expect(mockSetActiveFlow).toHaveBeenCalledWith('f1');
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
