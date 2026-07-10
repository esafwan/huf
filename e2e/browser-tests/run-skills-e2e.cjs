// Huf Skills System — Browser E2E harness
// Run: node e2e/browser-tests/run-skills-e2e.js

const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE_URL = process.env.HUF_BASE_URL || 'http://huf.localhost:8000';
const ADMIN_EMAIL = process.env.HUF_ADMIN_EMAIL || 'Administrator';
const ADMIN_PASSWORD = process.env.HUF_ADMIN_PASSWORD || 'HufE2E2026!';

const SCREENSHOT_DIR = path.join(__dirname, 'screenshots');
if (!fs.existsSync(SCREENSHOT_DIR)) fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

const results = [];

function stamp() {
  return new Date().toISOString().replace(/[:.]/g, '-');
}

async function screenshot(page, name) {
  const file = path.join(SCREENSHOT_DIR, `${stamp()}_${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  console.log('  📸', file);
  return file;
}

function log(step, status, detail) {
  const entry = { step, status, detail, time: new Date().toISOString() };
  results.push(entry);
  const icon = status === 'PASS' ? '✅' : status === 'FAIL' ? '❌' : '⏳';
  console.log(`${icon} ${step}${detail ? ': ' + detail : ''}`);
}

async function waitForToast(page, text, timeout = 15000) {
  await page.locator('[data-sonner-toast]').filter({ hasText: text }).first().waitFor({ timeout });
}

async function login(page) {
  log('T1 Login', 'START');
  await page.goto(`${BASE_URL}/huf`);
  await page.waitForURL(/\/login/, { timeout: 15000 });
  await page.locator('#login_email').fill(ADMIN_EMAIL);
  await page.locator('#login_password').fill(ADMIN_PASSWORD);
  await page.locator('.btn-login').click();
  await page.waitForURL(`${BASE_URL}/huf`, { timeout: 20000 });
  await page.locator('text=Dashboard').first().waitFor({ timeout: 20000 });
  await screenshot(page, '01-login-success');
  log('T1 Login', 'PASS');
}

async function testSkillsList(page) {
  log('T2 Skills list', 'START');
  await page.goto(`${BASE_URL}/huf/skills`);
  await page.waitForSelector('text=Manage reusable skill bundles', { timeout: 20000 });
  // Wait for the Skill list API response, then a brief render beat
  await page.waitForResponse(
    (resp) => resp.url().includes('/api/resource/Skill') && resp.status() === 200,
    { timeout: 20000 }
  );
  await page.waitForTimeout(500);
  await screenshot(page, '02-skills-list');
  log('T2 Skills list', 'PASS');
}

async function testCreateSkill(page) {
  log('T3 Create skill', 'START');
  await page.goto(`${BASE_URL}/huf/skills`);
  await page.getByRole('button', { name: 'New Skill' }).click();
  await page.waitForURL(/\/skills\/new$/, { timeout: 15000 });

  const unique = `e2e-browser-${Date.now()}`;
  await page.getByLabel('Skill Name').fill(unique);
  await page.getByLabel('Title').fill('E2E Browser Skill');
  await page.getByLabel('Description').fill('Created by browser E2E harness');
  await page.getByLabel('Version').fill('1.0.0');
  await page.getByLabel('Author').fill('E2E');
  await page.getByLabel('Instructions').fill('Browser E2E instructions.');

  await page.getByRole('button', { name: /^Create$/ }).click();
  await waitForToast(page, 'Skill created');
  await page.waitForURL(/\/skills\/[^/]+$/, { timeout: 20000 });
  await page.locator('text=E2E Browser Skill').first().waitFor();
  await screenshot(page, '03-skill-created');
  log('T3 Create skill', 'PASS', unique);
  return unique;
}

async function testExportSkill(page, skillName) {
  log('T4 Export .huf', 'START');
  await page.goto(`${BASE_URL}/huf/skills/${skillName}`);
  await page.locator('text=E2E Browser Skill').first().waitFor({ timeout: 20000 });

  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download .huf' }).click(),
  ]);
  const downloadPath = path.join(SCREENSHOT_DIR, `${skillName}.huf`);
  await download.saveAs(downloadPath);
  const stats = fs.statSync(downloadPath);
  if (!stats.size) throw new Error('Downloaded .huf file is empty');
  await screenshot(page, '04-skill-exported');
  log('T4 Export .huf', 'PASS', `${downloadPath} (${stats.size} bytes)`);
  return downloadPath;
}

async function apiContext() {
  const { request } = require('playwright');
  const context = await request.newContext({ baseURL: BASE_URL });
  const login = await context.post('/api/method/login', {
    form: { usr: ADMIN_EMAIL, pwd: ADMIN_PASSWORD },
  });
  if (!login.ok()) throw new Error('Login failed for API helper');
  return context;
}

async function deleteSkillViaApi(skillName) {
  const context = await apiContext();
  try {
    const resp = await context.get(`/api/resource/Skill`, {
      params: { filters: JSON.stringify([['skill_name', '=', skillName]]), fields: JSON.stringify(['name']) },
    });
    const data = await resp.json();
    const name = data?.data?.[0]?.name;
    if (name) {
      const del = await context.delete(`/api/resource/Skill/${name}`);
      if (!del.ok()) console.warn('  ⚠️ Failed to delete skill via API:', await del.text());
      else console.log('  🧹 Deleted skill via API:', name);
    }
  } finally {
    await context.dispose();
  }
}

async function ensureTestProviderAndModel() {
  const context = await apiContext();
  try {
    // Provider
    const providerResp = await context.get('/api/resource/AI Provider', {
      params: { filters: JSON.stringify([['provider_name', '=', 'E2E Test Provider']]), fields: JSON.stringify(['name']) },
    });
    const providerData = await providerResp.json();
    if (!providerData?.data?.length) {
      const create = await context.post('/api/resource/AI Provider', {
        data: { provider_name: 'E2E Test Provider', api_key: 'dummy-key' },
      });
      if (!create.ok()) throw new Error('Failed to create test provider');
      console.log('  🔌 Created test provider');
    }

    // Model
    const modelResp = await context.get('/api/resource/AI Model', {
      params: { filters: JSON.stringify([['model_name', '=', 'gpt-4-e2e']]), fields: JSON.stringify(['name']) },
    });
    const modelData = await modelResp.json();
    if (!modelData?.data?.length) {
      const create = await context.post('/api/resource/AI Model', {
        data: { model_name: 'gpt-4-e2e', provider: 'E2E Test Provider' },
      });
      if (!create.ok()) throw new Error('Failed to create test model');
      console.log('  🤖 Created test model');
    }
  } finally {
    await context.dispose();
  }
}

async function cleanupTestAgent(agentName) {
  const context = await apiContext();
  try {
    const resp = await context.get('/api/resource/Agent', {
      params: { filters: JSON.stringify([['agent_name', '=', agentName]]), fields: JSON.stringify(['name']) },
    });
    const data = await resp.json();
    const name = data?.data?.[0]?.name;
    if (name) {
      const del = await context.delete(`/api/resource/Agent/${name}`);
      if (!del.ok()) console.warn('  ⚠️ Failed to delete test agent:', await del.text());
      else console.log('  🧹 Deleted test agent via API:', name);
    }
  } finally {
    await context.dispose();
  }
}

async function testImportHuf(page, hufPath, skillName) {
  log('T5 Import .huf', 'START');
  await deleteSkillViaApi(skillName);

  await page.goto(`${BASE_URL}/huf/skills`);
  await page.getByRole('button', { name: 'Import' }).click();
  await page.getByRole('tab', { name: 'Upload .huf' }).click();
  await page.setInputFiles('#huf_file', hufPath);
  await page.getByRole('button', { name: /^Import$/ }).click();
  await waitForToast(page, 'imported successfully');
  await page.goto(`${BASE_URL}/huf/skills`);
  await page.locator(`text=E2E Browser Skill`).first().waitFor({ timeout: 20000 });
  await screenshot(page, '05-skill-imported');
  log('T5 Import .huf', 'PASS');
}

async function testMarketplace(page) {
  log('T6 Marketplace install', 'START');
  await page.goto(`${BASE_URL}/huf/skills`);
  await page.getByRole('button', { name: 'Marketplace' }).click();
  await page.locator('text=Skills Marketplace').first().waitFor({ timeout: 20000 });
  await page.locator('text=PDF Helper').first().waitFor({ timeout: 30000 });
  await screenshot(page, '06-marketplace-list');

  // Install HTTP Helper (small, fast)
  const skillRow = page.locator('div.rounded-lg.border.p-4').filter({ hasText: 'HTTP Helper' }).first();
  await skillRow.getByRole('button', { name: 'Install' }).click();
  await waitForToast(page, 'installed');
  await screenshot(page, '06-marketplace-installed');
  log('T6 Marketplace install', 'PASS');
}

async function testAgentSettings(page) {
  log('T7 Agent Settings destination', 'START');
  await page.goto(`${BASE_URL}/huf/settings`);
  await page.locator('text=Agent Settings').first().waitFor({ timeout: 20000 });

  const textarea = page.locator('#skill_destinations');
  const current = await textarea.inputValue();
  let parsed;
  try { parsed = JSON.parse(current); } catch { parsed = {}; }
  parsed['e2e-browser-destination'] = {
    repo_url: 'https://github.com/tridz-dev/huf-skills',
    path: 'skills',
    ref: 'main',
  };
  await textarea.fill(JSON.stringify(parsed, null, 2));
  await page.getByRole('button', { name: 'Save Destinations' }).click();
  await waitForToast(page, 'Agent Settings saved');

  await page.reload();
  await page.locator('text=Agent Settings').first().waitFor({ timeout: 20000 });
  const reloaded = await page.locator('#skill_destinations').inputValue();
  if (!reloaded.includes('e2e-browser-destination')) throw new Error('Custom destination did not persist');
  await screenshot(page, '07-custom-destination');

  // Verify it appears in the import modal common destinations dropdown
  await page.goto(`${BASE_URL}/huf/skills`);
  await page.getByRole('button', { name: 'Import' }).click();
  await page.getByRole('tab', { name: 'Common' }).click();
  await page.locator('option[value="e2e-browser-destination"]').first().waitFor({ state: 'attached', timeout: 10000 });
  await screenshot(page, '07-destination-in-modal');
  log('T7 Agent Settings destination', 'PASS');
}

async function testAttachSkillToAgent(page, skillName, skillTitle) {
  log('T8 Attach skill to Agent', 'START');
  await ensureTestProviderAndModel();

  const agentName = `E2E Attach Skill ${Date.now()}`;
  await cleanupTestAgent(agentName);

  await page.goto(`${BASE_URL}/huf/agents/new`);
  await page.locator('text=Agent Name').first().waitFor({ timeout: 20000 });

  // Fill general fields
  await page.locator('input[placeholder="Agent Name"]').fill(agentName);
  await page.getByRole('combobox', { name: 'Provider' }).click();
  await page.getByRole('option', { name: 'E2E Test Provider' }).click();
  await page.getByRole('combobox', { name: 'Model' }).click();
  await page.getByRole('option', { name: 'gpt-4-e2e' }).click();

  // Instructions are mandatory
  await page.getByPlaceholder('Define system prompt, goals, constraints...').fill('E2E instructions for skill attachment.');

  // Switch to Skills tab
  await page.getByRole('tab', { name: 'Skills' }).click();
  await page.locator('text=Reusable capability bundles attached to this agent').first().waitFor({ timeout: 10000 });

  // Open skill combobox and select the skill created earlier by its exact doc name
  await page.locator('button[role="combobox"]', { hasText: 'Select a skill...' }).first().click();
  await page.locator('[role="option"][data-value="' + skillName + '"]').click();
  await page.getByRole('button', { name: 'Add Skill' }).click();

  // Verify skill card appears
  await page.locator('text=' + skillTitle).first().waitFor({ timeout: 10000 });
  await screenshot(page, '08-skill-attached-before-save');

  // Save agent
  await page.getByRole('button', { name: 'Create' }).click();
  await waitForToast(page, 'Agent created successfully');
  await page.waitForURL(/\/agents\//, { timeout: 20000 });
  await page.getByRole('tab', { name: 'Skills' }).click();
  // After reload the skill title is shown from the persisted skill_name field
  await page.locator('text=' + skillTitle).first().waitFor({ timeout: 10000 });
  await screenshot(page, '08-skill-attached-after-save');

  log('T8 Attach skill to Agent', 'PASS');
  return agentName;
}

async function cleanupTestData(skillName) {
  try { await deleteSkillViaApi(skillName); } catch (e) { console.warn('cleanup warning:', e.message); }
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  page.on('console', (msg) => {
    if (msg.type() === 'error') console.log('  [console.error]', msg.text());
  });

  let skillName;
  let agentName;
  try {
    await login(page);
    await testSkillsList(page);
    skillName = await testCreateSkill(page);
    const hufPath = await testExportSkill(page, skillName);
    await testImportHuf(page, hufPath, skillName);
    await testMarketplace(page);
    await testAgentSettings(page);
    agentName = await testAttachSkillToAgent(page, skillName, 'E2E Browser Skill');
    log('All scenarios', 'PASS');
  } catch (err) {
    log(err.step || 'Unknown step', 'FAIL', err.message);
    try { await screenshot(page, 'FAILURE'); } catch {}
    process.exitCode = 1;
  } finally {
    // Delete agent first so the test skill can be cleaned up without LinkExistsError
    if (agentName) await cleanupTestAgent(agentName);
    if (skillName) await cleanupTestData(skillName);
    await browser.close();
    const reportPath = path.join(SCREENSHOT_DIR, 'report.json');
    fs.writeFileSync(reportPath, JSON.stringify(results, null, 2));
    console.log('\nReport:', reportPath);
  }
})();
