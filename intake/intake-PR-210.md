# Intake Dossier — PR #210

- **PR**: #210 — "Generative UI: structured component system for rich chat responses"
- **Author**: esafwan (via Cursor background agent)
- **State**: OPEN, **DRAFT**
- **Base**: `develop` ← **Head**: `dev/huf-generative-ui-evaluation-ec71` (`a55b25e2`)
- **Created**: 2026-03-19 · **Last updated**: 2026-03-24 (~4 months stale at intake date 2026-07-20)
- **GitHub mergeability**: `CONFLICTING` / `DIRTY`
- **Size**: +2,348 / −13 across 16 files (14 new, 2 modified)
- **Commits** (3):
  - `5b928aac` Add generative UI feasibility evaluation report
  - `20ea060c` Implement structured UI component system for generative UI in chat
  - `a55b25e2` Add comprehensive testing guide for generative UI components

---

## 1. Current purpose and implementation

The PR adds a **structured generative-UI tag system** to the chat frontend. AI agents can emit
`<ui-component type="..." data='{...json...}' />` tags inside ordinary message text; the frontend
parses the tag, looks the type up in a registry, and renders a purpose-built React component
inline. Surrounding text continues to render as markdown.

Implementation (all frontend, zero backend changes, zero new dependencies):

- `frontend/src/utils/uiComponentParser.ts` (new, 79 LoC) — regex-based extractor for
  self-closing `<ui-component>` tags (single-quoted `data` preferred, double-quoted fallback);
  HTML-entity decoding before `JSON.parse`; malformed JSON yields a component with an `error`
  field instead of throwing.
- `frontend/src/components/chat/ui-components/registry.ts` (new, 45 LoC) — static map of 9 type
  strings to renderer components.
- `frontend/src/components/chat/ui-components/UIComponentRenderer.tsx` (new, 59 LoC) — dispatcher
  with graceful fallbacks: destructive alert for parse errors, informational alert with raw JSON
  for unknown types.
- `frontend/src/components/chat/ui-components/renderers/*.tsx` (new, 9 renderers, ~653 LoC total):
  `stats-card`, `kpi-grid`, `bar-chart`, `line-chart`, `pie-chart`, `area-chart`, `data-table`,
  `progress-card`, `info-card` — ERP/analytics-oriented, built on existing Recharts + shadcn/ui.
- `frontend/src/types/artifact.types.ts` (modified, +16) — `ParsedUIComponent` /
  `UIComponentParseResult` types.
- `frontend/src/components/chat/MessageContentWithArtifacts.tsx` (modified, +21/−13) — wires UI
  component parsing into the chat message pipeline (parse order: UI components → JSX previews →
  web previews → artifacts).
- `docs/evaluations/generative-ui-feasibility.md` (new, 651 LoC) and
  `docs/evaluations/generative-ui-testing-guide.md` (new, 764 LoC) — feasibility report and a
  testing guide with 10 ERP prompt examples. Note: `develop` has **no `docs/` directory at all**,
  so this introduces a new top-level tree.

## 2. Whether the PR is still relevant

**Yes, conditionally.** Generative UI remains a live product direction: the feasibility doc (by the
PR itself) concludes Huf already has ~80% of the infrastructure, and a maintainer (shzdb) commented
on the PR on the product side ("Inject the system prompt with a checkbox 'Use generative UI'"),
indicating continued interest with a requested change. However:

- The PR is a **draft**, stale since 2026-03-24, and the one piece of human feedback (the checkbox /
  system-prompt injection) has not been addressed.
- Nothing in the PR makes agents actually *emit* `<ui-component>` tags — adoption depends on manual
  prompt editing per agent. Without the requested prompt-injection mechanism the feature is inert
  in practice.
- The existing `<jsx-preview>` / `<artifact type="jsx">` system on current `develop` already exposes
  Recharts (`LineChart`, `BarChart`, `PieChart`) and a ~100-component registry via
  `react-jsx-parser` (`frontend/src/components/ui/jsx-preview.tsx`), so free-form generative UI is
  already possible. The PR's value-add is a *constrained, validated, purpose-built* alternative —
  a product decision on which format is canonical is still open.

## 3. Current diff and affected modules

