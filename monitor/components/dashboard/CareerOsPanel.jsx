'use client';

import { useState } from 'react';
import { Seg, Tiles } from './ui';

const SUB_ABAS = [
  { id: 'hoje', rotulo: 'Hoje' },
  { id: 'radar', rotulo: 'Radar' },
  { id: 'empresas', rotulo: 'Empresas' },
  { id: 'processos', rotulo: 'Processos' },
  { id: 'resume', rotulo: 'Resume Studio' },
  { id: 'entrevistas', rotulo: 'Entrevistas' },
  { id: 'agentes', rotulo: 'Agentes' },
  { id: 'relatorios', rotulo: 'Relatórios' },
  { id: 'config', rotulo: 'Configurações' },
];

const ESTAGIOS_MATURIDADE = {
  configurado: '1/5 · Configurado',
  agendamento_confirmado: '2/5 · Agendamento confirmado',
  primeira_execucao: '3/5 · Primeira execução',
  integracao_validada: '4/5 · Integração validada',
  operacao_recorrente: '5/5 · Operação recorrente',
};

const AGENTES_BASE = [
  {
    agent_id: 'MUSE',
    role: 'Descoberta de vagas e acompanhamento de processos',
    schedule: '09:11 / 22:40 (America/Fortaleza)',
    tipo: 'Nuvem · reporta no chat',
    defaultStage: 'primeira_execucao',
    note: 'Agendamentos reportados ativos; handoff de teste JSON produzido; sem integração automática comprovada.',
  },
  {
    agent_id: 'GEMINI_03',
    role: 'Inteligência de empregadores e mercado',
    schedule: '~07:15 / 17:30 (America/Fortaleza)',
    tipo: 'Nuvem · reporta no chat',
    defaultStage: 'primeira_execucao',
    note: 'Agendamentos reportados ativos; pesquisa inicial de empregadores de Natal feita; sem integração automática comprovada.',
  },
  {
    agent_id: 'BRIAN',
    role: 'Coordenação de carreira (briefing + revisão semanal)',
    schedule: 'briefing 12:45 · revisão semanal dom 19:00 (America/Fortaleza)',
    tipo: 'Nuvem · reporta no chat',
    defaultStage: 'configurado',
    note: 'Ativação aceita; pendente confirmação efetiva dos agendamentos.',
  },
  {
    agent_id: 'MX_1',
    role: 'Motor determinístico SQLite + cron leve',
    schedule: '00:00–06:00 + tick',
    tipo: 'Infraestrutura local',
    defaultStage: 'configurado',
    note: 'Execução local isolada com namespace próprio (separado do NEXUM).',
  },
  {
    agent_id: 'DEXTER',
    role: 'Engenharia, integração, manutenção e artefatos profissionais',
    schedule: 'sob demanda (T3 Code)',
    tipo: 'Mantenedor',
    defaultStage: 'operacao_recorrente',
    note: 'Atuação sob demanda, sem loop residente.',
  },
];

function EmptyState({ titulo, detalhe }) {
  return (
    <div className="career-empty" role="status">
      <strong>{titulo}</strong>
      <p>{detalhe}</p>
    </div>
  );
}

