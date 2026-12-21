# Arquitetura — OportunizaVaga Career OS (v1.0)

## Visão geral
Evolução incremental e reversível do OportunizaVaga para uma agência de carreira pessoal local-first com **custo adicional alvo de R$ 0**, sem Redis, Kafka, Kubernetes ou serviços pagos.

- **Fonte de verdade privada:** SQLite WAL (`busy_timeout=10000`, `foreign_keys=ON`, UTC no armazenamento, `America/Fortaleza` na UI) gerenciado pelo pacote [`career_os/`](../../career_os/).
- **Compatibilidade com legado:** JSONs existentes (`aplicadas.json`, `vagas_fila.json`, `saude_portais.json`, `modelos_saude.json`) são preservados e importados de forma idempotente via `legacy_id_map`.
- **Monitor público vs privado:** o diretório `monitor/` é demo/OSS e **nunca** publica PII, CV real, contatos privados ou detalhes de banco local. A aba `Career OS` exibe apenas agregados autorizados ou estados vazios reais.

## Topologia de papéis e maturidade real
| Componente | Papel | Agenda (America/Fortaleza) | Estado real |
|---|---|---|---|
| **MUSE** | Descoberta de vagas e acompanhamento de processos | `09:11 / 22:40` | Nuvem · reporta no chat; handoff de teste JSON produzido (sem integração automática) |
| **GEMINI_03** | Inteligência de empregadores e mercado | `~07:15 / 17:30` | Nuvem · reporta no chat; pesquisa inicial de Natal feita (sem integração automática) |
| **BRIAN** | Coordenação de carreira (briefing + revisão semanal) | `12:45` · `dom 19:00` | Nuvem · ativação aceita; pendente confirmação efetiva dos agendamentos |
| **MX-1** | Motor determinístico local (`career_os/`, cron leve, Chrome CDP) | `00:00–06:00 + tick` | ~3,6 GiB RAM, 1 job pesado por vez |
| **DEXTER** | Engenharia, integração e artefatos profissionais no T3 Code | sob demanda | Sem loop contínuo de IA |

## Isolamento e transporte assíncrono (coordenação com NEXUM)
- **Namespaces separados:** `oportunizavaga` nunca compartilha banco SQLite, dados comerciais, histórico profissional ou schemas com o `NEXUM` (ou com a Wolfacilitates).
- **Canais gratuitos avaliados (R$ 0):** fallback manual obrigatório via arquivo `OPORTUNIZAVAGA_HANDOFF_v1` validado localmente; Google Drive gratuito e Gmail read-only ficam como conectores opt-in mediante autorização específica.
- **Zero exposição pública:** nenhum banco local ou porta CDP é exposto à internet.

## Módulos (`career_os/`)
- `policies.py`: bloqueio Gupy (incluindo redirects), anti-SSRF, sanitização HTML/prompt injection, redação de PII, datas UTC/`America/Fortaleza`.
- `schema.py`: migrations versionadas (v1: 30 tabelas incluindo `opportunities`, `source_observations`, `application_channels`, `applications`, `application_events`, `handoff_runs`, `handoff_records`, `jobs`, `job_attempts`, `approvals`, `audit_events`, `verified_cv_facts`, `contacts`, `organisations`, `legacy_id_map`).
- `db.py`: conexão SQLite WAL, transações curtas (`BEGIN IMMEDIATE`), `backup()`, `restore_verify()`, `export_table()` JSON/CSV e `audit()`.
- `importer.py`: importação idempotente de legado + reconciliação shadow dual-read.
- `handoff.py`: validador estrito de `config/career-os/06_HANDOFF.schema.json` (JSON, CSV estrito, Markdown com bloco JSON), quarentena de fixtures e ACK persistido.
- `departments.py`: Discovery/Verification, Matching (score 100 + eliminatórios), Resume Studio factual, Application Ops (`WAIT_APPROVAL` / `UNKNOWN_SUBMISSION`), Interview Lab, Networking (`opt_out`), Analytics.
- `orchestrator.py`: fila durável com leases, heartbeat, `retry_after`, `heavy_job_limit=1`, circuit breaker por fonte (429/quota), kill switch global, `schedule_tick()` e `doctor()`.
- `cli.py` / `scripts/career`: interface CLI completa com `--dry-run`, `--json` e auditoria.
