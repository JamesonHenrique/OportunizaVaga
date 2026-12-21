# ADR-001 — Arquitetura do Frontend Privado do Career OS

- **Status:** Aceito (Fase V — 21/12/2026)
- **Contexto:** O painel privado anterior (`career_os/private_ui.py`) misturava HTML/CSS/JS inline com CSP `'unsafe-inline'` e continha uma falha crítica onde `.app { display: grid; }` sobrescrevia o atributo HTML `hidden`, exibindo login e shell autenticado simultaneamente. O host de produção (MX-1) tem ~3,6 GiB de RAM utilizáveis e já mantém Chrome CDP, `ai-memory`, `opencode`, `publish-status` e `quota-daemon`.
- **Alternativas avaliadas:**
  1. *Next.js no MX-1:* bom ecossistema, porém adiciona processo Node residente (~120–250 MB RSS) e build pesado para um único usuário privado.
  2. *React + Vite estático:* exige toolchain Node/bundler e dependências adicionais para manter; viável, mas adiciona complexidade de build sem ganho essencial frente a um app single-user de baixa latência.
  3. *Vanilla HTML/CSS/JS modular estático servido pelo próprio `ThreadingHTTPServer` Python (`career_os/static/`):* **zero** processo residente extra (~26 MB RSS totais), build zero, deploy atômico instantâneo, CSP estrita (`script-src 'self'; style-src 'self'` sem `'unsafe-inline'`), compatível com todas as APIs Python existentes e testável integralmente com Playwright E2E real.
- **Decisão:** Adotar a **opção 3** (`career_os/static/index.html`, `app.css`, `app.js`), com máquina de estados de autenticação mutuamente exclusiva (`data-auth-state="authenticating | unauthenticated | authenticated | session_expired | error"`), `[hidden]{display:none !important;}`, tokens de design próprios OportunizaVaga (Light/Dark mode) e suíte Playwright E2E em 5 viewports como gate obrigatório (`UX-GATE`).
- **Consequências:**
  - Elimina `'unsafe-inline'` da CSP.
  - Mantém o consumo de memória no MX-1 mínimo (~26 MB RSS).
  - Permite evoluir futuramente para Vite/React mantendo exatamente o mesmo contrato REST `/api/*`, caso a complexidade visual passe a exigir.
