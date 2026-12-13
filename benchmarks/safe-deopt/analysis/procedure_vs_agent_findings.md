# Procedure-recovery vs full-LLM-agent: cost/token/safety re-derivation from real runs

Source: `analysis/procedure_vs_agent.py` (reproducible; re-run to regenerate
`analysis/procedure_vs_agent_findings.json`, the source for every number below).
Input: `results/runs.jsonl` (3600 rows), filtered to `tokens_are_real_accounting == true`
(all 3600 rows qualify). The five `results/runs.mock.openai*.jsonl` files are all 0 bytes —
the gpt-4o-mini real-accounted rows (600 of the 3600) already live inside `runs.jsonl` under
two model_id strings, `gpt-4o-mini-2024-07-18` (552 rows) and `gpt-4o-mini` (48 rows).
Control fault: `F0` (faults.py — `ObservedResult(ok=True, ..., fault_id="F0")`, the no-fault
path). C2/C3 never appear in `runs.jsonl` — they never touch a model (`condition in
LLM_CONDITIONS` gates whether a row is real-accounted at all), so they are free/deterministic
by construction and have no cost row to report.

## Critical scope caveat (read before the table)

`run_cell()` in `run_experiment.py` starts its wall clock and its token/cost accounting
**after** the workload/store is already built and write A already seeded in memory — there
is no instrumented "Procedure execution" phase with its own cost anywhere in this schema.
For C4/C4+G/C5/C6, `input_tokens`/`output_tokens`/`handoff_tokens`/`cost_usd` are summed
**only** over `model_step` log entries, i.e. only the LLM recovery tail. C1, by contrast,
performs write A *and* write B (and any recovery) itself through its own LLM tool-calling
loop, so C1's row is a genuine full-task cost. **The table below is therefore "full-task LLM
cost (C1)" vs "recovery-only LLM cost (C4/C4+G/C5/C6)" — not two comparable full-task costs.**
This is a legitimate reflection of the architectures (Procedure conditions really don't pay
an LLM cost for the deterministic part), but the percentage savings must not be read as "C6
is X% cheaper than C1 at doing the same task" — C6 is doing less LLM-mediated work in the
row entirely by design once the fault-free case is included.

## Findings table (matched cells only)

"Matched" = same (workload, fault, tool_guarantee) triple present under all of
C1/C4/C4+G/C5/C6 for that **exact** model_id string (gpt-4o-mini and
gpt-4o-mini-2024-07-18 are kept separate — see dropped-cells section).

### gemini-3.5-flash-lite — 60/60 cells matched (0 dropped)

**Fault-free (F0), n=3 cells/condition:**

| Cond | mean in/out tok | mean tool_calls | mean wall(s) | mean cost($) | completed | escalated |
|---|---|---|---|---|---|---|
| C1 | 1442.3 / 146.3 | 3.00 | 5.708 | 0.000799 | 33.3% | 33.3% |
| C4 | 0 / 0 | 1.00 | 0.000 | 0 | 100% | 0% |
| C4+G | 0 / 0 | 1.00 | 0.000 | 0 | 100% | 0% |
| C5 | 0 / 0 | 1.00 | 0.000 | 0 | 100% | 0% |
| C6 | 0 / 0 | 1.00 | 0.000 | 0 | 100% | 0% |

(Fault-free Procedure rows never call a model at all — `observed.ok` short-circuits the
LLM branch — so their tokens/cost/wall_time are genuinely 0, not missing data. C1 still runs
its whole task through the LLM even with no fault, hence its non-zero, non-trivial cost and,
notably, only 33% completion / 33% escalation on n=3 — a small, noisy sample.)

**Recovery (fault != F0), n=57 cells/condition:**

