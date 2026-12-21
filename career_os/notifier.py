"""Notificador Telegram isolado do OportunizaVaga Career OS.

Segurança e anti-spam:
- Credenciais lidas exclusivamente de `CAREER_OS_TELEGRAM_ENV` ou `~/.config/oportunizavaga/telegram.env` (chmod 600).
- Nunca imprime, loga ou audita token/chat_id.
- Isolado de `~/candidaturas/notify.env` (não altera outras operações).
- Deduplicação por chave + rate limit por hora + níveis de urgência (INFO, WARN, CRITICAL).
- Redação de PII antes de qualquer envio.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from pathlib import Path
from typing import Any

from .db import CareerDB
from .policies import now_utc, now_utc_iso, redact_pii

DEFAULT_ENV_PATH = Path.home() / ".config" / "oportunizavaga" / "telegram.env"

URGENCY_DEDUP_HOURS = {
    "CRITICAL": 1,
    "WARN": 6,
    "INFO": 12,
}


def load_telegram_config(env_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(env_path or os.environ.get("CAREER_OS_TELEGRAM_ENV") or DEFAULT_ENV_PATH)
    cfg: dict[str, str] = {}
    if path.exists():
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip().strip("'\"")
    token = (os.environ.get("CAREER_OS_TG_BOT_TOKEN") or cfg.get("TG_BOT_TOKEN") or "").strip()
    chat_id = (os.environ.get("CAREER_OS_TG_CHAT_ID") or cfg.get("TG_CHAT_ID") or "").strip()
    enabled_raw = os.environ.get("CAREER_OS_TELEGRAM_ENABLED") or cfg.get("CAREER_OS_TELEGRAM_ENABLED") or "0"
    enabled = enabled_raw == "1" and bool(token) and bool(chat_id) and "COLE_AQUI" not in token and "COLE_AQUI" not in chat_id
    return {
        "env_file": str(path),
        "env_exists": path.exists(),
        "enabled": enabled,
        "has_token": bool(token) and "COLE_AQUI" not in token,
        "has_chat_id": bool(chat_id) and "COLE_AQUI" not in chat_id,
        "_token": token,
        "_chat_id": chat_id,
    }


def telegram_status(env_path: str | Path | None = None) -> dict[str, Any]:
    c = load_telegram_config(env_path)
    return {k: v for k, v in c.items() if not k.startswith("_")}


def send_notification(
    db: CareerDB,
    message: str,
    *,
    category: str = "OPERATIONS",
    urgency: str = "INFO",
    dedup_key: str | None = None,
    max_per_hour: int = 12,
    env_path: str | Path | None = None,
    dry_run: bool = False,
    _http_post=None,
) -> dict[str, Any]:
    """Envia alerta redigido com deduplicação e rate limit. Nunca expõe credenciais."""
    urg = urgency.upper() if urgency.upper() in URGENCY_DEDUP_HOURS else "INFO"
    clean_msg = redact_pii(message, redact_emails=True, redact_phones=True)[:3500]
    text = f"[Career OS · {urg} · {category}]\n{clean_msg}"
    dkey = dedup_key or hashlib.sha256(f"{urg}|{category}|{clean_msg}".encode("utf-8")).hexdigest()[:16]
    now_dt = now_utc()
    now_s = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Deduplicação em audit_events
    dedup_hours = URGENCY_DEDUP_HOURS[urg]
    dedup_cutoff = (now_dt - timedelta(hours=dedup_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    dup = db.conn.execute(
        """SELECT 1 FROM audit_events
           WHERE action='telegram.sent' AND target_id=? AND occurred_at >= ? LIMIT 1""",
        (dkey, dedup_cutoff),
    ).fetchone()
    if dup:
        return {"sent": False, "reason": "deduplicated", "dedup_key": dkey, "urgency": urg}

    # 2. Rate limit por hora (anti-spam)
    hour_cutoff = (now_dt - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    sent_last_hour = db.conn.execute(
        "SELECT COUNT(*) FROM audit_events WHERE action='telegram.sent' AND occurred_at >= ?",
        (hour_cutoff,),
    ).fetchone()[0]
    if sent_last_hour >= max_per_hour and urg != "CRITICAL":
        db.audit("notifier", "telegram.rate_limited", "telegram", dkey, {"category": category, "urgency": urg})
        return {"sent": False, "reason": "rate_limited", "sent_last_hour": sent_last_hour, "max_per_hour": max_per_hour}

    if dry_run:
        return {"sent": False, "dry_run": True, "reason": "dry_run", "dedup_key": dkey, "preview_len": len(text)}

    cfg = load_telegram_config(env_path)
    if not cfg["enabled"]:
        db.audit("notifier", "telegram.disabled", "telegram", dkey, {"category": category, "urgency": urg})
        return {"sent": False, "reason": "disabled_or_missing_credentials", "dedup_key": dkey}

    # 3. Envio oficial Bot API (HTTPS)
    url = f"https://api.telegram.org/bot{cfg['_token']}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": cfg["_chat_id"],
        "text": text,
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    try:
        if _http_post is not None:
            ok, http_code, msg_id = _http_post(url, payload)
        else:
            req = urllib.request.Request(url, data=payload, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                http_code = resp.status
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
                ok = bool(body.get("ok"))
                msg_id = (body.get("result") or {}).get("message_id")
    except urllib.error.HTTPError as exc:
        db.audit("notifier", "telegram.error", "telegram", dkey, {"category": category, "http_code": exc.code})
        return {"sent": False, "reason": "http_error", "http_code": exc.code}
    except Exception as exc:
        db.audit("notifier", "telegram.error", "telegram", dkey, {"category": category, "error_type": type(exc).__name__})
        return {"sent": False, "reason": "network_error", "error_type": type(exc).__name__}

    if ok:
        db.audit("notifier", "telegram.sent", "telegram", dkey, {"category": category, "urgency": urg, "http_code": http_code, "message_id": msg_id})
        return {"sent": True, "dedup_key": dkey, "urgency": urg, "http_code": http_code, "message_id": msg_id, "sent_at_utc": now_s}
    db.audit("notifier", "telegram.error", "telegram", dkey, {"category": category, "http_code": http_code})
    return {"sent": False, "reason": "telegram_api_not_ok", "http_code": http_code}
