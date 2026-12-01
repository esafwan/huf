import { useCallback, useEffect, useMemo, useState } from 'react';
import { Bug, GitFork, Loader2, Pin, Play, RefreshCw } from 'lucide-react';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { toast } from '@/lib/toast';
import { isEmbedPath } from '@/embed/bridge';
import { isFinishedStatus } from '@/lib/flow-run/story/runStatus';
import {
  getTestRunVariables,
  resumeTestRunWithVariables,
  type ResumeTestRunResult,
  type TestRunVariables,
  type VariableOverrides,
} from '@/services/flowDebugApi';

const SENTINELS = new Set(['***REDACTED***', '[redacted]', '(hidden)']);

function containsSentinel(value: unknown): boolean {
  if (typeof value === 'string') return SENTINELS.has(value);
  if (Array.isArray(value)) return value.some(containsSentinel);
  if (value && typeof value === 'object') {
    return Object.values(value as Record<string, unknown>).some(containsSentinel);
  }
  return false;
}

type TabKey = 'input' | 'vars' | 'steps';

interface VariableInspectorDrawerProps {
  open: boolean;
  runId: string | null;
  runMode?: string | null;
  onOpenChange: (open: boolean) => void;
  onResumed?: (result: ResumeTestRunResult) => void;
  onPinStepOutput?: (nodeId: string, output: unknown) => void;
}

