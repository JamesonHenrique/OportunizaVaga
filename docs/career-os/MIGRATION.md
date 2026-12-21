# OportunizaVaga Career OS — Relatório de Migração e Compatibilidade (Fase III)

## Inventário de escritores/leitores legados
- **Escritor legado vivo:** `~/candidaturas/loop.sh` / `estado.py` → `~/candidaturas/aplicadas.json` e `~/candidaturas/state/vagas_fila.json`.
- **Leitores legados:** `gupy-status.py`, `linkedin-status.py`, `infojobs-status.py`, `gmail-status.py`, `kit-entrevista.py` (duas janelas preservadas), `publish-status.mjs`.
- **Career Core (privado):** `~/.local/share/oportunizavaga/career_os.sqlite3` (SQLite WAL, migrations `[1, 2]`, 33 tabelas, `chmod 600`).

## Estado da migração de `aplicadas.json`
- **Backup, restore-verify, import idempotente e reconciliação shadow:** **CONCLUÍDOS** (`310` aplicadas, `162` Gupy read-only, `216` bloqueios, `7` quase_la, `39` envios cancelados, `8.830` fila, `620` organizações, `9.363` oportunidades, `60` fatos CV).
- **Cutover definitivo do escritor legado (`aplicadas.json`):** **NÃO EXECUTADO ainda — mantido em shadow dual-read** porque **G6** (3 ciclos reais com `MUSE`, `BRIAN` e `GEMINI_03`) ainda não foi concluído com relatórios reais. Conforme a regra de segurança do mandato, não desligar escritores legados nem declarar go-live integral antes da conclusão dos gates obrigatórios.
- **Rollback comprovado:** `crontab ~/.local/share/oportunizavaga/backups/crontab.20261221.bak` + backups verificados (`career_os_shadow_init.sqlite3` e `career_os_prereboot.sqlite3`).
