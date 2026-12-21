import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright');

const ROOT = path.resolve(new URL('.', import.meta.url).pathname, '../..');
const SHOT_DIR = process.env.CAREER_OS_SHOT_DIR || fs.mkdtempSync(path.join(os.tmpdir(), 'career-os-shots-'));
fs.mkdirSync(SHOT_DIR, { recursive: true });

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'career-os-e2e-'));
const DB_PATH = path.join(TMP, 'career_e2e.sqlite3');
const TOKEN = 'e2e-test-token-' + 'a'.repeat(24);
const PORT = Number(process.env.CAREER_OS_E2E_PORT || 18787);
const BASE = `http://127.0.0.1:${PORT}`;

// Sobe servidor isolado com dados sintéticos
const serverProc = spawn('python3', [
  '-c',
  `
import sys, json, threading
sys.path.insert(0, ${JSON.stringify(ROOT)})
from datetime import datetime, timezone
from career_os.db import CareerDB
from career_os.departments import upsert_company, add_cv_fact, build_interview_kit
from career_os.handoff import import_handoff
from career_os.server import create_server

now_s = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
with CareerDB(${JSON.stringify(DB_PATH)}) as db:
    db.migrate()
    upsert_company(db, "Potiguar Tech Ltda", city="Natal", state="RN", sector="Software", is_local_rn=True, careers_url="https://potiguartech.example.com/carreiras")
    add_cv_fact(db, "EXPERIÊNCIA PROFISSIONAL", "Implementou APIs REST em Java e Spring Boot.", "e2e-synth", experience_key="Empresa Sintetica A")
    build_interview_kit(db, "Potiguar Tech Ltda", "Dev Full Stack Junior")
    import_handoff(db, {
        "schema": "OPORTUNIZAVAGA_HANDOFF_v1",
        "fixture": False,
        "agent": "MUSE",
        "run_id": "e2e-seed-001",
        "observed_at": now_s,
        "status": "OK",
        "records": [{
            "type": "OPORTUNIDADE",
            "key": "e2e-1",
            "title": "Desenvolvedor Full Stack Junior",
            "company": "Potiguar Tech Ltda",
            "location": "Natal/RN",
            "work_mode": "HIBRIDO",
            "seniority": "Junior",
            "source_url": "https://potiguartech.example.com/vagas/10",
            "published_at": now_s,
            "observed_at": now_s,
            "verified_at": now_s,
            "verification": "CONFIRMADA_RECENTE",
            "evidence": "Vaga sintetica para E2E com Java, Spring, Angular e Docker.",
            "channels": [{"name": "Portal Oficial", "url": "https://potiguartech.example.com/apply/10", "verification": "CONFIRMADO"}],
            "priority": "P0",
            "next_action": "Revisar no painel."
        }]
    })
httpd, _ = create_server(${JSON.stringify(DB_PATH)}, host="127.0.0.1", port=${PORT}, token=${JSON.stringify(TOKEN)})
print("READY", flush=True)
httpd.serve_forever()
`,
], { stdio: ['ignore', 'pipe', 'pipe'] });

await new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error('timeout starting E2E server')), 10000);
  serverProc.stdout.on('data', chunk => {
    if (chunk.toString().includes('READY')) { clearTimeout(timer); resolve(); }
  });
  serverProc.stderr.on('data', chunk => process.stderr.write(chunk));
  serverProc.on('exit', code => { clearTimeout(timer); reject(new Error(`server exited ${code}`)); });
});

const consoleErrors = [];
const pageErrors = [];
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });

