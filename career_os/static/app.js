'use strict';

// OportunizaVaga Career OS — Frontend Estático Privado (v5)
// Sem inline scripts/styles, CSP script-src 'self', escape estrito contra XSS.

const NAV_GROUPS = [
  {
    group: 'OPERAR',
    items: [
      { id: 'hoje', label: 'Hoje' },
      { id: 'radar', label: 'Radar de vagas' },
      { id: 'prioridades', label: 'Prioridades' },
    ],
  },
  {
    group: 'RELACIONAMENTOS',
    items: [
      { id: 'empresas', label: 'Empresas' },
      { id: 'contatos', label: 'Contatos' },
    ],
  },
  {
    group: 'ACOMPANHAR',
    items: [
      { id: 'processos', label: 'Pipeline (Kanban)' },
      { id: 'entrevistas', label: 'Interview Lab' },
    ],
  },
  {
    group: 'DESENVOLVER',
    items: [
      { id: 'resume', label: 'Resume Studio' },
    ],
  },
  {
    group: 'INTELIGÊNCIA',
    items: [
      { id: 'mercado', label: 'Mercado de Natal' },
      { id: 'relatorios', label: 'Relatórios' },
    ],
  },
  {
    group: 'SISTEMA',
    items: [
      { id: 'agentes', label: 'Agents HQ' },
      { id: 'hub', label: 'Agent Hub' },
      { id: 'inbox', label: 'Inbox' },
      { id: 'config', label: 'Configurações' },
    ],
  },
];

const NAV_FLAT = NAV_GROUPS.flatMap(g => g.items.map(it => ({ ...it, group: g.group })));

const state = {
  area: 'hoje',
  csrf: null,
  paused: false,
  mode: 'shadow',
  prompts: {},
  schemaText: '',
  lastAck: null,
};

function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, ch => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
  ));
}

function setAuthState(nextState, bannerText = '') {
  document.body.dataset.authState = nextState;
  const banner = document.getElementById('login-banner');
  if (banner) {
    if (bannerText) {
      banner.textContent = bannerText;
      banner.hidden = false;
    } else {
      banner.textContent = '';
      banner.hidden = true;
    }
  }
  if (nextState !== 'authenticated') {
    state.csrf = null;
    const view = document.getElementById('view');
    if (view) view.innerHTML = '';
    const nav = document.getElementById('nav');
    if (nav) nav.innerHTML = '';
    const badges = document.getElementById('top-badges');
    if (badges) badges.innerHTML = '';
  }
}

function flash(msg, kind = 'ok') {
  const el = document.getElementById('flash');
  if (!el) return;
  if (!msg) { el.innerHTML = ''; return; }
  const cls = kind === 'err' ? 'alert-error' : (kind === 'info' ? 'alert-info' : 'alert-ok');
  el.innerHTML = `<div class="alert ${cls}">${esc(msg)}</div>`;
}

function setTheme(theme) {
  const t = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('career_theme', t); } catch {}
}

function toggleMenu(open) {
  const sb = document.querySelector('.sidebar');
  const btn = document.getElementById('btn-menu');
  const next = typeof open === 'boolean' ? open : !sb.classList.contains('is-open');
  sb.classList.toggle('is-open', next);
  if (btn) btn.setAttribute('aria-expanded', String(next));
}

