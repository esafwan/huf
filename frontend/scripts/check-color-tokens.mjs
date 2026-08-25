#!/usr/bin/env node
// Guards against regressions into the dark-mode token bugs fixed under
// Tracks/safwan-erooth.NightModeAudit: dead `dark:` variants (dead because
// tailwind.config.js sets darkMode: false — theming is [data-theme]-based
// across 4 themes, not a light/dark boolean) and literal gray/zinc/white/
// black Tailwind color classes that bypass the CSS-variable tokens in
// src/index.css and so don't flip with the active theme.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, extname } from 'node:path';

const SRC = new URL('../src', import.meta.url).pathname;

const FORBIDDEN = [
  { name: 'dark: variant (dead — darkMode: false)', re: /\bdark:[a-zA-Z0-9_-]+/g },
  { name: 'literal gray/zinc/slate/neutral/stone color class', re: /\b(?:bg|text|border|ring|from|via|to|fill|stroke)-(?:gray|zinc|slate|neutral|stone)-\d{2,3}\b/g },
  { name: 'literal white/black color class', re: /\b(?:bg|text|border|ring|fill|stroke)-(?:white|black)\b/g },
];

// Files/dirs allowed to keep literal colors deliberately (content-canvas,
// export rasterization, chart palettes — reviewed during the audit).
const ALLOWLIST = [
  'components/ui/jsx-preview.tsx',   // content-canvas + PNG-export raster color, not UI chrome
  'pages/PreviewViewPage.tsx',       // PNG-export raster color, not UI chrome
  'pages/ArtifactViewPage.tsx',      // PNG-export raster color + PDF content-canvas
  'components/ui/dialog.tsx',        // bg-black/80 modal scrim — intentional, theme-independent
  'components/ui/drawer.tsx',        // bg-black/80 modal scrim — intentional, theme-independent
  'components/ui/sheet.tsx',         // bg-black/80 modal scrim — intentional, theme-independent
  'components/ui/alert-dialog.tsx',  // bg-black/80 modal scrim — intentional, theme-independent
  'pages/GatewaysPage.tsx',          // bg-black/50 modal scrim — intentional, theme-independent
  'components/ai-elements/video.tsx',      // bg-black video letterbox — intentional
  'components/ai-elements/code-block.tsx', // bg-zinc-950/text-zinc-50 — deliberately always-dark code block
  'components/chat/ChatAvatar.tsx',        // text-white on colored gradient avatar — always readable
  'components/chat/DocumentPreview.tsx',   // bg-white document content-canvas, like a PDF page
  'components/hub/HubAskUser.tsx',         // text-white on bg-signal (saturated accent, readable in all themes)
  'components/hub/HubConversationView.tsx',// text-white on bg-signal (saturated accent, readable in all themes)
  'components/ui/context-bar.tsx',         // bg-slate-500 is an arbitrary status-dot color, not an ink/gray token
  'components/FlowRunViewer.tsx',          // text-white on bg-green-600 button, always readable
];

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    const st = statSync(full);
    if (st.isDirectory()) walk(full, out);
    else if (['.ts', '.tsx'].includes(extname(full))) out.push(full);
  }
  return out;
}

let violations = [];
for (const file of walk(SRC)) {
  const rel = file.slice(SRC.length + 1);
  if (ALLOWLIST.some((a) => rel === a || rel.endsWith('/' + a))) continue;
  const text = readFileSync(file, 'utf8');
  for (const { name, re } of FORBIDDEN) {
    const matches = text.match(re);
    if (matches) {
      violations.push({ file: rel, name, matches: [...new Set(matches)] });
    }
  }
}

if (violations.length) {
  console.error('Dark-mode token check failed — hardcoded colors bypass the theme system:\n');
  for (const v of violations) {
    console.error(`  ${v.file}: ${v.name} -> ${v.matches.join(', ')}`);
  }
  console.error('\nUse token-backed classes instead (bg-paper, bg-panel, bg-ink, text-ink, text-steel,');
  console.error('text-steel-soft, border-line — see tailwind.config.js theme.extend.colors).');
  console.error('If this file legitimately needs a fixed color (content-canvas, export raster,');
  console.error('chart palette), add it to ALLOWLIST in scripts/check-color-tokens.mjs with a reason.');
  process.exit(1);
} else {
  console.log('Dark-mode token check passed.');
}
