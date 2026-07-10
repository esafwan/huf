# Huf Skills System — Browser E2E Test Plan & Evidence

**Date:** 2026-06-14
**Branch:** `feature/skills-system`
**Tester:** Kimi Code CLI
**Target:** `http://huf.localhost:8000/huf`

## 1. Goal

Validate the Huf Skills System end-to-end through the browser UI:

1. Login and navigation
2. Skills list page
3. Create a skill via UI form
4. Export a skill as `.huf`
5. Import a skill from `.huf`
6. Marketplace browse & install
7. Agent Settings custom skill destinations
8. Attach a skill to an Agent

## 2. Environment

| Item | Value |
|------|-------|
| Repo | `/Users/safwan/Code/Huf/huf` |
| Bench app copy | `/Users/safwan/Code/Docker/frappe_docker/development/16/apps/huf` |
| Docker container | `frappe_docker_devcontainer-frappe-1` |
| Site URL | `http://huf.localhost:8000` (maps to `127.0.0.1`) |
| Admin user | `Administrator` |
| Admin password | `HufE2E2026!` |
| Browser | Playwright Chromium (headless) |
| Harness | `e2e/browser-tests/run-skills-e2e.cjs` |
| Screenshots | `e2e/browser-tests/screenshots/` |

### Pre-requisites used

- `bench --site huf.localhost set-admin-password HufE2E2026!`
- `cd apps/huf/frontend && yarn build`
- Playwright installed under `e2e/browser-tests/node_modules`

## 3. How to run

```bash
cd /Users/safwan/Code/Huf/huf/e2e/browser-tests
node run-skills-e2e.cjs
```

Optional environment variables:

```bash
HUF_BASE_URL=http://huf.localhost:8000 \
HUF_ADMIN_EMAIL=Administrator \
HUF_ADMIN_PASSWORD=HufE2E2026! \
node run-skills-e2e.cjs
```

## 4. Test Scenarios & Results

All scenarios passed on the final run.

| Step | Scenario | Status | Evidence |
|------|----------|--------|----------|
| T1 | Login | ✅ PASS | `2026-06-14T00-45-55-010Z_01-login-success.png` |
| T2 | Skills list page loads | ✅ PASS | `2026-06-14T00-45-55-799Z_02-skills-list.png` |
| T3 | Create skill via UI form | ✅ PASS | `2026-06-14T00-45-56-399Z_03-skill-created.png` |
| T4 | Export skill as `.huf` | ✅ PASS | `2026-06-14T00-45-56-736Z_04-skill-exported.png`, `e2e-browser-1781397956093.huf` |
| T5 | Import skill from `.huf` | ✅ PASS | `2026-06-14T00-45-58-020Z_05-skill-imported.png` |
| T6 | Marketplace install (HTTP Helper) | ✅ PASS | `2026-06-14T00-45-59-110Z_06-marketplace-list.png`, `2026-06-14T00-46-00-457Z_06-marketplace-installed.png` |
| T7 | Agent Settings custom destination | ✅ PASS | `2026-06-14T00-46-01-358Z_07-custom-destination.png`, `2026-06-14T00-46-01-850Z_07-destination-in-modal.png` |
| T8 | Attach skill to Agent | ✅ PASS | `2026-06-14T00-46-03-582Z_08-skill-attached-before-save.png`, `2026-06-14T00-46-03-832Z_08-skill-attached-after-save.png` |

Final machine-readable report: `e2e/browser-tests/screenshots/report.json`

## 5. Bugs found and fixed

### 5.1 Skill title was lost after saving an Agent attachment

**Symptom:** After attaching a skill to an Agent and saving, the Skills tab displayed the raw Skill doc name (e.g. `e2e-browser-1781397694676`) instead of the human-readable title (`E2E Browser Skill`).

**Root cause:** The `Agent Skill` child table only stored the `skill` Link field. The `skill_name` value used by the frontend was computed from the skill options list at attachment time and was not persisted.

**Fix:**

1. Added a read-only `skill_name` field to the `Agent Skill` child table with `fetch_from: skill.title`.
2. Updated `frontend/src/components/agent/SkillsTab.tsx` to fall back to the live options label when `skill_name` is absent, so existing rows still render correctly.
3. Ran `bench --site huf.localhost migrate` and rebuilt the frontend.

Files changed:

- `huf/huf/doctype/agent_skill/agent_skill.json`
- `frontend/src/components/agent/SkillsTab.tsx`

## 6. Known issues (not blocking)

The following console errors appear on every page load but do not break the Skills feature:

- `frappe.auth.get_logged_user is not whitelisted` (403)
- `huf.permissions.get_me is not whitelisted` (403)
- `Socket connection error: Unauthorized: TypeError: fetch failed`

These are emitted during the unauthenticated initial load and by the socket connection. Login, API calls, and all tested scenarios continue to work. They are considered pre-existing auth/socket configuration noise rather than Skills-specific defects.

## 7. Cleanup

The harness deletes the test Agent and Skill it creates. Leftover records from earlier failed runs were cleaned up with a one-off Playwright script.

## 8. Conclusion

The Huf Skills System browser E2E suite is fully automated and passing. The one real UI bug discovered (skill title not persisted on Agent attachment) has been fixed and verified.
