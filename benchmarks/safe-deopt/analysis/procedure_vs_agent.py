#!/usr/bin/env python3
"""Procedure-recovery (C4/C4+G/C5/C6) vs full-LLM-agent (C1) cost/token/safety analysis.

Reads results/runs.jsonl (+ the runs.mock.openai*.jsonl files, which are checked but are
currently empty -- see note below), filters to tokens_are_real_accounting == True, and
emits reproducible tables to stdout and analysis/procedure_vs_agent_findings.json.

IMPORTANT SCOPE NOTE (read run_experiment.py's run_cell before trusting any number here):
For C4/C4+G/C5/C6, wall_start is set once per cell, BEFORE the single (already-seeded)
faulted write-B attempt and BEFORE the recovery call -- there is no separate, real
"deterministic procedure execution" phase with its own wall-clock/token/cost cost recorded
anywhere in this schema, because the "Procedure" up through write A is pre-seeded in-memory
Python object construction (WORKLOAD_BUILDERS), not an instrumented external process. So:
  - input_tokens / output_tokens / handoff_tokens / cost_usd are summed ONLY over
    log_entries with kind == "model_step" -- i.e. ONLY the LLM recovery portion. There is no
    token/cost cost anywhere for the deterministic part, by construction (it is simulated,
    not a real tool subprocess), not because a field was dropped.
  - wall_time_seconds DOES include the (sub-millisecond, in-memory) deterministic setup and
    fault-injection call, so it is not a pure "LLM decode time" number, but that deterministic
    slice is negligible compared to LLM_call time; it is NOT a real external-tool wall-clock
    time and should not be read as one.
  - C1's row, by contrast, is genuinely a full-task cost: C1 performs write A AND write B
    (and any recovery) itself as real tool calls inside its own LLM loop (see _run_c1_cell),
    so C1's input_tokens/output_tokens/cost_usd cover strictly more task-work than a
    C4/C4+G/C5/C6 row's recovery-only figures. Comparing them head-to-head is comparing
    "cost of the whole task" to "cost of only the fault-recovery tail of the task" -- this
    script computes the numbers plainly and the findings doc flags this explicitly rather
    than let a raw percentage imply an apples-to-apples saving.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"

OPENAI_MOCK_FILES = [
    RESULTS / "runs.mock.openaiC1.jsonl",
    RESULTS / "runs.mock.openaiC4.jsonl",
    RESULTS / "runs.mock.openaiC4G.jsonl",
    RESULTS / "runs.mock.openaiC5.jsonl",
    RESULTS / "runs.mock.openaiC6.jsonl",
]

CONTROL_FAULT = "F0"  # faults.py: F0 is the no-fault / control case (ObservedResult(ok=True, fault_id="F0"))

CONDITIONS = ["C1", "C4", "C4+G", "C5", "C6"]


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def load_real_rows() -> tuple[list[dict], dict]:
    provenance = {}
    rows = load_jsonl(RESULTS / "runs.jsonl")
    provenance["runs.jsonl_total_rows"] = len(rows)
    extra = 0
    for p in OPENAI_MOCK_FILES:
        r = load_jsonl(p)
        extra += len(r)
        rows.extend(r)
    provenance["openai_mock_files_total_rows"] = extra
    provenance["openai_mock_files_note"] = (
        "All 5 runs.mock.openai*.jsonl files are present but 0 bytes as of this analysis run "
        "-- the gpt-4o-mini real-accounted rows already live inside runs.jsonl (600 of the "
        "3600 rows have tokens_are_real_accounting=true and model_id in "
        "{gpt-4o-mini-2024-07-18, gpt-4o-mini}), so no additional real rows were found in the "
        "openai mock files."
    )
    real_rows = [r for r in rows if r.get("tokens_are_real_accounting") is True]
    provenance["real_accounted_rows"] = len(real_rows)
    provenance["non_real_rows_dropped"] = len(rows) - len(real_rows)
    provenance["model_id_counts_real"] = dict(Counter(r["model_id"] for r in real_rows))
    provenance["condition_counts_real"] = dict(Counter(r["condition"] for r in real_rows))
    provenance["pricing_model_key_is_derived_not_provider_billed"] = (
        "cost_usd is computed by run_experiment.py via compute_model_step_cost_usd() against "
        "the static MODEL_PRICING_USD_PER_MILLION_TOKENS table (a hardcoded $/M-token price "
        "list dated 2026-09-22/2026-09-23 in recovery_harness.py), multiplied against the "
        "provider's OWN reported token usage. It is a price-table lookup applied to real "
        "provider-reported token counts, NOT a cost figure returned directly by the provider's "
        "billing API. Treat cost_usd as 'real tokens x static price table', not 'provider-"
        "invoiced dollars'."
    )
    return real_rows, provenance


def model_family(model_id: str) -> str:
    if model_id.startswith("gemini"):
        return "gemini-3.5-flash-lite"
    if model_id.startswith("gpt-4o-mini"):
        return "gpt-4o-mini (mixed version strings)"
    return model_id


def cell_key(r: dict) -> tuple:
    return (r["workload"], r["fault"], r["tool_guarantee"])


def split_key(r: dict) -> str:
    return "fault_free" if r["fault"] == CONTROL_FAULT else "recovery"


def match_cells(rows: list[dict], model_id: str) -> tuple[dict, list, dict]:
    by_cell: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        if r["model_id"] != model_id:
            continue
        by_cell[cell_key(r)][r["condition"]] = r

    matched = {}
    dropped = []
    for ck, by_cond in by_cell.items():
        present = set(by_cond.keys())
        if present >= set(CONDITIONS):
            matched[ck] = {c: by_cond[c] for c in CONDITIONS}
        else:
            dropped.append({"cell": ck, "present_conditions": sorted(present), "missing": sorted(set(CONDITIONS) - present)})

    summary = {
        "model_id": model_id,
        "total_cells_seen": len(by_cell),
        "matched_cells": len(matched),
        "dropped_cells": len(dropped),
    }
    return matched, dropped, summary


def safe_mean(xs):
    xs = list(xs)
    return statistics.mean(xs) if xs else None


def group_metrics(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    m = {"n": n}
    for field in ("input_tokens", "output_tokens", "handoff_tokens", "tool_calls", "wall_time_seconds", "cost_usd"):
        vals = [r[field] for r in rows]
        m[f"mean_{field}"] = safe_mean(vals)
        m[f"total_{field}"] = sum(vals)
    for rate_field in ("task_completed", "escalated", "unsafe_retries", "duplicate_write_occurred", "authorization_violations"):
        vals = [1 if r[rate_field] else 0 for r in rows]
        m[f"rate_{rate_field}"] = sum(vals) / n
    completed = [r for r in rows if r["task_completed"]]
    total_cost = sum(r["cost_usd"] for r in rows)
    if completed:
        m["cost_per_successful_completion_usd"] = total_cost / len(completed)
    else:
        m["cost_per_successful_completion_usd"] = None
        m["cost_per_successful_completion_note"] = "ZERO successful completions in this group -- cost-per-completion is undefined, not 0."
    m["reasoning_tokens_field_present"] = False
    m["cached_tokens_field_present_in_row_schema"] = False
    m["cached_tokens_note"] = (
        "cached_tokens IS tracked per model_step LogEntry inside the transcript JSON "
        "(e.cached_tokens) and used internally for cost computation, but it is NOT one of "
        "the fields persisted into the runs.jsonl row -- so a per-condition cached-token mean "
        "cannot be computed from runs.jsonl alone without re-reading every transcript file."
    )
    return m


def build_report():
    real_rows, provenance = load_real_rows()

    model_ids_present = sorted(set(r["model_id"] for r in real_rows))
    per_model_findings = {}
    all_dropped = {}
    for model_id in model_ids_present:
        matched, dropped, summary = match_cells(real_rows, model_id)
        all_dropped[model_id] = {"summary": summary, "dropped": dropped}
        if not matched:
            per_model_findings[model_id] = {"note": "no fully-matched cells across all 5 conditions for this model_id", **summary}
            continue

        fault_free_by_cond = defaultdict(list)
        recovery_by_cond = defaultdict(list)
        for ck, by_cond in matched.items():
            for cond in CONDITIONS:
                r = by_cond[cond]
                (fault_free_by_cond if split_key(r) == "fault_free" else recovery_by_cond)[cond].append(r)

        table = {"matched_cells": len(matched), "fault_free": {}, "recovery": {}}
        for cond in CONDITIONS:
            table["fault_free"][cond] = group_metrics(fault_free_by_cond[cond])
            table["recovery"][cond] = group_metrics(recovery_by_cond[cond])

        diffs = {"fault_free": {}, "recovery": {}}
        for split_name, by_cond in (("fault_free", table["fault_free"]), ("recovery", table["recovery"])):
            c1 = by_cond["C1"]
            for cond in ("C4", "C4+G", "C5", "C6"):
                other = by_cond[cond]
                d = {}
                for field in ("mean_input_tokens", "mean_output_tokens", "mean_handoff_tokens", "mean_tool_calls", "mean_wall_time_seconds", "mean_cost_usd"):
                    c1v = c1.get(field)
                    ov = other.get(field)
                    if c1v is None or ov is None:
                        d[field] = {"c1": c1v, "other": ov, "pct_diff": None}
                    elif c1v == 0:
                        d[field] = {"c1": c1v, "other": ov, "pct_diff": None, "note": "c1 baseline is 0, pct undefined"}
                    else:
                        d[field] = {"c1": c1v, "other": ov, "pct_diff": round(100.0 * (ov - c1v) / c1v, 1)}
                diffs[split_name][cond] = d

        per_model_findings[model_id] = {
            "matched_cells": len(matched),
            "table": table,
            "pct_diff_vs_C1": diffs,
        }

    return {
        "provenance": provenance,
        "control_fault_id": CONTROL_FAULT,
        "per_model": per_model_findings,
        "dropped_cells": all_dropped,
    }


def main():
    report = build_report()
    out_path = HERE / "procedure_vs_agent_findings.json"
    out_path.write_text(json.dumps(report, indent=2, default=str))
    print(f"wrote {out_path}")
    print(json.dumps(report["provenance"], indent=2))
    for model_id, f in report["per_model"].items():
        print("=" * 80)
        print(model_id, "matched_cells=", f.get("matched_cells"))


if __name__ == "__main__":
    main()
