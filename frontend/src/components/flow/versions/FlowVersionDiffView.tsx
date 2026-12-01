import type { CompareFlowVersionsResponse } from '@/types/flowVersion.types';

interface FlowVersionDiffViewProps {
  comparison: CompareFlowVersionsResponse;
}

function formatVal(val: unknown): string {
  if (val === null || val === undefined) return '—';
  if (typeof val === 'string') return val;
  return JSON.stringify(val);
}

export function FlowVersionDiffView({ comparison }: FlowVersionDiffViewProps) {
  const { from_version, to_version, diff } = comparison;
  const { summary } = diff;
  const targetLabel = to_version === 'draft' ? 'Current draft' : `v${to_version}`;

  return (
    <div className="grid gap-3 rounded-lg border border-border bg-muted/30 p-3 text-sm" data-testid="flow-version-diff">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-foreground">
          Comparing v{from_version} &rarr; {targetLabel}
        </span>
        {summary.identical && (
          <span className="rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">No changes</span>
        )}
      </div>

      {!summary.identical && (
        <div className="flex flex-wrap gap-1.5 text-xs">
          {summary.nodes_added > 0 && (
            <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-700 dark:text-emerald-300">
              +{summary.nodes_added} added
            </span>
          )}
          {summary.nodes_removed > 0 && (
            <span className="rounded bg-destructive/15 px-2 py-0.5 text-destructive">
              -{summary.nodes_removed} removed
            </span>
          )}
          {summary.nodes_modified > 0 && (
            <span className="rounded bg-amber-500/15 px-2 py-0.5 text-amber-700 dark:text-amber-300">
              ~{summary.nodes_modified} modified
            </span>
          )}
          {(summary.edges_added > 0 || summary.edges_removed > 0) && (
            <span className="rounded bg-muted px-2 py-0.5 text-muted-foreground">
              {summary.edges_added + summary.edges_removed} edge changes
            </span>
          )}
          {summary.layout_only_changes > 0 && (
            <span className="rounded bg-muted px-2 py-0.5 text-muted-foreground">
              {summary.layout_only_changes} layout moved
            </span>
          )}
        </div>
      )}

      {diff.nodes_added.length > 0 && (
        <div className="grid gap-1">
          <div className="text-xs font-medium text-muted-foreground">Added steps</div>
          <ul className="grid gap-1">
            {diff.nodes_added.map((n) => (
              <li key={n.id} className="rounded bg-emerald-500/10 px-2 py-1 text-xs">
                + <strong>{n.label || n.id}</strong> <span className="text-muted-foreground">({n.type})</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {diff.nodes_removed.length > 0 && (
        <div className="grid gap-1">
          <div className="text-xs font-medium text-muted-foreground">Removed steps</div>
          <ul className="grid gap-1">
            {diff.nodes_removed.map((n) => (
              <li key={n.id} className="rounded bg-destructive/10 px-2 py-1 text-xs">
                - <strong>{n.label || n.id}</strong> <span className="text-muted-foreground">({n.type})</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {diff.nodes_modified.length > 0 && (
        <div className="grid gap-1.5">
          <div className="text-xs font-medium text-muted-foreground">Modified steps</div>
          {diff.nodes_modified.map((n) => (
            <div key={n.id} className="grid gap-1 rounded border border-border/60 bg-background p-2 text-xs">
              <div className="font-medium text-foreground">
                {n.label || n.id} <span className="font-normal text-muted-foreground">({n.type})</span>
              </div>
              {n.changes.map((c) => (
                <div key={c.field} className="grid gap-0.5 pl-2">
                  <span className="font-mono text-xs text-muted-foreground">{c.field}</span>
                  <div className="flex flex-wrap gap-2">
                    <span className="text-destructive line-through">{formatVal(c.before)}</span>
                    <span className="text-emerald-700 dark:text-emerald-300">{formatVal(c.after)}</span>
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}

      {(diff.edges_added.length > 0 || diff.edges_removed.length > 0) && (
        <div className="grid gap-1">
          <div className="text-xs font-medium text-muted-foreground">Connection changes</div>
          <ul className="grid gap-1 text-xs">
            {diff.edges_added.map((e, i) => (
              <li key={`ea-${i}`} className="text-emerald-700 dark:text-emerald-300">
                + {e.from_id}.{e.pointer} &rarr; {e.to_id}
              </li>
            ))}
            {diff.edges_removed.map((e, i) => (
              <li key={`er-${i}`} className="text-destructive">
                - {e.from_id}.{e.pointer} &rarr; {e.to_id}
              </li>
            ))}
          </ul>
        </div>
      )}

      {diff.truncated && (
        <p className="text-xs text-muted-foreground">Some additional differences were truncated.</p>
      )}
    </div>
  );
}
