# Release Checklist e Gates (G0–G7 + UX-GATE) — Career OS (Fase V — 21/12/2026)

| Gate | Estado Real | Evidência / Bloqueio |
|---|---|---|
| **G0 BASELINE** | **CONCLUÍDO** | Backup read-only MX-1 (`SHA256SUMS`, `restore-test` OK); duas janelas de `kit-entrevista.py` preservadas. |
| **G1 CORE** | **CONCLUÍDO** | SQLite WAL + migrations `[1, 2]` + 33 tabelas + `backup`/`restore-verify` OK; `310` aplicadas, `162` Gupy RO, `620` organizações, `9.363` oportunidades, `60` fatos CV; `reconcile ok: true`. |
| **G2 HANDOFF** | **CONCLUÍDO (local/Nível 1/Agent Hub bridge)** | `06_HANDOFF.schema.json` + Agent Gateway + Inbox Nível 1 + **bridge isolado Agent Hub** (`career_os/agent_hub_bridge.py`, nunca lê namespace `NEXUM`). Nota: `OPORTUNIZAVAGA_HANDOFF_v1` usa exclusivamente `records` (`type: "EVENTO_PROCESSO"`), não `process_events` no topo. |
| **G3 POLÍTICAS** | **CONCLUÍDO** | Bloqueio Gupy (incl. redirects), score 100 + eliminatórios, recência, link lista, Resume Studio factual, `WAIT_APPROVAL`, `payload_hash`, `UNKNOWN_SUBMISSION`, kill switch, `opt_out`. |
| **G4 OPERAÇÃO** | **CONCLUÍDO** | Reboot físico MX-1 (`61s`), `@reboot startup-recover` (`recovered: 1`), `career-keepalive.sh` com espera de interface Tailscale, `watchdog: ok`, **Telegram isolado real (`http_code: 200`, `message_id: 535`)**, `1.8 GiB` RAM livres. |
| **G5 UI** | **CONCLUÍDO (revalidado)** | Redesign v5 em `career_os/static/` (ADR-001), **CSP estrita sem `'unsafe-inline'`**, Light/Dark mode, 6 grupos / 14 seções reais, rate limit brute-force (`429`) e TTL sessão (8h). |
| **UX-GATE** | **CONCLUÍDO** | Causa raiz P0 corrigida (`[hidden]{display:none !important;}` + máquina `data-auth-state`), **Playwright E2E aprovado** (14 rotas, 5 viewports `1920/1440/1280/768/390`, `pageErrors: 0`, zero overflow), screenshots reais inspecionadas e **`MX1_LIVE_UX_GATE_UNAUTH_OK`** comprovado no MX-1 vivo. |
| **G6 SHADOW** | **BLOQUEADO EXTERNAMENTE** | Aguarda 3 ciclos reais com entregas de **MUSE**, **BRIAN** e **GEMINI_03** (não substituídos por fixtures). |
| **G7 RELEASE** | **SHADOW/PRIVADO OPERACIONAL** | Cutover definitivo de `aplicadas.json` **mantido pendente** até conclusão de G6. |

## Bloqueios externos reais
1. **Agentes pessoais (`MUSE`, `BRIAN`, `GEMINI_03`):** sem transporte automático comprovado de entrada no MX-1/Agent Hub (`automated_inbound_transport: false`); ativação requer envio dos prompts nas conversas existentes.
2. **Tailscale Serve (HTTPS):** recurso não habilitado na tailnet (habilitação única no console Tailscale). Fallback privado em `http://<TAILSCALE_IP_MX1>:8787` está ativo e validado com cookie `Secure` automático quando `X-Forwarded-Proto: https`.
3. **Bullets abaixo de 15 no Resume Studio:** duas experiências privadas seguem com `11` (gap `4`) e `6` (gap `9`) sem invenção.
4. **Cutover de `aplicadas.json`:** adiado até fechamento de **G6**.
