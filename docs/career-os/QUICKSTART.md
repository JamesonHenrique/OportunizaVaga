# Guia Inicial do Usuário — Career OS

1. **Verifique a saúde do banco:**
   ```bash
   ./scripts/career --db ~/.local/share/oportunizavaga/career_os.sqlite3 doctor
   ```
2. **Importe um relatório de agente (MUSE, GEMINI_03 ou BRIAN):**
   - Primeiro valide com `--dry-run`; depois importe sem a flag e guarde o ACK retornado.
   - Nunca use `--allow-fixtures` no banco real.
3. **Gere o digest diário (máx. 5 ações):**
   ```bash
   ./scripts/career --db ~/.local/share/oportunizavaga/career_os.sqlite3 export-digest
   ```
4. **Revise e aprove somente o que quiser:**
   - Nenhuma candidatura é enviada automaticamente. Use `approve --id <ID> --hash <HASH>` apenas após conferir canal, CV e texto.
5. **Pausa de emergência:**
   - `./scripts/career --db "$DB" pause` interrompe aprovações e leases imediatamente.
