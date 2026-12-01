import { useEffect, useRef, useState } from 'react';
import { GitCompare, History, Loader2, RotateCcw } from 'lucide-react';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Button } from '@/components/ui/button';
import { compareFlowVersions, listFlowVersions } from '@/services/flowVersionApi';
import { flowService } from '@/services/flowService';
import { useFlowContext } from '@/contexts/FlowContext';
import { useFlowPermissions } from '@/hooks/flow/useFlowPermissions';
import { embedPolicy } from '@/embed/bridge';
import { toast } from '@/lib/toast';
import { humanizeFlowError } from '@/lib/flow-graph/flowValidation';
import type { CompareFlowVersionsResponse, FlowVersionSummary } from '@/types/flowVersion.types';
import { FlowVersionDiffView } from './FlowVersionDiffView';

interface FlowVersionHistoryDrawerProps {
  flowId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRestored?: () => void;
}

export function FlowVersionHistoryDrawer({ flowId, open, onOpenChange, onRestored }: FlowVersionHistoryDrawerProps) {
  const { hasUnsavedChanges, setActiveFlow, refreshFlows } = useFlowContext();
  const { canManage } = useFlowPermissions();
  const isEmbed = Boolean(embedPolicy());
  const canRestore = canManage && !isEmbed;

  const [versions, setVersions] = useState<FlowVersionSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [comparison, setComparison] = useState<CompareFlowVersionsResponse | null>(null);
  const [comparingVersion, setComparingVersion] = useState<number | null>(null);
  const [restoringVersion, setRestoringVersion] = useState<number | null>(null);
  const [confirmVersion, setConfirmVersion] = useState<number | null>(null);
  const latestReq = useRef(0);

  const loadVersions = async () => {
    if (!flowId) return;
    const req = ++latestReq.current;
    setLoading(true);
    setError(null);
    try {
      const res = await listFlowVersions(flowId);
      if (req !== latestReq.current) return;
      setVersions(res.versions || []);
    } catch (err) {
      if (req === latestReq.current) setError(humanizeFlowError(err));
    } finally {
      if (req === latestReq.current) setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      setComparison(null);
      setConfirmVersion(null);
      void loadVersions();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, flowId]);

  const handleCompare = async (fromVersion: number, toVersion?: number) => {
    setComparingVersion(fromVersion);
    try {
      const res = await compareFlowVersions(flowId, fromVersion, toVersion);
      setComparison(res);
    } catch (err) {
      toast.error('Could not compare versions', { description: humanizeFlowError(err) });
    } finally {
      setComparingVersion(null);
    }
  };

  const handleRestore = async (versionNo: number) => {
    if (hasUnsavedChanges && confirmVersion !== versionNo) {
      setConfirmVersion(versionNo);
      return;
    }
    setRestoringVersion(versionNo);
    try {
      await flowService.restoreFlowVersion(flowId, versionNo);
      setActiveFlow(flowId);
      await refreshFlows();
      toast.success(`Restored v${versionNo} to draft`, {
        description: 'Review the draft and publish when ready.',
      });
      setConfirmVersion(null);
      onOpenChange(false);
      onRestored?.();
    } catch (err) {
      toast.error('Could not restore version', { description: humanizeFlowError(err) });
    } finally {
      setRestoringVersion(null);
    }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="flex w-full flex-col gap-4 overflow-y-auto sm:max-w-lg" data-testid="flow-version-drawer">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            <History className="h-4 w-4" />
            Published versions
          </SheetTitle>
          <SheetDescription>
            Immutable snapshots created when this flow is published. Restoring loads a version into Draft without deleting history.
          </SheetDescription>
        </SheetHeader>

        {loading && (
          <div className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading version history...
          </div>
        )}

        {error && !loading && (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        {!loading && !error && versions.length === 0 && (
          <div className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted-foreground" data-testid="flow-version-empty">
            No published versions yet. Publish this flow to create its first snapshot.
          </div>
        )}

        {comparison && <FlowVersionDiffView comparison={comparison} />}

        <div className="grid gap-2.5">
          {versions.map((v, idx) => {
            const prev = versions[idx + 1];
            const isBusy = restoringVersion === v.version_no;
            const isComparing = comparingVersion === v.version_no;
            const needsConfirm = confirmVersion === v.version_no;
            return (
              <div
                key={v.name}
                className="grid gap-2 rounded-lg border border-border bg-card p-3"
                data-testid={`flow-version-row-${v.version_no}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="grid gap-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-foreground">v{v.version_no}</span>
                      <span
                        className={
                          v.status === 'Published'
                            ? 'rounded bg-emerald-500/15 px-1.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300'
                            : 'rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground'
                        }
                      >
                        {v.status}
                      </span>
                      {v.source_version && (
                        <span className="text-xs text-muted-foreground">from v{v.source_version}</span>
                      )}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {v.published_by || 'Unknown'} &middot; {v.published_at || '—'}
                    </div>
                  </div>
                </div>

                {v.release_note && <p className="text-xs text-foreground">{v.release_note}</p>}

                <div className="flex flex-wrap items-center gap-1.5 pt-1">
                  <Button
                    variant="outline"
                    size="sm"
                    className="gap-1 text-xs"
                    disabled={isComparing}
                    data-testid={`flow-version-compare-draft-${v.version_no}`}
                    onClick={() => void handleCompare(v.version_no)}
                  >
                    {isComparing ? <Loader2 className="h-3 w-3 animate-spin" /> : <GitCompare className="h-3 w-3" />}
                    Compare to draft
                  </Button>
                  {prev && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="gap-1 text-xs"
                      disabled={isComparing}
                      data-testid={`flow-version-compare-prev-${v.version_no}`}
                      onClick={() => void handleCompare(prev.version_no, v.version_no)}
                    >
                      Diff vs v{prev.version_no}
                    </Button>
                  )}
                  {canRestore && (
                    <Button
                      variant={needsConfirm ? 'destructive' : 'outline'}
                      size="sm"
                      className="gap-1 text-xs"
                      disabled={isBusy}
                      data-testid={`flow-version-restore-${v.version_no}`}
                      onClick={() => void handleRestore(v.version_no)}
                    >
                      {isBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : <RotateCcw className="h-3 w-3" />}
                      {needsConfirm ? 'Discard unsaved & restore' : 'Restore to draft'}
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </SheetContent>
    </Sheet>
  );
}
