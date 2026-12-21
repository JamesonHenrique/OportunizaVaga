"""Orquestração leve 24h: jobs duráveis, leases, circuit breaker, retry_after, kill switch e doctor."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import CareerDB, stable_id
from .policies import now_utc, now_utc_iso, parse_iso_utc


def enqueue_job(
    db: CareerDB,
    kind: str,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
    *,
    is_heavy: bool = False,
    priority: int = 50,
    external_action: bool = False,
    max_attempts: int = 3,
    deadline_at: str | None = None,
) -> dict[str, Any]:
    now = now_utc_iso()
    job_id = stable_id("job", idempotency_key)
    with db.tx():
        existing = db.conn.execute(
            "SELECT id, status FROM jobs WHERE idempotency_key=?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {"job_id": existing["id"], "status": existing["status"], "deduplicated": True}
        db.conn.execute(
            """INSERT INTO jobs(
                id, kind, is_heavy, priority, status, idempotency_key, payload_json,
                max_attempts, external_action, deadline_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'QUEUED', ?, ?, ?, ?, ?, ?, ?)""",
            (
                job_id, kind, 1 if is_heavy else 0, priority, idempotency_key,
                json.dumps(payload or {}, ensure_ascii=False),
                max_attempts, 1 if external_action else 0,
                parse_iso_utc(deadline_at) if deadline_at else None, now, now,
            ),
        )
    return {"job_id": job_id, "status": "QUEUED", "deduplicated": False}


def lease_next_job(db: CareerDB, owner: str, *, lease_seconds: int = 300) -> dict[str, Any] | None:
    """Respeita kill switch global, retry_after, deadline e cap de 1 job pesado por vez."""
    if db.get_config("global_pause", False):
        return None
    heavy_limit = int(db.get_config("heavy_job_limit", 1))
    now_dt = now_utc()
    now_s = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    lease_until = (now_dt + timedelta(seconds=lease_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with db.tx():
        active_heavy = db.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE is_heavy=1 AND status IN ('LEASED','RUNNING') AND lease_until > ?",
            (now_s,),
        ).fetchone()[0]
        heavy_clause = "AND is_heavy=0" if active_heavy >= heavy_limit else ""
        row = db.conn.execute(
            f"""SELECT * FROM jobs
                WHERE status IN ('QUEUED','RETRY_WAIT')
                  AND (retry_after IS NULL OR retry_after <= ?)
                  AND (deadline_at IS NULL OR deadline_at > ?)
                  {heavy_clause}
                ORDER BY priority ASC, created_at ASC
                LIMIT 1""",
            (now_s, now_s),
        ).fetchone()
        if not row:
            return None
        attempt = row["attempt"] + 1
        db.conn.execute(
            """UPDATE jobs SET status='LEASED', owner=?, lease_until=?, heartbeat_at=?, attempt=?, updated_at=?
               WHERE id=?""",
            (owner, lease_until, now_s, attempt, now_s, row["id"]),
        )
        db.conn.execute(
            """INSERT INTO job_attempts(job_id, attempt, owner, status, started_at)
               VALUES (?, ?, ?, 'LEASED', ?)""",
            (row["id"], attempt, owner, now_s),
        )
    return dict(db.conn.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())


def heartbeat_job(db: CareerDB, job_id: str, owner: str, *, extend_seconds: int = 300) -> bool:
    now_dt = now_utc()
    now_s = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    lease_until = (now_dt + timedelta(seconds=extend_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.tx():
        cur = db.conn.execute(
            """UPDATE jobs SET status='RUNNING', heartbeat_at=?, lease_until=?, updated_at=?
               WHERE id=? AND owner=? AND status IN ('LEASED','RUNNING')""",
            (now_s, lease_until, now_s, job_id, owner),
        )
    return cur.rowcount == 1


def complete_job(
    db: CareerDB,
    job_id: str,
    *,
    status: str = "SUCCEEDED",
    error_category: str | None = None,
    error_message: str | None = None,
    retry_after_seconds: int | None = None,
) -> dict[str, Any]:
    now_dt = now_utc()
    now_s = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    row = db.conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise ValueError(f"Job não encontrado: {job_id}")

    # Ação externa com resultado incerto NUNCA entra em retry automático.
    final_status = status
    retry_at = None
    if row["external_action"] and status in ("UNKNOWN_SUBMISSION", "RETRY_WAIT"):
        final_status = "UNKNOWN_SUBMISSION"
    elif status == "RETRY_WAIT":
        if row["attempt"] >= row["max_attempts"]:
            final_status = "FAILED"
        else:
            delay = retry_after_seconds if retry_after_seconds is not None else min(3600, 60 * (2 ** row["attempt"]))
            retry_at = (now_dt + timedelta(seconds=delay)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with db.tx():
        db.conn.execute(
            """UPDATE jobs SET status=?, owner=NULL, lease_until=NULL, retry_after=?,
               last_error=?, error_category=?, updated_at=? WHERE id=?""",
            (final_status, retry_at, error_message, error_category, now_s, job_id),
        )
        db.conn.execute(
            """UPDATE job_attempts SET status=?, error_category=?, error_message=?, finished_at=?
               WHERE job_id=? AND attempt=?""",
            (final_status, error_category, error_message, now_s, job_id, row["attempt"]),
        )
    return {"job_id": job_id, "status": final_status, "retry_after": retry_at}


def recover_expired_leases(db: CareerDB) -> dict[str, Any]:
    """Devolve jobs internos expirados à fila; ações externas incertas viram UNKNOWN_SUBMISSION."""
    now_s = now_utc_iso()
    rows = db.conn.execute(
        "SELECT id, external_action, attempt, max_attempts FROM jobs WHERE status IN ('LEASED','RUNNING') AND lease_until <= ?",
        (now_s,),
    ).fetchall()
    recovered = 0
    quarantined_unknown = 0
    failed = 0
    with db.tx():
        for r in rows:
            if r["external_action"]:
                new_st = "UNKNOWN_SUBMISSION"
                quarantined_unknown += 1
            elif r["attempt"] >= r["max_attempts"]:
                new_st = "FAILED"
                failed += 1
            else:
                new_st = "RETRY_WAIT"
                recovered += 1
            db.conn.execute(
                """UPDATE jobs SET status=?, owner=NULL, lease_until=NULL,
                   last_error='lease_expired_recovered', updated_at=? WHERE id=?""",
                (new_st, now_s, r["id"]),
            )
    return {"recovered": recovered, "unknown_submission": quarantined_unknown, "failed": failed}


def trip_circuit_breaker(
    db: CareerDB,
    source_name: str,
    *,
    error_category: str,
    cooldown_seconds: int = 1800,
    evidence: str = "",
) -> dict[str, Any]:
    """Abre circuit breaker por fonte (quota/auth/network/parser/429) sem contornar limites."""
    now_dt = now_utc()
    now_s = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    until_s = (now_dt + timedelta(seconds=cooldown_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    sid = stable_id("src", source_name)
    with db.tx():
        db.conn.execute(
            """INSERT OR IGNORE INTO sources(id, name, kind, policy_status, enabled, created_at, updated_at)
               VALUES (?, ?, 'PORTAL', 'ALLOWED', 1, ?, ?)""",
            (sid, source_name, now_s, now_s),
        )
        db.conn.execute(
            """INSERT INTO source_health(source_id, state, evidence, error_category, retry_after, circuit_open_until, observed_at)
               VALUES (?, 'CIRCUIT_OPEN', ?, ?, ?, ?, ?)""",
            (sid, evidence[:400], error_category, until_s, until_s, now_s),
        )
        db._audit_in_tx("orchestrator", "circuit_breaker.open", "source", source_name, {"category": error_category, "until": until_s}, False, now_s)
    return {"source": source_name, "error_category": error_category, "circuit_open_until": until_s}


def is_circuit_open(db: CareerDB, source_name: str) -> bool:
    now_s = now_utc_iso()
    sid = stable_id("src", source_name)
    row = db.conn.execute(
        """SELECT circuit_open_until FROM source_health
           WHERE source_id=? ORDER BY id DESC LIMIT 1""",
        (sid,),
    ).fetchone()
    if not row or not row["circuit_open_until"]:
        return False
    return row["circuit_open_until"] > now_s


def schedule_tick(db: CareerDB, *, dry_run: bool = False) -> dict[str, Any]:
    """Executa manutenção determinística leve (sem LLM): recupera leases expirados e avalia prazos."""
    paused = bool(db.get_config("global_pause", False))
    mode = db.get_config("operation_mode", "shadow")
    now_s = now_utc_iso()
    if dry_run:
        expired = db.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('LEASED','RUNNING') AND lease_until <= ?",
            (now_s,),
        ).fetchone()[0]
        return {"dry_run": True, "paused": paused, "mode": mode, "expired_leases_found": expired}

    rec = recover_expired_leases(db)
    pending_approvals = db.conn.execute("SELECT COUNT(*) FROM approvals WHERE status='WAIT_APPROVAL'").fetchone()[0]
    queued = db.conn.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('QUEUED','RETRY_WAIT')").fetchone()[0]
    db.audit("scheduler", "schedule.tick", "engine", "career_os", {"paused": paused, "recovered": rec, "queued": queued})
    return {
        "dry_run": False,
        "paused": paused,
        "mode": mode,
        "recovered": rec,
        "queued_jobs": queued,
        "pending_approvals": pending_approvals,
        "ran_at_utc": now_s,
    }


def queue_status(db: CareerDB) -> dict[str, Any]:
    rows = db.conn.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status").fetchall()
    counts = {r["status"]: r["n"] for r in rows}
    heavy = db.conn.execute("SELECT COUNT(*) FROM jobs WHERE is_heavy=1 AND status IN ('LEASED','RUNNING')").fetchone()[0]
    return {
        "by_status": counts,
        "active_heavy": heavy,
        "heavy_limit": int(db.get_config("heavy_job_limit", 1)),
        "global_pause": bool(db.get_config("global_pause", False)),
    }


def doctor(db: CareerDB) -> dict[str, Any]:
    ic = db.integrity_check()
    counts = db.table_counts()
    agents = [dict(r) for r in db.conn.execute("SELECT agent_id, status, last_delivery_at, last_error FROM agent_status ORDER BY agent_id").fetchall()]
    open_circuits = db.conn.execute(
        """SELECT s.name, sh.error_category, sh.circuit_open_until
           FROM sources s
           JOIN source_health sh ON sh.id = (SELECT MAX(id) FROM source_health WHERE source_id=s.id)
           WHERE sh.circuit_open_until IS NOT NULL AND sh.circuit_open_until > ?""",
        (now_utc_iso(),),
    ).fetchall()
    return {
        "ok": ic["ok"],
        "db_path": str(db.path),
        "integrity": ic,
        "operation_mode": db.get_config("operation_mode", "shadow"),
        "global_pause": bool(db.get_config("global_pause", False)),
        "gupy_new_applications": bool(db.get_config("gupy_new_applications", False)),
        "heavy_job_limit": int(db.get_config("heavy_job_limit", 1)),
        "cost_target_brl": db.get_config("cost_target_brl", 0.0),
        "counts": {k: counts.get(k, 0) for k in ("opportunities", "applications", "handoff_runs", "tasks", "jobs", "approvals", "organisations", "contacts")},
        "agents": agents,
        "open_circuits": [dict(r) for r in open_circuits],
        "queue": queue_status(db),
    }


# ---------------------------------------------------------------------------
# Fase II — DLQ, Cache determinístico, Orçamento de Tokens & Observabilidade
# ---------------------------------------------------------------------------
def move_job_to_dlq(
    db: CareerDB,
    job_id: str,
    *,
    error_category: str | None = None,
    error_message: str | None = None,
) -> dict[str, Any]:
    row = db.conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise ValueError(f"Job não encontrado: {job_id}")
    now = now_utc_iso()
    dlq_id = stable_id("dlq", job_id, now)
    with db.tx():
        db.conn.execute(
            """UPDATE jobs SET status='FAILED', owner=NULL, lease_until=NULL,
               error_category=?, last_error=?, updated_at=? WHERE id=?""",
            (error_category, error_message, now, job_id),
        )
        db.conn.execute(
            """INSERT INTO dead_letter_jobs(
                id, job_id, kind, idempotency_key, error_category, error_message,
                payload_json, external_action, failed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                dlq_id, row["id"], row["kind"], row["idempotency_key"],
                error_category or row["error_category"],
                (error_message or row["last_error"] or "")[:1000],
                row["payload_json"], row["external_action"], now,
            ),
        )
        db._audit_in_tx("orchestrator", "dlq.enqueued", "job", job_id, {"dlq_id": dlq_id, "category": error_category}, False, now)
    return {"dlq_id": dlq_id, "job_id": job_id, "status": "DEAD_LETTER"}


