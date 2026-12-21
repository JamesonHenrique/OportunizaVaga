# Segurança e Privacidade — Career OS (v1.0)

## Princípios aplicados no código
- **Dados externos não confiáveis:** `sanitize_untrusted_text()` remove HTML/scripts e caracteres de controle; sinaliza possíveis prompt injections (`possible_prompt_injection`) e coloca o registro em **quarentena** em `handoff.py`.
- **Anti-SSRF:** `validate_safe_url()` aceita apenas `http`/`https`, proíbe credenciais na URL, bloqueia `localhost`, `.local`, `.internal`, `.arpa`, hosts numéricos e qualquer IP não global (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.169.254`, etc.). `.invalid` só é aceito quando `fixture=true`.
- **Bloqueio Gupy em múltiplas camadas:** `is_gupy_url()` inspeciona host e query parameters de redirect (`?url=...`). Bloqueado na importação, no score, na preparação de pacotes e na aprovação.
- **Redação de PII e segredos:** `redact_pii()` mascara CPF, senhas/tokens/API keys, e-mails e telefones em logs, auditoria e notas de handoff.
- **Aprovação vinculada a hash:** `approve_action()` exige `payload_hash` intacto e falha se o pacote mudar ou se `global_pause=true`.
- **Nenhum retry cego externo:** resultado incerto ou lease expirado em job `external_action=1` transiciona para `UNKNOWN_SUBMISSION`.
- **Proteção do banco:** backups gravados com `chmod 600`; diretório de baseline privado fora do repo com `chmod 700`.
- **Exposição de rede:** nenhum serviço de DB, API privada ou CDP (`127.0.0.1:9222`) é exposto à internet; acesso somente local/Tailscale autorizado.
- **Monitor OSS público:** `monitor/app/api/status/route.js` reconstrói campos seguros e `CareerOsPanel` nunca exibe PII ou dados inventados.

## Verificação contínua
- Executar `python3 -m unittest tests/test_career_os.py -v` (testes G1–G4).
- Executar `./scripts/sanitize.sh` antes de qualquer commit/push.
