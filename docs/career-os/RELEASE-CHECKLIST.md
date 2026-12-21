# Release Checklist e Gates (G0–G7) — Career OS (Fase IV — 21/12/2026)

| Gate | Estado Real | Evidência / Bloqueio |
|---|---|---|
| **G0 BASELINE** | **CONCLUÍDO** | Backup read-only MX-1 (`~/backups/career-os-baseline-20261221/`, `chmod 700`), `SHA256SUMS`, `restore-test` OK; duas janelas de `kit-entrevista.py` preservadas. |
| **G1 CORE** | **CONCLUÍDO** | SQLite WAL + migrations `[1, 2]` + 33 tabelas + `backup`/`restore-verify` OK; import real (`310` aplicadas, `162` Gupy RO, `216` bloqueios, `7` quase_la, `39` cancelados, `8.830` fila, `620` organizações, `9.363` oportunidades, `60` fatos CV); re-import idempotente; `reconcile ok: true`. |
| **G2 HANDOFF** | **CONCLUÍDO (local/Nível 1)** | `06_HANDOFF.schema.json` + Agent Gateway + Inbox Nível 1 (`pending/processed/quarantine/ack`) + todos os 6 exemplos JSON dos prompts validados no importador real. Falta 1º relatório real dos 3 agentes. |
| **G3 POLÍTICAS** | **CONCLUÍDO** | Bloqueio Gupy (incl. redirects), score 100 + eliminatórios, recência, link lista, Resume Studio factual sem resumo/invenção, `WAIT_APPROVAL`, `payload_hash`, `UNKNOWN_SUBMISSION`, kill switch, `opt_out`. |
| **G4 OPERAÇÃO** | **CONCLUÍDO** | Reboot físico controlado do MX-1 (`61s` retorno), `@reboot startup-recover` (`recovered: 1`), corrida de bind no boot corrigida em `career-keepalive.sh`, painel persistente ativo em `<TAILSCALE_IP_MX1>:8787`, `watchdog: ok`, `2.1 GiB` RAM livres e **Telegram isolado operacional com entrega real comprovada (`http_code: 200`, `message_id: 535`)**. |
| **G5 UI** | **CONCLUÍDO** | Painel privado persistente autenticado (`Bearer` + cookie `HttpOnly; SameSite=Strict` + `Secure` automático sob HTTPS + CSRF + CSP + `--allowed-origins` Tailscale) com **Agent Activation Center**, tela **Hoje** executiva, **Career Intelligence Engine** (`181` elegíveis ranqueadas) e **Radar RN** honesto (`620` em `sem_local_confirmado`). |
| **G6 SHADOW** | **BLOQUEADO EXTERNAMENTE** | Aguarda 3 ciclos reais read-only com entregas efetivas de **MUSE**, **BRIAN** e **GEMINI_03** (não substituídos por fixtures). |
| **G7 RELEASE** | **SHADOW/PRIVADO OPERACIONAL** | Código sanitizado publicado em `origin/main` (`55dff77`). Cutover definitivo de `aplicadas.json` **aguarda conclusão de G6**. |

## Bloqueios externos reais
1. **Agentes pessoais (`MUSE`, `BRIAN`, `GEMINI_03`):** sem conector oficial autenticado a partir do MX-1; ativação exige envio dos prompts da Fase IV (`docs/career-os/prompts/` ou `OPORTUNIZAVAGA_AGENTS_PHASE4_KIT.zip`) nas conversas existentes.
2. **Tailscale Serve (HTTPS):** recurso não habilitado na tailnet (habilitação única no console Tailscale). Fallback privado direto em `http://<TAILSCALE_IP_MX1>:8787` já opera normalmente; cookie `Secure` automático já pronto quando `X-Forwarded-Proto: https`.
3. **Bullets abaixo de 15 no Resume Studio:** duas experiências privadas seguem abaixo de 15 (`11`, gap `4` — dossiê até 14/12 cobre apenas Discovery/Auditoria/Arquitetura; e `6`, gap `9` — repositório privado sem código local). Nenhuma invenção foi adicionada.
4. **Cutover de `aplicadas.json`:** mantido em shadow dual-read até conclusão de **G6**.