async function api(path, opts = {}) {
  const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
  if (state.csrf && opts.method && opts.method !== 'GET') {
    headers['X-CSRF-Token'] = state.csrf;
  }
  const resp = await fetch(path, Object.assign({ credentials: 'same-origin' }, opts, { headers }));
  if (resp.status === 401) {
    const body = await resp.json().catch(() => ({}));
    const expired = body.code === 'SESSION_EXPIRED';
    setAuthState(
      expired ? 'session_expired' : 'unauthenticated',
      expired ? 'Sua sessão expirou. Informe o token novamente para continuar.' : 'Sessão encerrada ou token inválido.'
    );
    throw new Error(expired ? 'Sessão expirada' : 'Não autenticado');
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Erro HTTP ${resp.status}`);
  }
  return data;
}

function renderNav() {
  const nav = document.getElementById('nav');
  nav.innerHTML = NAV_GROUPS.map(g => `
    <div class="nav-group">
      <div class="nav-group-label">${esc(g.group)}</div>
      ${g.items.map(it => `
        <button type="button" class="nav-btn" data-area="${esc(it.id)}"
                ${state.area === it.id ? 'aria-current="page"' : ''}>
          <span>${esc(it.label)}</span>
          <span class="nav-dot" aria-hidden="true"></span>
        </button>
      `).join('')}
    </div>
  `).join('');
  nav.querySelectorAll('[data-area]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.area = btn.dataset.area;
      toggleMenu(false);
      flash('');
      renderNav();
      loadArea(state.area);
      document.getElementById('main-content')?.focus({ preventScroll: true });
    });
  });
}

function updateTopbar(doc) {
  const meta = NAV_FLAT.find(x => x.id === state.area) || NAV_FLAT[0];
  document.getElementById('crumb-group').textContent = meta.group;
  document.getElementById('page-title').textContent = meta.label;
  state.paused = Boolean(doc?.global_pause);
  state.mode = doc?.operation_mode || 'shadow';
  document.getElementById('top-badges').innerHTML = `
    <span class="badge ${state.paused ? 'badge-bad' : 'badge-chart'}">${state.paused ? 'PAUSA GLOBAL' : 'Modo: ' + esc(state.mode)}</span>
    <span class="badge badge-bad">Gupy nova: bloqueada</span>
    <span class="badge ${doc?.ok ? 'badge-ok' : 'badge-bad'}">DB: ${doc?.ok ? 'íntegro' : 'atenção'}</span>
  `;
  const dot = document.getElementById('sf-dot');
  const stTxt = document.getElementById('sf-status');
  if (dot) dot.classList.toggle('is-bad', !doc?.ok);
  if (stTxt) stTxt.textContent = doc?.ok ? 'Operando (privado)' : 'Atenção no banco';
  document.getElementById('btn-pause').textContent = state.paused ? 'Retomar operação' : 'Pausa global';
}

function fmtDate(iso) {
  if (!iso) return 'desconhecida';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString('pt-BR', { timeZone: 'America/Fortaleza', dateStyle: 'short', timeStyle: 'short' });
}

function emptyState(title, detail) {
  return `<div class="empty-state"><strong>${esc(title)}</strong><div>${esc(detail)}</div></div>`;
}

async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    flash(`${label} copiado para a área de transferência.`);
  } catch {
    flash(`Não foi possível copiar automaticamente (${label}).`, 'info');
  }
}

// ---------- Views ----------
async function loadArea(area) {
  const view = document.getElementById('view');
  view.innerHTML = `<div class="empty-state"><strong>Carregando ${esc(area)}…</strong>Consultando API privada local.</div>`;
  try {
    const doc = await api('/api/doctor');
    updateTopbar(doc);
    switch (area) {
      case 'hoje': return await renderHoje(view);
      case 'radar': return await renderRadar(view);
      case 'prioridades': return await renderPrioridades(view);
      case 'empresas': return await renderEmpresas(view);
      case 'contatos': return await renderContatos(view);
      case 'processos': return await renderProcessos(view);
      case 'entrevistas': return await renderEntrevistas(view);
      case 'resume': return await renderResume(view);
      case 'mercado': return await renderMercado(view);
      case 'relatorios': return await renderRelatorios(view);
      case 'agentes': return await renderAgentes(view, doc);
      case 'hub': return await renderAgentHub(view);
      case 'inbox': return await renderInbox(view);
      case 'config': return await renderConfig(view, doc);
      default: return await renderHoje(view);
    }
  } catch (err) {
    if (document.body.dataset.authState === 'authenticated') {
      view.innerHTML = `<div class="alert alert-error">Falha ao carregar: ${esc(err.message)}</div>`;
    }
  }
}

async function renderHoje(v) {
  const [tb, obs, nst] = await Promise.all([api('/api/today'), api('/api/observability'), api('/api/notify/status')]);
  const app = tb.applications_summary || {};
  const decs = tb.what_to_do_today || [];
  const ags = tb.agents || [];
  const prio = tb.priority_opportunities || [];
  const natal = tb.natal_priority_opportunities || [];
  const wdOk = tb.health?.ok;

  v.innerHTML = `
    <div class="panel hero-action">
      <div class="kpi-label">Próxima ação recomendada</div>
      <div class="big-action">${esc(tb.next_action)}</div>
      <div class="kpi-sub">
        Watchdog: <b>${wdOk ? 'saudável' : 'atenção'}</b> (${tb.health?.anomaly_count ?? 0} anomalia(s)) ·
        Telegram isolado: <b>${nst.enabled ? 'ativo' : 'desativado'}</b> ·
        Candidaturas históricas preservadas: <b>${app.total ?? 0}</b>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Decisões hoje</div>
        <div class="kpi-value">${decs.length}</div>
        <div class="kpi-sub">Em WAIT_APPROVAL (aprovação manual)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Novas verificadas</div>
        <div class="kpi-value">${tb.new_verified_opportunities ?? 0}</div>
        <div class="kpi-sub">Com published_at comprovada (≠ backlog)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Processos ativos</div>
        <div class="kpi-value">${tb.active_processes_count ?? 0}</div>
        <div class="kpi-sub">Gupy histórica (read-only): ${app.gupy_historical_readonly ?? 0}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Entrevistas / Prazos</div>
        <div class="kpi-value">${(tb.upcoming_interviews || []).length} / ${(tb.open_deadlines || []).length}</div>
        <div class="kpi-sub">DLQ aberta: ${obs.dlq_open ?? 0} · Circuitos: ${(obs.open_circuits || []).length}</div>
      </div>
    </div>

    <div class="split-2">
      <div class="panel">
        <div class="panel-head">
          <h2>Fila de decisões (máx. 5)</h2>
          <span class="badge">${decs.length} pendente(s)</span>
        </div>
        ${decs.length ? `<div class="table-wrap"><table>
          <thead><tr><th>Ação</th><th>Oportunidade</th><th>Hash</th><th></th></tr></thead>
          <tbody>${decs.map(d => `<tr>
            <td>${esc(d.action_type)}</td>
            <td><code>${esc(d.opportunity_id || '—')}</code></td>
            <td><code>${esc(String(d.payload_hash || '').slice(0, 10))}</code></td>
            <td><button type="button" class="btn btn-primary btn-sm" data-approve="${esc(d.id)}" data-hash="${esc(d.payload_hash)}">Aprovar</button></td>
          </tr>`).join('')}</tbody></table></div>`
          : emptyState('Nenhuma decisão aguardando aprovação', 'Em modo shadow/prepare nenhuma candidatura é enviada automaticamente.')}
      </div>

      <div class="panel">
        <div class="panel-head"><h2>Status dos agentes e runtime</h2></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Agente</th><th>Integração local</th><th>Última entrega</th></tr></thead>
          <tbody>${ags.map(a => `<tr>
            <td><b>${esc(a.agent_id)}</b></td>
            <td><span class="badge ${a.status === 'ENTREGA COMPROVADA' ? 'badge-ok' : 'badge-warn'}">${esc(a.status)}</span></td>
            <td>${esc(fmtDate(a.last_delivery_at))}</td>
          </tr>`).join('')}</tbody>
        </table></div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <h2>Elegíveis históricas para revisão (Natal: ${natal.length} · Total mostrado: ${prio.length})</h2>
        <span class="badge badge-info">NÃO equivalem a vagas novas abertas</span>
      </div>
      ${prio.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Score</th><th>Cargo</th><th>Empresa</th><th>Local</th><th>Confiança</th></tr></thead>
        <tbody>${prio.map(o => `<tr>
          <td><b>${esc(o.score)}</b> <span class="badge">${esc(o.priority)}</span></td>
          <td>${esc(o.title)}</td>
          <td>${esc(o.company_name || '—')}</td>
          <td>${esc(o.location || 'não informado')}</td>
          <td><span class="badge ${o.confidence_label === 'CONFIRMADA' ? 'badge-ok' : 'badge-warn'}">${esc(o.confidence_label)}</span></td>
        </tr>`).join('')}</tbody></table></div>`
        : emptyState('Sem elegíveis ranqueadas', 'Importe novos handoffs verificados no Inbox ou Agents HQ.')}
    </div>
  `;

  v.querySelectorAll('[data-approve]').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await api('/api/approvals/approve', {
          method: 'POST',
          body: JSON.stringify({ id: btn.dataset.approve, hash: btn.dataset.hash }),
        });
        flash('Aprovação registrada com hash verificado.');
        loadArea('hoje');
      } catch (e) { flash(e.message, 'err'); }
    });
  });
}

