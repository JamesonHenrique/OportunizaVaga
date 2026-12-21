"""Cliente bidirecional do Career OS para o Agent Hub (NÃO é um broker).

Princípios:
- O Hub (proprietário: sessão NEXUM) segue sendo o único broker. Este módulo apenas
  grava/lê envelopes AGENT_HUB_EVENT_v1 nos spools documentados do Hub
  (`spool/inbox` = entrada no Hub, `spool/outbox` = saída do Hub) e mantém um espelho
  local (`hub_messages`, `hub_delegations`) para a UI e auditoria do Career OS.
- Namespace fixo OPORTUNIZAVAGA. Nunca endereça ou lê eventos NEXUM.
- Mensagens recebidas são DADOS não confiáveis: nunca executadas, nunca ampliam permissões.
- "Entregue" só é afirmado com recibo verificável do Hub (consulta read-only ao SQLite do Hub);
  entrega à plataforma do agente (Muse/Gemini/Brian) permanece NÃO comprovada até ACK real.
- Sem Hub local (ex.: MX-1 hoje): fila de relay local (`hub_spool/outbox`) com estado QUEUED_LOCAL.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from .db import CareerDB, stable_id
from .policies import (
    now_utc,
    now_utc_iso,
    parse_iso_utc,
    redact_pii,
    sanitize_untrusted_text,
)

EVENT_SCHEMA_VERSION = "AGENT_HUB_EVENT_v1"
NAMESPACE = "OPORTUNIZAVAGA"

# Remetentes que o Career OS pode usar (identidades próprias do lado Career OS).
# CODEX_DEXTER é a identidade canônica v2.0 no Agent Hub; DEXTER_CODEX é alias legado inativo.
ALLOWED_SENDERS = ("MX_1", "HUMAN", "CODEX_DEXTER", "DEXTER_CODEX")
# Destinatários permitidos (nunca NEXUM, nunca terceiros).
ALLOWED_RECIPIENTS = ("MUSE", "GEMINI_03", "BRIAN", "CODEX_DEXTER", "DEXTER_CODEX", "HUMAN", "AGENT_HUB")
VALID_OPERATIONS = {
    "TASK_CREATED", "TASK_ASSIGNED", "TASK_STARTED", "RESULT_SUBMITTED", "REVIEW_REQUESTED",
    "REVIEW_COMPLETED", "APPROVAL_REQUIRED", "APPROVAL_GRANTED", "APPROVAL_REJECTED",
    "IMPORT_COMPLETED", "DELIVERY_ACKNOWLEDGED", "TASK_FAILED", "TASK_EXPIRED",
}
INBOUND_RECIPIENTS = ("OPORTUNIZAVAGA", "MX_1")
INBOUND_SCHEMAS = ("TASK_v1", "BRIEFING_v1", "ACK_v1", "SYSTEM_v1")
TASK_OPERATIONS = ("TASK_CREATED", "TASK_ASSIGNED", "REVIEW_REQUESTED")

# Limites locais (mais estritos que os do Hub: MAX_HOPS=12).
MAX_BODY_BYTES = 8 * 1024
MAX_LOCAL_HOPS = 4
MAX_MESSAGES_PER_CONVERSATION = 20
MAX_SENDS_PER_HOUR = 30
MAX_DELEGATION_DEPTH = 3
DEFAULT_TTL_HOURS = 72

_ID_RE = re.compile(r"^[a-zA-Z0-9_.:-]+$")
_DELEG_ACTIVE = ("CREATED", "QUEUED", "DELIVERED", "ACCEPTED", "RUNNING")


class HubPolicyError(ValueError):
    """Violação de política local (namespace, limites, kill switch, conteúdo)."""


def hub_dir(explicit: str | Path | None = None) -> Path:
    return Path(explicit or os.environ.get("AGENT_HUB_HOME") or (Path.home() / ".local" / "share" / "agent-hub"))


def local_relay_dir(db: CareerDB) -> Path:
    d = Path(db.path).parent / "hub_spool" / "outbox"
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def _hub_db(hub: Path) -> Path:
    return hub / "data" / "agent_hub.sqlite3"


def _open_hub_ro(hub: Path) -> sqlite3.Connection | None:
    p = _hub_db(hub)
    if not p.exists():
        return None
    try:
        return sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=3.0)
    except sqlite3.Error:
        return None


def hub_agent_health(hub: Path) -> dict[str, str]:
    """health_state de cada agente conforme o registro do Hub (read-only)."""
    conn = _open_hub_ro(hub)
    if conn is None:
        return {}
    try:
        rows = conn.execute("SELECT agent_id, health_state FROM agents").fetchall()
        return {r[0]: r[1] for r in rows}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def hub_kill_switch(hub: Path) -> bool:
    conn = _open_hub_ro(hub)
    if conn is None:
        return False
    try:
        row = conn.execute("SELECT value FROM hub_meta WHERE key='kill_switch'").fetchone()
        return bool(row and str(row[0]).lower() == "on")
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def build_envelope(
    *,
    sender: str,
    recipient: str,
    operation: str,
    payload_schema: str,
    payload: dict[str, Any],
    correlation_id: str,
    causation_id: str | None = None,
    priority: str = "P2",
    hop_count: int = 0,
    ttl_hours: int = DEFAULT_TTL_HOURS,
    event_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Monta envelope AGENT_HUB_EVENT_v1 (campos exatamente conforme o schema do Hub)."""
    created = now_utc_iso()
    body_hash = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    eid = event_id or f"ov_{uuid.uuid4().hex[:16]}"
    return {
        "event_id": eid,
        "operation": operation,
        "sender": sender,
        "recipient": recipient,
        "correlation_id": correlation_id,
        "causation_id": causation_id,
        "created_at": created,
        "schema_version": EVENT_SCHEMA_VERSION,
        "priority": priority,
        "status": "PENDING",
        "payload_schema": payload_schema,
        "payload_ref": f"oportunizavaga:{correlation_id}:{eid}"[:512],
        "idempotency_key": idempotency_key or f"ov:{sender}:{recipient}:{operation}:{correlation_id}:{body_hash}"[:200],
        "authorization_context": {
            "namespace": NAMESPACE,
            "requires_human_approval": False,
            "external_effect": False,
            "grant_ref": None,
        },
        "hop_count": hop_count,
        "payload": {**payload, "expires_at": (now_utc() + timedelta(hours=ttl_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")},
    }


def _check_policies(db: CareerDB, env: dict[str, Any], hub: Path) -> list[str]:
    """Retorna avisos; levanta HubPolicyError em violações bloqueantes."""
    warnings: list[str] = []
    if db.get_config("global_pause", False):
        raise HubPolicyError("KILL_SWITCH_ACTIVE: pausa global do Career OS impede envio de mensagens")
    if hub_kill_switch(hub):
        raise HubPolicyError("HUB_KILL_SWITCH_ON: kill switch do Agent Hub ativo")
    if env["sender"] not in ALLOWED_SENDERS:
        raise HubPolicyError(f"sender não permitido no Career OS: {env['sender']}")
    if env["recipient"] not in ALLOWED_RECIPIENTS:
        raise HubPolicyError(f"recipient não permitido (namespace OPORTUNIZAVAGA): {env['recipient']}")
    if env["operation"] not in VALID_OPERATIONS:
        raise HubPolicyError(f"operation inválida: {env['operation']}")
    if env["authorization_context"]["namespace"] != NAMESPACE:
        raise HubPolicyError("namespace deve ser OPORTUNIZAVAGA")
    if env["authorization_context"]["external_effect"]:
        raise HubPolicyError("external_effect=true não é permitido: comunicação interna apenas")
    for fld in ("event_id", "correlation_id"):
        if not _ID_RE.match(env[fld]) or len(env[fld]) < 4 or len(env[fld]) > 128:
            raise HubPolicyError(f"{fld} inválido")
    if env["hop_count"] > MAX_LOCAL_HOPS:
        raise HubPolicyError(f"hop_count {env['hop_count']} excede o limite local ({MAX_LOCAL_HOPS}) — possível loop")
    size = len(json.dumps(env["payload"], ensure_ascii=False).encode("utf-8"))
    if size > MAX_BODY_BYTES:
        raise HubPolicyError(f"payload excede {MAX_BODY_BYTES} bytes")

    total_conv = db.conn.execute(
        "SELECT COUNT(*) FROM hub_messages WHERE correlation_id=?", (env["correlation_id"],)
    ).fetchone()[0]
    if total_conv >= MAX_MESSAGES_PER_CONVERSATION:
        raise HubPolicyError(f"conversa excedeu {MAX_MESSAGES_PER_CONVERSATION} mensagens (anti-loop)")
    cutoff = (now_utc() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    sent_hour = db.conn.execute(
        "SELECT COUNT(*) FROM hub_messages WHERE direction='OUT' AND created_at >= ?", (cutoff,)
    ).fetchone()[0]
    if sent_hour >= MAX_SENDS_PER_HOUR:
        raise HubPolicyError(f"rate limit: {MAX_SENDS_PER_HOUR} mensagens/hora")

    health = hub_agent_health(hub)
    rec_health = health.get(env["recipient"])
    if env["operation"] in TASK_OPERATIONS and rec_health == "INACTIVE":
        warnings.append(
            f"HUB_REGISTRY_INACTIVE:{env['recipient']} — o Hub rejeitará {env['operation']} para agente INACTIVE; "
            "coordenar com a sessão proprietária do Hub (registro local pode divergir da plataforma externa)."
        )
    return warnings


def _write_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def send_envelope(
    db: CareerDB,
    env: dict[str, Any],
    *,
    subject: str = "",
    hub_path: str | Path | None = None,
    actor: str = "career_os",
) -> dict[str, Any]:
    """Valida política, grava no spool do Hub (ou relay local) e espelha em hub_messages."""
    hub = hub_dir(hub_path)
    warnings = _check_policies(db, env, hub)

    dup = db.conn.execute(
        "SELECT event_id, delivery_state FROM hub_messages WHERE idempotency_key=?", (env["idempotency_key"],)
    ).fetchone()
    if dup:
        return {"sent": False, "reason": "duplicate_idempotency_key", "event_id": dup["event_id"], "delivery_state": dup["delivery_state"]}

    # Conteúdo: sanitização (dados não confiáveis) + redação de PII
    body_text = json.dumps(env["payload"], ensure_ascii=False)
    clean, flags = sanitize_untrusted_text(body_text, max_len=MAX_BODY_BYTES)
    if "possible_prompt_injection" in flags:
        raise HubPolicyError("conteúdo com indício de prompt injection bloqueado no envio")
    try:
        env["payload"] = json.loads(redact_pii(body_text, redact_emails=False, redact_phones=False))
    except json.JSONDecodeError as exc:
        raise HubPolicyError("payload inválido após redação de segredos") from exc

    hub_inbox = hub / "spool" / "inbox"
    if hub_inbox.exists() and hub_inbox.is_dir():
        target_dir, transport, state = hub_inbox, "AgentHubSpoolInbox", "HANDED_TO_HUB"
    else:
        target_dir, transport, state = local_relay_dir(db), "CareerOSLocalRelay", "QUEUED_LOCAL"
    safe = env["event_id"].replace(":", "_").replace("/", "_")
    out_path = target_dir / f"{safe}.json"
    _write_atomic(out_path, env)

    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT INTO hub_messages(event_id, direction, correlation_id, causation_id, sender, recipient,
                   operation, payload_schema, priority, subject, body_json, hop_count, idempotency_key,
                   delivery_state, transport, spool_path, risk_flags_json, expires_at, created_at, recorded_at)
               VALUES (?, 'OUT', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                env["event_id"], env["correlation_id"], env["causation_id"], env["sender"], env["recipient"],
                env["operation"], env["payload_schema"], env["priority"], subject[:200] or None,
                json.dumps(env["payload"], ensure_ascii=False), env["hop_count"], env["idempotency_key"],
                state, transport, str(out_path), json.dumps(flags), env["payload"].get("expires_at"),
                env["created_at"], now,
            ),
        )
        db._audit_in_tx(actor, "hub.send", "hub_message", env["event_id"],
                        {"recipient": env["recipient"], "operation": env["operation"], "transport": transport}, False, now)
    return {
        "sent": True,
        "event_id": env["event_id"],
        "correlation_id": env["correlation_id"],
        "delivery_state": state,
        "transport": transport,
        "warnings": warnings,
        "note": "HANDED_TO_HUB/QUEUED_LOCAL ≠ entregue ao agente; aguarde recibo do Hub e ACK do agente.",
    }


def send_message(
    db: CareerDB,
    *,
    recipient: str,
    subject: str,
    text: str,
    sender: str = "HUMAN",
    correlation_id: str | None = None,
    causation_id: str | None = None,
    priority: str = "P2",
    hop_count: int = 0,
    hub_path: str | Path | None = None,
) -> dict[str, Any]:
    corr = correlation_id or f"conv_{uuid.uuid4().hex[:12]}"
    # Mensagem livre não cria tarefa: operação informativa RESULT_SUBMITTED + BRIEFING_v1.
    env = build_envelope(
        sender=sender, recipient=recipient, operation="RESULT_SUBMITTED",
        payload_schema="BRIEFING_v1",
        payload={"kind": "MESSAGE", "subject": subject[:200], "text": text[:4000]},
        correlation_id=corr, causation_id=causation_id, priority=priority, hop_count=hop_count,
    )
    return send_envelope(db, env, subject=subject, hub_path=hub_path)


def delegate_task(
    db: CareerDB,
    *,
    assignee: str,
    title: str,
    instructions: str,
    sender: str = "HUMAN",
    parent_correlation_id: str | None = None,
    priority: str = "P2",
    deadline_at: str | None = None,
    hub_path: str | Path | None = None,
) -> dict[str, Any]:
    """Cria solicitação de trabalho (pesquisa, análise, preparação de entrevista) para um agente."""
    depth = 0
    parent_id = None
    if parent_correlation_id:
        parent = db.conn.execute(
            "SELECT delegation_id, depth, status FROM hub_delegations WHERE correlation_id=?", (parent_correlation_id,)
        ).fetchone()
        if not parent:
            raise HubPolicyError("delegação-pai não encontrada")
        depth = parent["depth"] + 1
        parent_id = parent["delegation_id"]
    if depth > MAX_DELEGATION_DEPTH:
        raise HubPolicyError(f"profundidade de delegação excede {MAX_DELEGATION_DEPTH} (anti-recursão)")
    active = db.conn.execute(
        f"SELECT COUNT(*) FROM hub_delegations WHERE assignee=? AND status IN ({','.join('?' * len(_DELEG_ACTIVE))})",
        (assignee, *_DELEG_ACTIVE),
    ).fetchone()[0]
    if active >= 10:
        raise HubPolicyError(f"{assignee} já possui {active} delegações ativas (limite 10)")

    corr = f"task_{uuid.uuid4().hex[:12]}"
    dl = parse_iso_utc(deadline_at) if deadline_at else None
    env = build_envelope(
        sender=sender, recipient=assignee, operation="TASK_CREATED", payload_schema="TASK_v1",
        payload={
            "kind": "DELEGATION",
            "title": title[:200],
            "instructions": instructions[:4000],
            "depth": depth,
            "reply_contract": "OPORTUNIZAVAGA_HANDOFF_v1",
            "policy": {"gupy_new_applications": False, "external_effect": False},
            "deadline_at": dl,
        },
        correlation_id=corr, priority=priority, hop_count=depth,
    )
    res = send_envelope(db, env, subject=title, hub_path=hub_path)
    now = now_utc_iso()
    state_map = {"HANDED_TO_HUB": "QUEUED", "QUEUED_LOCAL": "CREATED"}
    with db.tx():
        db.conn.execute(
            """INSERT INTO hub_delegations(delegation_id, correlation_id, requester, assignee, title, status, depth,
                   parent_delegation_id, deadline_at, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (stable_id("del", corr), corr, sender, assignee, title[:200], state_map.get(res["delivery_state"], "CREATED"),
             depth, parent_id, dl, now, now),
        )
    return {**res, "delegation_id": stable_id("del", corr), "status": state_map.get(res["delivery_state"], "CREATED"), "depth": depth}


def cancel_delegation(db: CareerDB, correlation_id: str, *, actor: str = "owner", hub_path: str | Path | None = None) -> dict[str, Any]:
    row = db.conn.execute("SELECT * FROM hub_delegations WHERE correlation_id=?", (correlation_id,)).fetchone()
    if not row:
        raise HubPolicyError("delegação não encontrada")
    if row["status"] not in _DELEG_ACTIVE:
        return {"cancelled": False, "reason": f"status {row['status']} não é cancelável"}
    env = build_envelope(
        sender="HUMAN", recipient=row["assignee"], operation="TASK_EXPIRED", payload_schema="TASK_v1",
        payload={"kind": "CANCEL", "title": row["title"], "reason": "cancelado pelo titular"},
        correlation_id=correlation_id, priority="P2",
    )
    res = send_envelope(db, env, subject=f"CANCEL: {row['title']}", hub_path=hub_path, actor=actor)
    now = now_utc_iso()
    with db.tx():
        db.conn.execute("UPDATE hub_delegations SET status='CANCELLED', updated_at=? WHERE correlation_id=?", (now, correlation_id))
        db._audit_in_tx(actor, "hub.cancel", "hub_delegation", correlation_id, {}, False, now)
    return {"cancelled": True, "send": res}


def refresh_hub_receipts(db: CareerDB, *, hub_path: str | Path | None = None) -> dict[str, Any]:
    """Confere no SQLite do Hub (read-only) se os eventos enviados foram aceitos (recibo verificável)."""
    hub = hub_dir(hub_path)
    conn = _open_hub_ro(hub)
    if conn is None:
        return {"hub_available": False, "checked": 0, "confirmed": 0}
    checked = confirmed = 0
    try:
        pend = db.conn.execute(
            "SELECT event_id FROM hub_messages WHERE direction='OUT' AND delivery_state IN ('HANDED_TO_HUB','QUEUED_LOCAL')"
        ).fetchall()
        now = now_utc_iso()
        for r in pend:
            checked += 1
            try:
                rc = conn.execute(
                    "SELECT ack_status FROM receipts WHERE event_id=? ORDER BY recorded_at DESC LIMIT 1", (r["event_id"],)
                ).fetchone()
            except sqlite3.Error:
                rc = None
            if rc and rc[0] in ("ACCEPTED", "DUPLICATE"):
                confirmed += 1
                with db.tx():
                    db.conn.execute(
                        "UPDATE hub_messages SET delivery_state='HUB_RECEIPT_CONFIRMED', hub_receipt_status=?, hub_receipt_checked_at=? WHERE event_id=?",
                        (rc[0], now, r["event_id"]),
                    )
                    db.conn.execute(
                        """UPDATE hub_delegations SET status='DELIVERED', updated_at=?
                           WHERE status IN ('CREATED','QUEUED') AND correlation_id=(SELECT correlation_id FROM hub_messages WHERE event_id=?)""",
                        (now, r["event_id"]),
                    )
    finally:
        conn.close()
    return {"hub_available": True, "checked": checked, "confirmed": confirmed}


def relay_local_outbox_to_hub(db: CareerDB, *, hub_path: str | Path | None = None) -> dict[str, Any]:
    """Move mensagens QUEUED_LOCAL para o spool/inbox do Hub quando ele estiver disponível neste host."""
    hub = hub_dir(hub_path)
    inbox = hub / "spool" / "inbox"
    if not inbox.exists():
        return {"hub_available": False, "relayed": 0}
    relayed = 0
    rows = db.conn.execute("SELECT event_id, spool_path FROM hub_messages WHERE direction='OUT' AND delivery_state='QUEUED_LOCAL'").fetchall()
    for r in rows:
        src = Path(r["spool_path"] or "")
        if not src.exists():
            continue
        dst = inbox / src.name
        os.replace(src, dst)
        with db.tx():
            db.conn.execute(
                "UPDATE hub_messages SET delivery_state='HANDED_TO_HUB', transport='AgentHubSpoolInbox', spool_path=? WHERE event_id=?",
                (str(dst), r["event_id"]),
            )
        relayed += 1
    return {"hub_available": True, "relayed": relayed}


def pull_inbound(db: CareerDB, *, hub_path: str | Path | None = None, send_acks: bool = True) -> dict[str, Any]:
    """Lê eventos do outbox do Hub endereçados ao Career OS (namespace OPORTUNIZAVAGA), não-handoff.

    Handoffs (OPORTUNIZAVAGA_HANDOFF_v1) continuam no `agent_hub_bridge.pull_oportunizavaga_events`.
    """
    hub = hub_dir(hub_path)
    outbox = hub / "spool" / "outbox"
    summary = {"hub_available": outbox.exists(), "scanned": 0, "stored": 0, "duplicate": 0, "quarantined": 0, "acks_sent": 0, "ignored_foreign_namespace": 0}
    if not outbox.exists():
        return summary
    for fp in sorted(outbox.glob("*.json")):
        if fp.is_symlink():
            continue
        try:
            env = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(env, dict):
            continue
        ctx = env.get("authorization_context") or {}
        if ctx.get("namespace") != NAMESPACE:
            if ctx.get("namespace") == "NEXUM":
                summary["ignored_foreign_namespace"] += 1
            continue
        if env.get("recipient") not in INBOUND_RECIPIENTS or env.get("payload_schema") not in INBOUND_SCHEMAS:
            continue
        eid = str(env.get("event_id") or "")
        if not eid or not _ID_RE.match(eid):
            continue
        summary["scanned"] += 1
        if db.conn.execute("SELECT 1 FROM hub_messages WHERE event_id=?", (eid,)).fetchone():
            summary["duplicate"] += 1
            continue
        raw_payload = env.get("payload") if isinstance(env.get("payload"), dict) else {}
        text_blob = json.dumps(raw_payload, ensure_ascii=False)
        clean, flags = sanitize_untrusted_text(text_blob, max_len=MAX_BODY_BYTES)
        hop = env.get("hop_count") if isinstance(env.get("hop_count"), int) else 0
        state = "RECEIVED"
        if "possible_prompt_injection" in flags or hop > MAX_LOCAL_HOPS or len(text_blob.encode("utf-8")) > MAX_BODY_BYTES:
            state = "QUARANTINED"
            summary["quarantined"] += 1
        now = now_utc_iso()
        body = {"sanitized_excerpt": redact_pii(clean, redact_emails=False, redact_phones=False)[:2000]} if state == "QUARANTINED" else json.loads(redact_pii(text_blob, redact_emails=False, redact_phones=False))
        with db.tx():
            db.conn.execute(
                """INSERT INTO hub_messages(event_id, direction, correlation_id, causation_id, sender, recipient, operation,
                       payload_schema, priority, subject, body_json, hop_count, idempotency_key, delivery_state, transport,
                       spool_path, risk_flags_json, created_at, recorded_at)
                   VALUES (?, 'IN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'AgentHubSpoolOutbox', ?, ?, ?, ?)""",
                (
                    eid, str(env.get("correlation_id") or "conv_unknown"), env.get("causation_id"),
                    str(env.get("sender")), str(env.get("recipient")), str(env.get("operation")),
                    str(env.get("payload_schema")), str(env.get("priority") or "P2"),
                    str(raw_payload.get("subject") or raw_payload.get("title") or "")[:200] or None,
                    json.dumps(body, ensure_ascii=False), hop,
                    str(env.get("idempotency_key") or f"in:{eid}")[:200], state, str(fp), json.dumps(flags),
                    str(env.get("created_at") or now), now,
                ),
            )
            # Atualiza delegação correspondente conforme operação (dado → só muda estado, nunca executa)
            op = env.get("operation")
            corr = str(env.get("correlation_id") or "")
            status_map = {"TASK_STARTED": "RUNNING", "RESULT_SUBMITTED": "COMPLETED", "TASK_FAILED": "FAILED", "TASK_EXPIRED": "EXPIRED", "DELIVERY_ACKNOWLEDGED": "ACCEPTED"}
            if state == "RECEIVED" and op in status_map:
                db.conn.execute(
                    "UPDATE hub_delegations SET status=?, updated_at=?, result_json=COALESCE(?, result_json) WHERE correlation_id=? AND status IN ('CREATED','QUEUED','DELIVERED','ACCEPTED','RUNNING')",
                    (status_map[op], now, json.dumps(body, ensure_ascii=False) if op == "RESULT_SUBMITTED" else None, corr),
                )
            db._audit_in_tx("hub_client", "hub.receive", "hub_message", eid, {"sender": env.get("sender"), "state": state}, False, now)
        summary["stored"] += 1
        if send_acks and state == "RECEIVED" and env.get("sender") in ALLOWED_RECIPIENTS:
            ack_env = build_envelope(
                sender="MX_1", recipient=str(env["sender"]), operation="DELIVERY_ACKNOWLEDGED", payload_schema="ACK_v1",
                payload={"kind": "ACK", "acked_event_id": eid, "ack_status": "ACCEPTED"},
                correlation_id=str(env.get("correlation_id")), causation_id=eid, priority="P3",
                hop_count=min(MAX_LOCAL_HOPS, hop + 1),
            )
            try:
                r = send_envelope(db, ack_env, subject="ACK", hub_path=hub_path)
                if r.get("sent"):
                    summary["acks_sent"] += 1
                    with db.tx():
                        db.conn.execute("UPDATE hub_messages SET acked_at=? WHERE event_id=?", (now_utc_iso(), eid))
            except HubPolicyError:
                pass
    return summary


def list_conversations(db: CareerDB, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.conn.execute(
        """SELECT m.correlation_id,
                  COUNT(*) AS messages,
                  SUM(CASE WHEN m.direction='IN' THEN 1 ELSE 0 END) AS inbound,
                  MAX(m.created_at) AS last_at,
                  GROUP_CONCAT(DISTINCT m.sender) AS senders,
                  GROUP_CONCAT(DISTINCT m.recipient) AS recipients,
                  (SELECT subject FROM hub_messages x WHERE x.correlation_id=m.correlation_id AND x.subject IS NOT NULL ORDER BY x.created_at ASC LIMIT 1) AS subject,
                  (SELECT status FROM hub_delegations d WHERE d.correlation_id=m.correlation_id) AS delegation_status
           FROM hub_messages m GROUP BY m.correlation_id ORDER BY last_at DESC LIMIT ?""",
        (max(1, min(200, int(limit))),),
    ).fetchall()
    return [dict(r) for r in rows]


def get_conversation(db: CareerDB, correlation_id: str) -> dict[str, Any]:
    msgs = db.conn.execute(
        "SELECT * FROM hub_messages WHERE correlation_id=? ORDER BY created_at ASC, recorded_at ASC", (correlation_id,)
    ).fetchall()
    deleg = db.conn.execute("SELECT * FROM hub_delegations WHERE correlation_id=?", (correlation_id,)).fetchone()
    return {
        "correlation_id": correlation_id,
        "delegation": dict(deleg) if deleg else None,
        "messages": [{**dict(m), "body": json.loads(m["body_json"] or "{}")} for m in msgs],
    }


def hub_client_status(db: CareerDB, *, hub_path: str | Path | None = None) -> dict[str, Any]:
    hub = hub_dir(hub_path)
    counts = {
        r["delivery_state"]: r["n"]
        for r in db.conn.execute("SELECT delivery_state, COUNT(*) AS n FROM hub_messages GROUP BY delivery_state").fetchall()
    }
    deleg = {r["status"]: r["n"] for r in db.conn.execute("SELECT status, COUNT(*) AS n FROM hub_delegations GROUP BY status").fetchall()}
    return {
        "hub_dir": str(hub),
        "hub_present": (hub / "spool").exists(),
        "hub_kill_switch": hub_kill_switch(hub),
        "hub_agent_health": hub_agent_health(hub),
        "messages_by_state": counts,
        "delegations_by_status": deleg,
        "limits": {
            "max_local_hops": MAX_LOCAL_HOPS,
            "max_messages_per_conversation": MAX_MESSAGES_PER_CONVERSATION,
            "max_sends_per_hour": MAX_SENDS_PER_HOUR,
            "max_delegation_depth": MAX_DELEGATION_DEPTH,
        },
        "honesty_note": "Recibo do Hub comprova entrada no Hub; entrega à plataforma do agente exige ACK real do agente.",
    }
