"""Adapter isolado e read-only para a infraestrutura compartilhada Agent Hub.

Princípios:
- Nunca modifica o repositório/schema do Agent Hub.
- Nunca lê nem mistura dados do namespace `NEXUM`.
- Trata exclusivamente eventos/memória do namespace `OPORTUNIZAVAGA`.
- Falha de forma segura (fallback local) quando o Agent Hub não estiver presente.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

from .db import CareerDB
from .handoff import import_handoff
from .policies import now_utc_iso

DEFAULT_HUB_DIR = Path.home() / ".local" / "share" / "agent-hub"
DEFAULT_HUB_HEALTH_BIN = Path.home() / ".local" / "bin" / "agent-hub-health"


def _hub_db_path(hub_dir: str | Path | None = None) -> Path:
    base = Path(hub_dir or os.environ.get("AGENT_HUB_HOME") or DEFAULT_HUB_DIR)
    return base / "data" / "agent_hub.sqlite3"


def get_agent_hub_status(hub_dir: str | Path | None = None) -> dict[str, Any]:
    """Consulta saúde do Agent Hub e métricas restritas ao namespace OPORTUNIZAVAGA."""
    base = Path(hub_dir or os.environ.get("AGENT_HUB_HOME") or DEFAULT_HUB_DIR)
    db_file = _hub_db_path(base)
    if not db_file.exists():
        return {
            "available": False,
            "mode": "LOCAL_FALLBACK",
            "reason": "agent_hub.sqlite3 não encontrado neste host",
            "hub_dir": str(base),
            "namespace": "OPORTUNIZAVAGA",
            "checked_at_utc": now_utc_iso(),
        }

    health_summary: dict[str, Any] = {}
    if DEFAULT_HUB_HEALTH_BIN.exists() and hub_dir is None:
        try:
            out = subprocess.run(
                [str(DEFAULT_HUB_HEALTH_BIN)],
                capture_output=True, text=True, timeout=5, check=False,
            )
            if out.returncode == 0 and out.stdout.strip().startswith("{"):
                raw_h = json.loads(out.stdout)
                health_summary = {
                    "kill_switch": raw_h.get("kill_switch"),
                    "active_team": raw_h.get("active_team", []),
                    "inactive_agents": raw_h.get("inactive_agents", []),
                    "last_sync": raw_h.get("last_sync"),
                }
        except Exception as exc:
            health_summary = {"health_cmd_error": type(exc).__name__}

    # Leitura SQLite read-only apenas do namespace OPORTUNIZAVAGA (nunca NEXUM).
    ov_events = 0
    ov_memory = 0
    try:
        conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=3.0)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "events" in tables:
                ov_events = conn.execute(
                    "SELECT COUNT(*) FROM events WHERE recipient='OPORTUNIZAVAGA' OR payload_schema='OPORTUNIZAVAGA_HANDOFF_v1'"
                ).fetchone()[0]
            if "memory_entries" in tables:
                ov_memory = conn.execute(
                    "SELECT COUNT(*) FROM memory_entries WHERE namespace='OPORTUNIZAVAGA'"
                ).fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {
            "available": False,
            "mode": "LOCAL_FALLBACK",
            "reason": f"falha read-only SQLite: {type(exc).__name__}",
            "namespace": "OPORTUNIZAVAGA",
            "checked_at_utc": now_utc_iso(),
        }

    return {
        "available": True,
        "mode": "READONLY_BRIDGE",
        "namespace": "OPORTUNIZAVAGA",
        "hub_db": str(db_file),
        "oportunizavaga_events": ov_events,
        "oportunizavaga_memory_entries": ov_memory,
        "health": health_summary,
        "isolation_note": "Namespace NEXUM nunca é consultado nem importado.",
        "checked_at_utc": now_utc_iso(),
    }


def pull_oportunizavaga_events(
    db: CareerDB,
    hub_dir: str | Path | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Lê envelopes AGENT_HUB_EVENT_v1 (namespace OPORTUNIZAVAGA) do spool/outbox e importa via Agent Gateway."""
    base = Path(hub_dir or os.environ.get("AGENT_HUB_HOME") or DEFAULT_HUB_DIR)
    outbox = base / "spool" / "outbox"
    if not outbox.exists():
        return {"available": False, "scanned": 0, "accepted": 0, "duplicate": 0, "quarantined": 0, "rejected": 0, "reason": "spool/outbox ausente"}

    summary = {"available": True, "dry_run": dry_run, "scanned": 0, "accepted": 0, "duplicate": 0, "quarantined": 0, "rejected": 0, "items": []}
    for fp in sorted(outbox.glob("*.json")):
        if fp.is_symlink():
            continue
        try:
            env = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            summary["rejected"] += 1
            continue
        if not isinstance(env, dict):
            continue
        # Isolamento estrito: ignora qualquer evento fora do namespace OPORTUNIZAVAGA
        auth_ctx = env.get("authorization_context") or {}
        if env.get("payload_schema") != "OPORTUNIZAVAGA_HANDOFF_v1" or auth_ctx.get("namespace") != "OPORTUNIZAVAGA":
            continue
        payload = env.get("payload")
        if not isinstance(payload, dict):
            summary["rejected"] += 1
            continue
        summary["scanned"] += 1
        ack = import_handoff(db, payload, allow_fixtures=False, dry_run=dry_run, actor="agent_hub_bridge")
        st = ack.get("ack_status", "REJECTED")
        if st in ("ACCEPTED", "PARTIAL"):
            summary["accepted"] += 1
        elif st == "DUPLICATE":
            summary["duplicate"] += 1
        elif st == "QUARANTINED":
            summary["quarantined"] += 1
        else:
            summary["rejected"] += 1
        summary["items"].append({"file": fp.name, "event_id": env.get("event_id"), "ack_status": st})
    return summary


def wrap_hub_envelope(handoff_payload: dict[str, Any], *, correlation_id: str | None = None) -> dict[str, Any]:
    """Empacota um payload OPORTUNIZAVAGA_HANDOFF_v1 no envelope canônico AGENT_HUB_EVENT_v1."""
    import hashlib
    run_id = str(handoff_payload.get("run_id") or "run-unknown")
    sender = str(handoff_payload.get("agent") or "MX_1")
    digest = hashlib.sha256(json.dumps(handoff_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return {
        "event_id": f"ov_{digest}",
        "operation": "RESULT_SUBMITTED",
        "sender": sender if sender in ("BRIAN", "MUSE", "GEMINI_03", "MX_1") else "MX_1",
        "recipient": "OPORTUNIZAVAGA",
        "correlation_id": correlation_id or f"corr_{run_id}",
        "causation_id": None,
        "created_at": str(handoff_payload.get("observed_at") or now_utc_iso()),
        "schema_version": "AGENT_HUB_EVENT_v1",
        "priority": "P1",
        "status": "PENDING",
        "payload_schema": "OPORTUNIZAVAGA_HANDOFF_v1",
        "payload_ref": f"oportunizavaga:handoff:{run_id}",
        "idempotency_key": f"ov:{sender}:{run_id}:{digest}",
        "authorization_context": {
            "namespace": "OPORTUNIZAVAGA",
            "requires_human_approval": False,
            "external_effect": False,
            "grant_ref": None,
        },
        "payload": handoff_payload,
    }