// Painel aditivo Career OS. Usa exclusivamente dados reais/agregados vindos de `dados.careerOs`.
// Nunca exibe dados fictícios como fatos; em modo público/demo sem payload Career OS, mostra estados vazios reais.
export default function CareerOsPanel({ careerOs, modo }) {
  const [sub, setSub] = useState('hoje');
  const co = careerOs || null;
  const isPublicOrDemo = modo?.id === 'publico' || modo?.id === 'demo';
  const agentsMap = Object.fromEntries((co?.agents || []).map(a => [a.agent_id, a]));
  const opps = co?.opportunitiesSummary || null;
  const apps = co?.applicationsSummary || null;
  const decisions = co?.topDecisions || [];
  const tasks = co?.topTasks || [];
  const isPaused = Boolean(co?.global_pause);
  const modeLabel = co?.operation_mode || 'shadow';

  const perguntasDiarias = [
    {
      q: '1. Quais vagas novas e elegíveis apareceram?',
      v: opps?.recent_verified != null ? `${opps.recent_verified} recente(s) verificada(s)` : 'Aguardando importação real',
    },
    {
      q: '2. Quais são minhas melhores candidaturas hoje?',
      v: decisions.length > 0 ? `${Math.min(decisions.length, 5)} decisão(ões) em WAIT_APPROVAL` : 'Nenhuma aprovação carregada',
    },
    {
      q: '3. Onde posso me candidatar gratuitamente?',
      v: opps?.free_non_gupy != null ? `${opps.free_non_gupy} canal(is) gratuito(s) fora da Gupy` : 'Gupy nova bloqueada · consulte CLI local',
    },
    {
      q: '4. Quais empresas devo acompanhar?',
      v: co?.companiesSummary?.watching != null ? `${co.companiesSummary.watching} empresa(s) no mapa` : 'Mapa local em construção (Natal/RN + remoto BR)',
    },
    {
      q: '5. Tenho entrevistas ou prazos próximos?',
      v: co?.upcomingDeadlines != null ? `${co.upcomingDeadlines} prazo(s)/entrevista(s)` : 'Sem conector de e-mail autorizado neste snapshot',
    },
    {
      q: '6. Quais processos mudaram de estado?',
      v: apps?.recent_changes != null ? `${apps.recent_changes} mudança(s) recente(s)` : 'Histórico preservado; sem novo diff carregado',
    },
    {
      q: '7. O que os funcionários fizeram enquanto eu estava ausente?',
      v: co?.recentRunsCount != null ? `${co.recentRunsCount} relatório(s) recebido(s) com ACK` : 'Sem integração automática comprovada (chats isolados)',
    },
  ];

  return (
    <div className="career-os">
      <div className="career-banner" role="region" aria-label="Modo de operação Career OS">
        <div>
          <span className="career-badge">{isPaused ? 'Pausa global ativa' : `Modo: ${modeLabel}`}</span>
          <span className="career-badge career-badge-muted">Gupy nova: bloqueada</span>
          <span className="career-badge career-badge-muted">Namespace: oportunizavaga</span>
          <span className="career-badge career-badge-muted">Custo adicional alvo: R$ 0</span>
        </div>
        <small>
          {isPublicOrDemo
            ? 'Visão pública/demo: somente agregados autorizados são exibidos; detalhes privados ficam no acesso local.'
            : 'Fonte de verdade privada: SQLite WAL local (UTC no armazenamento, America/Fortaleza na interface).'}
        </small>
      </div>

      <Seg opcoes={SUB_ABAS} valor={sub} onChange={setSub} rotulo="Seções do Career OS" />

      {sub === 'hoje' && (
        <div className="career-grid">
          <Tiles itens={[
            { rotulo: 'Decisões pendentes', valor: decisions.length || (co ? 0 : '—'), sub: 'máx. 5 em WAIT_APPROVAL' },
            { rotulo: 'Vagas recentes verificadas', valor: opps?.recent_verified ?? '—', sub: 'published_at comprovada' },
            { rotulo: 'Data desconhecida', valor: opps?.date_unknown ?? '—', sub: 'nunca inferida de first_seen' },
            { rotulo: 'Gupy histórica (read-only)', valor: apps?.gupy_historical_readonly ?? '—', sub: 'sem novas candidaturas' },
          ]} />
          <section className="panel career-panel" aria-label="Sete perguntas operacionais do dia">
            <h2>Central diária (7 perguntas)</h2>
            <ul className="career-list">
              {perguntasDiarias.map(item => (
                <li key={item.q} className="career-item">
                  <div>
                    <strong>{item.q}</strong>
                    <small>{item.v}</small>
                  </div>
                </li>
              ))}
            </ul>
          </section>
          {decisions.length > 0 ? (
            <section className="panel career-panel" aria-label="Fila de decisões">
              <h2>Até 5 decisões prioritárias</h2>
              <ul className="career-list">
                {decisions.slice(0, 5).map(dec => (
                  <li key={dec.id} className="career-item">
                    <div>
                      <strong>{dec.action_type}</strong>
                      <small>{dec.opportunity_id || 'sem vínculo'} · hash {String(dec.payload_hash || '').slice(0, 12)}</small>
                    </div>
                    <span className="career-pill">{dec.status || 'WAIT_APPROVAL'}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <EmptyState
              titulo="Nenhuma decisão pendente carregada nesta visão"
              detalhe="Use `scripts/career export-digest` localmente para revisar aprovações WAIT_APPROVAL. O modo padrão é shadow/prepare."
            />
          )}
          {tasks.length > 0 && (
            <section className="panel career-panel" aria-label="Tarefas abertas">
              <h2>Próximas ações</h2>
              <ul className="career-list">
                {tasks.slice(0, 5).map(t => (
                  <li key={t.id} className="career-item">
                    <div>
                      <strong>{t.title}</strong>
                      <small>{t.kind} · {t.owner_agent || 'MX_1'}</small>
                    </div>
                    <span className="career-pill">{t.priority || 'P2'}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}

      {sub === 'radar' && (
        <section className="panel career-panel" aria-label="Radar de oportunidades">
          <h2>Radar (Natal/RN, Parnamirim e região viável + remoto BR)</h2>
          <Tiles itens={[
            { rotulo: 'Total indexado', valor: opps?.total ?? '—', sub: 'deduplicado por entidade' },
            { rotulo: 'Recentes verificadas', valor: opps?.recent_verified ?? '—', sub: 'até 72h / 7d' },
            { rotulo: 'Bloqueio Gupy', valor: opps?.gupy_blocked ?? '—', sub: 'inelegíveis para envio' },
            { rotulo: 'Sem data', valor: opps?.date_unknown ?? '—', sub: 'nunca inferida de first_seen' },
          ]} />
          <EmptyState
            titulo="Listagem detalhada disponível apenas na CLI/UI privada"
            detalhe="Para evitar exposição de dados privados em deploy público, rode `scripts/career opportunities list` ou `import-handoff` no ambiente local autorizado."
          />
        </section>
      )}

      {sub === 'empresas' && (
        <section className="panel career-panel" aria-label="Empresas e contatos">
          <h2>Empresas e contatos públicos profissionais</h2>
          <EmptyState
            titulo="Radar corporativo privado (Natal, Parnamirim e região)"
            detalhe="Armazena apenas páginas oficiais, sinais com fonte/data, hipóteses explicitadas (nunca confundidas com vaga aberta) e contatos públicos com política de opt-out (`scripts/career contacts opt-out`)."
          />
        </section>
      )}

      {sub === 'processos' && (
        <section className="panel career-panel" aria-label="Processos seletivos">
          <h2>Processos e recibos verificáveis</h2>
          <Tiles itens={[
            { rotulo: 'Aplicadas', valor: apps?.total ?? '—', sub: 'fonte reconciliada' },
            { rotulo: 'Progressão', valor: apps?.progression_count ?? '—', sub: apps?.progression_rate_pct != null ? `${apps.progression_rate_pct}% sobre ${apps.total}` : 'sem denominador' },
            { rotulo: 'Taxa de entrevista', valor: apps?.interview_rate_pct != null ? `${apps.interview_rate_pct}%` : '—', sub: apps?.interview_rate_denominator ? `base: ${apps.interview_rate_denominator}` : 'dados insuficientes' },
            { rotulo: 'Gupy read-only', valor: apps?.gupy_historical_readonly ?? '—', sub: 'estado preservado' },
          ]} />
          <EmptyState
            titulo="Ações incertas exigem reconciliação manual"
            detalhe="Candidaturas só são confirmadas com recibo verificável. Qualquer resultado incerto permanece em UNKNOWN_SUBMISSION (sem retry cego)."
          />
        </section>
      )}

      {sub === 'resume' && (
        <section className="panel career-panel" aria-label="Resume Studio factual">
          <h2>Resume Studio (factual, sem resumo privado)</h2>
          <p className="career-copy">
            Ordem canônica: EXPERIÊNCIA PROFISSIONAL → PROJETOS SELECIONADOS → COMPETÊNCIAS TÉCNICAS → FORMAÇÃO ACADÊMICA, CURSOS E IDIOMAS.
            CV real e fatos privados ficam fora do repositório público OSS.
          </p>
          <EmptyState
            titulo="Renderização local via CLI"
            detalhe="Execute `scripts/career resume render --keywords ...` com seu banco SQLite privado. Lacunas de evidência são sinalizadas em vez de inventadas."
          />
        </section>
      )}

      {sub === 'entrevistas' && (
        <section className="panel career-panel" aria-label="Interview Lab">
          <h2>Entrevistas e kits práticos</h2>
          <EmptyState
            titulo="Nenhum kit de entrevista exposto no painel público"
            detalhe="Use `scripts/career interview kit --company ... --role ...` para gerar checklist, prompts STAR factuais e checagem de agenda. Testes seletivos reais nunca são automatizados."
          />
        </section>
      )}

      {sub === 'agentes' && (
        <section className="panel career-panel" aria-label="Agentes e motor local">
          <h2>Central de funcionários (estado real de maturidade)</h2>
          <ul className="career-list">
            {AGENTES_BASE.map(base => {
              const live = agentsMap[base.agent_id];
              const requestedStage = live?.maturity_stage || base.defaultStage;
              const hasDeliveryProof = Boolean(live?.last_delivery_at);
              const verifiedStage = (
                (requestedStage === 'integracao_validada' || requestedStage === 'operacao_recorrente')
                && base.agent_id !== 'DEXTER'
                && !hasDeliveryProof
              ) ? 'primeira_execucao' : requestedStage;
              const stageLabel = ESTAGIOS_MATURIDADE[verifiedStage] || verifiedStage;
              return (
                <li key={base.agent_id} className="career-item">
                  <div>
                    <strong>{base.agent_id} · <span className="career-muted">{base.tipo}</span></strong>
                    <small>{base.role} · agenda: {base.schedule}</small>
                    {!isPublicOrDemo && <small>{live?.maturity_note || base.note}</small>}
                    {hasDeliveryProof && <small>Última entrega comprovada: {live.last_delivery_at}</small>}
                  </div>
                  <span className="career-pill">{hasDeliveryProof && live?.status ? live.status : stageLabel}</span>
                </li>
              );
            })}
          </ul>
          <p className="career-copy">
            Estágios: Configurado → Agendamento confirmado → Primeira execução → Integração validada → Operação recorrente.
            Transporte padrão Nível 0 (handoff validado por `06_HANDOFF.schema.json`, namespace `oportunizavaga`). Nenhum funcionário é exibido como integrado sem entrega comprovada e ACK persistido.
          </p>
        </section>
      )}

      {sub === 'relatorios' && (
        <section className="panel career-panel" aria-label="Relatórios e métricas">
          <h2>Analytics com denominadores explícitos</h2>
          {apps ? (
            <Tiles itens={[
              { rotulo: 'Total de aplicações', valor: apps.total, sub: 'excluindo fixtures' },
              { rotulo: 'Entrevistas (%)', valor: apps.interview_rate_pct != null ? `${apps.interview_rate_pct}%` : '—', sub: `denominador: ${apps.interview_rate_denominator}` },
              { rotulo: 'Progressão (%)', valor: apps.progression_rate_pct != null ? `${apps.progression_rate_pct}%` : '—', sub: `${apps.progression_count} registros` },
              { rotulo: 'Custo adicional alvo', valor: 'R$ 0', sub: 'recursos locais existentes' },
            ]} />
          ) : (
            <EmptyState
              titulo="Dados insuficientes nesta visão"
              detalhe="Não há snapshot agregado do Career OS anexado ao payload atual. Rode `scripts/career analytics` localmente."
            />
          )}
        </section>
      )}

      {sub === 'config' && (
        <section className="panel career-panel" aria-label="Configurações e guardrails">
          <h2>Configurações e travas de segurança</h2>
          <Tiles itens={[
            { rotulo: 'Modo', valor: modeLabel, sub: 'shadow/prepare por padrão' },
            { rotulo: 'Kill switch global', valor: isPaused ? 'ATIVO' : 'desligado', sub: 'scripts/career pause' },
            { rotulo: 'Gupy nova', valor: 'BLOQUEADA', sub: 'regra não negociável' },
            { rotulo: 'Transporte NEXUM', valor: 'ISOLADO', sub: 'namespace oportunizavaga' },
          ]} />
        </section>
      )}
    </div>
  );
}
