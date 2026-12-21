"""HTML/CSS/JS da UI privada operacional do OportunizaVaga Career OS.

Usa os tokens oficiais OportunizaVaga (navy/cobalt/chartreuse/coral), responsiva,
acessível (WCAG AA) e com escape estrito contra XSS em toda interpolação dinâmica.
Sem dependências CDN externas (funciona offline em localhost/Tailscale).
"""
from __future__ import annotations

PRIVATE_UI_HTML = r"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>OportunizaVaga Career OS — Painel Privado</title>
<style>
:root {
  --brand-navy:#101826; --brand-cobalt:#3e63f5; --brand-cobalt-hover:#3154e7;
  --brand-chartreuse:#d7f36a; --brand-chartreuse-ink:#27320a; --brand-mist:#e6eaf0; --brand-coral:#ff725e;
  --bg:#f7f7f2; --surface:#fff; --surface-2:#f7f8fa; --line:#d9dfe8; --tx:#101826; --tx2:#536176;
  --ok:#18794e; --ok-bg:#e8f5ec; --warn:#8a5200; --warn-bg:#fff3d7; --bad:#b42318; --bad-bg:#fdecea;
  --radius:12px; --font:ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
body{margin:0;font-family:var(--font);background:var(--bg);color:var(--tx);font-size:14px;line-height:1.5}
.skip{position:absolute;left:-9999px;top:0;background:var(--brand-navy);color:#fff;padding:8px 12px;z-index:99}
.skip:focus{left:8px;top:8px}
.app{display:grid;grid-template-columns:240px 1fr;min-height:100vh}
.side{background:var(--brand-navy);color:#fff;padding:16px;display:flex;flex-direction:column;gap:12px}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;font-size:16px;letter-spacing:-0.01em}
.dot{width:12px;height:12px;border-radius:999px;background:var(--brand-chartreuse);display:inline-block}
.nav{display:flex;flex-direction:column;gap:4px}
.nav button{all:unset;cursor:pointer;padding:10px 12px;border-radius:8px;color:#dce3ee;font-weight:600;display:flex;justify-content:space-between;align-items:center;min-height:40px}
.nav button:hover,.nav button:focus-visible{background:#1b2840;outline:2px solid var(--brand-chartreuse);outline-offset:-2px}
.nav button[aria-current="page"]{background:var(--brand-cobalt);color:#fff}
.side-foot{margin-top:auto;font-size:12px;color:#a9b6cb;border-top:1px solid #24334d;padding-top:12px}
.main{padding:20px;max-width:1240px;width:100%}
.topbar{display:flex;flex-wrap:wrap;gap:10px;justify-content:space-between;align-items:center;margin-bottom:16px;padding:12px 16px;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}
.badges{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.badge{font-size:12px;font-weight:700;padding:4px 10px;border-radius:999px;background:var(--brand-mist);color:var(--tx)}
.badge-chart{background:var(--brand-chartreuse);color:var(--brand-chartreuse-ink)}
.badge-bad{background:var(--bad-bg);color:var(--bad)}
.badge-ok{background:var(--ok-bg);color:var(--ok)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px;margin-bottom:16px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:14px}
.tile small{color:var(--tx2);font-size:12px;display:block}
.tile b{font-size:24px;display:block;margin:4px 0}
.panel{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:16px;margin-bottom:16px}
.panel h2{margin:0 0 12px;font-size:16px}
.row{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;align-items:center}
input,select,textarea{font-family:inherit;font-size:14px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--tx);min-height:40px}
textarea{width:100%;font-family:var(--mono);font-size:12px;min-height:130px}
button.btn{cursor:pointer;min-height:40px;padding:8px 14px;border-radius:8px;border:1px solid var(--brand-cobalt);background:var(--brand-cobalt);color:#fff;font-weight:700}
button.btn:hover{background:var(--brand-cobalt-hover)}
button.btn-sec{background:var(--surface);color:var(--tx);border-color:var(--line)}
button.btn-bad{background:var(--bad);border-color:var(--bad);color:#fff}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--surface-2);color:var(--tx2);font-weight:700}
.empty{padding:16px;border:1px dashed var(--line);border-radius:8px;color:var(--tx2);background:var(--surface-2)}
.err{padding:12px;border-radius:8px;background:var(--bad-bg);color:var(--bad);margin-bottom:12px;font-weight:600}
.ok{padding:12px;border-radius:8px;background:var(--ok-bg);color:var(--ok);margin-bottom:12px;font-weight:600}
pre{background:var(--brand-navy);color:#e6eaf0;padding:12px;border-radius:8px;overflow:auto;font-family:var(--mono);font-size:12px;max-height:360px}
.kanban{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.kcol{background:var(--surface-2);border:1px solid var(--line);border-radius:8px;padding:10px}
.kcol h3{margin:0 0 8px;font-size:13px;display:flex;justify-content:space-between}
.kcard{background:#fff;border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:8px;font-size:12px}
.login-box{max-width:420px;margin:80px auto;background:#fff;border:1px solid var(--line);border-radius:var(--radius);padding:24px}
@media(max-width:860px){.app{grid-template-columns:1fr}.side{flex-direction:column}.nav{flex-direction:row;flex-wrap:wrap}}
</style>
</head>
<body>
<a class="skip" href="#conteudo">Pular para o conteúdo</a>
<div id="login-view" class="login-box" hidden>
  <div class="brand" style="margin-bottom:12px"><span class="dot"></span>OportunizaVaga Career OS</div>
  <p style="color:var(--tx2);margin-top:0">Acesso privado local/Tailscale. Informe o token salvo em <code>career_os.token</code> (chmod 600).</p>
  <div id="login-err" class="err" hidden></div>
  <form id="login-form" class="row" style="flex-direction:column;align-items:stretch">
    <label for="token-inp">Token de acesso</label>
    <input id="token-inp" type="password" autocomplete="current-password" required placeholder="Bearer token local">
    <button type="submit" class="btn">Entrar</button>
  </form>
</div>
<div id="app-view" class="app" hidden>
  <aside class="side">
    <div class="brand"><span class="dot"></span>Career OS</div>
    <nav class="nav" aria-label="Áreas do Career OS" id="nav"></nav>
    <div class="side-foot">
      <div>Somente local / Tailscale</div>
      <div>UTC no DB · America/Fortaleza na UI</div>
      <div style="margin-top:8px"><button type="button" class="btn btn-sec" id="btn-logout" style="width:100%">Sair</button></div>
    </div>
  </aside>
  <main class="main" id="conteudo" tabindex="-1">
    <div class="topbar">
      <div class="badges" id="top-badges"></div>
      <div class="row" style="margin:0">
        <button type="button" class="btn btn-sec" id="btn-refresh">Atualizar</button>
        <button type="button" class="btn btn-bad" id="btn-pause">Pausa global</button>
      </div>
    </div>
    <div id="flash"></div>
    <section id="view"></section>
  </main>
</div>
<script>
const AREAS = [
  ['hoje','Hoje'],['radar','Radar'],['empresas','Empresas'],['processos','Processos'],
  ['resume','Resume Studio'],['entrevistas','Interview Lab'],['agentes','Agents HQ'],
  ['relatorios','Relatórios'],['config','Configurações']
];
let state = { area: 'hoje', csrf: null, paused: false, mode: 'shadow' };

function esc(v){
  return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function flash(msg, kind='ok'){
  const el = document.getElementById('flash');
  el.innerHTML = msg ? `<div class="${kind==='err'?'err':'ok'}" role="status">${esc(msg)}</div>` : '';
}
async function api(path, opts={}){
  const headers = Object.assign({'Content-Type':'application/json'}, opts.headers || {});
  if (state.csrf && opts.method && opts.method !== 'GET') headers['X-CSRF-Token'] = state.csrf;
  const r = await fetch(path, Object.assign({credentials:'same-origin'}, opts, {headers}));
  if (r.status === 401) { showLogin(); throw new Error('Sessão expirada ou token inválido'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Erro HTTP ${r.status}`);
  return data;
}
function showLogin(){
  document.getElementById('app-view').hidden = true;
  document.getElementById('login-view').hidden = false;
}
function showApp(){
  document.getElementById('login-view').hidden = true;
  document.getElementById('app-view').hidden = false;
  renderNav();
  loadArea(state.area);
}
function renderNav(){
  document.getElementById('nav').innerHTML = AREAS.map(([id,lbl]) =>
    `<button type="button" data-area="${id}" ${state.area===id?'aria-current="page"':''}><span>${esc(lbl)}</span></button>`
  ).join('');
  document.querySelectorAll('#nav button').forEach(b => b.onclick = () => { state.area = b.dataset.area; renderNav(); flash(''); loadArea(state.area); });
}
function renderTopBadges(doc){
  state.paused = Boolean(doc?.global_pause);
  state.mode = doc?.operation_mode || 'shadow';
  document.getElementById('top-badges').innerHTML = `
    <span class="badge ${state.paused?'badge-bad':'badge-chart'}">${state.paused?'PAUSA GLOBAL ATIVA':'Modo: '+esc(state.mode)}</span>
    <span class="badge badge-bad">Gupy nova: BLOQUEADA</span>
    <span class="badge badge-ok">Custo adicional alvo: R$ 0</span>
    <span class="badge">DB: ${doc?.ok?'OK':'ATENÇÃO'}</span>`;
  document.getElementById('btn-pause').textContent = state.paused ? 'Retomar operação' : 'Pausa global';
}
async function loadArea(area){
  const v = document.getElementById('view');
  v.innerHTML = '<div class="empty">Carregando dados reais...</div>';
  try {
    const doc = await api('/api/doctor');
    renderTopBadges(doc);
    if (area === 'hoje') return await renderHoje(v, doc);
    if (area === 'radar') return await renderRadar(v);
    if (area === 'empresas') return await renderEmpresas(v);
    if (area === 'processos') return await renderProcessos(v);
    if (area === 'resume') return await renderResume(v);
    if (area === 'entrevistas') return await renderEntrevistas(v);
    if (area === 'agentes') return await renderAgentes(v, doc);
    if (area === 'relatorios') return await renderRelatorios(v);
    if (area === 'config') return await renderConfig(v, doc);
  } catch (e) {
    v.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
}
async function renderHoje(v, doc){
  const [tb, obs, nst] = await Promise.all([api('/api/today'), api('/api/observability'), api('/api/notify/status')]);
  const app = tb.applications_summary || {};
  const decs = tb.what_to_do_today || [];
  const prio = tb.priority_opportunities || [];
  const natal = tb.natal_priority_opportunities || [];
  const ags = tb.agents || [];
  v.innerHTML = `
    <div class="panel" style="border-left:4px solid var(--brand-cobalt)">
      <h2>Próxima ação recomendada</h2>
      <p style="margin:0;font-weight:700">${esc(tb.next_action)}</p>
      <small style="color:var(--tx2)">Watchdog: ${tb.health?.ok?'OK':'ATENÇÃO'} (${tb.health?.anomaly_count ?? 0} anomalia(s)) · Telegram isolado: ${nst.enabled?'ATIVO':'DESATIVADO/SEM CRED'}</small>
    </div>
    <div class="tiles">
      <div class="tile"><small>Decisões hoje</small><b>${decs.length}</b><small>WAIT_APPROVAL</small></div>
      <div class="tile"><small>Vagas novas verificadas</small><b>${tb.new_verified_opportunities ?? 0}</b><small>published_at comprovada</small></div>
      <div class="tile"><small>Processos ativos</small><b>${tb.active_processes_count ?? 0}</b><small>Total: ${app.total ?? 0} · Gupy RO: ${app.gupy_historical_readonly ?? 0}</small></div>
      <div class="tile"><small>Entrevistas / Prazos</small><b>${(tb.upcoming_interviews||[]).length} / ${(tb.open_deadlines||[]).length}</b><small>DLQ: ${obs.dlq_open} · Circuitos: ${(obs.open_circuits||[]).length}</small></div>
    </div>
    <div class="panel"><h2>Top oportunidades elegíveis (Natal: ${natal.length} · Geral: ${prio.length})</h2>
      ${prio.length ? `<table><tr><th>Score</th><th>Título</th><th>Empresa</th><th>Local</th><th>Confiança</th></tr>
      ${prio.map(o => `<tr><td><b>${esc(o.score)}</b> <span class="badge">${esc(o.priority)}</span></td><td>${esc(o.title)}</td><td>${esc(o.company_name||'—')}</td><td>${esc(o.location||'—')}</td><td>${esc(o.confidence_label)}</td></tr>`).join('')}</table>`
      : '<div class="empty">Nenhuma oportunidade elegível com score calculado nesta janela.</div>'}
    </div>
    <div class="panel"><h2>Entregas dos agentes</h2>
      <table><tr><th>Agente</th><th>Status real</th><th>Última entrega</th></tr>
      ${ags.map(a => `<tr><td><b>${esc(a.agent_id)}</b></td><td><span class="badge">${esc(a.status)}</span></td><td>${esc(a.last_delivery_at||'—')}</td></tr>`).join('')}</table>
    </div>
    <div class="panel"><h2>Decisões pendentes (aprovação manual)</h2>
      ${decs.length ? `<table><tr><th>ID</th><th>Ação</th><th>Oportunidade</th><th>Hash</th><th>Ações</th></tr>
      ${decs.map(d => `<tr><td><code>${esc(d.id)}</code></td><td>${esc(d.action_type)}</td><td>${esc(d.opportunity_id||'—')}</td><td><code>${esc((d.payload_hash||'').slice(0,12))}</code></td>
      <td><button class="btn" data-approve="${esc(d.id)}" data-hash="${esc(d.payload_hash)}">Aprovar</button></td></tr>`).join('')}</table>`
      : '<div class="empty">Nenhuma aprovação pendente. Modo shadow/prepare não envia candidaturas automaticamente.</div>'}
    </div>`;
  v.querySelectorAll('[data-approve]').forEach(b => b.onclick = async () => {
    try { await api('/api/approvals/approve', {method:'POST', body: JSON.stringify({id:b.dataset.approve, hash:b.dataset.hash})}); flash('Aprovação registrada com hash verificado.'); loadArea('hoje'); }
    catch (e) { flash(e.message, 'err'); }
  });
}
async function renderRadar(v){
  const res = await api('/api/opportunities?limit=50');
  v.innerHTML = `<div class="panel"><h2>Radar de oportunidades (${res.total} indexadas)</h2>
    <form id="rf" class="row">
      <input name="q" placeholder="Buscar título, empresa ou cidade" style="min-width:240px">
      <select name="work_mode"><option value="">Modalidade</option><option value="REMOTO">Remoto</option><option value="HIBRIDO">Híbrido</option><option value="PRESENCIAL">Presencial</option></select>
      <label><input type="checkbox" name="recent"> Só recentes verificadas</label>
      <label><input type="checkbox" name="gupy"> Incluir bloqueio Gupy</label>
      <button class="btn" type="submit">Filtrar</button>
    </form>
    <div id="rtbl"></div></div>`;
  const draw = data => {
    document.getElementById('rtbl').innerHTML = data.items.length ?
      `<table><tr><th>Título</th><th>Empresa</th><th>Local / Modelo</th><th>Verificação</th><th>Publicada</th><th>Score</th></tr>
      ${data.items.map(o => `<tr><td>${o.canonical_url?`<a href="${esc(o.canonical_url)}" target="_blank" rel="noopener noreferrer">${esc(o.title)}</a>`:esc(o.title)}</td>
      <td>${esc(o.company_name||'—')}</td><td>${esc(o.location||'—')} · ${esc(o.work_mode)}</td>
      <td>${esc(o.verification_status)}${o.gupy_blocked?' <span class="badge badge-bad">GUPY</span>':''}</td>
      <td>${esc(o.published_at||'desconhecida')}</td><td>${o.score!=null?esc(o.score)+' ('+esc(o.priority)+')':'—'}</td></tr>`).join('')}</table>`
      : '<div class="empty">Nenhuma oportunidade encontrada para este filtro.</div>';
  };
  draw(res);
  document.getElementById('rf').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    const qs = new URLSearchParams({limit:'50', q:f.q.value, work_mode:f.work_mode.value, recent:f.recent.checked?'1':'', gupy:f.gupy.checked?'1':''});
    draw(await api('/api/opportunities?'+qs));
  };
}
async function renderEmpresas(v){
  const [orgs, cts] = await Promise.all([api('/api/companies'), api('/api/contacts')]);
  v.innerHTML = `<div class="panel"><h2>Empresas (${orgs.items.length})</h2>
    <form id="cf" class="row">
      <input name="name" required placeholder="Nome da empresa"><input name="city" placeholder="Cidade (ex: Natal)">
      <input name="sector" placeholder="Setor"><input name="careers_url" placeholder="https://carreiras...">
      <label><input type="checkbox" name="local"> RN local</label><button class="btn" type="submit">Salvar</button>
    </form>
    ${orgs.items.length ? `<table><tr><th>Empresa</th><th>Cidade</th><th>Setor</th><th>Vagas</th><th>Contatos</th></tr>
    ${orgs.items.slice(0,80).map(o => `<tr><td>${esc(o.name)}</td><td>${esc(o.city||'—')}</td><td>${esc(o.sector||'—')}</td><td>${o.opp_count}</td><td>${o.contact_count}</td></tr>`).join('')}</table>`
    : '<div class="empty">Nenhuma empresa cadastrada.</div>'}</div>
    <div class="panel"><h2>Contatos públicos profissionais (${cts.items.length})</h2>
      ${cts.items.length ? `<table><tr><th>Nome</th><th>Tipo</th><th>Fonte</th><th>Status</th><th>Ação</th></tr>
      ${cts.items.map(c => `<tr><td>${esc(c.name)}</td><td>${esc(c.contact_type)}</td><td>${esc(c.source)}</td><td>${c.opt_out?'OPT_OUT':'PUBLIC_READONLY'}</td>
      <td>${c.opt_out?'—':`<button class="btn btn-sec" data-oo="${esc(c.id)}">Opt-out</button>`}</td></tr>`).join('')}</table>`
      : '<div class="empty">Nenhum contato público cadastrado. Não realizamos scraping de contatos pessoais.</div>'}</div>`;
  document.getElementById('cf').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try { await api('/api/companies', {method:'POST', body:JSON.stringify({name:f.name.value,city:f.city.value||null,sector:f.sector.value||null,careers_url:f.careers_url.value||null,is_local_rn:f.local.checked})}); flash('Empresa salva.'); loadArea('empresas'); }
    catch(err){ flash(err.message,'err'); }
  };
  v.querySelectorAll('[data-oo]').forEach(b => b.onclick = async () => {
    try { await api('/api/contacts/opt-out', {method:'POST', body:JSON.stringify({id:b.dataset.oo})}); flash('Opt-out registrado.'); loadArea('empresas'); }
    catch(err){ flash(err.message,'err'); }
  });
}
async function renderProcessos(v){
  const k = await api('/api/applications/kanban');
  const cols = Object.entries(k.columns || {});
  v.innerHTML = `<div class="panel"><h2>Kanban de processos (${k.total} registros)</h2>
    ${cols.length ? `<div class="kanban">${cols.map(([st, list]) => `<div class="kcol"><h3><span>${esc(st)}</span><span>${list.length}</span></h3>
      ${list.slice(0,25).map(a => `<div class="kcard"><b>${esc(a.company_name||'—')}</b><div>${esc(a.role_title)}</div>
      <div style="color:var(--tx2)">${esc(a.portal_name||'—')} ${a.is_gupy_historical?'<span class="badge">Gupy RO</span>':''}</div></div>`).join('')}
      ${list.length>25?`<small>+${list.length-25} registros</small>`:''}</div>`).join('')}</div>`
    : '<div class="empty">Nenhuma candidatura registrada.</div>'}</div>`;
}
async function renderResume(v){
  const [facts, vers] = await Promise.all([api('/api/cv/facts'), api('/api/cv/versions')]);
  v.innerHTML = `<div class="panel"><h2>Banco de fatos verificados (${facts.items.length})</h2>
    <form id="ff" class="row">
      <select name="section">
        <option>EXPERIÊNCIA PROFISSIONAL</option><option>PROJETOS SELECIONADOS</option>
        <option>COMPETÊNCIAS TÉCNICAS</option><option>FORMAÇÃO ACADÊMICA, CURSOS E IDIOMAS</option>
      </select>
      <input name="exp" placeholder="Experiência / Empresa"><input name="prov" required placeholder="Proveniência">
      <input name="stmt" required placeholder="Fato comprovado" style="min-width:260px">
      <button class="btn" type="submit">Adicionar fato</button>
    </form>
    <div class="row"><input id="kw" placeholder="Keywords ATS (ex: java,spring,docker)"><button class="btn btn-sec" id="btn-render-cv">Gerar preview factual</button></div>
    <div id="cv-out"></div>
    <h3>Versões salvas (${vers.items.length})</h3>
    ${vers.items.length ? `<table><tr><th>Versão</th><th>SHA256</th><th>Status</th><th>ATS</th></tr>
      ${vers.items.map(x => `<tr><td>${esc(x.version)}</td><td><code>${esc(x.sha256.slice(0,12))}</code></td><td>${esc(x.approval_status)}</td><td>${x.ats_pct!=null?esc(x.ats_pct)+'%':'—'}</td></tr>`).join('')}</table>`
    : '<div class="empty">Nenhuma versão salva ainda.</div>'}</div>`;
  document.getElementById('ff').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try { await api('/api/cv/facts', {method:'POST', body:JSON.stringify({section:f.section.value,experience_key:f.exp.value||null,provenance:f.prov.value,statement:f.stmt.value})}); flash('Fato salvo.'); loadArea('resume'); }
    catch(err){ flash(err.message,'err'); }
  };
  document.getElementById('btn-render-cv').onclick = async () => {
    const r = await api('/api/cv/render?keywords='+encodeURIComponent(document.getElementById('kw').value));
    document.getElementById('cv-out').innerHTML = `<pre>${esc(r.markdown)}</pre><small>Lacunas sem invenção: ${esc(JSON.stringify(r.evidence_gaps_request_user))}</small>`;
  };
}
async function renderEntrevistas(v){
  const res = await api('/api/interviews/kits');
  v.innerHTML = `<div class="panel"><h2>Interview Lab (${res.items.length} kits)</h2>
    <form id="kf" class="row"><input name="company" required placeholder="Empresa"><input name="role" required placeholder="Cargo"><button class="btn" type="submit">Gerar kit</button></form>
    ${res.items.length ? res.items.map(k => `<div class="kcard"><b>${esc(k.company_name)} — ${esc(k.role_title)}</b><pre>${esc(JSON.stringify(k.kit.star_prompts,null,2))}</pre></div>`).join('')
    : '<div class="empty">Nenhum kit criado ainda. Testes seletivos reais nunca são automatizados.</div>'}</div>`;
  document.getElementById('kf').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try { await api('/api/interviews/kits', {method:'POST', body:JSON.stringify({company:f.company.value, role:f.role.value})}); flash('Kit gerado.'); loadArea('entrevistas'); }
    catch(err){ flash(err.message,'err'); }
  };
}
async function renderAgentes(v, doc){
  const [hist, center] = await Promise.all([api('/api/handoff/history'), api('/api/agents/center')]);
  const cards = center.agents || [];
  window.__agentPrompts = {};
  cards.forEach(c => { window.__agentPrompts[c.agent_id] = c.prompt_markdown || ''; });
  v.innerHTML = `<div class="panel"><h2>Agent Activation Center (${esc(center.schema_name)})</h2>
    <div class="kanban">
      ${cards.map(c => `<div class="kcol">
        <h3><span>${esc(c.agent_id)}</span><span class="badge">${esc(c.status)}</span></h3>
        <div style="font-size:12px;color:var(--tx2);margin-bottom:6px">${esc(c.role)}</div>
        <div style="font-size:12px"><b>Agenda:</b> ${esc(c.expected_schedule)}</div>
        <div style="font-size:12px"><b>Última entrega:</b> ${esc(c.last_delivery_at||'nenhuma comprovada')}</div>
        <div style="font-size:12px;margin-bottom:8px"><b>Transporte:</b> ${esc(c.transport)}</div>
        <div class="row" style="margin-bottom:6px">
          <button type="button" class="btn" data-copy="${esc(c.agent_id)}" ${c.prompt_available?'':'disabled'}>Copiar prompt</button>
          <button type="button" class="btn btn-sec" data-fb="${esc(c.agent_id)}">Feedback</button>
        </div>
        <ol style="font-size:11px;color:var(--tx2);padding-left:18px;margin:6px 0 0">
          ${(c.activation_steps||[]).map(s => `<li>${esc(s)}</li>`).join('')}
        </ol>
      </div>`).join('')}
    </div>
    <div id="ag-fb-out" style="margin-top:10px"></div></div>
    <div class="panel"><h2>Status consolidado (incl. MX-1 e Dexter)</h2>
    <table><tr><th>Agente</th><th>Status comprovado</th><th>Última entrega</th><th>Erro</th></tr>
    ${(doc.agents||[]).map(a => `<tr><td><b>${esc(a.agent_id)}</b></td><td><span class="badge">${esc(a.status)}</span></td><td>${esc(a.last_delivery_at||'—')}</td><td>${esc(a.last_error||'—')}</td></tr>`).join('')}</table></div>
    <div class="panel"><h2>Agent Gateway — Importar handoff v1 (JSON / CSV / Markdown)</h2>
      <textarea id="hf-raw" placeholder='Cole aqui o relatório OPORTUNIZAVAGA_HANDOFF_v1...'></textarea>
      <div class="row" style="margin-top:8px">
        <button class="btn btn-sec" id="hf-prev">Preview (dry-run)</button>
        <button class="btn" id="hf-imp">Importar e gerar ACK</button>
      </div>
      <div id="hf-out"></div>
    </div>
    <div class="panel"><h2>Histórico de importações (${hist.items.length})</h2>
      ${hist.items.length ? `<table><tr><th>Agente</th><th>Run ID</th><th>ACK</th><th>Acc/Dup/Quar/Rej</th><th>Recebido</th></tr>
      ${hist.items.map(h => `<tr><td>${esc(h.agent)}</td><td><code>${esc(h.run_id)}</code></td><td>${esc(h.ack_status)}</td><td>${h.accepted_count}/${h.duplicate_count}/${h.quarantined_count}/${h.rejected_count}</td><td>${esc(h.received_at)}</td></tr>`).join('')}</table>`
      : '<div class="empty">Nenhum handoff real importado ainda.</div>'}</div>`;
  v.querySelectorAll('[data-copy]').forEach(b => b.onclick = async () => {
    const txt = window.__agentPrompts[b.dataset.copy] || '';
    try { await navigator.clipboard.writeText(txt); flash('Prompt de '+b.dataset.copy+' copiado.'); }
    catch { document.getElementById('ag-fb-out').innerHTML = `<pre>${esc(txt)}</pre>`; flash('Clipboard bloqueado; prompt exibido abaixo para cópia manual.'); }
  });
  v.querySelectorAll('[data-fb]').forEach(b => b.onclick = async () => {
    try { const r = await api('/api/handoff/feedback/'+encodeURIComponent(b.dataset.fb)); document.getElementById('ag-fb-out').innerHTML = `<pre>${esc(JSON.stringify(r.feedback,null,2))}</pre>`; }
    catch(e){ flash(e.message,'err'); }
  });
  document.getElementById('hf-prev').onclick = async () => {
    try { const r = await api('/api/handoff/preview', {method:'POST', body:JSON.stringify({raw:document.getElementById('hf-raw').value})}); document.getElementById('hf-out').innerHTML = `<pre>${esc(JSON.stringify(r,null,2))}</pre>`; }
    catch(e){ flash(e.message,'err'); }
  };
  document.getElementById('hf-imp').onclick = async () => {
    try { const r = await api('/api/handoff/import', {method:'POST', body:JSON.stringify({raw:document.getElementById('hf-raw').value})}); document.getElementById('hf-out').innerHTML = `<pre>${esc(JSON.stringify(r,null,2))}</pre>`; flash('Handoff processado: '+r.ack_status); }
    catch(e){ flash(e.message,'err'); }
  };
}
async function renderRelatorios(v){
  const [an, obs] = await Promise.all([api('/api/analytics'), api('/api/observability')]);
  v.innerHTML = `<div class="panel"><h2>Analytics detalhado (denominadores explícitos)</h2>
    <div class="tiles">
      <div class="tile"><small>Cobertura Natal/RN</small><b>${an.natal_rn_coverage ?? 0}</b></div>
      <div class="tile"><small>Taxa entrevista</small><b>${an.applications?.interview_rate_pct!=null?an.applications.interview_rate_pct+'%':'—'}</b><small>Base: ${an.applications?.interview_rate_denominator ?? 0}</small></div>
      <div class="tile"><small>Custo registrado</small><b>R$ ${obs.budget?.cost_brl ?? 0}</b><small>Meta: R$ 0</small></div>
      <div class="tile"><small>Cache vivo</small><b>${obs.cache_entries_live ?? 0}</b></div>
    </div>
    <pre>${esc(JSON.stringify(an, null, 2))}</pre></div>`;
}
async function renderConfig(v, doc){
  const dlq = await api('/api/dlq');
  v.innerHTML = `<div class="panel"><h2>Configurações, backups e DLQ</h2>
    <pre>${esc(JSON.stringify({operation_mode:doc.operation_mode,global_pause:doc.global_pause,gupy_new_applications:doc.gupy_new_applications,heavy_job_limit:doc.heavy_job_limit,cost_target_brl:doc.cost_target_brl}, null, 2))}</pre>
    <div class="row">
      <button class="btn" id="btn-bk">Criar backup SQLite</button>
      <a class="btn btn-sec" href="/api/export/applications?format=csv" style="text-decoration:none;display:inline-flex;align-items:center">Exportar aplicações CSV</a>
      <a class="btn btn-sec" href="/api/export/opportunities?format=json" style="text-decoration:none;display:inline-flex;align-items:center">Exportar oportunidades JSON</a>
    </div>
    <h3>Dead-Letter Queue (${dlq.items.length})</h3>
    ${dlq.items.length ? `<table><tr><th>ID</th><th>Kind</th><th>Categoria</th><th>Externa</th><th>Ação</th></tr>
    ${dlq.items.map(d => `<tr><td><code>${esc(d.id)}</code></td><td>${esc(d.kind)}</td><td>${esc(d.error_category||'—')}</td><td>${d.external_action?'SIM (bloqueado)':'NÃO'}</td>
    <td>${d.external_action?'Reconciliar manual':`<button class="btn btn-sec" data-rpl="${esc(d.id)}">Replay</button>`}</td></tr>`).join('')}</table>`
    : '<div class="empty">DLQ vazia.</div>'}</div>`;
  document.getElementById('btn-bk').onclick = async () => {
    try { const r = await api('/api/backups/create', {method:'POST', body:'{}'}); flash('Backup criado e verificado: '+r.sha256.slice(0,12)); }
    catch(e){ flash(e.message,'err'); }
  };
  v.querySelectorAll('[data-rpl]').forEach(b => b.onclick = async () => {
    try { await api('/api/dlq/replay', {method:'POST', body:JSON.stringify({id:b.dataset.rpl})}); flash('Job reenfileirado.'); loadArea('config'); }
    catch(e){ flash(e.message,'err'); }
  });
}
document.getElementById('btn-refresh').onclick = () => loadArea(state.area);
document.getElementById('btn-pause').onclick = async () => {
  try { await api('/api/config/pause', {method:'POST', body:JSON.stringify({paused:!state.paused})}); flash(state.paused?'Operação retomada.':'Pausa global ativada.'); loadArea(state.area); }
  catch(e){ flash(e.message,'err'); }
};
document.getElementById('btn-logout').onclick = async () => { await fetch('/api/auth/logout',{method:'POST'}); state.csrf=null; showLogin(); };
document.getElementById('login-form').onsubmit = async e => {
  e.preventDefault();
  const tok = document.getElementById('token-inp').value;
  const r = await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:tok})});
  const d = await r.json().catch(()=>({}));
  if (!r.ok){ const el=document.getElementById('login-err'); el.textContent=d.error||'Token inválido'; el.hidden=false; return; }
  state.csrf = d.csrf_token; document.getElementById('token-inp').value=''; showApp();
};
(async () => {
  try { const s = await fetch('/api/auth/session',{credentials:'same-origin'}); if (s.ok){ const d = await s.json(); state.csrf = d.csrf_token; showApp(); } else showLogin(); }
  catch { showLogin(); }
})();
</script>
</body>
</html>
"""