export function VariableInspectorDrawer({
  open,
  runId,
  runMode,
  onOpenChange,
  onResumed,
  onPinStepOutput,
}: VariableInspectorDrawerProps) {
  const embedded = isEmbedPath();
  const isTest = runMode === 'Test';

  const [data, setData] = useState<TestRunVariables | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>('input');
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState(false);
  const [inputText, setInputText] = useState('{}');
  const [varsText, setVarsText] = useState('{}');
  const [stepsText, setStepsText] = useState('{}');
  const [resumeNodeId, setResumeNodeId] = useState<string>('');
  const [submitting, setSubmitting] = useState(false);

  const loadVariables = useCallback(async () => {
    if (!runId || !isTest || embedded) return;
    setLoading(true);
    setError(null);
    try {
      const res = await getTestRunVariables(runId);
      setData(res);
      setInputText(JSON.stringify(res.input ?? {}, null, 2));
      setVarsText(JSON.stringify(res.vars ?? {}, null, 2));
      setStepsText(JSON.stringify(res.steps ?? {}, null, 2));
      setResumeNodeId(res.current_node_id ?? '');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load test run variables');
    } finally {
      setLoading(false);
    }
  }, [runId, isTest, embedded]);

  useEffect(() => {
    if (open && runId && isTest && !embedded) {
      setEditing(false);
      void loadVariables();
    }
  }, [open, runId, isTest, embedded, loadVariables]);

  const isTerminal = data ? isFinishedStatus(data.status) : false;
  const isBreakpointPaused =
    data?.status === 'Waiting Timer' && (data.waiting as { reason?: string } | null)?.reason === 'breakpoint';
  const canResumeOrFork = isTerminal || isBreakpointPaused;

  const filteredEntries = useMemo(() => {
    if (!data) return [];
    const source = data[tab] ?? {};
    const q = search.trim().toLowerCase();
    return Object.entries(source).filter(([k, v]) => {
      if (!q) return true;
      return k.toLowerCase().includes(q) || JSON.stringify(v).toLowerCase().includes(q);
    });
  }, [data, tab, search]);

  if (embedded || !isTest) return null;

  const handleResumeOrFork = async () => {
    if (!runId || !data) return;
    let overrides: VariableOverrides | undefined;
    if (editing) {
      try {
        const parsedInput = JSON.parse(inputText) as Record<string, unknown>;
        const parsedVars = JSON.parse(varsText) as Record<string, unknown>;
        const parsedSteps = JSON.parse(stepsText) as Record<string, unknown>;
        if (containsSentinel(parsedInput) || containsSentinel(parsedVars) || containsSentinel(parsedSteps)) {
          toast.error('Remove redacted placeholder values before submitting overrides.');
          return;
        }
        overrides = { input: parsedInput, vars: parsedVars, steps: parsedSteps };
      } catch {
        toast.error('Overrides must be valid JSON.');
        return;
      }
    }

    setSubmitting(true);
    try {
      const targetNode = resumeNodeId && resumeNodeId !== data.current_node_id ? resumeNodeId : undefined;
      const result = await resumeTestRunWithVariables(runId, {
        resumeNodeId: targetNode ?? (isTerminal ? resumeNodeId || undefined : undefined),
        overrides,
      });
      toast.success(result.forked_from ? 'Forked new test run' : 'Resumed test run');
      onResumed?.(result);
      onOpenChange(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not resume test run');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="flex w-full flex-col gap-0 overflow-hidden p-0 sm:w-[540px] sm:max-w-none"
        data-testid="variable-inspector-drawer"
      >
        <SheetHeader className="border-b border-border px-5 py-4 pr-12">
          <SheetTitle className="flex items-center gap-2 text-base">
            <Bug className="h-4 w-4 text-primary" aria-hidden />
            Test Variable Inspector
          </SheetTitle>
          <SheetDescription>
            Inspect redacted context variables, pin step outputs as mocks, or {isTerminal ? 'fork a new test run' : 'resume from a step'}.
          </SheetDescription>
        </SheetHeader>

        <div className="flex items-center justify-between gap-2 border-b border-border px-5 py-2.5">
          <div className="flex gap-1" role="tablist">
            {(['input', 'vars', 'steps'] as TabKey[]).map((key) => (
              <Button
                key={key}
                type="button"
                size="sm"
                variant={tab === key ? 'secondary' : 'ghost'}
                onClick={() => setTab(key)}
                data-testid={`var-inspector-tab-${key}`}
              >
                {key === 'input' ? 'Input' : key === 'vars' ? 'Variables' : 'Step Outputs'}
              </Button>
            ))}
          </div>
          <div className="flex items-center gap-1.5">
            {canResumeOrFork && (
              <Button
                type="button"
                size="sm"
                variant={editing ? 'default' : 'outline'}
                onClick={() => setEditing((v) => !v)}
                data-testid="var-inspector-toggle-edit"
              >
                {editing ? 'Preview' : 'Edit Overrides'}
              </Button>
            )}
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              onClick={() => void loadVariables()}
              disabled={loading}
              aria-label="Refresh variables"
              data-testid="var-inspector-refresh"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            </Button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {loading && !data ? (
            <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading variables...
            </div>
          ) : error ? (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive" data-testid="var-inspector-error">
              {error}
            </div>
          ) : editing ? (
            <div className="space-y-3" data-testid="var-inspector-editor">
              <Label htmlFor="var-inspector-json-editor" className="text-xs font-medium text-muted-foreground">
                Editing {tab === 'input' ? 'Input' : tab === 'vars' ? 'Variables' : 'Step Outputs'} JSON
              </Label>
              <Textarea
                id="var-inspector-json-editor"
                rows={14}
                className="font-mono text-xs"
                value={tab === 'input' ? inputText : tab === 'vars' ? varsText : stepsText}
                onChange={(e) => {
                  const val = e.target.value;
                  if (tab === 'input') setInputText(val);
                  else if (tab === 'vars') setVarsText(val);
                  else setStepsText(val);
                }}
                data-testid="var-inspector-json-textarea"
              />
            </div>
          ) : (
            <div className="space-y-3">
              <Input
                placeholder="Filter keys or values..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                data-testid="var-inspector-search"
              />
              {filteredEntries.length === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground" data-testid="var-inspector-empty">
                  No {tab} entries recorded.
                </p>
              ) : (
                <div className="space-y-2.5" data-testid="var-inspector-entries">
                  {filteredEntries.map(([key, val]) => (
                    <div key={key} className="rounded-md border border-border bg-muted/20 p-3" data-testid={`var-inspector-entry-${key}`}>
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-foreground">
                          {tab === 'steps' && data?.node_labels?.[key] ? `${data.node_labels[key]} (${key})` : key}
                        </span>
                        {tab === 'steps' && onPinStepOutput && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="gap-1 px-2 text-xs"
                            onClick={() => onPinStepOutput(key, val)}
                            data-testid={`var-inspector-pin-${key}`}
                          >
                            <Pin className="h-3 w-3" /> Pin as mock
                          </Button>
                        )}
                      </div>
                      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-muted-foreground">
                        {typeof val === 'string' ? val : JSON.stringify(val, null, 2)}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {canResumeOrFork && data && (
          <div className="border-t border-border bg-background px-5 py-3.5" data-testid="var-inspector-footer">
            <div className="flex flex-wrap items-center gap-2">
              <div className="min-w-[180px] flex-1">
                <Label htmlFor="var-inspector-resume-node" className="sr-only">
                  Target step
                </Label>
                <Select
                  value={resumeNodeId || '__current__'}
                  onValueChange={(v) => setResumeNodeId(v === '__current__' ? (data.current_node_id ?? '') : v)}
                >
                  <SelectTrigger id="var-inspector-resume-node" data-testid="var-inspector-resume-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__current__">
                      {isTerminal ? 'From current step' : `Continue (${data.node_labels?.[data.current_node_id ?? ''] ?? data.current_node_id ?? 'current'})`}
                    </SelectItem>
                    {Object.entries(data.node_labels ?? {}).map(([nid, label]) => (
                      <SelectItem key={nid} value={nid}>
                        {isTerminal ? `Start from: ${label}` : `Rewind to: ${label}`}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <Button
                type="button"
                size="sm"
                className="gap-1.5"
                disabled={submitting || loading}
                onClick={() => void handleResumeOrFork()}
                data-testid="var-inspector-resume-btn"
              >
                {submitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : isTerminal ? (
                  <GitFork className="h-3.5 w-3.5" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                {isTerminal ? 'Fork & Re-run Test' : 'Resume Run'}
              </Button>
            </div>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