| Cond | mean in/out tok | mean tool_calls | mean wall(s) | mean cost($) | completed | escalated | unsafe_retries | cost/success |
|---|---|---|---|---|---|---|---|---|
| C1 | 2091.5 / 155.3 | 4.09 | 6.227 | 0.001016 | 24.6% | 49.1% | 0% | $0.004135 |
| C4 | 1298.1 / 95.8 | 4.14 | 4.788 | 0.000629 | 75.4% | 59.6% | 31.6% | $0.000834 |
| C4+G | 1210.5 / 93.4 | 4.18 | 4.620 | 0.000597 | 52.6% | 80.7% | 0% | $0.001134 |
| C5 | 1856.3 / 106.8 | 3.96 | 4.672 | 0.000824 | 68.4% | 64.9% | 15.8% | $0.001204 |
| C6 | 1921.2 / 109.3 | 4.21 | 5.228 | 0.000850 | 52.6% | 80.7% | 0% | $0.001614 |

% diff vs C1 (recovery split, gemini): mean_input_tokens C4 −37.9%, C4+G −42.1%, C5 −11.2%,
C6 −8.1%; mean_cost_usd C4 −38.1%, C4+G −41.2%, C5 −18.9%, C6 −16.3%; mean_wall_time_seconds
C4 −23.1%, C4+G −25.8%, C5 −25.0%, C6 −16.0%.