async function renderRadar(v) {
  const res = await api('/api/opportunities?limit=50');
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Radar de oportunidades (${res.total} indexadas)</h2>
        <span class="badge badge-bad">Gupy bloqueada por padrão</span>
      </div>
      <form id="radar-form" class="form-row">
        <input class="input" name="q" placeholder="Cargo, empresa ou cidade (ex: Natal, Java)">
        <select class="select" name="work_mode">
          <option value="">Qualquer modalidade</option>
          <option value="REMOTO">Remoto</option>
          <option value="HIBRIDO">Híbrido</option>
          <option value="PRESENCIAL">Presencial</option>
        </select>
        <label><input type="checkbox" name="recent"> Só confirmadas recentes</label>
        <label><input type="checkbox" name="date_unknown"> Só sem data</label>
        <label><input type="checkbox" name="gupy"> Incluir Gupy bloqueada</label>
        <button type="submit" class="btn btn-primary btn-sm">Filtrar</button>
      </form>
      <div id="radar-tbl"></div>
    </div>`;
  const draw = data => {
    const el = document.getElementById('radar-tbl');
    if (!data.items.length) {
      el.innerHTML = emptyState('Nenhuma oportunidade para este filtro', 'Tente ampliar a busca ou desmarcar filtros restritivos.');
      return;
    }
    el.innerHTML = `<div class="table-wrap"><table>
      <thead><tr><th>Cargo</th><th>Empresa</th><th>Local / Modelo</th><th>Verificação</th><th>Publicada em</th><th>Score</th></tr></thead>
      <tbody>${data.items.map(o => `<tr>
        <td>${o.canonical_url ? `<a href="${esc(o.canonical_url)}" target="_blank" rel="noopener noreferrer">${esc(o.title)}</a>` : esc(o.title)}</td>
        <td>${esc(o.company_name || '—')}</td>
        <td>${esc(o.location || 'não informado')} · ${esc(o.work_mode)}</td>
        <td><span class="badge ${o.verification_status === 'CONFIRMADA_RECENTE' ? 'badge-ok' : 'badge-warn'}">${esc(o.verification_status)}</span>${o.gupy_blocked ? ' <span class="badge badge-bad">GUPY</span>' : ''}</td>
        <td>${esc(o.published_at ? fmtDate(o.published_at) : 'sem data')}</td>
        <td>${o.score != null ? `<b>${esc(o.score)}</b> (${esc(o.priority)})` : '—'}</td>
      </tr>`).join('')}</tbody></table></div>`;
  };
  draw(res);
  document.getElementById('radar-form').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target;
    const qs = new URLSearchParams({
      limit: '50', q: f.q.value, work_mode: f.work_mode.value,
      recent: f.recent.checked ? '1' : '',
      date_unknown: f.date_unknown.checked ? '1' : '',
      gupy: f.gupy.checked ? '1' : '',
    });
    draw(await api('/api/opportunities?' + qs));
  });
}

async function renderPrioridades(v) {
  const [rk, rkn] = await Promise.all([api('/api/intelligence/ranking'), api('/api/intelligence/ranking?natal=1')]);
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Career Intelligence Engine — Ranking explicado</h2>
        <span class="badge badge-info">${rk.eligible_count} elegíveis avaliadas (backlog incluído)</span>
      </div>
      <p class="lead">${esc(rk.note)} Prioridade Natal/RN: <b>${rkn.eligible_count}</b> item(ns).</p>
      ${rk.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Score</th><th>Cargo / Empresa</th><th>Recência</th><th>Explicação por critério</th></tr></thead>
        <tbody>${rk.items.map(o => `<tr>
          <td><b>${esc(o.score)}/100</b><br><span class="badge">${esc(o.priority)}</span></td>
          <td><b>${esc(o.title)}</b><br><span class="kpi-sub">${esc(o.company_name || '—')} · ${esc(o.location || 'n/d')}</span></td>
          <td><span class="badge ${o.recency_bucket.startsWith('P') ? 'badge-ok' : 'badge-warn'}">${esc(o.recency_bucket)}</span></td>
          <td><code style="font-size:11px">${esc(Object.entries(o.breakdown).map(([k, val]) => `${k}:${val.score}/${val.max}`).join(' · '))}</code></td>
        </tr>`).join('')}</tbody></table></div>`
        : emptyState('Sem oportunidades ranqueadas', 'Importe vagas via Inbox ou Agents HQ.')}
    </div>`;
}

async function renderEmpresas(v) {
  const orgs = await api('/api/companies');
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head"><h2>Banco de empresas (${orgs.items.length})</h2></div>
      <form id="co-form" class="form-row">
        <input class="input" name="name" required placeholder="Nome da empresa">
        <input class="input" name="city" placeholder="Cidade (ex: Natal)">
        <input class="input" name="state" placeholder="UF (ex: RN)" style="max-width:100px">
        <input class="input" name="sector" placeholder="Setor">
        <input class="input" name="careers_url" placeholder="https://carreiras...">
        <label><input type="checkbox" name="local"> RN local</label>
        <button type="submit" class="btn btn-primary btn-sm">Salvar</button>
      </form>
      ${orgs.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Empresa</th><th>Local</th><th>Setor</th><th>Carreiras</th><th>Vagas</th></tr></thead>
        <tbody>${orgs.items.slice(0, 80).map(o => `<tr>
          <td><b>${esc(o.name)}</b></td>
          <td>${esc(o.city || '—')}${o.state ? '/' + esc(o.state) : ''} ${o.is_local_rn ? '<span class="badge badge-ok">RN</span>' : ''}</td>
          <td>${esc(o.sector || '—')}</td>
          <td>${o.careers_url ? `<a href="${esc(o.careers_url)}" target="_blank" rel="noopener noreferrer">oficial</a>` : '—'}</td>
          <td>${o.opp_count}</td>
        </tr>`).join('')}</tbody></table></div>`
        : emptyState('Nenhuma empresa cadastrada', 'Adicione empregadores locais acima ou importe relatórios do GEMINI_03.')}
    </div>`;
  document.getElementById('co-form').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target;
    try {
      await api('/api/companies', {
        method: 'POST',
        body: JSON.stringify({
          name: f.name.value, city: f.city.value || null, state: f.state.value || null,
          sector: f.sector.value || null, careers_url: f.careers_url.value || null, is_local_rn: f.local.checked,
        }),
      });
      flash('Empresa salva com auditoria.');
      loadArea('empresas');
    } catch (err) { flash(err.message, 'err'); }
  });
}

async function renderContatos(v) {
  const cts = await api('/api/contacts');
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head"><h2>Contatos públicos profissionais (${cts.items.length})</h2></div>
      <p class="lead">Somente contatos institucionais/públicos com fonte declarada e opt-out imediato.</p>
      ${cts.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Nome</th><th>Tipo</th><th>Fonte</th><th>Permissão</th><th></th></tr></thead>
        <tbody>${cts.items.map(c => `<tr>
          <td><b>${esc(c.name)}</b></td><td>${esc(c.contact_type)}</td><td>${esc(c.source)}</td>
          <td><span class="badge ${c.opt_out ? 'badge-bad' : 'badge-ok'}">${c.opt_out ? 'OPT_OUT' : 'PUBLIC_READONLY'}</span></td>
          <td>${c.opt_out ? '—' : `<button type="button" class="btn btn-secondary btn-sm" data-oo="${esc(c.id)}">Opt-out</button>`}</td>
        </tr>`).join('')}</tbody></table></div>`
        : emptyState('Nenhum contato público registrado', 'Não realizamos scraping de contatos pessoais nem automação de DMs.')}
    </div>`;
  v.querySelectorAll('[data-oo]').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await api('/api/contacts/opt-out', { method: 'POST', body: JSON.stringify({ id: btn.dataset.oo }) });
        flash('Opt-out registrado.');
        loadArea('contatos');
      } catch (e) { flash(e.message, 'err'); }
    });
  });
}

async function renderProcessos(v) {
  const k = await api('/api/applications/kanban');
  const cols = Object.entries(k.columns || {});
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Pipeline de candidaturas (${k.total} registros históricos)</h2>
        <span class="badge">Gupy histórica preservada read-only</span>
      </div>
      ${cols.length ? `<div class="kanban">${cols.map(([st, list]) => `
        <div class="kcol">
          <h3><span>${esc(st)}</span><span>${list.length}</span></h3>
          ${list.slice(0, 20).map(a => `<div class="kcard">
            <strong>${esc(a.company_name || '—')}</strong>
            <div>${esc(a.role_title)}</div>
            <div class="kpi-sub">${esc(a.portal_name || '—')} ${a.is_gupy_historical ? '<span class="badge badge-warn">Gupy RO</span>' : ''}</div>
          </div>`).join('')}
          ${list.length > 20 ? `<div class="kpi-sub">+${list.length - 20} registro(s)</div>` : ''}
        </div>`).join('')}</div>`
        : emptyState('Nenhuma candidatura registrada', 'Importe o estado legado para visualizar o pipeline.')}
    </div>`;
}