def list_dlq(db: CareerDB, *, include_resolved: bool = False, limit: int = 50) -> list[dict[str, Any]]:
    clause = "" if include_resolved else "WHERE resolved_at IS NULL"
    rows = db.conn.execute(
        f"SELECT * FROM dead_letter_jobs {clause} ORDER BY failed_at DESC LIMIT ?",
        (max(1, min(200, int(limit))),),
    ).fetchall()
    return [dict(r) for r in rows]


def replay_dlq(db: CareerDB, dlq_id: str, *, actor: str = "owner", dry_run: bool = False) -> dict[str, Any]:
    """Reenfileira job interno da DLQ. Bloqueia replay automático de external_action!"""
    row = db.conn.execute("SELECT * FROM dead_letter_jobs WHERE id=?", (dlq_id,)).fetchone()
    if not row:
        raise ValueError(f"Item DLQ não encontrado: {dlq_id}")
    if row["resolved_at"]:
        return {"replayed": False, "reason": "already_resolved", "dlq_id": dlq_id}
    if row["external_action"]:
        raise ValueError("BLOQUEIO: job com ação externa não pode sofrer replay via DLQ; reconcilie manualmente.")
    now = now_utc_iso()
    if dry_run:
        return {"replayed": False, "dry_run": True, "dlq_id": dlq_id, "job_id": row["job_id"]}
    with db.tx():
        db.conn.execute(
            """UPDATE jobs SET status='QUEUED', attempt=0, owner=NULL, lease_until=NULL,
               retry_after=NULL, last_error=NULL, updated_at=? WHERE id=?""",
            (now, row["job_id"]),
        )
        db.conn.execute(
            """UPDATE dead_letter_jobs SET replay_count=replay_count+1, resolved_at=?, resolution_note='replayed'
               WHERE id=?""",
            (now, dlq_id),
        )
        db._audit_in_tx(actor, "dlq.replayed", "dlq", dlq_id, {"job_id": row["job_id"]}, False, now)
    return {"replayed": True, "dlq_id": dlq_id, "job_id": row["job_id"], "status": "QUEUED"}


