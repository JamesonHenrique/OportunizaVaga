# Runbook — Career OS (v1.0)

## Diagnóstico rápido
```bash
./scripts/career --db "$HOME/.local/share/oportunizavaga/career_os.sqlite3" --json doctor
./scripts/career --db "$HOME/.local/share/oportunizavaga/career_os.sqlite3" --json queue status
./scripts/career --db "$HOME/.local/share/oportunizavaga/career_os.sqlite3" --json export-digest
```

## Operações rotineiras
- **Importar handoff real (dry-run primeiro):**
  ```bash
  ./scripts/career --db "$DB" import-handoff --file relatorio.json --dry-run
  ./scripts/career --db "$DB" import-handoff --file relatorio.json
  ```
- **Testar fixture sintética (somente DB de teste):**
  ```bash
  ./scripts/career --db /tmp/test_career.sqlite3 import-handoff --file config/career-os/07_HANDOFF_FIXTURE.json --allow-fixtures
  ```
- **Tick determinístico leve (cron MX-1):**
  ```bash
  ./scripts/career --db "$DB" schedule tick
  ```
- **Backup e verificação de restore:**
  ```bash
  ./scripts/career --db "$DB" backup --dest "$HOME/backups/career_os_$(date +%Y%m%d).sqlite3"
  ./scripts/career restore-verify --file "$HOME/backups/career_os_$(date +%Y%m%d).sqlite3"
  ```
- **Pausa global (kill switch) e retomada:**
  ```bash
  ./scripts/career --db "$DB" pause
  ./scripts/career --db "$DB" resume-ops
  ```

## Resposta a incidentes
- **`UNKNOWN_SUBMISSION`:** verificar portal/e-mail manualmente. **Nunca** reexecutar envio automático sem confirmar se houve recibo.
- **HTTP 429 / quota esgotada:** manter circuit breaker aberto até expirar cooldown; jobs determinísticos continuam operando.
- **MX-1 offline:** relatórios em nuvem dos agentes ficam retidos em seus chats e são importados quando MX-1 retornar (Nível 0).
- **Restore de emergência:** interromper `schedule tick`, rodar `restore-verify` no backup mais recente e só substituir o DB após `ok: true`.

## Painel Privado (Local / Tailscale)
O painel privado **nunca** é publicado no Vercel nem exposto à internet. Para abrir no desktop com segurança:
```bash
# No MX-1 (ou localmente com seu DB privado):
./scripts/career --db ~/.local/share/oportunizavaga/career_os.sqlite3 serve --host 127.0.0.1 --port 8787
```
Se estiver rodando no MX-1, faça encaminhamento SSH autorizado:
```bash
ssh -L 8787:127.0.0.1:8787 <usuario>@<host-tailscale-mx1>
```
Depois acesse `http://127.0.0.1:8787` e informe o token salvo em `~/.local/share/oportunizavaga/career_os.token` (`chmod 600`).

## Agent Gateway e DLQ
```bash
./scripts/career --db "$DB" handoff preview --file relatorio.json
./scripts/career --db "$DB" handoff history --agent MUSE
./scripts/career --db "$DB" handoff feedback --agent MUSE
./scripts/career --db "$DB" dlq list
./scripts/career --db "$DB" dlq replay --id <DLQ_ID> --dry-run
./scripts/career --db "$DB" startup-recover
./scripts/career --db "$DB" observability
```

## Fase III — Painel Persistente, Inbox N1 e Alertas
- **Supervisor SysVinit/cron:** `scripts/career-keepalive.sh` (`@reboot` e `*/5 * * * *`), bind privado Tailscale (`<TAILSCALE_IP_MX1>:8787`, **zero** exposição pública/Funnel), log rotacionado em `~/.local/share/oportunizavaga/logs/server.log`.
- **Acesso privado direto (desktop/celular na Tailnet):** `http://<TAILSCALE_IP_MX1>:8787` (autenticação por token em `~/.local/share/oportunizavaga/career_os.token`, `chmod 600`).
- **HTTPS opcional via Tailscale Serve:** habilitar uma única vez no console Tailscale (`tailscale serve --bg --https=8787 http://127.0.0.1:8787`). Nunca usar Funnel.
- **Inbox Nível 1 (`*/10 * * * *`):** deposite `.json`, `.csv` ou `.md` em `~/.local/share/oportunizavaga/inbox/pending/`; resultado em `processed/` ou `quarantine/` + ACK persistido em `ack/`.
- **Watchdog (`7 * * * *`):** `scripts/career watchdog` verifica integridade DB, DLQ, `UNKNOWN_SUBMISSION`, circuitos abertos, staleness de `schedule tick`, backup vencido e disco livre.
- **Resume Studio privado:** populado via `scripts/career import-cv-md --file ~/candidaturas/cv_base.md` diretamente no SQLite privado (zero PII no repositório OSS).
