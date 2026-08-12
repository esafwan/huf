import { useEffect, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { ContextBar } from '@/components/ui/context-bar';
import { getLatestAgentRunId } from '@/services/chatApi';
import { getRunContextMetrics } from '@/services/runContextMetricsApi';
import type { RunContextMetricsResponse, SegmentTokens } from '@/types/runContextMetrics.types';

interface ChatContextMeterProps {
  chatId: string;
}

const SEGMENT_ROWS: Array<{ key: keyof SegmentTokens; label: string; color: string }> = [
  { key: 'system', label: 'System prompt', color: 'bg-slate-500' },
  { key: 'tools', label: 'Tools', color: 'bg-indigo-500' },
  { key: 'knowledge', label: 'Knowledge', color: 'bg-emerald-500' },
  { key: 'history', label: 'Messages', color: 'bg-amber-500' },
  { key: 'message', label: 'Latest message', color: 'bg-rose-500' },
];

function formatTokens(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k`;
  return String(n);
}

const EMPTY_SEGMENTS: SegmentTokens = {
  system: null,
  tools: null,
  knowledge: null,
  history: null,
  message: null,
};

/**
 * Chat-header context window meter. Reads the most recent agent turn's
 * segment breakdown (already computed server-side by
 * agent_run_context_api.get_run_context_metrics) and renders it the way
 * Claude's context-window panel does: a composition bar plus a per-segment
 * legend with token counts, percentages, and free space.
 */
export function ChatContextMeter({ chatId }: ChatContextMeterProps) {
  const [runId, setRunId] = useState<string | undefined>(undefined);
  const [metrics, setMetrics] = useState<RunContextMetricsResponse | null>(null);
  const [metricsLoading, setMetricsLoading] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setMetrics(null);
    setRunId(undefined);

    if (!chatId) return;

    (async () => {
      const latest = await getLatestAgentRunId(chatId);
      if (!cancelled) setRunId(latest);
    })();

    return () => {
      cancelled = true;
    };
  }, [chatId]);

  // Refetch whenever the popover opens, so the panel reflects the most
  // recent turn even if it landed after the header last polled runId.
  useEffect(() => {
    if (!open || !chatId) return;
    let cancelled = false;
    setMetricsLoading(true);

    (async () => {
      const latest = await getLatestAgentRunId(chatId);
      if (cancelled || !latest) {
        if (!cancelled) setMetricsLoading(false);
        return;
      }
      setRunId(latest);
      const data = await getRunContextMetrics(latest);
      if (!cancelled) {
        setMetrics(data);
        setMetricsLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [open, chatId]);

  if (!runId) return null;

  const segments = metrics?.segment_tokens;
  const total = metrics?.context_window ?? 200000;
  const known = segments
    ? SEGMENT_ROWS.reduce((sum, { key }) => sum + (segments[key] ?? 0), 0)
    : 0;
  const freeSpace = Math.max(total - known, 0);
  const usedPct = total > 0 ? Math.min((known / total) * 100, 100) : 0;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="hidden sm:flex items-center gap-1.5 rounded-md border border-line px-2 py-1 text-xs text-steel hover:text-ink hover:bg-muted transition-colors"
          title="Context window usage"
        >
          <span className="w-16">
            <ContextBar segments={segments ?? EMPTY_SEGMENTS} total={total} size="sm" />
          </span>
          <span className="tabular-nums">{usedPct.toFixed(0)}%</span>
          <ChevronDown className="w-3 h-3" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80">
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-ink">Context window</span>
            <span className="text-xs text-steel tabular-nums">
              {formatTokens(known)} / {formatTokens(total)}
            </span>
          </div>

          {!segments ? (
            <p className="text-xs text-steel">
              {metricsLoading ? 'Loading context breakdown…' : 'Context breakdown unavailable for this turn.'}
            </p>
          ) : (
            <>
              <ContextBar segments={segments} total={total} size="md" />
              <div className="space-y-1.5">
                {SEGMENT_ROWS.map(({ key, label, color }) => {
                  const value = segments[key];
                  if (value === null || value === undefined) {
                    return (
                      <div key={key} className="flex items-center justify-between text-xs">
                        <span className="flex items-center gap-2 text-steel">
                          <span className={`w-2 h-2 rounded-full ${color} opacity-30`} />
                          {label}
                        </span>
                        <span className="text-steel">Unavailable</span>
                      </div>
                    );
                  }
                  const pct = total > 0 ? (value / total) * 100 : 0;
                  return (
                    <div key={key} className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-2 text-steel">
                        <span className={`w-2 h-2 rounded-full ${color}`} />
                        {label}
                      </span>
                      <span className="text-ink tabular-nums">
                        {formatTokens(value)} &middot; {pct.toFixed(1)}%
                      </span>
                    </div>
                  );
                })}
                <div className="flex items-center justify-between text-xs pt-1 border-t border-line">
                  <span className="flex items-center gap-2 text-steel">
                    <span className="w-2 h-2 rounded-full border border-line" />
                    Free space
                  </span>
                  <span className="text-ink tabular-nums">
                    {formatTokens(freeSpace)} &middot; {(100 - usedPct).toFixed(1)}%
                  </span>
                </div>
              </div>
              {typeof metrics?.metrics.cache_read_share === 'number' && (
                <div className="text-xs text-steel pt-1 border-t border-line">
                  Cache read share: {(metrics.metrics.cache_read_share * 100).toFixed(0)}%
                </div>
              )}
            </>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