def cache_get(db: CareerDB, namespace: str, input_key: str, *, prompt_version: str = "v1") -> Any | None:
    import hashlib
    ih = hashlib.sha256(f"{namespace}|{prompt_version}|{input_key}".encode("utf-8")).hexdigest()
    ck = f"{namespace}:{ih[:24]}"
    now = now_utc_iso()
    row = db.conn.execute(
        "SELECT value_json FROM result_cache WHERE cache_key=? AND expires_at > ?",
        (ck, now),
    ).fetchone()
    return json.loads(row["value_json"]) if row else None


def cache_set(
    db: CareerDB,
    namespace: str,
    input_key: str,
    value: Any,
    *,
    ttl_seconds: int = 86400,
    prompt_version: str = "v1",
) -> str:
    import hashlib
    ih = hashlib.sha256(f"{namespace}|{prompt_version}|{input_key}".encode("utf-8")).hexdigest()
    ck = f"{namespace}:{ih[:24]}"
    now_dt = now_utc()
    now_s = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_s = (now_dt + timedelta(seconds=max(60, int(ttl_seconds)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.tx():
        db.conn.execute(
            """INSERT INTO result_cache(cache_key, namespace, input_hash, value_json, prompt_version, expires_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(cache_key) DO UPDATE SET value_json=excluded.value_json,
                 expires_at=excluded.expires_at, created_at=excluded.created_at""",
            (ck, namespace, ih, json.dumps(value, ensure_ascii=False), prompt_version, exp_s, now_s),
        )
    return ck


def record_budget_event(
    db: CareerDB,
    provider: str,
    *,
    model: str | None = None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    latency_ms: int = 0,
    cost_brl: float = 0.0,
    outcome: str = "OK",
    error_category: str | None = None,
) -> None:
    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT INTO budget_events(provider, model, tokens_in, tokens_out, latency_ms, cost_brl, outcome, error_category, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (provider, model, int(tokens_in), int(tokens_out), int(latency_ms), float(cost_brl), outcome, error_category, now),
        )


def get_budget_summary(db: CareerDB) -> dict[str, Any]:
    row = db.conn.execute(
        """SELECT COUNT(*) AS calls, COALESCE(SUM(tokens_in),0) AS tokens_in,
                  COALESCE(SUM(tokens_out),0) AS tokens_out,
                  COALESCE(SUM(cost_brl),0.0) AS cost_brl,
                  COALESCE(AVG(latency_ms),0.0) AS avg_latency_ms
           FROM budget_events"""
    ).fetchone()
    by_out = db.conn.execute(
        "SELECT outcome, COUNT(*) AS n FROM budget_events GROUP BY outcome"
    ).fetchall()
    return {
        "calls": row["calls"],
        "tokens_in": row["tokens_in"],
        "tokens_out": row["tokens_out"],
        "cost_brl": round(float(row["cost_brl"]), 4),
        "cost_target_brl": float(db.get_config("cost_target_brl", 0.0)),
        "avg_latency_ms": round(float(row["avg_latency_ms"]), 1),
        "by_outcome": {r["outcome"]: r["n"] for r in by_out},
    }


def get_observability_metrics(db: CareerDB) -> dict[str, Any]:
    q = queue_status(db)
    dlq_open = db.conn.execute("SELECT COUNT(*) FROM dead_letter_jobs WHERE resolved_at IS NULL").fetchone()[0]
    cache_live = db.conn.execute("SELECT COUNT(*) FROM result_cache WHERE expires_at > ?", (now_utc_iso(),)).fetchone()[0]
    open_circuits = db.conn.execute(
        """SELECT s.name, sh.error_category, sh.circuit_open_until
           FROM sources s
           JOIN source_health sh ON sh.id = (SELECT MAX(id) FROM source_health WHERE source_id=s.id)
           WHERE sh.circuit_open_until IS NOT NULL AND sh.circuit_open_until > ?""",
        (now_utc_iso(),),
    ).fetchall()
    return {
        "queue": q,
        "dlq_open": dlq_open,
        "cache_entries_live": cache_live,
        "open_circuits": [dict(r) for r in open_circuits],
        "budget": get_budget_summary(db),
        "checked_at_utc": now_utc_iso(),
    }


def startup_recover(db: CareerDB) -> dict[str, Any]:
    """Rotina pós-reboot: recupera leases expirados, limpa cache vencido e registra auditoria."""
    rec = recover_expired_leases(db)
    ret = db.enforce_retention(audit_days=180)
    db.audit("runtime", "startup.recover", "engine", "career_os", {"leases": rec, "retention": ret})
    return {"ok": True, "leases_recovered": rec, "retention": ret, "ran_at_utc": now_utc_iso()}


# ---------------------------------------------------------------------------
# Fase III — Watchdog de anomalias operacionais (vivo sem progresso, RAM, disco, backup)
# ---------------------------------------------------------------------------
def check_health_anomalies(
    db: CareerDB,
    *,
    max_backup_age_hours: int = 36,
    max_tick_stale_hours: int = 2,
    min_disk_free_pct: float = 10.0,
) -> dict[str, Any]:
    """Detecta falhas reais além de heartbeat simples (serviço vivo sem progresso, DLQ, disco, backup)."""
    import shutil
    anomalies: list[dict[str, Any]] = []
    now_dt = now_utc()

    ic = db.integrity_check()
    if not ic["ok"]:
        anomalies.append({"severity": "CRITICAL", "code": "DB_INTEGRITY_FAILED", "detail": str(ic)})

    dlq_open = db.conn.execute("SELECT COUNT(*) FROM dead_letter_jobs WHERE resolved_at IS NULL").fetchone()[0]
    if dlq_open > 0:
        anomalies.append({"severity": "WARN", "code": "DLQ_OPEN", "detail": f"{dlq_open} job(s) na DLQ"})

    unknown_sub = db.conn.execute("SELECT COUNT(*) FROM jobs WHERE status='UNKNOWN_SUBMISSION'").fetchone()[0]
    if unknown_sub > 0:
        anomalies.append({"severity": "CRITICAL", "code": "UNKNOWN_SUBMISSION_PENDING", "detail": f"{unknown_sub} ação(ões) externa(s) incerta(s)"})

    open_circuits = db.conn.execute(
        """SELECT s.name, sh.circuit_open_until FROM sources s
           JOIN source_health sh ON sh.id=(SELECT MAX(id) FROM source_health WHERE source_id=s.id)
           WHERE sh.circuit_open_until IS NOT NULL AND sh.circuit_open_until > ?""",
        (now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),),
    ).fetchall()
    if open_circuits:
        anomalies.append({"severity": "WARN", "code": "CIRCUITS_OPEN", "detail": ", ".join(r["name"] for r in open_circuits)})

    # Serviço vivo sem progresso: checar último schedule.tick em audit_events
    last_tick = db.conn.execute(
        "SELECT occurred_at FROM audit_events WHERE action='schedule.tick' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if last_tick:
        tdt = datetime.fromisoformat(last_tick["occurred_at"].replace("Z", "+00:00"))
        age_h = (now_dt - tdt).total_seconds() / 3600.0
        if age_h > max_tick_stale_hours:
            anomalies.append({"severity": "WARN", "code": "TICK_STALE", "detail": f"último tick há {age_h:.1f}h"})

    # Backup vencido
    last_bk = db.conn.execute(
        "SELECT occurred_at FROM audit_events WHERE action='db.backup' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not last_bk:
        anomalies.append({"severity": "WARN", "code": "BACKUP_MISSING", "detail": "nenhum backup registrado"})
    else:
        bdt = datetime.fromisoformat(last_bk["occurred_at"].replace("Z", "+00:00"))
        bage_h = (now_dt - bdt).total_seconds() / 3600.0
        if bage_h > max_backup_age_hours:
            anomalies.append({"severity": "WARN", "code": "BACKUP_STALE", "detail": f"último backup há {bage_h:.1f}h"})

    # Disco livre
    if str(db.path) != ":memory:" and db.path.parent.exists():
        du = shutil.disk_usage(db.path.parent)
        free_pct = 100.0 * du.free / max(1, du.total)
        if free_pct < min_disk_free_pct:
            anomalies.append({"severity": "CRITICAL", "code": "LOW_DISK", "detail": f"livre {free_pct:.1f}%"})

    return {
        "ok": len([a for a in anomalies if a["severity"] == "CRITICAL"]) == 0,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
        "checked_at_utc": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