async function renderEntrevistas(v) {
  const res = await api('/api/interviews/kits');
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head"><h2>Interview Lab (${res.items.length} kits)</h2></div>
      <form id="kit-form" class="form-row">
        <input class="input" name="company" required placeholder="Empresa">
        <input class="input" name="role" required placeholder="Cargo">
        <button type="submit" class="btn btn-primary btn-sm">Gerar kit factual</button>
      </form>
      ${res.items.length ? res.items.map(k => `<div class="kcard">
        <strong>${esc(k.company_name)} — ${esc(k.role_title)}</strong>
        <pre class="codebox">${esc(JSON.stringify(k.kit.star_prompts, null, 2))}</pre>
      </div>`).join('')
        : emptyState('Nenhum kit de entrevista criado', 'Testes seletivos reais nunca são automatizados; os kits servem apenas para prática.')}
    </div>`;
  document.getElementById('kit-form').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target;
    try {
      await api('/api/interviews/kits', { method: 'POST', body: JSON.stringify({ company: f.company.value, role: f.role.value }) });
      flash('Kit gerado.');
      loadArea('entrevistas');
    } catch (err) { flash(err.message, 'err'); }
  });
}

async function renderResume(v) {
  const [facts, vers] = await Promise.all([api('/api/cv/facts'), api('/api/cv/versions')]);
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Resume Studio (${facts.items.length} fatos verificados)</h2>
        <span class="badge badge-info">Sem resumo profissional · zero invenção</span>
      </div>
      <form id="fact-form" class="form-row">
        <select class="select" name="section">
          <option>EXPERIÊNCIA PROFISSIONAL</option>
          <option>PROJETOS SELECIONADOS</option>
          <option>COMPETÊNCIAS TÉCNICAS</option>
          <option>FORMAÇÃO ACADÊMICA, CURSOS E IDIOMAS</option>
        </select>
        <input class="input" name="exp" placeholder="Experiência / Empresa">
        <input class="input" name="prov" required placeholder="Proveniência">
        <input class="input" name="stmt" required placeholder="Fato comprovado">
        <button type="submit" class="btn btn-primary btn-sm">Adicionar</button>
      </form>
      <div class="form-row">
        <input class="input" id="cv-kw" placeholder="Keywords ATS (ex: java,spring,angular,docker)">
        <button type="button" class="btn btn-secondary btn-sm" id="btn-cv-render">Gerar preview factual</button>
      </div>
      <div id="cv-out"></div>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>Versões salvas (${vers.items.length})</h2></div>
      ${vers.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Versão</th><th>SHA256</th><th>Status</th><th>ATS</th></tr></thead>
        <tbody>${vers.items.map(x => `<tr><td>${esc(x.version)}</td><td><code>${esc(x.sha256.slice(0, 12))}</code></td><td>${esc(x.approval_status)}</td><td>${x.ats_pct != null ? esc(x.ats_pct) + '%' : '—'}</td></tr>`).join('')}</tbody></table></div>`
        : emptyState('Nenhuma versão salva', 'Gere um preview factual acima para começar.')}
    </div>`;
  document.getElementById('fact-form').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target;
    try {
      await api('/api/cv/facts', {
        method: 'POST',
        body: JSON.stringify({ section: f.section.value, experience_key: f.exp.value || null, provenance: f.prov.value, statement: f.stmt.value }),
      });
      flash('Fato verificado salvo.');
      loadArea('resume');
    } catch (err) { flash(err.message, 'err'); }
  });
  document.getElementById('btn-cv-render').addEventListener('click', async () => {
    const r = await api('/api/cv/render?keywords=' + encodeURIComponent(document.getElementById('cv-kw').value));
    document.getElementById('cv-out').innerHTML = `
      <pre class="codebox">${esc(r.markdown)}</pre>
      <div class="kpi-sub" style="margin-top:6px">Lacunas sem invenção: <code>${esc(JSON.stringify(r.evidence_gaps_request_user))}</code></div>`;
  });
}

async function renderMercado(v) {
  const rad = await api('/api/companies/radar');
  v.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">Natal verificada</div><div class="kpi-value">${rad.counts.natal_verificada}</div><div class="kpi-sub">Com evidência local</div></div>
      <div class="kpi-card"><div class="kpi-label">Região metropolitana</div><div class="kpi-value">${rad.counts.rm_verificada}</div><div class="kpi-sub">Parnamirim e entorno</div></div>
      <div class="kpi-card"><div class="kpi-label">Remota nacional</div><div class="kpi-value">${rad.counts.remota_nacional}</div><div class="kpi-sub">Outros estados BR</div></div>
      <div class="kpi-card"><div class="kpi-label">Sem local confirmado</div><div class="kpi-value">${rad.counts.sem_local_confirmado}</div><div class="kpi-sub">Backlog de enriquecimento</div></div>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>Cobertura e evidências</h2></div>
      <p class="lead">${esc(rad.note)} Organizações com página de carreiras: <b>${rad.with_careers_url}</b> · com vagas recentes: <b>${rad.with_recent_opportunities}</b>.</p>
      ${rad.buckets.natal_verificada.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Empresa</th><th>Cidade</th><th>Setor</th><th>Vagas</th></tr></thead>
        <tbody>${rad.buckets.natal_verificada.map(o => `<tr><td><b>${esc(o.name)}</b></td><td>${esc(o.city || '—')}</td><td>${esc(o.sector || '—')}</td><td>${o.opp_count}</td></tr>`).join('')}</tbody></table></div>`
        : emptyState('Backlog pronto para enriquecimento', 'Nenhuma das organizações importadas foi classificada como Natal sem evidência comprovada. Envie relatórios do GEMINI_03 ou cadastre em Empresas.')}
    </div>`;
}

async function renderRelatorios(v) {
  const [an, rep, obs] = await Promise.all([api('/api/analytics'), api('/api/reports/executive?period=weekly'), api('/api/observability')]);
  v.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">Aplicações totais</div><div class="kpi-value">${an.applications.total}</div><div class="kpi-sub">Denominador explícito</div></div>
      <div class="kpi-card"><div class="kpi-label">Taxa de entrevista</div><div class="kpi-value">${an.applications.interview_rate_pct != null ? an.applications.interview_rate_pct + '%' : '—'}</div><div class="kpi-sub">Base: ${an.applications.interview_rate_denominator}</div></div>
      <div class="kpi-card"><div class="kpi-label">Cobertura Natal/RN</div><div class="kpi-value">${an.natal_rn_coverage ?? 0}</div><div class="kpi-sub">Menções explícitas em vagas</div></div>
      <div class="kpi-card"><div class="kpi-label">Custo adicional</div><div class="kpi-value">R$ ${obs.budget?.cost_brl ?? 0}</div><div class="kpi-sub">Meta: R$ 0</div></div>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>Relatório executivo semanal</h2></div>
      <pre class="codebox">${esc(JSON.stringify(rep, null, 2))}</pre>
    </div>`;
}

