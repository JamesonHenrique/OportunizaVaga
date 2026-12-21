# Release Checklist e Gates (G0–G7 + UX-GATE) — Career OS (Fase VII — 21/12/2026)

| Gate | Estado Real | Evidência / Bloqueio |
|---|---|---|
| **G0 BASELINE** | **CONCLUÍDO** | Backup read-only MX-1 (`SHA256SUMS`, `restore-test` OK); backup pré-Fase VI em `backups/pre_phase6_20261221_154255/` (`6.3M` SQLite + runtime). |
| **G1 CORE** | **CONCLUÍDO (MX-1)** | SQLite WAL + migrations `[1, 2, 3]` **aplicadas ao vivo no MX-1** (`hub_messages`, `hub_delegations`, `integrity_check: ok`), `310` aplicadas, `162` Gupy RO, `620` organizações, `9.363` oportunidades, `60` fatos CV. |
| **G2 HANDOFF** | **CONCLUÍDO (local + MX-1)** | `06_HANDOFF.schema.json` + Agent Gateway + Inbox Nível 1 + `agent_hub_bridge.py` + `hub_client.py` (identidade canônica `CODEX_DEXTER`, alias legado `DEXTER_CODEX` preservado em leitura). |
| **G3 POLÍTICAS** | **CONCLUÍDO** | Bloqueio Gupy (incl. redirects), score 100 + eliminatórios, recência, link lista, Resume Studio factual, `WAIT_APPROVAL`, `payload_hash`, `UNKNOWN_SUBMISSION`, kill switch (local + Hub), `opt_out`, anti-loop/profundidade/rate limit/quarentena. |
| **G4 OPERAÇÃO** | **CONCLUÍDO** | MX-1 ativo (`100.115.232.10:8787`, `PID 7045`, `1.71 GiB` RAM livres), `career-keepalive.sh`, `watchdog: ok`, Telegram isolado real (`message_id: 535`). |
| **G5 UI** | **CONCLUÍDO (MX-1 live)** | Redesign v5 + aba **Agent Hub 2.0** em produção no MX-1 (`main @ 3bd6500`), `/api/hub/status` (`401` sem auth, `200` com auth), `/api/hub/conversations` (`200`), CSP estrita. |
| **UX-GATE** | **CONCLUÍDO (MX-1 live)** | `MX1_LIVE_UX_GATE_V6` comprovado ao vivo: `body[data-auth-state="unauthenticated"]`, `loginDisplay: flex`, `appDisplay: none`, `consoleErrors: []`; `29/29` testes Python + Playwright E2E (14 rotas, 5 viewports, `pageErrors: 0`). |
| **G6 SHADOW** | **BLOQUEADO EXTERNAMENTE** | Aguarda 3 ciclos reais de **OPORTUNIZAVAGA_HANDOFF_v1** (`records`) no Career OS (o primeiro evento real do Muse `evt-muse-live-20261221` já entrou no Agent Hub!). |
| **G7 RELEASE** | **SHADOW/PRIVADO OPERACIONAL** | Cutover definitivo de `aplicadas.json` **mantido pendente** até fechamento de **G6** (conforme regra do mandato). |

## Estado real do Agent Hub 2.0 (revalidado em 21/12/2026 — read-only em `100.115.116.68`)
- **Infraestrutura:** `agent_hub.sqlite3` reside em `100.115.116.68` (`hostname: mx`, cron `*/15 agent-hub-sync`, `kill_switch: off`, `last_sync_status: OK`). **Observação de topologia:** o Career OS em `100.115.232.10` (`mx-1`) roda em modo `LOCAL_FALLBACK` (`hub_present: false`), pronto para relay quando houver sincronização de spool entre os dois hosts.
- **Eventos reais comprovados:**
  1. `evt-muse-live-20261221` (`MUSE → GEMINI_03`, `RESULT_SUBMITTED`, `ACCEPTED` + replay bloqueado como `DUPLICATE`): **MUSE → Gmail → Apps Script (gatilho 10 min) → `AGENT_HUB_EVENT_STORE` → SQLite**.
  2. `evt-g3-probe-20261221` (`GEMINI_03 → AGENT_HUB`, `DELIVERY_ACKNOWLEDGED`, `ACCEPTED` em `2026-12-21T18:39:15Z`).
- **Identidades reconciliadas:**
  - `CODEX_DEXTER`: **`VERIFIED`** (identidade canônica v2.0).
  - `GEMINI_03`: **`VERIFIED`** (leitura/escrita comprovadas na pasta `AGENT_HUB` e planilha `AGENT_HUB_EVENT_STORE`; Gmail monitor `UNSUPPORTED`).
  - `MUSE`: **`SCHEDULED`** (`gmail_send: VERIFIED_APPROVAL_REQUIRED`, `muse_mail: UNSUPPORTED`, `google_drive: NOT_CONNECTED`).
  - `BRIAN`, `GEMINI_01`, `GEMINI_02`, `DEXTER_CODEX`: **`INACTIVE`** (equipe consolidada em 3 agentes; `DEXTER_CODEX` preservado como alias legado).

## Bloqueios externos reais e ações mínimas de Jameson
1. **MUSE — conectar Google Drive oficial (1 clique OAuth em `https://muse.ai/`):** elimina o card `Needs approval` recorrente do envio por Gmail e destrava `MUSE → Drive → Apps Script` zero-touch.
2. **Confirmar sincronização de spool entre `100.115.116.68` (Agent Hub) e `100.115.232.10` (`mx-1` Career OS):** hoje os dois hosts estão em nós distintos da Tailnet (`mx` vs `mx-1`).
3. **3 ciclos reais `OPORTUNIZAVAGA_HANDOFF_v1`:** necessários para fechar **G6** e liberar o cutover definitivo de `aplicadas.json` (já pré-aprovado por Jameson após G6).
4. **Tailscale Serve (HTTPS):** opcional, habilitação única no console Tailscale.
5. **Resume Studio:** duas experiências privadas seguem com `11` e `6` bullets sem invenção.
