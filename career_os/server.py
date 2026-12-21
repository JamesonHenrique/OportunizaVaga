"""Servidor HTTP privado do Career OS (stdlib ThreadingHTTPServer, localhost/Tailscale apenas).

Segurança:
- Bind padrão em 127.0.0.1 (nunca 0.0.0.0 por padrão).
- Autenticação obrigatória por token em arquivo 0600 (Bearer ou cookie HttpOnly; SameSite=Strict).
- CSRF token obrigatório em mutações via cookie + checagem de Origin.
- CSP restritiva, X-Frame-Options DENY, X-Content-Type-Options nosniff, Referrer-Policy no-referrer.
- Limite estrito de payload (512 KiB).
- Exports somente via allowlist de tabelas e em memória (sem path traversal).
"""
from __future__ import annotations

import csv
import hmac
import io
import ipaddress
import json
import os
import secrets
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import hub_client
from .agent_hub_bridge import get_agent_hub_status, pull_oportunizavaga_events

from .cli import _export_digest
from .db import CareerDB
from .departments import (
    add_contact,
    add_cv_fact,
    approve_action,
    build_interview_kit,
    career_intelligence_ranking,
    companies_radar,
    compute_analytics_detailed,
    diff_cv_versions,
    executive_report,
    list_application_timeline,
    list_applications_kanban,
    list_companies,
    list_contacts,
    list_cv_facts,
    list_cv_versions,
    list_interview_kits,
    prepare_followup_draft,
    render_resume_markdown,
    save_cv_version,
    search_opportunities,
    set_contact_opt_out,
    today_briefing,
    upsert_company,
)
from .notifier import send_notification, telegram_status
from .handoff import (
    MAX_PAYLOAD_BYTES,
    export_agent_feedback,
    import_handoff,
    list_handoff_history,
    preview_handoff,
    reprocess_handoff_record,
)
from .orchestrator import doctor, get_observability_metrics, list_dlq, replay_dlq, schedule_tick
from .private_ui import PRIVATE_UI_HTML, STATIC_DIR