try {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => pageErrors.push(String(e)));

  // 1 & 2: Sem sessão -> exclusivamente login, app-view oculto, zero sidebar/pausa!
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('body[data-auth-state="unauthenticated"]');
  const unauthDiag = await page.evaluate(() => ({
    state: document.body.dataset.authState,
    loginVis: document.getElementById('login-view').getBoundingClientRect().height > 0,
    appVis: document.getElementById('app-view').getBoundingClientRect().height > 0,
    pauseVis: document.getElementById('btn-pause').getBoundingClientRect().height > 0,
    navCount: document.querySelectorAll('#nav button').length,
  }));
  assert.equal(unauthDiag.loginVis, true, 'login must be visible');
  assert.equal(unauthDiag.appVis, false, 'app-view must be hidden when unauthenticated');
  assert.equal(unauthDiag.pauseVis, false, 'pause button must be hidden when unauthenticated');
  assert.equal(unauthDiag.navCount, 0, 'nav must be empty when unauthenticated');
  await page.screenshot({ path: path.join(SHOT_DIR, 'after_login_1280.png'), fullPage: true });
  assert.equal(consoleErrors.length, 0, `unexpected console errors on login: ${consoleErrors.join('; ')}`);

  // 3 & 4: Token inválido -> erro claro, app-view continua oculto
  await page.fill('#token-inp', 'wrong-token');
  await page.click('#login-submit');
  await page.waitForSelector('#login-banner:not([hidden])');
  assert.match(await page.textContent('#login-banner'), /inválido/i);
  assert.equal(await page.evaluate(() => document.getElementById('app-view').getBoundingClientRect().height > 0), false);
  // Ignorar o 401 esperado do login inválido daqui em diante
  consoleErrors.length = 0;

  // 5, 6, 7 & 8: Autenticar com token válido -> login oculto, sidebar completa (14 itens), Hoje
  await page.fill('#token-inp', TOKEN);
  await page.click('#login-submit');
  await page.waitForSelector('body[data-auth-state="authenticated"]');
  await page.waitForSelector('.hero-action');
  const authDiag = await page.evaluate(() => ({
    loginVis: document.getElementById('login-view').getBoundingClientRect().height > 0,
    appVis: document.getElementById('app-view').getBoundingClientRect().height > 0,
    navCount: document.querySelectorAll('#nav button').length,
  }));
  assert.equal(authDiag.loginVis, false, 'login must be hidden when authenticated');
  assert.equal(authDiag.appVis, true, 'app-view must be visible when authenticated');
  assert.equal(authDiag.navCount, 14, 'expected 14 nav items across 6 groups');

  // 10: Reload mantém sessão autenticada
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForSelector('body[data-auth-state="authenticated"]');
  await page.waitForSelector('.hero-action');
  await page.screenshot({ path: path.join(SHOT_DIR, 'after_hoje_1280.png'), fullPage: true });

  // 9: Navegar por todas as 14 rotas reais
  const routes = ['radar', 'prioridades', 'empresas', 'contatos', 'processos', 'entrevistas', 'resume', 'mercado', 'relatorios', 'agentes', 'hub', 'inbox', 'config', 'hoje'];
  for (const r of routes) {
    await page.click(`#nav button[data-area="${r}"]`);
    await page.waitForTimeout(250);
    const hasErr = await page.evaluate(() => document.querySelector('#view .alert-error') !== null);
    assert.equal(hasErr, false, `route ${r} showed error banner`);
    if (r === 'agentes') {
      await page.waitForSelector('.agent-card');
      await page.screenshot({ path: path.join(SHOT_DIR, 'after_agents_1280.png'), fullPage: true });
    }
    if (r === 'hub') {
      await page.waitForSelector('#btn-hub-sync');
    }
    if (r === 'inbox') {
      await page.waitForSelector('#inbox-raw', { timeout: 8000 });
      // Testar rejeição de payload inválido na UI Inbox
      await page.fill('#inbox-raw', '{invalido');
      await page.click('#btn-inb-prev');
      await page.waitForSelector('#inbox-out pre');
      assert.match(await page.textContent('#inbox-out pre'), /REJECTED/);
      await page.screenshot({ path: path.join(SHOT_DIR, 'after_inbox_1280.png'), fullPage: true });
    }
  }

  // Dark mode screenshot
  await page.click('#btn-theme');
  await page.waitForTimeout(150);
  await page.screenshot({ path: path.join(SHOT_DIR, 'after_dark_1280.png'), fullPage: true });
  await page.click('#btn-theme'); // volta ao light

  // 26: 5 viewports sem overflow horizontal
  const viewports = [
    [1920, 1080],
    [1440, 900],
    [1280, 720],
    [768, 1024],
    [390, 844],
  ];
  for (const [w, h] of viewports) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(150);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(overflow <= 2, `horizontal overflow ${overflow}px at ${w}x${h}`);
    if ([1920, 1440, 768, 390].includes(w)) {
      await page.screenshot({ path: path.join(SHOT_DIR, `after_hoje_${w}.png`), fullPage: true });
    }
  }

  // 23: Logout -> volta para login exclusivo
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.click('#btn-logout');
  await page.waitForSelector('body[data-auth-state="unauthenticated"]');
  assert.equal(await page.evaluate(() => document.getElementById('app-view').getBoundingClientRect().height > 0), false);
  assert.equal(pageErrors.length, 0, `unexpected page errors: ${pageErrors.join('; ')}`);

  console.log('E2E_ALL_PASS', JSON.stringify({ routes: routes.length, viewports: viewports.length, shotDir: SHOT_DIR, consoleErrors: consoleErrors.length, pageErrors: pageErrors.length }));
} finally {
  await browser.close();
  serverProc.kill('SIGTERM');
  fs.rmSync(TMP, { recursive: true, force: true });
}
