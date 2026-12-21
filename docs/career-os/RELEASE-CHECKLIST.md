# Release Checklist e Gates (G0–G7) — Career OS (Fase III — 21/12/2026)

| Gate | Estado Real | Evidência / Bloqueio |
|---|---|---|
| **G0 BASELINE** | **CONCLUÍDO** | Backup read-only MX-1 (`~/backups/career-os-baseline-20261221/`, `chmod 700`), `SHA256SUMS`, `restore-test` OK; drift inventariado sem reset; duas janelas de `kit-entrevista.py` preservadas. |
| **G1 CORE** | **CONCLUÍDO** | SQLite WAL + migrations `[1, 2]` + 33 tabelas + `backup`/`restore-verify` OK; import real (`310` aplicadas, `162` Gupy RO, `216` bloqueios, `7` quase_la, `39` cancelados, `8.830` fila, `620` organizações, `9.363` oportunidades, `60` fatos CV); re-import idempotente; `reconcile ok: true`. |
| **G2 HANDOFF** | **CONCLUÍDO (local/Nível 1)** | `06_HANDOFF.schema.json` + Agent Gateway (`preview`, `import`, `history`, `feedback`, `reprocess`, alerta `REPLAY_RUN_ID_DIVERGENTE`) + Inbox Nível 1 (`pending/processed/quarantine/ack`). Falta 1º relatório real dos 3 agentes. |
| **G3 POLÍTICAS** | **CONCLUÍDO** | Bloqueio Gupy (incl. redirects), score 100 + eliminatórios, recência, link lista, Resume Studio factual sem resumo/invenção, `WAIT_APPROVAL`, `payload_hash`, `UNKNOWN_SUBMISSION`, kill switch, `opt_out`. |
| **G4 OPERAÇÃO** | **CONCLUÍDO (com ressalva Telegram)** | Reboot físico controlado do MX-1 (`61s` retorno), `@reboot startup-recover` recuperando job canário (`recovered: 1`), corrida de bind no boot corrigida em `career-keepalive.sh`, painel persistente ativo em `<TAILSCALE_IP_MX1>:8787`, `watchdog: ok`, `1.9 GiB` RAM livres pós-reboot. *Ressalva externa:* alerta push no Telegram permanece desativado (`OV_DISABLE_TELEGRAM=1`, conforme escolha prévia do usuário). |
| **G5 UI** | **CONCLUÍDO** | Painel privado persistente autenticado (`Bearer` + cookie `HttpOnly; SameSite=Strict` + CSRF + CSP + `--allowed-origins` Tailscale, zero exposição pública) e aba `Career OS` agregada no `monitor/` OSS isolado (`MONITOR_ISOLATION_OK`). |
| **G6 SHADOW** | **BLOQUEADO EXTERNAMENTE** | Aguarda 3 ciclos reais read-only com entregas efetivas de **MUSE**, **BRIAN** e **GEMINI_03** (não substituídos por fixtures). Prompts e ZIP prontos em `docs/career-os/prompts/` e `OPORTUNIZAVAGA_AGENTS_PHASE3_KIT.zip`. |
| **G7 RELEASE** | **SHADOW/PRIVADO OPERACIONAL** | Código sanitizado publicado em `origin/main`; runtime persistente no MX-1 em `shadow`. **Cutover definitivo de `aplicadas.json` adiado até conclusão de G6.** |

## Bloqueios externos reais
1. **Agentes pessoais (`MUSE`, `BRIAN`, `GEMINI_03`):** sem API/conector oficial autenticado a partir do MX-1; ativação inicial exige envio manual dos prompts da Fase III nas conversas existentes.
2. **Tailscale Serve (HTTPS):** recurso não habilitado na tailnet (exige habilitação única no console Tailscale). Fallback privado direto em `http://<TAILSCALE_IP_MX1>:8787` já está ativo e validado.
3. **Telegram push:** `OV_DISABLE_TELEGRAM=1` configurado em `~/candidaturas/notificar.sh` por decisão anterior do usuário; mantido desativado até autorização específica de reativação.
4. **Bullets abaixo de 15 no Resume Studio:** duas experiências privadas ainda estão abaixo de 15 bullets (`11`, gap `4`; e `6`, gap `9`) e exigem evidências adicionais do titular no banco local privado (nada inventado).