EXPORT_ALLOWLIST = {"applications", "opportunities", "organisations", "contacts", "handoff_runs", "tasks", "dead_letter_jobs"}
STATIC_ALLOWLIST = {
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
SESSION_TTL_SECONDS = 8 * 3600
LOGIN_MAX_FAILS = 10
LOGIN_WINDOW_SECONDS = 300


def load_or_create_token(db_path: Path) -> tuple[str, Path]:
    env_tok = os.environ.get("CAREER_OS_TOKEN", "").strip()
    tok_file = db_path.parent / "career_os.token"
    if env_tok:
        return env_tok, tok_file
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if tok_file.exists():
        tok = tok_file.read_text(encoding="utf-8").strip()
        if len(tok) >= 24:
            return tok, tok_file
    tok = secrets.token_urlsafe(32)
    tok_file.write_text(tok + "\n", encoding="utf-8")
    os.chmod(tok_file, 0o600)
    return tok, tok_file


def _is_safe_bind_host(host: str) -> bool:
    """Permite somente localhost ou IP privado/Tailscale (nunca 0.0.0.0)."""
    if host in ("127.0.0.1", "localhost", "::1"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_unspecified:
            return False
        # Tailscale CGNAT (100.64.0.0/10) ou privado RFC1918/loopback
        cgnat = ipaddress.ip_network("100.64.0.0/10")
        return ip.is_loopback or ip.is_private or (ip.version == 4 and ip in cgnat)
    except ValueError:
        return False


def create_server(
    db_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8787,
    token: str | None = None,
    allowed_origins: list[str] | None = None,
) -> tuple[ThreadingHTTPServer, dict[str, Any]]:
    if not _is_safe_bind_host(host):
        raise ValueError(f"Bind recusado por política de segurança (exposição pública): {host}")
    dbp = Path(db_path)
    with CareerDB(dbp) as db:
        db.migrate()
    if token:
        auth_token, tok_file = token, dbp.parent / "career_os.token"
    else:
        auth_token, tok_file = load_or_create_token(dbp)

    origin_hosts = {host, "127.0.0.1", "localhost"}
    for o in allowed_origins or []:
        oh = o.strip().lower().rstrip(".")
        if oh:
            origin_hosts.add(oh)

    sessions: dict[str, dict[str, Any]] = {}  # session_id -> {csrf, expires_at}
    login_failures: dict[str, list[float]] = {}  # client_ip -> timestamps

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            # Logs mínimos redigidos (nunca imprime tokens nem payloads).
            pass

        def _sec_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
            )

        def _send_json(self, code: int, obj: Any, *, extra_headers: dict[str, str] | None = None) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self._sec_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, code: int, body: bytes, content_type: str, *, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self._sec_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            cl = self.headers.get("Content-Length")
            try:
                length = int(cl or "0")
            except ValueError:
                raise ValueError("Content-Length inválido")
            if length < 0 or length > MAX_PAYLOAD_BYTES:
                raise OverflowError(f"Payload excede {MAX_PAYLOAD_BYTES} bytes")
            raw = self.rfile.read(length) if length else b"{}"
            if not raw.strip():
                return {}
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Corpo JSON deve ser um objeto")
            return data

        def _get_cookie(self, name: str) -> str | None:
            raw = self.headers.get("Cookie")
            if not raw:
                return None
            c = SimpleCookie()
            c.load(raw)
            m = c.get(name)
            return m.value if m else None

        def _auth(self, *, require_csrf: bool = False) -> tuple[bool, str | None, str | None]:
            auth_hdr = self.headers.get("Authorization", "")
            if auth_hdr.startswith("Bearer "):
                cand = auth_hdr[7:].strip()
                if hmac.compare_digest(cand, auth_token):
                    return True, None, None
            sid = self._get_cookie("career_sid")
            if sid and sid in sessions:
                sess = sessions[sid]
                if time.time() > float(sess["expires_at"]):
                    sessions.pop(sid, None)
                    return False, "Sessão expirada", "SESSION_EXPIRED"
                csrf = str(sess["csrf"])
                if require_csrf:
                    origin = self.headers.get("Origin")
                    if origin:
                        op = urlparse(origin)
                        if (op.hostname or "").lower().rstrip(".") not in origin_hosts:
                            return False, "Origin inválido (CSRF)", "CSRF_ERROR"
                    hdr_csrf = self.headers.get("X-CSRF-Token", "")
                    if not hmac.compare_digest(hdr_csrf, csrf):
                        return False, "CSRF token ausente ou inválido", "CSRF_ERROR"
                return True, csrf, None
            return False, "Não autenticado", "UNAUTHENTICATED"

        def do_GET(self) -> None:  # noqa: N802
            p = urlparse(self.path)
            qs = parse_qs(p.query)
            if p.path == "/" or p.path == "/index.html":
                return self._send_bytes(200, PRIVATE_UI_HTML.encode("utf-8"), "text/html; charset=utf-8")
            if p.path == "/favicon.ico":
                return self._send_bytes(204, b"", "image/x-icon")
            if p.path in STATIC_ALLOWLIST:
                fname, ctype = STATIC_ALLOWLIST[p.path]
                fpath = STATIC_DIR / fname
                return self._send_bytes(200, fpath.read_bytes(), ctype, extra_headers={"Cache-Control": "no-cache"})
            if p.path == "/api/health":
                return self._send_json(200, {"ok": True, "service": "career-os-private"})
            if p.path == "/api/auth/session":
                ok, csrf, code = self._auth(require_csrf=False)
                if not ok:
                    return self._send_json(200, {"authenticated": False, "expired": code == "SESSION_EXPIRED"})
                return self._send_json(200, {"authenticated": True, "csrf_token": csrf})

            ok, err, code = self._auth(require_csrf=False)
            if not ok:
                return self._send_json(401, {"error": err, "code": code})

            try:
                with CareerDB(dbp) as db:
                    if p.path == "/api/doctor":
                        return self._send_json(200, doctor(db))
                    if p.path == "/api/digest":
                        return self._send_json(200, _export_digest(db))
                    if p.path == "/api/today":
                        return self._send_json(200, today_briefing(db))
                    if p.path == "/api/intelligence/ranking":
                        return self._send_json(200, career_intelligence_ranking(db, only_natal=(qs.get("natal") or [""])[0] == "1"))
                    if p.path == "/api/companies/radar":
                        return self._send_json(200, companies_radar(db))
                    if p.path == "/api/reports/executive":
                        per = (qs.get("period") or ["daily"])[0]
                        return self._send_json(200, executive_report(db, period="weekly" if per == "weekly" else "daily"))
                    if p.path == "/api/notify/status":
                        return self._send_json(200, telegram_status())
                    if p.path == "/api/agent-hub/status":
                        return self._send_json(200, get_agent_hub_status())
                    if p.path == "/api/hub/status":
                        return self._send_json(200, hub_client.hub_client_status(db))
                    if p.path == "/api/hub/conversations":
                        return self._send_json(200, {"items": hub_client.list_conversations(db)})
                    if p.path == "/api/hub/conversation":
                        return self._send_json(200, hub_client.get_conversation(db, (qs.get("id") or [""])[0]))
                    if p.path == "/api/handoff/schema":
                        from .handoff import DEFAULT_SCHEMA_PATH
                        return self._send_bytes(200, DEFAULT_SCHEMA_PATH.read_bytes(), "application/json; charset=utf-8")
                    if p.path == "/api/agents/center":
                        root_dir = Path(__file__).resolve().parent.parent
                        pdir = root_dir / "docs" / "career-os" / "prompts"
                        if not pdir.exists():
                            pdir = Path(dbp).parent / "runtime" / "docs" / "career-os" / "prompts"
                        ag_rows = {
                            r["agent_id"]: dict(r)
                            for r in db.conn.execute("SELECT * FROM agent_status ORDER BY agent_id").fetchall()
                        }
                        defs = [
                            ("MUSE", "Talent Discovery & Process Intelligence", "09:11 / 22:40 (America/Fortaleza)", "MUSE.md"),
                            ("BRIAN", "Chief Career Operations Officer", "12:45 / 23:15 (America/Fortaleza)", "BRIAN.md"),
                            ("GEMINI_03", "Market Intelligence & Career Development", "07:00 / 17:30 (America/Fortaleza) ou sob demanda", "GEMINI_03.md"),
                        ]
                        cards = []
                        for aid, role, sched, fname in defs:
                            fp = pdir / fname
                            prompt_txt = fp.read_text(encoding="utf-8") if fp.exists() else ""
                            row = ag_rows.get(aid, {})
                            hist = list_handoff_history(db, agent=aid, limit=5)
                            cards.append({
                                "agent_id": aid,
                                "role": role,
                                "expected_schedule": sched,
                                "status": row.get("status", "NÃO CONFIGURADO"),
                                "last_delivery_at": row.get("last_delivery_at"),
                                "last_run_id": row.get("last_run_id"),
                                "last_error": row.get("last_error"),
                                "transport": "Nível 0 (manual painel) + Nível 1 (inbox privada)",
                                "prompt_available": bool(prompt_txt),
                                "prompt_markdown": prompt_txt,
                                "recent_runs": hist,
                                "activation_steps": [
                                    f"Copiar prompt atualizado de {aid} e enviar na conversa existente (sem duplicar agendamentos).",
                                    "Solicitar primeira execução retornando JSON OPORTUNIZAVAGA_HANDOFF_v1.",
                                    "Importar em Agents HQ (Preview → Importar) ou salvar em inbox/pending/.",
                                    "Confirmar ACK persistido no histórico.",
                                ],
                            })
                        return self._send_json(200, {"schema_name": "OPORTUNIZAVAGA_HANDOFF_v1", "agents": cards})
                    if p.path == "/api/observability":
                        return self._send_json(200, get_observability_metrics(db))
                    if p.path == "/api/analytics":
                        return self._send_json(200, compute_analytics_detailed(db))
                    if p.path == "/api/opportunities":
                        return self._send_json(
                            200,
                            search_opportunities(
                                db,
                                q=(qs.get("q") or [""])[0],
                                status=(qs.get("status") or [""])[0],
                                work_mode=(qs.get("work_mode") or [""])[0],
                                seniority=(qs.get("seniority") or [""])[0],
                                include_gupy=(qs.get("gupy") or [""])[0] == "1",
                                only_recent_verified=(qs.get("recent") or [""])[0] == "1",
                                only_date_unknown=(qs.get("date_unknown") or [""])[0] == "1",
                                limit=int((qs.get("limit") or ["50"])[0]),
                                offset=int((qs.get("offset") or ["0"])[0]),
                            ),
                        )
                    if p.path == "/api/companies":
                        return self._send_json(
                            200,
                            {"items": list_companies(db, q=(qs.get("q") or [""])[0], only_local_rn=(qs.get("local") or [""])[0] == "1")},
                        )
                    if p.path == "/api/contacts":
                        return self._send_json(200, {"items": list_contacts(db)})
                    if p.path == "/api/applications/kanban":
                        return self._send_json(200, list_applications_kanban(db, include_gupy_historical=(qs.get("gupy") or ["1"])[0] != "0"))
                    if p.path.startswith("/api/applications/") and p.path.endswith("/timeline"):
                        app_id = p.path.split("/")[3]
                        return self._send_json(200, {"items": list_application_timeline(db, app_id)})
                    if p.path == "/api/cv/facts":
                        return self._send_json(200, {"items": list_cv_facts(db)})
                    if p.path == "/api/cv/versions":
                        return self._send_json(200, {"items": list_cv_versions(db)})
                    if p.path == "/api/cv/render":
                        kws = [k.strip() for k in (qs.get("keywords") or [""])[0].split(",") if k.strip()]
                        return self._send_json(200, render_resume_markdown(db, role_keywords=kws))
                    if p.path == "/api/cv/diff":
                        a = (qs.get("a") or [""])[0]
                        b = (qs.get("b") or [""])[0]
                        return self._send_json(200, diff_cv_versions(db, a, b))
                    if p.path == "/api/interviews/kits":
                        return self._send_json(200, {"items": list_interview_kits(db)})
                    if p.path == "/api/handoff/history":
                        ag = (qs.get("agent") or [""])[0] or None
                        return self._send_json(200, {"items": list_handoff_history(db, agent=ag)})
                    if p.path.startswith("/api/handoff/feedback/"):
                        ag = p.path.rsplit("/", 1)[-1].upper()
                        return self._send_json(200, export_agent_feedback(db, ag))
                    if p.path == "/api/dlq":
                        return self._send_json(200, {"items": list_dlq(db, include_resolved=(qs.get("all") or [""])[0] == "1")})
                    if p.path.startswith("/api/export/"):
                        table = p.path.rsplit("/", 1)[-1]
                        if table not in EXPORT_ALLOWLIST:
                            return self._send_json(400, {"error": f"Tabela não permitida para exportação: {table}"})
                        fmt = (qs.get("format") or ["json"])[0].lower()
                        rows = [dict(r) for r in db.conn.execute(f'SELECT * FROM "{table}"').fetchall()]
                        if fmt == "json":
                            body = json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8")
                            return self._send_bytes(200, body, "application/json; charset=utf-8", extra_headers={"Content-Disposition": f'attachment; filename="{table}.json"'})
                        if fmt == "csv":
                            buf = io.StringIO()
                            cols = list(rows[0].keys()) if rows else [r["name"] for r in db.conn.execute(f'PRAGMA table_info("{table}")').fetchall()]
                            w = csv.DictWriter(buf, fieldnames=cols)
                            w.writeheader()
                            w.writerows(rows)
                            return self._send_bytes(200, buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", extra_headers={"Content-Disposition": f'attachment; filename="{table}.csv"'})
                        return self._send_json(400, {"error": "Formato deve ser json ou csv"})
                return self._send_json(404, {"error": "Rota não encontrada"})
            except ValueError as exc:
                return self._send_json(400, {"error": str(exc)})
            except Exception:
                return self._send_json(500, {"error": "Erro interno"})

        def do_POST(self) -> None:  # noqa: N802
            p = urlparse(self.path)
            try:
                if p.path == "/api/auth/login":
                    cip = self.client_address[0] if self.client_address else "unknown"
                    now_ts = time.time()
                    fails = [t for t in login_failures.get(cip, []) if now_ts - t < LOGIN_WINDOW_SECONDS]
                    if len(fails) >= LOGIN_MAX_FAILS:
                        return self._send_json(429, {"error": "Muitas tentativas inválidas. Aguarde alguns minutos."})
                    body = self._read_json()
                    cand = str(body.get("token") or "")
                    if not hmac.compare_digest(cand, auth_token):
                        fails.append(now_ts)
                        login_failures[cip] = fails
                        return self._send_json(401, {"error": "Token inválido"})
                    login_failures.pop(cip, None)
                    sid = secrets.token_urlsafe(24)
                    csrf = secrets.token_urlsafe(24)
                    sessions[sid] = {"csrf": csrf, "expires_at": now_ts + SESSION_TTL_SECONDS}
                    secure_flag = "; Secure" if self.headers.get("X-Forwarded-Proto", "").lower() == "https" else ""
                    return self._send_json(
                        200,
                        {"authenticated": True, "csrf_token": csrf, "expires_in": SESSION_TTL_SECONDS},
                        extra_headers={"Set-Cookie": f"career_sid={sid}; HttpOnly; SameSite=Strict; Path=/{secure_flag}"},
                    )
                if p.path == "/api/auth/logout":
                    sid = self._get_cookie("career_sid")
                    if sid:
                        sessions.pop(sid, None)
                    return self._send_json(
                        200,
                        {"authenticated": False},
                        extra_headers={"Set-Cookie": "career_sid=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"},
                    )

                ok, err, code = self._auth(require_csrf=True)
                if not ok:
                    return self._send_json(401 if code in ("UNAUTHENTICATED", "SESSION_EXPIRED") else 403, {"error": err, "code": code})

                body = self._read_json()
                with CareerDB(dbp) as db:
                    if p.path == "/api/handoff/preview":
                        raw = body.get("raw") if "raw" in body else body.get("payload")
                        if raw is None:
                            return self._send_json(400, {"error": "Campo 'raw' obrigatório"})
                        return self._send_json(200, preview_handoff(db, raw, fmt=str(body.get("format") or "auto"), allow_fixtures=False))
                    if p.path == "/api/handoff/import":
                        raw = body.get("raw") if "raw" in body else body.get("payload")
                        if raw is None:
                            return self._send_json(400, {"error": "Campo 'raw' obrigatório"})
                        ack = import_handoff(db, raw, fmt=str(body.get("format") or "auto"), allow_fixtures=False, dry_run=bool(body.get("dry_run")))
                        code = 200 if ack.get("ack_status") in ("ACCEPTED", "DUPLICATE", "PARTIAL") else 422
                        return self._send_json(code, ack)
                    if p.path == "/api/handoff/reprocess":
                        return self._send_json(200, reprocess_handoff_record(db, str(body["id"]), note=str(body.get("note") or "")))
                    if p.path == "/api/approvals/approve":
                        return self._send_json(200, approve_action(db, str(body["id"]), expected_hash=body.get("hash"), note=str(body.get("note") or "")))
                    if p.path == "/api/applications/followup-draft":
                        return self._send_json(200, prepare_followup_draft(db, str(body["application_id"]), str(body["message"])))
                    if p.path == "/api/companies":
                        return self._send_json(
                            200,
                            upsert_company(
                                db, str(body["name"]), sector=body.get("sector"), city=body.get("city"),
                                state=body.get("state"), website_url=body.get("website_url"),
                                careers_url=body.get("careers_url"), is_local_rn=bool(body.get("is_local_rn")),
                                hiring_hypothesis=body.get("hiring_hypothesis"), evidence_notes=body.get("evidence_notes"),
                            ),
                        )
                    if p.path == "/api/contacts":
                        return self._send_json(
                            200,
                            add_contact(
                                db, str(body["name"]), str(body["contact_type"]), str(body["source"]),
                                organisation_id=body.get("organisation_id"), role=body.get("role"),
                                channel=body.get("channel"), public_url=body.get("public_url"), notes=body.get("notes"),
                            ),
                        )
                    if p.path == "/api/contacts/opt-out":
                        return self._send_json(200, set_contact_opt_out(db, str(body["id"])))
                    if p.path == "/api/cv/facts":
                        return self._send_json(
                            200,
                            add_cv_fact(
                                db, str(body["section"]), str(body["statement"]), str(body["provenance"]),
                                experience_key=body.get("experience_key"), tags=body.get("tags"),
                            ),
                        )
                    if p.path == "/api/cv/versions":
                        return self._send_json(
                            200,
                            save_cv_version(
                                db, str(body["version"]), str(body["markdown"]),
                                opportunity_id=body.get("opportunity_id"), ats_pct=body.get("ats_pct"),
                            ),
                        )
                    if p.path == "/api/interviews/kits":
                        return self._send_json(200, build_interview_kit(db, str(body["company"]), str(body["role"]), opportunity_id=body.get("opportunity_id")))
                    if p.path == "/api/config/pause":
                        paused = bool(body.get("paused", True))
                        db.set_config("global_pause", paused, actor="private_ui")
                        return self._send_json(200, {"global_pause": paused})
                    if p.path == "/api/dlq/replay":
                        return self._send_json(200, replay_dlq(db, str(body["id"]), dry_run=bool(body.get("dry_run"))))
                    if p.path == "/api/schedule/tick":
                        return self._send_json(200, schedule_tick(db, dry_run=bool(body.get("dry_run"))))
                    if p.path == "/api/backups/create":
                        from .policies import now_utc
                        stamp = now_utc().strftime("%Y%m%dT%H%M%SZ")
                        dest = dbp.parent / "backups" / f"career_os_{stamp}.sqlite3"
                        bk = db.backup(dest)
                        rv = CareerDB.restore_verify(dest)
                        return self._send_json(200, {**bk, "restore_verify_ok": rv["ok"]})
                    if p.path == "/api/notify/test":
                        res = send_notification(db, str(body.get("message") or "Teste operacional Career OS."), category="TEST", urgency="INFO", dedup_key=body.get("dedup_key"))
                        return self._send_json(200, res)
                    if p.path == "/api/hub/send":
                        return self._send_json(200, hub_client.send_message(
                            db, recipient=str(body["recipient"]), subject=str(body.get("subject") or ""),
                            text=str(body["text"]), sender="HUMAN", correlation_id=body.get("correlation_id"),
                            priority=str(body.get("priority") or "P2")))
                    if p.path == "/api/hub/delegate":
                        return self._send_json(200, hub_client.delegate_task(
                            db, assignee=str(body["assignee"]), title=str(body["title"]),
                            instructions=str(body["instructions"]), sender="HUMAN",
                            parent_correlation_id=body.get("parent_correlation_id"),
                            priority=str(body.get("priority") or "P2"), deadline_at=body.get("deadline_at")))
                    if p.path == "/api/hub/cancel":
                        return self._send_json(200, hub_client.cancel_delegation(db, str(body["correlation_id"]), actor="private_ui"))
                    if p.path == "/api/hub/pull":
                        relay = hub_client.relay_local_outbox_to_hub(db)
                        inbound = hub_client.pull_inbound(db)
                        receipts = hub_client.refresh_hub_receipts(db)
                        return self._send_json(200, {"relay": relay, "inbound": inbound, "receipts": receipts})
                    if p.path == "/api/agent-hub/sync":
                        return self._send_json(200, pull_oportunizavaga_events(db, dry_run=bool(body.get("dry_run"))))
                return self._send_json(404, {"error": "Rota não encontrada"})
            except OverflowError as exc:
                return self._send_json(413, {"error": str(exc)})
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                return self._send_json(400, {"error": str(exc)})
            except Exception:
                return self._send_json(500, {"error": "Erro interno"})

    httpd = ThreadingHTTPServer((host, port), Handler)
    return httpd, {"host": host, "port": httpd.server_address[1], "token_file": str(tok_file), "db_path": str(dbp)}