Diff vs merge-base `bcf37dc4` (verified locally; matches GitHub's +2,348/−13):

| File | Change | Module |
|---|---|---|
| `docs/evaluations/generative-ui-feasibility.md` | +651 (new) | docs |
| `docs/evaluations/generative-ui-testing-guide.md` | +764 (new) | docs |
| `frontend/src/components/chat/MessageContentWithArtifacts.tsx` | +21/−13 | chat message pipeline |
| `frontend/src/components/chat/ui-components/UIComponentRenderer.tsx` | +59 (new) | chat UI |
| `frontend/src/components/chat/ui-components/registry.ts` | +45 (new) | chat UI |
| `frontend/src/components/chat/ui-components/renderers/` (9 files) | +653 (new) | chat UI |
| `frontend/src/types/artifact.types.ts` | +16 | shared types |
| `frontend/src/utils/uiComponentParser.ts` | +79 (new) | chat parsing |

Affected modules: **frontend chat rendering only**. No backend (Python/DocType) files touched.

## 4. Relationship to current `develop`

- Merge-base with `develop`: `bcf37dc4`; **409 develop commits** have landed since (2026-03-19 → 2026-07-20).
- Local 3-way merge-tree check: **exactly one conflicting file** —
  `frontend/src/components/chat/MessageContentWithArtifacts.tsx`.
- Root cause of conflict: develop commit `6f60afd` (2026-06-17, "fix(frontend): extract shared
  message content parsing utilities") refactored that file to use the new shared helpers
  `parseMessagePreviewContent` (`frontend/src/utils/messageContentParser.ts`) and
  `decodeHtmlEntities` (`frontend/src/utils/decodeHtmlEntities.ts`), renamed the prop
  `messageKey` → `messageId`, and replaced the inline (innerHTML-based) entity decoder with a safe
  string-replacement version. The PR still patches the pre-refactor shape.
- `frontend/src/types/artifact.types.ts`: **no develop drift** since merge-base — the +16 line type
  addition applies cleanly.
- All 14 new files: no path collisions with develop; `docs/` does not exist on develop.
- Dependency compatibility: `recharts@^2.12.7` is already in `frontend/package.json` on both
  branches; no `package.json` change in the PR.

## 5. Conflicts, dependencies, and overlapping PRs

- **Conflict (1 file)**: `MessageContentWithArtifacts.tsx` — semantic, not just textual. Correct
  resolution is *not* "take theirs"; it is to re-express the feature on develop's architecture:
  extend `parseMessagePreviewContent()` in `frontend/src/utils/messageContentParser.ts` to also
  extract UI components (new `uiComponents` field on `ParsedMessageContent`), then render
  `<UIComponentRenderer>` from `MessageContentWithArtifacts.tsx` using the `messageId` prop
  convention.
- **Overlapping open PRs** (checked files of open chat-area PRs against the PR's file set):
  - PR #260 (standalone chat-only UI) touches `ChatInput.tsx` / `ChatMessageList.tsx` — adjacent,
    no shared files; also CONFLICTING/stale itself.
  - PR #243 (Hub Simple chat-first home), PR #261 (PWA), PR #405 (MessageAudit docs), PR #175
    (flow backend): **no shared files** with PR #210.
  - No other open PR introduces a competing structured-component format.
- **Dependencies**: none on other PRs. Self-contained frontend change.

## 6. Findings already addressed elsewhere

- The "can we render charts/components in chat" question is already answered on develop: the
  `<jsx-preview>` pipeline with the Recharts-enabled JSX registry covers the free-form case. This
  PR does not fix a known bug; it adds a second, stricter authoring format.
- Develop's `6f60afd` already fixed the unsafe innerHTML-based entity decoding that the PR's
  version of `MessageContentWithArtifacts.tsx` still contains — rebasing *must not* reintroduce it.

## 7. Remaining work (on the PR itself)

1. Resolve the `MessageContentWithArtifacts.tsx` conflict by porting to the
   `parseMessagePreviewContent` architecture (see §5).
2. Address maintainer feedback: opt-in mechanism ("Use generative UI" checkbox → injects the
   component-usage instructions into the agent system prompt). This is a **backend + agent-form
   change** not present in the PR at all.
3. Add automated tests — the PR ships none (no unit test for `uiComponentParser`, no component
   tests). Frontend has vitest + playwright configured.
4. Un-draft and re-verify: `tsc --noEmit`, eslint, vitest; manual QA per the testing guide.
5. Product decision: canonical generative-UI format (structured `<ui-component>` vs free-form
   `<jsx-preview>`) — or documented coexistence rules.

## 8. Frappe-standard concerns

- No backend changes, so no DocType/migration/permission concerns from the diff as-is.
- Frontend repo rules (root `AGENTS.md`): strict TypeScript — unused imports/variables fail the
  build (`TS6133`). The conflict resolution must be careful not to leave unused parser imports in
  `MessageContentWithArtifacts.tsx`.
- New top-level `docs/` tree: acceptable, but the two evaluation docs total ~1,400 lines for a
  900-line feature; consider trimming the feasibility doc to a short decision record.
- Minor code-quality note: `registry.ts` claims "Lazy-loaded registry" in its comment but imports
  all renderers eagerly — comment/code mismatch (harmless at this size since Recharts is already in
  the main bundle via `jsx-preview.tsx`, but should be corrected).

## 9. Security, migration, compatibility, and regression risks

- **XSS**: low. New code contains no `dangerouslySetInnerHTML`; component data flows through
  `JSON.parse` into typed React props. Charts render via Recharts SVG. Main residual risk is
  unexpected string content inside renderers (e.g. table cells) — all rendered as React text, so
  escaped by default.
- **Regression risk (primary)**: the parse pipeline is order-sensitive. Inserting UI-component
  extraction ahead of JSX/web-preview/artifact parsing can mis-split nested or adjacent tags.
  Must be covered by parser unit tests (multiple tag types in one message, malformed JSON,
  unterminated tag during streaming).
- **Streaming behavior**: a partial `<ui-component ...` tag renders as raw text until `/>`
  arrives; verify no flicker/regression vs the other tag types' handling.
- **Compatibility**: none — additive; messages without tags follow the existing markdown path.
- **Migration**: none.
- **Staleness risk**: 409 develop commits since branch point and the chat area is actively
  refactored; further drift is likely if parked longer.

## 10. Required tests

- `cd frontend && yarn typecheck` (`tsc --noEmit -p tsconfig.app.json`) — must pass with 0 errors.
- `cd frontend && yarn lint` — clean on new/changed files.
- `cd frontend && yarn test` (vitest) — existing suite green, **plus** a new
  `uiComponentParser.test.ts` mirroring `jsxPreambleParser.test.ts`, covering: single/multiple
  tags, single- vs double-quoted data, HTML-entity-encoded JSON, malformed JSON (error path),
  unknown type (fallback), interleaving with `<jsx-preview>`/`<artifact>` tags, unterminated tag.
- Manual QA: follow `docs/evaluations/generative-ui-testing-guide.md` (inject test messages; verify
  all 9 renderers, streaming mid-tag, error fallback).
- Optional: playwright e2e for a chat message containing a `stats-card` + `data-table`.

## 11. Recommended disposition

**Rebase through a new owned branch** (repair-in-place is blocked by the semantic conflict; the
branch is 4 months stale and authored by a bot account).

The bulk of the PR (14 of 16 files, ~2,300 of 2,348 added lines) is conflict-free and salvageable
as-is. The one conflicting file needs re-implementation against develop's shared parsing pipeline,
not textual conflict resolution. The maintainer's checkbox request should be a **separate follow-up
task/PR** (backend + agent form), not folded into the rebase.

## 12. Phases and atomic subtasks

**Phase 1 — Rebase & integration port**
- **T1**: Create owned branch `feat/generative-ui-components` from current `develop`; squash-apply
  the PR's 3 commits, excluding `MessageContentWithArtifacts.tsx` changes.
  Difficulty: low · Risk: low · Uncertainty: low · Type: git/frontend
- **T2**: Port the integration: extend `parseMessagePreviewContent()` in
  `frontend/src/utils/messageContentParser.ts` with UI-component extraction (`uiComponents` field),
  and render `<UIComponentRenderer>` in `MessageContentWithArtifacts.tsx` using the `messageId`
  prop. Keep parse order UI → JSX → web-preview → artifact.
  Difficulty: medium · Risk: medium · Uncertainty: low · Type: frontend
- **T3**: Verify strict TS/eslint cleanliness (no unused imports after the port — `TS6133` fails
  the build).
  Difficulty: low · Risk: low · Uncertainty: low · Type: frontend

**Phase 2 — Tests & docs**
- **T4**: Add `frontend/src/utils/uiComponentParser.test.ts` with the cases listed in §10; run
  vitest suite.
  Difficulty: low-medium · Risk: low · Uncertainty: low · Type: frontend test
- **T5**: Trim/relocate the two evaluation docs (keep the testing guide; condense feasibility doc
  to a decision note); fix the "lazy-loaded" comment in `registry.ts`.
  Difficulty: low · Risk: low · Uncertainty: low · Type: docs

**Phase 3 — Manual verification & handoff**
- **T6**: Manual QA per testing guide (all 9 renderers, streaming, malformed tag); open PR for
  review as non-draft.
  Difficulty: low · Risk: low · Uncertainty: medium (needs a running site) · Type: QA

**Follow-up (separate packet/PR, do not block Phase 1–3)**
- **T7**: "Use generative UI" opt-in: Agent DocType checkbox + system-prompt injection of the
  component instruction template (maintainer feedback).
  Difficulty: medium · Risk: medium · Uncertainty: high (backend design + prompt engineering
  undecided) · Type: fullstack

## 13. Dependency graph

```
T1 ──► T2 ──► T3 ──► T4 ──► T6
T5 (docs) independent of T2–T4, must land before T6
T7 independent (separate PR); not required for merge of Phases 1–3
```

T1→T2 and T2→T3 are strictly sequential (same file scope). T4 and T5 may run in parallel with each
other once T2 lands. Per MISSION §7, at most two implementation workers on this PR simultaneously.

## 14. Acceptance criteria

- [ ] Owned branch from current `develop` contains all PR #210 functionality.
- [ ] `MessageContentWithArtifacts.tsx` matches develop's post-`6f60afd` architecture (uses
      `parseMessagePreviewContent`, `messageId` prop, safe `decodeHtmlEntities`); no innerHTML
      decoding reintroduced.
- [ ] `cd frontend && yarn typecheck` passes with 0 errors; `yarn lint` clean; `yarn test` green
      including new `uiComponentParser.test.ts`.
- [ ] All 9 component types render correctly in chat; malformed JSON and unknown types show the
      designed fallbacks; partial tags during streaming do not break rendering.
- [ ] No changes outside `frontend/src/**` and `docs/**`; no new runtime dependencies.
- [ ] Maintainer checkbox feedback (T7) tracked as a separate follow-up, not silently dropped.
