# Decisões Arquiteturais — Career OS (v1.0)

1. **SQLite WAL local + stdlib Python (sem Redis/Kafka/K8s):** compatível com MX-1 (i3, ~3,6 GiB RAM utilizáveis) e custo adicional R$ 0.
2. **Shadow dual-read antes de qualquer cutover:** JSONs legados permanecem ativos em produção até validação G6 (3 ciclos reais read-only) e aprovação explícita de corte.
3. **Gupy proibida para novas candidaturas:** bloqueada em `policies.py`, `handoff.py`, `departments.py` (score e preparação de pacote) e `configuration` (tentativa de habilitar `gupy_new_applications=true` lança erro). As candidaturas históricas (162 no baseline de 21/12) ficam preservadas como `is_gupy_historical=1`, `readonly_historical=1`.
4. **Nenhum envio externo automático por padrão:** `operation_mode="shadow"`, pacotes sempre entram em `WAIT_APPROVAL`, aprovação exige `payload_hash` e ausência de recibo gera `UNKNOWN_SUBMISSION` sem retry cego.
5. **Fixtures isoladas em produção:** payloads com `fixture=true` são quarentenados automaticamente quando `allow_fixtures=False`.
6. **Separação OSS vs Privado:** backup, estado real, CV e dados pessoais ficam fora do repositório Git (`~/backups/career-os-baseline-20261221/`, `chmod 700`). A UI do monitor OSS não inventa mocks como fato.
7. **Sem invenção no Resume Studio:** ordem canônica sem resumo privado; lacunas de evidência são retornadas em `evidence_gaps_request_user` em vez de preencher quota com ficção.
8. **Score 100 com eliminatórios antes da nota:** dados ausentes recebem 0 pontos sem falso negativo automático; P0 (≥85) exige `CONFIRMADA_RECENTE` e canal válido confirmado.
9. **Isolamento Nexum:** Career OS é fila e workspace separados; não compartilha banco, contatos, tokens ou currículos com Nexum.