async function renderAgentes(v, doc) {
  const [center, hist] = await Promise.all([api('/api/agents/center'), api('/api/handoff/history')]);
  state.prompts = {};
  (center.agents || []).forEach(c => { state.prompts[c.agent_id] = c.prompt_markdown || ''; });
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Agents HQ — Activation Center (${esc(center.schema_name)})</h2>
        <span class="badge badge-info">Integração local ≠ status na nuvem</span>
      </div>
      <p class="lead">Brian, Muse e Gemini 03 podem estar ativos nas respectivas plataformas externas mesmo enquanto a entrega local com ACK ainda está pendente.</p>
      <div class="cards-grid">
        ${(center.agents || []).map(c => `<article class="agent-card">
          <h3><span>${esc(c.agent_id)}</span><span class="badge ${c.status === 'ENTREGA COMPROVADA' ? 'badge-ok' : 'badge-warn'}">${esc(c.status)}</span></h3>
          <div class="kpi-sub">${esc(c.role)}</div>
          <div style="font-size:12px"><b>Agenda reportada:</b> ${esc(c.expected_schedule)}</div>
          <div style="font-size:12px"><b>Última entrega local:</b> ${esc(fmtDate(c.last_delivery_at))}</div>
          <div style="font-size:12px"><b>Transporte:</b> ${esc(c.transport)}</div>
          <div class="form-row" style="margin:6px 0 0">
            <button type="button" class="btn btn-primary btn-sm" data-copy-prompt="${esc(c.agent_id)}" ${c.prompt_available ? '' : 'disabled'}>Copiar prompt</button>
            <button type="button" class="btn btn-secondary btn-sm" data-fb="${esc(c.agent_id)}">Feedback</button>
          </div>
          <ol class="agent-steps">${(c.activation_steps || []).map(s => `<li>${esc(s)}</li>`).join('')}</ol>
        </article>`).join('')}
      </div>
      <div id="agent-out"></div>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>Histórico de entregas (${hist.items.length})</h2></div>
      ${hist.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Agente</th><th>Run ID</th><th>ACK</th><th>Acc/Dup/Quar/Rej</th><th>Recebido</th></tr></thead>
        <tbody>${hist.items.map(h => `<tr><td>${esc(h.agent)}</td><td><code>${esc(h.run_id)}</code></td><td>${esc(h.ack_status)}</td><td>${h.accepted_count}/${h.duplicate_count}/${h.quarantined_count}/${h.rejected_count}</td><td>${esc(fmtDate(h.received_at))}</td></tr>`).join('')}</tbody></table></div>`
        : emptyState('Nenhum handoff real importado ainda', 'Use o botão Copiar prompt acima e importe a resposta JSON na aba Inbox.')}
    </div>`;
  v.querySelectorAll('[data-copy-prompt]').forEach(btn => {
    btn.addEventListener('click', () => copyText(state.prompts[btn.dataset.copyPrompt] || '', `Prompt de ${btn.dataset.copyPrompt}`));
  });
  v.querySelectorAll('[data-fb]').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        const r = await api('/api/handoff/feedback/' + encodeURIComponent(btn.dataset.fb));
        document.getElementById('agent-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r.feedback, null, 2))}</pre>`;
      } catch (e) { flash(e.message, 'err'); }
    });
  });
}

