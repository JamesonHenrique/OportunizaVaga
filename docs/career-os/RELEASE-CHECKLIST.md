# Release Checklist e Gates (G0–G7) — Career OS v1.0

| Gate | Estado em 21/12/2026 | Evidência / Pendência |
|---|---|---|
| **G0 BASELINE** | **CONCLUÍDO** | Backup read-only do MX-1 em `~/backups/career-os-baseline-20261221/` (`chmod 700`), `SHA256SUMS` e `restore-test` OK; inventário de drift salvo sem reset. |
| **G1 CORE** | **CONCLUÍDO** | SQLite WAL + 30 tabelas + `backup`/`restore-verify` OK; import real shadow (`310` aplicadas, `162` Gupy read-only, `8.830` fila, `9.358` oportunidades); re-import `0` duplicatas; `reconcile` `ok: true`. |
| **G2 HANDOFF** | **CONCLUÍDO (local/sintético)** | `06_HANDOFF.schema.json` + fixture `07` quarentenada em produção, aceita/deduplicada em teste; bloqueios SSRF, prompt injection, oversize, timestamp naive e redação PII validados. Falta import de 1º relatório real autorizado de `MUSE`/`GEMINI_03`/`BRIAN`. |
| **G3 POLÍTICAS** | **CONCLUÍDO** | Bloqueio Gupy (incl. redirects), score 100 + eliminatórios, recência, link de lista, Resume Studio factual sem resumo/invenção, `WAIT_APPROVAL`, `payload_hash`, `UNKNOWN_SUBMISSION`, kill switch, `opt_out` testados. |
| **G4 OPERAÇÃO** | **PARCIAL (local validado)** | Leases, cap pesado=1, recovery de lease expirado, circuit breaker 429/quota, `schedule tick` e `doctor` validados em teste. Pendente: teste com MX-1 offline/reboot em janela autorizada e alerta móvel ponta a ponta. |
| **G5 UI** | **CONCLUÍDO** | Aba aditiva `Career OS` em `monitor/` preservando tokens navy/chartreuse, sem PII e com estados vazios reais; 27/27 testes Node e `next build` em validação. |
| **G6 SHADOW** | **PENDENTE (exige operação real)** | Executar 3 ciclos reais read-only com validação humana (`MUSE` → `GEMINI_03` → `BRIAN` → `MX-1`) antes de habilitar qualquer canal opt-in ou desligar escritor legado. |
| **G7 RELEASE** | **PENDENTE (revisão/aprovação)** | Branch `feat/career-os` local criada em worktree isolado; **não** foi feito push/merge/deploy nem alteração no MX-1 vivo. |

## Aprovações pendentes do usuário
1. Confirmar reconciliação futura do drift não commitado no MX-1 (`~/candidaturas`, `~/linkedin-rh`, `~/monitor`). As duas linhas de `kit-entrevista.py` foram verificadas e **preservadas** (pós-Gmail e pós-leitores de portal).
2. Atualizar manualmente os prompts/agendamentos existentes de `MUSE`, `BRIAN` e `GEMINI_03` (sem duplicar tarefas) para emitir relatórios `OPORTUNIZAVAGA_HANDOFF_v1` e validar entrega em nuvem com PC principal desligado.
3. Fornecer fatos adicionais verificados caso deseje ampliar bullets do Resume Studio (não inventados automaticamente).
4. Autorizar commit/merge de `feat/career-os` e implantação do banco shadow no MX-1 quando pronto para iniciar o G6.
