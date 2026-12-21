# Migração e Reconciliação — Career OS (v1.0)

## Estratégia por fases (sem perda de estado)
1. **Baseline e backup verificável (G0 — concluído em 21/12/2026):**
   - Cópia read-only dos arquivos de estado do MX-1 (`aplicadas.json` e `state/*.json`) em `~/backups/career-os-baseline-20261221/` (`chmod 700`), fora do Git.
   - `SHA256SUMS` e teste de restore em `restore-test/` concluídos com sucesso.
   - Drift de produção inventariado (apenas `--stat`): `~/candidaturas` (24 arquivos modificados), `~/linkedin-rh` (4 modificados), `~/monitor` (34 modificados). Nenhum reset/force-push executado.
2. **Importação idempotente em shadow DB (G1 — concluído em 21/12/2026):**
   - Banco isolado: `~/backups/career-os-baseline-20261221/career_os_shadow.sqlite3` (`chmod 600`).
   - Reconciliação comprovada:
     - `aplicadas`: `310` legado == `310` SQLite (100% match em todos os 7 status: `encerrada=108`, `em_analise=82`, `enviada=78`, `proxima_etapa=21`, `entrevista=11`, `sem_resposta=8`, `etapa_teste=2`).
     - `gupy_historical`: `162` legado == `162` SQLite (preservadas com `readonly_historical=1`).
     - `bloqueados=211`, `quase_la=7`, `envios_cancelados=39`, `vagas_fila=8830`, `sources_health=14`, `organisations=616`, `opportunities=9358`.
     - Re-import idempotente: `0` inserções duplicadas (`310` e `8830` skipped).
     - `backup` + `restore-verify`: `ok: true`, `integrity: ok`, `foreign_key_violations: 0`.
3. **Cutover (pendente — exige G6):**
   - Não desligar escritores legados (`aplicadas.json` / `vagas_fila.json`) antes de 3 ciclos reais read-only com validação humana (G6).
   - **Rollback:** manter JSONs legados intactos; em caso de falha, basta pausar o `schedule tick` e reverter o uso para o JSON legado/backup verificado (`restore-verify`).

## Comandos
```bash
./scripts/career --db "$DB" import-legacy --aplicadas "$AP" --vagas-fila "$VF" --state-dir "$SD" --dry-run
./scripts/career --db "$DB" import-legacy --aplicadas "$AP" --vagas-fila "$VF" --state-dir "$SD"
./scripts/career --db "$DB" reconcile --aplicadas "$AP" --vagas-fila "$VF"
./scripts/career --db "$DB" backup --dest "$BK"
./scripts/career restore-verify --file "$BK"
```