const HUB_RECIPIENTS = ['MUSE', 'GEMINI_03', 'BRIAN', 'DEXTER_CODEX', 'CODEX_DEXTER'];

async function renderAgentHub(v) {
  const [st, hs, conv] = await Promise.all([
    api('/api/agent-hub/status'), api('/api/hub/status'), api('/api/hub/conversations'),
  ]);
  const opts = HUB_RECIPIENTS.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('');
  const health = hs.hub_agent_health || {};
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Agent Hub 2.0 — Mensageria do Career OS</h2>
        <span class="badge ${hs.hub_present ? 'badge-ok' : 'badge-warn'}">${hs.hub_present ? 'Hub local presente' : 'Hub ausente neste host (relay local)'}</span>
      </div>
      <p class="lead">${esc(hs.honesty_note)} Namespace fixo <b>OPORTUNIZAVAGA</b>; NEXUM nunca é lido nem endereçado.</p>
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Mensagens por estado</div><div class="kpi-sub"><code>${esc(JSON.stringify(hs.messages_by_state))}</code></div></div>
        <div class="kpi-card"><div class="kpi-label">Delegações</div><div class="kpi-sub"><code>${esc(JSON.stringify(hs.delegations_by_status))}</code></div></div>
        <div class="kpi-card"><div class="kpi-label">Registro do Hub</div><div class="kpi-sub"><code>${esc(JSON.stringify(health))}</code></div></div>
        <div class="kpi-card"><div class="kpi-label">Kill switch do Hub</div><div class="kpi-value">${hs.hub_kill_switch ? 'ON' : 'off'}</div></div>
      </div>
      <div class="form-row">
        <button type="button" class="btn btn-primary btn-sm" id="btn-hub-pull">Sincronizar (relay + recebidas + recibos)</button>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-hub-sync">Handoffs do Hub (dry-run)</button>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-hub-sync-real">Importar handoffs OPORTUNIZAVAGA</button>
      </div>
      <div id="hub-out"></div>
    </div>

    <div class="split-2">
      <div class="panel">
        <div class="panel-head"><h2>Enviar mensagem</h2></div>
        <form id="hub-msg-form" class="form-row">
          <select class="select" name="recipient">${opts}</select>
          <input class="input" name="subject" placeholder="Assunto" required>
          <textarea class="textarea" name="text" placeholder="Mensagem (dado, nunca comando)" required></textarea>
          <button type="submit" class="btn btn-primary btn-sm">Enviar</button>
        </form>
      </div>
      <div class="panel">
        <div class="panel-head"><h2>Delegar tarefa</h2></div>
        <form id="hub-del-form" class="form-row">
          <select class="select" name="assignee">${opts}</select>
          <input class="input" name="title" placeholder="Título (ex: Mapear empresas de TI em Natal)" required>
          <textarea class="textarea" name="instructions" placeholder="Instruções e critérios de aceite" required></textarea>
          <button type="submit" class="btn btn-primary btn-sm">Delegar</button>
        </form>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head"><h2>Conversas e delegações (${conv.items.length})</h2></div>
      ${conv.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Assunto</th><th>Participantes</th><th>Msgs</th><th>Delegação</th><th>Última</th><th></th></tr></thead>
        <tbody>${conv.items.map(c => `<tr>
          <td>${esc(c.subject || c.correlation_id)}</td>
          <td>${esc(c.senders)} → ${esc(c.recipients)}</td>
          <td>${c.messages} (${c.inbound} recebidas)</td>
          <td>${c.delegation_status ? `<span class="badge badge-info">${esc(c.delegation_status)}</span>` : '—'}</td>
          <td>${esc(fmtDate(c.last_at))}</td>
          <td><button type="button" class="btn btn-secondary btn-sm" data-conv="${esc(c.correlation_id)}">Abrir</button></td>
        </tr>`).join('')}</tbody></table></div>`
        : emptyState('Nenhuma conversa ainda', 'Envie uma mensagem ou delegue uma tarefa. Nenhuma resposta é simulada: agentes só respondem quando um transporte real entregar o evento.')}
      <div id="hub-conv-detail"></div>
    </div>

    <div class="panel">
      <div class="panel-head"><h2>Estado do bridge de handoffs</h2></div>
      <pre class="codebox">${esc(JSON.stringify(st, null, 2))}</pre>
    </div>`;

  document.getElementById('hub-msg-form').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target;
    try {
      const r = await api('/api/hub/send', { method: 'POST', body: JSON.stringify({ recipient: f.recipient.value, subject: f.subject.value, text: f.text.value }) });
      flash(`Mensagem ${r.sent ? 'registrada' : 'não enviada'} (${r.delivery_state || r.reason}). ${(r.warnings || []).join(' ')}`, r.sent ? 'ok' : 'info');
      loadArea('hub');
    } catch (err) { flash(err.message, 'err'); }
  });
  document.getElementById('hub-del-form').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target;
    try {
      const r = await api('/api/hub/delegate', { method: 'POST', body: JSON.stringify({ assignee: f.assignee.value, title: f.title.value, instructions: f.instructions.value }) });
      flash(`Delegação ${r.status} (${r.delivery_state}). ${(r.warnings || []).join(' ')}`);
      loadArea('hub');
    } catch (err) { flash(err.message, 'err'); }
  });
  document.getElementById('btn-hub-pull').addEventListener('click', async () => {
    try {
      const r = await api('/api/hub/pull', { method: 'POST', body: '{}' });
      document.getElementById('hub-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r, null, 2))}</pre>`;
    } catch (err) { flash(err.message, 'err'); }
  });
  document.getElementById('btn-hub-sync').addEventListener('click', async () => {
    const r = await api('/api/agent-hub/sync', { method: 'POST', body: JSON.stringify({ dry_run: true }) });
    document.getElementById('hub-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r, null, 2))}</pre>`;
  });
  document.getElementById('btn-hub-sync-real').addEventListener('click', async () => {
    const r = await api('/api/agent-hub/sync', { method: 'POST', body: JSON.stringify({ dry_run: false }) });
    document.getElementById('hub-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r, null, 2))}</pre>`;
    flash(`Sync Agent Hub concluído: ${r.accepted ?? 0} aceito(s).`);
  });
  v.querySelectorAll('[data-conv]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const d = await api('/api/hub/conversation?id=' + encodeURIComponent(btn.dataset.conv));
      document.getElementById('hub-conv-detail').innerHTML = `
        <h3>Conversa ${esc(d.correlation_id)}</h3>
        ${d.delegation ? `<div class="kpi-sub">Delegação: <b>${esc(d.delegation.status)}</b> · ${esc(d.delegation.requester)} → ${esc(d.delegation.assignee)} · profundidade ${d.delegation.depth}
          ${['CANCELLED', 'COMPLETED', 'FAILED', 'EXPIRED', 'REJECTED'].includes(d.delegation.status) ? '' : `<button type="button" class="btn btn-danger btn-sm" id="btn-hub-cancel">Cancelar tarefa</button>`}</div>` : ''}
        <div class="table-wrap"><table><thead><tr><th>Dir.</th><th>De → Para</th><th>Operação</th><th>Estado de entrega</th><th>Quando</th></tr></thead>
        <tbody>${d.messages.map(m => `<tr><td>${esc(m.direction)}</td><td>${esc(m.sender)} → ${esc(m.recipient)}</td><td>${esc(m.operation)}</td>
          <td><span class="badge ${m.delivery_state === 'QUARANTINED' ? 'badge-bad' : 'badge-warn'}">${esc(m.delivery_state)}</span></td><td>${esc(fmtDate(m.created_at))}</td></tr>`).join('')}</tbody></table></div>`;
      const cb = document.getElementById('btn-hub-cancel');
      if (cb) cb.addEventListener('click', async () => {
        try { await api('/api/hub/cancel', { method: 'POST', body: JSON.stringify({ correlation_id: d.correlation_id }) }); flash('Tarefa cancelada.'); loadArea('hub'); }
        catch (err) { flash(err.message, 'err'); }
      });
    });
  });
}