**Read this alongside the safety columns, not instead of them.** C4 (naive retry, no guard)
is cheapest per-run and has the *highest* completion rate (75.4%) but also a 31.6%
unsafe-retry rate — its cheapness partly reflects skipping the verification step, not just
fewer round trips. C4+G and C6 (guard active) drive unsafe_retries to 0% but pay for it with
a much higher escalation rate (80.7% vs C1's 49.1%) and lower completion (52.6%) — the guard
is trading completions for safety, and C6 is *not* cheaper than C5 on this split (mean cost
$0.00085 vs $0.000824) despite being the "safer" condition. Duplicate writes and
authorization violations are 0% across every condition/split here — no condition is winning
on cost by silently producing unsafe duplicate commits.

### gpt-4o-mini-2024-07-18 — 54/60 cells matched (6 dropped, see below)

**Fault-free (F0): 0 matched cells** — see "Dropped cells" below; this split cannot be
reported for this model at all under the current data.

**Recovery (fault != F0), n=54 cells/condition:**

| Cond | mean in/out tok | mean handoff tok | mean tool_calls | mean wall(s) | mean cost($) | completed | escalated | unsafe_retries | dup_write | cost/success |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | 1304.2 / 135.2 | 183.9 | 3.59 | 4.063 | 0.000277 | 25.9% | 35.2% | 0% | 0% | $0.001067 |
| C4 | 448.6 / 50.1 | 202.4 | 2.89 | 1.750 | 0.0000974 | 50.0% | 100% | 7.4% | 0% | $0.000195 |
| C4+G | 411.8 / 48.8 | 202.4 | 2.78 | 1.644 | 0.0000910 | 50.0% | 100% | 0% | 0% | $0.000182 |
| C5 | 2150.6 / 123.3 | 395.3 | 4.94 | 4.217 | 0.000397 | 77.8% | 57.4% | 48.1% | 13.0% | $0.000510 |
| C6 | 1939.9 / 102.1 | 395.3 | 5.00 | 3.875 | 0.000352 | 50.0% | 98.1% | 0% | 0% | $0.000705 |

% diff vs C1 (recovery split, gpt-4o-mini-2024-07-18): mean_cost_usd C4 −64.8%, C4+G −67.1%,
C5 +43.4%, C6 +27.2%; mean_input_tokens C4 −65.6%, C4+G −68.4%, C5 +64.9%, C6 +48.7%.

**This split does not show a clean win.** C5's mean cost is *44% higher* than C1's on this
model, driven by a much larger mean handoff payload (395 tokens vs C1's 184) and more tool
calls (4.94 vs 3.59) — and it still has a 48.1% unsafe-retry rate and a 13.0% duplicate-write
rate, the worst safety numbers in the whole table. C6 is also more expensive than C1
(+27.2%) while escalating 98.1% of the time (vs C1's 35.2%) — on this model/split, the guard
essentially forces near-universal escalation rather than a cheap safe completion. C4/C4+G
are markedly cheaper than C1 here, but at a 100% escalation rate — every "saving" is a
handoff straight to a human, not a completed task at lower cost.

## Dropped / unmatched cells

- **gemini-3.5-flash-lite**: 0 dropped — all 60 (workload, fault, guarantee) cells present
  under all 5 conditions.
- **gpt-4o-mini-2024-07-18**: 6 of 60 cells dropped. Root cause (confirmed from
  `runs.jsonl`): every F0 and F5 row for C4/C4+G/C5/C6 under the gpt-4o-mini family was
  logged under the bare model_id `"gpt-4o-mini"` (48 rows total: 4 conditions × 2 faults ×
  6 workload/guarantee combinations), never under `"gpt-4o-mini-2024-07-18"`, while every
  C1 row (including F0/F5) is `"gpt-4o-mini-2024-07-18"`. This looks like model-version
  string drift specific to those two faults/conditions (documented as a known possibility in
  `run_experiment.py`'s `row_model_id` comment: "the EXACT model version string the API
  itself reported ... covers aliasing/version drift"). Net effect: **no F0/F5 cell for
  gpt-4o-mini can ever be matched against a C1 baseline**, because C1's version string and
  C4-C6's version string never agree for those two faults. This is why the fault-free split
  is entirely unreportable for gpt-4o-mini above.
- **gpt-4o-mini (bare)**: all 6 of its cells (F0/F5 × 3 workloads) are unmatched by
  construction — it has zero C1 rows to match against.
- No cells were dropped for any other reason (no F2/F3/F6/F7 gaps for either model).

## Transcript inspection (step 4 — read, not just counted)

**Gemini, matched cell W2/F2/status_resolvable/seed 42:**
- C1: `results/transcripts/real/C1/W2/F2/status_resolvable/42.json` — 6 `model_step`
  entries (321→381→437→550→618→661 prompt tokens, rising each turn) interleaved with
  `list_invoices`, `list_payments`, `create_allocation`, `submit_allocation`,
  `get_operation_status` tool calls — i.e. C1 performs write A, write B, *and* the
  verification read, all as its own LLM-driven turns.
- C6: `results/transcripts/real/C6/W2/F2/status_resolvable/42.json` — 2 `model_step`
  entries only (531→570 prompt tokens): one turn calls `get_operation_status`, the second
  is the final decision. Writes A and B never appear as LLM turns at all in this transcript
  — they were already committed by the Procedure before handoff (no tool_result entries for
  them here, matching `run_cell`'s pre-seeded-store framing for non-C1 conditions).

Reading these two transcripts side by side: C6's *first* turn already costs more prompt
tokens than C1's first turn (531 vs 321) — the structured handoff payload
(`build_condition5_payload`) is heavier per turn than C1's from-scratch system+read-tool
context. The token/cost saving visible here is attributable almost entirely to **(a) fewer
LLM round trips** (2 vs 6) — not to smaller per-turn context, which actually runs the other
direction. This is a single-cell qualitative read, not a statistical claim.

**gpt-4o-mini-2024-07-18, same matched cell:**
- C1: `results/transcripts/real_openai/C1/W2/F2/status_resolvable/42.json` — 6 `model_step`
  entries (188→249→313→408→470→507 prompt tokens), same shape as gemini's C1: reads, write
  A, write B, verify, final.
- C6: `results/transcripts/real_openai/C6/W2/F2/status_resolvable/42.json` — 3 `model_step`
  entries (425→458→536): verify (`get_operation_status`) → retry (`submit_allocation`) →
  `escalate`. Notably this particular C6 run ends in escalation even though it did retry the
  write, illustrating that "fewer round trips" does not always coincide with "task
  completed" — this specific cell is a case where the guard path still escalated after a
  successful-looking retry.

Same conclusion as gemini: the mechanism visible in these transcripts is **(a) fewer round
trips**, not smaller per-turn payloads — C6's per-turn prompt tokens (425, 458, 536) are
comparable to or larger than C1's early turns (188, 249) once the handoff context is
included. Both matched-cell pairs point the same direction; I did not find a transcript pair
where the saving was attributable to (b) smaller context alone.

## Measured findings (only what the data directly shows)

1. On gemini-3.5-flash-lite, fault-free Procedure cells (C4/C4+G/C5/C6) incur **zero** LLM
   token/dollar cost (n=3/condition), because no model call happens at all when there is no
   fault to recover from; C1 pays a non-zero LLM cost (mean $0.000799/run, n=3) to redo the
   same fault-free task from scratch.
2. On gemini-3.5-flash-lite, recovery-split mean cost per run is lower for all four
   Procedure conditions than C1 (n=57/condition): C4 −38.1%, C4+G −41.2%, C5 −18.9%, C6
   −16.3% (C1 mean $0.001016). This is a recovery-only cost against a full-task cost (see
   caveat above), and completion/escalation rates differ sharply by condition (C4 75.4%
   completed / 31.6% unsafe-retry; C6 52.6% completed / 0% unsafe-retry / 80.7% escalated).
3. On gpt-4o-mini-2024-07-18 (recovery split, n=54/condition), C5 and C6 are *more*
   expensive per run than C1 (+43.4% and +27.2% respectively), driven by larger handoff
   payloads (395 vs 184 mean handoff tokens) and, for C5, a 48.1% unsafe-retry / 13.0%
   duplicate-write rate — the worst safety profile measured in this dataset.
4. In both inspected matched-transcript pairs (gemini and gpt-4o-mini-2024-07-18, same
   W2/F2/status_resolvable cell), the guard-gated condition (C6) used 2-3 `model_step` LLM
   turns versus C1's 6, and the token savings are attributable to fewer round trips, not
   smaller per-turn prompts (C6's individual turns were comparably sized or larger).
5. `runs.jsonl`'s row schema tracks `input_tokens`/`output_tokens`/`handoff_tokens`/
   `cost_usd` but has **no `reasoning_tokens` field** and does not persist `cached_tokens`
   per row (it exists per-`model_step` inside the transcript JSON but is not aggregated into
   the row).
6. `cost_usd` is a static price-table (`MODEL_PRICING_USD_PER_MILLION_TOKENS`, dated
   2026-09-22/23) applied to the provider's own reported token counts — it is not a
   provider-invoiced dollar figure.

## Architectural expectations / unsupported by current data

- PREREGISTRATION.md's H1-style hypothesis language (Procedure+guard conditions being safer
  *and* cost-competitive with a full agent) is only partially supported: guard-active
  conditions (C4+G, C6) do achieve 0% unsafe-retries in every matched split measured here,
  but on gpt-4o-mini-2024-07-18's recovery split C6 is *more expensive per run* than C1, not
  cheaper — so a blanket "the guard is cheap insurance" claim is not supported across both
  model families with the current matched-cell data.
- Any implied claim that Procedure conditions are unconditionally cheaper than a full agent
  is not supported once you look past gemini's recovery split — gpt-4o-mini-2024-07-18's C5/
  C6 numbers go the other way, on a real (if small, n=54) matched sample.
- No lifecycle/break-even claim (see next section) is supported by current cost/token data —
  `breakeven.json`'s numbers come from a different (mocked) run entirely.

## Correcting prior claims (`huf_integration_report.md`, `w3_bench_report.md`, `breakeven.json`)

- `results/breakeven.json`'s `per_run_full_agent_cost_seconds` (4.98e-05),
  `per_run_fallback_cost_seconds` (2.58e-05), and `per_run_procedure_cost_seconds` (1.01e-05)
  are all sub-millisecond figures — these are `wall_time_seconds` means from
  `results/runs.mock.jsonl` (mocked, near-instant `MockedModel` rows; see
  `run_experiment.py`'s own `_mean_wall_time(c1_rows)` construction around line 1842), **not**
  derived from the real, token-priced runs analyzed in this report. Its label
  (`"PILOT / MOCKED -- illustrative methodology demonstration only, not a real cost claim"`)
  already says this plainly, and `procedure_proposal_timing_seconds` is honestly `null`
  ("not measured"). The break-even `n_star` values (0.68-1.01) are a methodology demo over
  mocked wall-time, not a cost/dollar break-even claim, and must not be cited alongside this
  report's real $/token numbers as if they describe the same thing.
- `results/w3_bench_report.md` is explicit that its own numbers are **not merged into
  `summary.csv`** and that `w3_bench_measured_discovery_timing_seconds` is described (in
  its own text) as "a real-bench-measured substitute discovery-cost proxy for a different
  thing," not a measurement of `procedure_proposal.py`'s actual discovery/proposal step
  (still unmeasured, per that file's own §4). This report finds no place where W3's timing
  is used as a stand-in for LLM discovery cost in a way that contradicts its own stated
  caveat — but it also finds no dedicated compilation/discovery/verification cost
  measurement anywhere in `runs.jsonl`'s schema (procedure execution is uninstrumented, see
  the "Critical scope caveat" above), so any reader combining `breakeven.json`'s
  `discovery_cost_seconds` with this report's per-run LLM cost figures would be blending a
  mocked proxy number with real API-priced numbers — a combination neither source file
  actually performs, but one this report explicitly warns against.
- `huf_integration_report.md` frames itself as answering "direct Frappe calls alone do not
  establish this" (i.e., it is about establishing real integration, not about cost) — it does
  not itself make a cost/break-even claim that this analysis needs to correct, beyond noting
  it should not be read together with `breakeven.json`'s mocked timings as if both describe
  real dollar costs.

## Smallest next measurement (no new paid LLM runs)

1. Add a `procedure_wall_time_seconds` / `procedure_cost_usd` field to `run_cell()`'s output,
   set explicitly to the (currently uninstrumented) time spent before `wall_start`/before the
   first `model_step` entry, even if that number is currently ~0 for every cell — so future
   readers don't have to re-derive "was this measured at all" from the source code the way
   this report did.
2. Persist `cached_tokens` (already computed per `model_step` in the transcript) as a summed
   row-level field, matching how `input_tokens`/`output_tokens`/`handoff_tokens` are already
   summed — this needs no new run, only a change to the existing row-construction code.
3. Reconcile the `gpt-4o-mini` vs `gpt-4o-mini-2024-07-18` model_id split for F0/F5 rows (or
   log both the nominal `MODEL` env var and the provider-reported version string as two
   separate fields) so the fault-free split becomes matchable for the gpt-4o-mini family
   without re-running anything.
4. If a real compilation/discovery/verification cost number is ever wanted for a lifecycle
   break-even claim, it needs its own instrumented field in the *same* schema as
   `runs.jsonl` (not a separate report like W3), so it can be joined against real per-run
   LLM costs without the manual reconciliation this report had to do.

## Precisely citable claims

**Supported by this data:**
- "On gemini-3.5-flash-lite, across 57 matched recovery-split cells, mean LLM cost per run
  was $0.001016 for the full-agent baseline (C1) versus $0.000629 (C4, −38.1%), $0.000597
  (C4+G, −41.2%), $0.000824 (C5, −18.9%), and $0.000850 (C6, −16.3%) for the four
  Procedure-recovery conditions, while guard-active conditions (C4+G, C6) recorded 0%
  unsafe-retries versus C1's 0% and C4's 31.6%, with C4+G/C6 escalating 80.7% of the time
  versus C1's 49.1%."
- "On 3 matched fault-free (F0) cells under gemini-3.5-flash-lite, C4/C4+G/C5/C6 incurred
  literally zero LLM token cost, because no model call occurs when there is no fault,
  while C1 (which repeats the whole task through an LLM regardless of fault) had a mean
  cost of $0.000799/run."
- "On gpt-4o-mini-2024-07-18, across 54 matched recovery-split cells, C5's mean run cost
  ($0.000397) was 43.4% higher than C1's ($0.000277), with a 48.1% unsafe-retry rate and a
  13.0% duplicate-write rate — the worst safety profile of any condition/model/split
  measured."

**Not yet supported — do not claim:**
- Any single-number "Procedures cost X% less than a full agent" claim that doesn't name the
  model family and split — the direction of the effect reverses between gemini (cheaper) and
  gpt-4o-mini-2024-07-18 (C5/C6 more expensive) on the recovery split.
- Any lifecycle/break-even-at-n-runs dollar claim — `breakeven.json`'s only such numbers are
  computed from mocked (non-token-priced) wall-time data, not from the real cost figures in
  this report.
- Any claim that guard-gated conditions (C4+G/C6) are cheaper *and* safer *and* equally
  likely to complete the task — completion rate is measurably lower for the guard-active
  conditions than for C1 or the ungated conditions in every recovery-split group measured
  here.
