# Release Checklist e Gates (G0–G7 + UX-GATE) — Career OS (Fase VIII — 21/12/2026)

| Gate | Estado Real | Evidência / Bloqueio |
|---|---|---|
| **G0 BASELINE** | **CONCLUÍDO** | Backups MX-1 (`pre_phase6_20261221_154255/`) e Agent Hub (`agent_hub_pre_brian_reactivation_20261221_155040.sqlite3`, `151.5 KB`). |
| **G1 CORE** | **CONCLUÍDO (MX-1)** | SQLite WAL + migrations `[1, 2, 3]` aplicadas ao vivo no MX-1 (`hub_messages`, `hub_delegations`, `integrity_check: ok`). |
| **G2 HANDOFF** | **CONCLUÍDO (MX-1 + relay)** | `06_HANDOFF.schema.json` + Agent Gateway + Inbox N1 + `hub_client.py` (`CODEX_DEXTER` canônico) + **relay lógico `mx` ↔ `mx-1`** (`career-hub-relay.py`, `*/5` com `flock`, snapshot filtrado `OPORTUNIZAVAGA`, zero vazamento `NEXUM`). |
| **G3 POLÍTICAS** | **CONCLUÍDO** | Bloqueio Gupy, score 100, Resume Studio factual, `WAIT_APPROVAL`, `UNKNOWN_SUBMISSION`, kill switch (local + Hub), anti-loop/profundidade/rate limit/quarentena. |
| **G4 OPERAÇÃO** | **CONCLUÍDO** | MX-1 ativo (`<TAILSCALE_IP_MX1>:8787`, `PID 7045`, `1.71 GiB` RAM livres), `hub_present: true` comprovado ao vivo via relay, Telegram isolado real (`message_id: 535`). |
| **G5 UI** | **CONCLUÍDO (MX-1 live)** | Redesign v5 + aba **Agent Hub 2.0** em produção no MX-1 (`hub_present: true`, `BRIAN: CONFIGURED`, `GEMINI_03: VERIFIED`, `CODEX_DEXTER: VERIFIED`, `MUSE: SCHEDULED`). |
| **UX-GATE** | **CONCLUÍDO (MX-1 live)** | `MX1_LIVE_UX_GATE_V6` (`consoleErrors: []`), `29/29` testes Python Career OS + `6/6` testes Agent Hub OK, Playwright E2E `14` rotas / `5` viewports. |
| **G6 SHADOW** | **BLOQUEADO EXTERNAMENTE** | Aguarda 3 ciclos reais de **`OPORTUNIZAVAGA_HANDOFF_v1`** (`records`) no Career OS. |
| **G7 RELEASE** | **SHADOW/PRIVADO OPERACIONAL** | Cutover definitivo de `aplicadas.json` **mantido pendente** até fechamento de **G6**. |

## Equipe oficial de 4 agentes (reconciliada na Fase VIII)
| Agente | Estado no Hub | Transporte real verificado |
|---|---|---|
| **`BRIAN`** | **`CONFIGURED`** | **Reativado** no SQLite oficial (com auditoria e `6/6` testes Hub OK; sessão NEXUM também atualizando `registry.py`/`control_plane.py`/`tasks.py`). **Não** marcado `VERIFIED` até receber o relatório real de capacidades e teste de ida e volta. |
| **`MUSE`** | **`SCHEDULED`** | `MUSE → Gmail → Apps Script 10 min → Event Store → SQLite` (`evt-muse-live-20261221`, `ACCEPTED`). Gmail exige `Needs approval`; Google Drive oficial disponível (pendente OAuth 1 clique). |
| **`GEMINI_03`** | **`VERIFIED`** | Leitura/escrita na pasta `AGENT_HUB` e planilha `AGENT_HUB_EVENT_STORE` (`evt-g3-probe-20261221`, `ACCEPTED`). Gmail monitor `UNSUPPORTED` (coberto pelo gatilho GAS 10 min). |
| **`CODEX_DEXTER`** | **`VERIFIED`** | Identidade canônica v2.0. Execução local e relay lógico `mx` ↔ `mx-1` ativos. (`DEXTER_CODEX`, `GEMINI_01`, `GEMINI_02` preservados como `INACTIVE`). |

## Topologia física adotada (Fase VIII)
- **Broker único:** `mx` (`<TAILSCALE_IP_MX>`) — `agent_hub.sqlite3` (cron `*/15 agent-hub-sync`). **Sem** segundo broker.
- **Career OS contínuo:** `mx-1` (`<TAILSCALE_IP_MX1>:8787`) — conectado por **`~/.local/bin/career-hub-relay.py`** (`*/5` com `flock`), que sincroniza apenas eventos `OPORTUNIZAVAGA` e snapshot filtrado (`agents`, `hub_meta`, `ov_receipts`), eliminando o `LOCAL_FALLBACK` no painel.
- *Nota honesta:* enquanto o broker permanecer em `mx`, se `mx` desligar, o `mx-1` preserva a operação do Career OS em fila local e o gatilho GAS 10 min segue coletando eventos na nuvem.

## Auditoria real de qualidade e prontidão de cutover (Fase IX — MX-1 read-only)
- **Integridade do banco (`career_os.sqlite3`):** `PRAGMA integrity_check: ok`.
- **Reconciliação de cutover (`aplicadas.json` ↔ SQLite):** `LEGACY_APLICADAS_COUNT: 310` == `DB_APPLICATIONS: 310` (`CUTOVER_COUNTS_MATCH: True`), `162` Gupy históricas preservadas read-only. **Bloqueio único do cutover:** `handoff_runs: 0` (aguarda 3 ciclos reais de **G6**).
- **Oportunidades (`9.363`):** `9.100` `LEAD`, `263` `CONFIRMADA_SEM_DATA`, `457` com `published_at`, `231` não-Gupy recentes (`≤14d`), `226` `gupy_blocked=1`.
- **Radar empresarial (`620` organizações):** `0` marcadas `is_local_rn=1` e `0` com `careers_url` (backlog pronto para enriquecimento verificável sem invenção).
- **Processos ativos (`34` prontos para Interview Lab):** `11 INTERVIEW`, `2 ASSESSMENT`, `21 NEXT_STAGE` (`interview_kits: 0`).
- **Resume Studio (`60` fatos):** Wolfacilitates `18`, Duarte e Almeida `15`, Entre Mundos `11` (gap `4`), Painel de Máquinas `6` (gap `9`), Formação `3`, Projetos `2`, Competências `5`.
- **Proteção de consolidação Agent Hub no MX-1:** `career-hub-relay.py` ganhou guarda `mx1_has_real_broker()` que detecta tabelas `events`/`audit_log` no MX-1 e auto-desativa a sobrescrita do snapshot caso a sessão NEXUM migre o broker real para lá.

## Ações humanas estritamente necessárias
1. **BRIAN (ChatGPT):** enviar `# BRIAN — AGENT HUB INTEGRATION MANDATE` na conversa real do Brian e colar o relatório das 10 capacidades aqui/na sessão NEXUM.
2. **MUSE (`https://muse.ai/`):** ativar o conector oficial **Google Drive** (1 clique OAuth) para eliminar `Needs approval` recorrente no Gmail.
3. **Fechar G6:** concluir 3 ciclos reais `OPORTUNIZAVAGA_HANDOFF_v1` para executar o cutover já pré-aprovado de `aplicadas.json`.