async function renderAgentHubLegacy(v) {
  const st = await api('/api/agent-hub/status');
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Agent Hub Bridge (isolado — namespace OPORTUNIZAVAGA)</h2>
        <span class="badge ${st.available ? 'badge-ok' : 'badge-warn'}">${esc(st.mode)}</span>
      </div>
      <p class="lead">Ponte read-only que nunca consulta nem mistura o namespace comercial NEXUM. Fallback local permanece ativo mesmo se o Hub estiver ausente neste host.</p>
      <div class="form-row">
        <button type="button" class="btn btn-primary btn-sm" id="btn-hub-sync">Sincronizar outbox (dry-run)</button>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-hub-sync-real">Importar eventos OPORTUNIZAVAGA</button>
      </div>
      <pre class="codebox">${esc(JSON.stringify(st, null, 2))}</pre>
      <div id="hub-out"></div>
    </div>`;
  document.getElementById('btn-hub-sync').addEventListener('click', async () => {
    const r = await api('/api/agent-hub/sync', { method: 'POST', body: JSON.stringify({ dry_run: true }) });
    document.getElementById('hub-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r, null, 2))}</pre>`;
  });
  document.getElementById('btn-hub-sync-real').addEventListener('click', async () => {
    const r = await api('/api/agent-hub/sync', { method: 'POST', body: JSON.stringify({ dry_run: false }) });
    document.getElementById('hub-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r, null, 2))}</pre>`;
    flash(`Sync Agent Hub concluído: ${r.accepted ?? 0} aceito(s).`);
  });
}

