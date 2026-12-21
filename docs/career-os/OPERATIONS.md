# Operação — Career OS (v1.0)

## Modos e travas
- **Modo padrão:** `shadow` (leitura, normalização, dedup, classificação, CV verificável e alertas; nenhum envio externo).
- **Kill switch global:** `scripts/career pause` (bloqueia `approve` e `lease_next_job`); reverter com `scripts/career resume-ops`.
- **Concorrência MX-1:** `heavy_job_limit=1` (1 Chrome/job pesado por vez); jobs leves seguem normalmente.
- **Sem LLM disponível:** discovery determinística, dedup, filtros, status, backup e notificações continuam operando; fila semântica aguarda sem travar o banco.

## Rotina proposta (`America/Fortaleza`)
| Janela | Responsável | Entrega |
|---|---|---|
| 00:00–06:00 | MX-1 | Backup, reconciliação, tick leve, coletas permitidas |
| 07:00 | GEMINI_03 | Sinais de empresas RN e inteligência |
| 09:11 | MUSE | Radar da manhã (tarefa existente) |
| após handoff | MX-1 | `import-handoff`, dedup, verificação e preparação |
| 12:45 | BRIAN | Digest curto (até 5 ações) |
| 17:30 | GEMINI_03 | Análise / entrevista / skills / portfólio |
| 22:40 | MUSE | Radar da noite (tarefa existente) |
| 23:15 | BRIAN | Digest curto noturno, se necessário |
| domingo | BRIAN + GEMINI_03 | Revisão semanal sem conflitar com Nexum |

> Nota operacional verificada em 21/12 no MX-1: `kit-entrevista.py` possui duas linhas de cron **com propósitos distintos e complementares** — `45 8,18 * * *` (5 min pós `gmail-status.py`) e `25 9,19 * * *` (15 min pós `leitores-status.sh`). Ambas foram **preservadas intactas**.

## Circuit breaker e rate limits
- `429` / `quota` / `auth` / `network` / `parser`: `trip_circuit_breaker()` respeita janela de cooldown (`Retry-After`), sem troca de conta/IP para burlar limites compartilhados.
- `models` em quarentena no MX-1 (retrato de 21/12 `11:22`): `beam-free`, `nemotron-3.5-super-vl-free`, `glm-5.3-flash-free`. Ativos com limite alto: `big-pickle` (27 ok / 102 limite) e `deepseek-v4.1-flash-free` (7 ok / 102 limite).