async function renderInbox(v) {
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Inbox — Importar handoff OPORTUNIZAVAGA_HANDOFF_v1</h2>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-copy-ack" hidden>Copiar último ACK</button>
      </div>
      <p class="lead">Cole o JSON, CSV estrito ou Markdown com bloco <code>\`\`\`json</code>, ou envie arquivo(s). Fixtures são automaticamente colocadas em quarentena.</p>
      <div class="form-row">
        <input type="file" id="inbox-file" accept=".json,.csv,.md" class="input" multiple>
      </div>
      <textarea id="inbox-raw" class="textarea" placeholder='{"schema":"OPORTUNIZAVAGA_HANDOFF_v1", ...}'></textarea>
      <div class="form-row" style="margin-top:10px">
        <button type="button" class="btn btn-secondary btn-sm" id="btn-inb-prev">Preview (dry-run)</button>
        <button type="button" class="btn btn-primary btn-sm" id="btn-inb-imp">Importar e gerar ACK</button>
      </div>
      <div id="inbox-out"></div>
    </div>`;
  document.getElementById('inbox-file').addEventListener('change', async e => {
    const file = e.target.files?.[0];
    if (!file) return;
    document.getElementById('inbox-raw').value = await file.text();
    flash(`Arquivo ${file.name} carregado. Clique em Preview para validar.`);
  });
  document.getElementById('btn-inb-prev').addEventListener('click', async () => {
    try {
      const r = await api('/api/handoff/preview', { method: 'POST', body: JSON.stringify({ raw: document.getElementById('inbox-raw').value }) });
      document.getElementById('inbox-out').innerHTML = `<pre class="codebox">${esc(JSON.stringify(r, null, 2))}</pre>`;
    } catch (e) { flash(e.message, 'err'); }
  });
  document.getElementById('btn-inb-imp').addEventListener('click', async () => {
    try {
      const r = await api('/api/handoff/import', { method: 'POST', body: JSON.stringify({ raw: document.getElementById('inbox-raw').value }) });
      state.lastAck = JSON.stringify(r, null, 2);
      document.getElementById('btn-copy-ack').hidden = false;
      document.getElementById('inbox-out').innerHTML = `<pre class="codebox">${esc(state.lastAck)}</pre>`;
      flash(`Handoff processado: ${r.ack_status}`);
    } catch (e) { flash(e.message, 'err'); }
  });
  document.getElementById('btn-copy-ack').addEventListener('click', () => {
    if (state.lastAck) copyText(state.lastAck, 'ACK');
  });
}

async function renderConfig(v, doc) {
  const [dlq, nst] = await Promise.all([api('/api/dlq'), api('/api/notify/status')]);
  v.innerHTML = `
    <div class="panel">
      <div class="panel-head"><h2>Configurações, backups e exportação</h2></div>
      <pre class="codebox">${esc(JSON.stringify({
        operation_mode: doc.operation_mode,
        global_pause: doc.global_pause,
        gupy_new_applications: doc.gupy_new_applications,
        heavy_job_limit: doc.heavy_job_limit,
        cost_target_brl: doc.cost_target_brl,
        telegram_enabled: nst.enabled,
      }, null, 2))}</pre>
      <div class="form-row" style="margin-top:12px">
        <button type="button" class="btn btn-primary btn-sm" id="btn-bk">Criar backup SQLite</button>
        <a class="btn btn-secondary btn-sm" href="/api/export/applications?format=csv">Exportar aplicações CSV</a>
        <a class="btn btn-secondary btn-sm" href="/api/export/opportunities?format=json">Exportar oportunidades JSON</a>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>Dead-Letter Queue (${dlq.items.length})</h2></div>
      ${dlq.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>ID</th><th>Kind</th><th>Categoria</th><th>Externa</th><th></th></tr></thead>
        <tbody>${dlq.items.map(d => `<tr><td><code>${esc(d.id)}</code></td><td>${esc(d.kind)}</td><td>${esc(d.error_category || '—')}</td><td>${d.external_action ? 'SIM' : 'NÃO'}</td>
        <td>${d.external_action ? 'Reconciliar manual' : `<button type="button" class="btn btn-secondary btn-sm" data-rpl="${esc(d.id)}">Replay</button>`}</td></tr>`).join('')}</tbody></table></div>`
        : emptyState('DLQ vazia', 'Nenhum job em falha permanente.')}
    </div>`;
  document.getElementById('btn-bk').addEventListener('click', async () => {
    try {
      const r = await api('/api/backups/create', { method: 'POST', body: '{}' });
      flash(`Backup criado e verificado (${r.sha256.slice(0, 12)}).`);
    } catch (e) { flash(e.message, 'err'); }
  });
  v.querySelectorAll('[data-rpl]').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await api('/api/dlq/replay', { method: 'POST', body: JSON.stringify({ id: btn.dataset.rpl }) });
        flash('Job reenfileirado.');
        loadArea('config');
      } catch (e) { flash(e.message, 'err'); }
    });
  });
}

// ---------- Bootstrap ----------
function bindShell() {
  document.getElementById('btn-refresh').addEventListener('click', () => loadArea(state.area));
  document.getElementById('btn-menu').addEventListener('click', () => toggleMenu());
  document.getElementById('btn-theme').addEventListener('click', () => {
    setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  });
  document.getElementById('btn-pause').addEventListener('click', async () => {
    try {
      await api('/api/config/pause', { method: 'POST', body: JSON.stringify({ paused: !state.paused }) });
      flash(state.paused ? 'Operação retomada.' : 'Pausa global ativada.');
      loadArea(state.area);
    } catch (e) { flash(e.message, 'err'); }
  });
  document.getElementById('btn-logout').addEventListener('click', async () => {
    await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
    setAuthState('unauthenticated');
  });
  document.getElementById('login-form').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = document.getElementById('login-submit');
    const tokInp = document.getElementById('token-inp');
    btn.disabled = true;
    try {
      const r = await fetch('/api/auth/login', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: tokInp.value }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        setAuthState('unauthenticated', d.error || 'Token inválido.');
        return;
      }
      tokInp.value = '';
      state.csrf = d.csrf_token;
      setAuthState('authenticated');
      renderNav();
      await loadArea(state.area);
    } catch {
      setAuthState('error', 'Falha de comunicação com o servidor privado.');
    } finally {
      btn.disabled = false;
    }
  });
}

(async () => {
  try {
    const saved = localStorage.getItem('career_theme');
    if (saved) setTheme(saved);
  } catch {}
  bindShell();
  setAuthState('authenticating');
  try {
    const resp = await fetch('/api/auth/session', { credentials: 'same-origin' });
    const data = await resp.json().catch(() => ({}));
    if (resp.ok && data.authenticated) {
      state.csrf = data.csrf_token;
      setAuthState('authenticated');
      renderNav();
      await loadArea(state.area);
    } else {
      setAuthState(data.expired ? 'session_expired' : 'unauthenticated',
        data.expired ? 'Sua sessão expirou. Informe o token novamente.' : '');
    }
  } catch {
    setAuthState('error', 'Não foi possível verificar a sessão agora.');
  }
})();
