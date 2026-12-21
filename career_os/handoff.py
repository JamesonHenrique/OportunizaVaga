"""Contrato de ingestão OPORTUNIZAVAGA_HANDOFF_v1 (JSON, CSV estrito, Markdown estruturado).

Segurança:
- Limite de bytes e maxItems
- Validação estrita do schema 06_HANDOFF.schema.json (unknown fields, enums, allOf)
- Anti-SSRF nas URLs (http/https públicos; .invalid permitido só quando fixture=true)
- Bloqueio Gupy em source_url e canais (incluindo redirects declarados)
- Sanitização de HTML/controle e detecção de prompt injection
- Redação de PII em logs/evidências
- Quarentena de fixture em produção (allow_fixtures=False)
- Dedup por (agent, run_id, payload_hash) e ACK persistido com accepted/duplicate/quarantined/rejected
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

from .db import CareerDB, stable_id
from .policies import (
    canonical_url,
    is_gupy_channel,
    is_gupy_url,
    is_listing_url,
    now_utc_iso,
    parse_iso_utc,
    redact_pii,
    sanitize_untrusted_text,
    validate_safe_url,
)

MAX_PAYLOAD_BYTES = 512 * 1024  # 512 KiB
DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "config" / "career-os" / "06_HANDOFF.schema.json"


def _load_schema(schema_path: Path | None = None) -> dict[str, Any]:
    path = schema_path or DEFAULT_SCHEMA_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def _validate_with_schema(payload: Any, schema: dict[str, Any]) -> list[str]:
    """Usa jsonschema (Draft202012Validator) se disponível; fallback determinístico para stdlib."""
    errors: list[str] = []
    try:
        from jsonschema import Draft202012Validator, FormatChecker  # type: ignore

        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        for err in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
            loc = ".".join(str(p) for p in err.path) or "$"
            errors.append(f"{loc}: {err.message}")
        return errors
    except ImportError:
        pass

    # Fallback estrito sem dependências externas.
    if not isinstance(payload, dict):
        return ["$: payload deve ser objeto JSON"]
    required_top = set(schema.get("required", []))
    allowed_top = set(schema.get("properties", {}).keys())
    for k in required_top - set(payload.keys()):
        errors.append(f"$: campo obrigatório ausente: {k}")
    for k in set(payload.keys()) - allowed_top:
        errors.append(f"$: campo desconhecido não permitido: {k}")
    if payload.get("schema") != "OPORTUNIZAVAGA_HANDOFF_v1":
        errors.append("schema: deve ser OPORTUNIZAVAGA_HANDOFF_v1")
    if not isinstance(payload.get("fixture"), bool):
        errors.append("fixture: deve ser boolean")
    if payload.get("agent") not in ("MUSE", "BRIAN", "GEMINI_03", "MX_1"):
        errors.append("agent: enum inválido")
    if payload.get("status") not in ("OK", "PARCIAL", "BLOQUEADO", "SEM_NOVIDADE"):
        errors.append("status: enum inválido")
    if not isinstance(payload.get("records"), list):
        errors.append("records: deve ser lista")
    elif len(payload["records"]) > 300:
        errors.append("records: excede maxItems=300")
    else:
        rec_schema = schema["properties"]["records"]["items"]
        rec_req = set(rec_schema["required"])
        rec_allowed = set(rec_schema["properties"].keys())
        for i, rec in enumerate(payload["records"]):
            if not isinstance(rec, dict):
                errors.append(f"records.{i}: deve ser objeto")
                continue
            for k in rec_req - set(rec.keys()):
                errors.append(f"records.{i}: campo obrigatório ausente: {k}")
            for k in set(rec.keys()) - rec_allowed:
                errors.append(f"records.{i}: campo desconhecido: {k}")
    return errors


def parse_handoff_input(raw_text: str, *, fmt: str = "auto") -> tuple[dict[str, Any] | None, str | None]:
    """Aceita JSON, CSV estrito ou Markdown estruturado (bloco ```json ...```)."""
    raw_bytes = raw_text.encode("utf-8")
    if len(raw_bytes) > MAX_PAYLOAD_BYTES:
        return None, f"payload excede limite de {MAX_PAYLOAD_BYTES} bytes"

    detected = fmt
    stripped = raw_text.strip()
    if detected == "auto":
        if stripped.startswith("{"):
            detected = "json"
        elif "```json" in stripped:
            detected = "markdown"
        elif "\n" in stripped and "," in stripped.splitlines()[0]:
            detected = "csv"
        else:
            detected = "json"

    if detected == "json":
        try:
            return json.loads(stripped), None
        except json.JSONDecodeError as exc:
            return None, f"JSON inválido: {exc}"

    if detected == "markdown":
        m = re.search(r"```json\s*(\{.*?\})\s*```", stripped, re.S | re.I)
        if not m:
            return None, "Markdown sem bloco ```json ... ``` estruturado"
        try:
            return json.loads(m.group(1)), None
        except json.JSONDecodeError as exc:
            return None, f"Bloco JSON no Markdown inválido: {exc}"

    if detected == "csv":
        required_cols = {"agent", "run_id", "type", "key", "title", "observed_at", "verification", "evidence", "next_action"}
        reader = csv.DictReader(io.StringIO(stripped))
        if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
            return None, f"CSV inválido: colunas obrigatórias ausentes ({sorted(required_cols)})"
        rows = list(reader)
        if not rows:
            return None, "CSV vazio"
        if len(rows) > 300:
            return None, "CSV excede 300 registros"
        first = rows[0]
        records = []
        for r in rows:
            records.append(
                {
                    "type": r["type"].strip(),
                    "key": r["key"].strip(),
                    "title": r["title"].strip(),
                    "company": r.get("company") or None,
                    "location": r.get("location") or None,
                    "work_mode": (r.get("work_mode") or "DESCONHECIDO").strip() or "DESCONHECIDO",
                    "seniority": r.get("seniority") or None,
                    "source_url": r.get("source_url") or None,
                    "published_at": r.get("published_at") or None,
                    "observed_at": r["observed_at"].strip(),
                    "verified_at": r.get("verified_at") or None,
                    "verification": r["verification"].strip(),
                    "evidence": r["evidence"].strip(),
                    "channels": [],
                    "priority": (r.get("priority") or None) or None,
                    "next_action": r["next_action"].strip(),
                }
            )
        return {
            "schema": "OPORTUNIZAVAGA_HANDOFF_v1",
            "fixture": str(first.get("fixture") or "false").lower() == "true",
            "agent": first["agent"].strip(),
            "run_id": first["run_id"].strip(),
            "observed_at": first["observed_at"].strip(),
            "status": (first.get("status") or "OK").strip(),
            "records": records,
        }, None

    return None, f"formato desconhecido: {detected}"


def import_handoff(
    db: CareerDB,
    payload: dict[str, Any] | str,
    *,
    fmt: str = "auto",
    allow_fixtures: bool = False,
    dry_run: bool = False,
    schema_path: Path | None = None,
    actor: str = "handoff_importer",
) -> dict[str, Any]:
    """Valida, sanitiza, deduplica e importa um handoff retornando ACK persistido."""
    if isinstance(payload, str):
        parsed, parse_err = parse_handoff_input(payload, fmt=fmt)
        if parse_err or parsed is None:
            return {
                "ack_status": "REJECTED",
                "accepted": 0,
                "duplicate": 0,
                "quarantined": 0,
                "rejected": 1,
                "errors": [parse_err or "payload inválido"],
                "dry_run": dry_run,
            }
        data = parsed
    else:
        raw_size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        if raw_size > MAX_PAYLOAD_BYTES:
            return {
                "ack_status": "REJECTED",
                "accepted": 0,
                "duplicate": 0,
                "quarantined": 0,
                "rejected": 1,
                "errors": [f"payload excede limite de {MAX_PAYLOAD_BYTES} bytes"],
                "dry_run": dry_run,
            }
        data = payload

    schema = _load_schema(schema_path)
    schema_errors = _validate_with_schema(data, schema)
    if schema_errors:
        return {
            "ack_status": "REJECTED",
            "accepted": 0,
            "duplicate": 0,
            "quarantined": 0,
            "rejected": len(data.get("records") or []) or 1,
            "errors": schema_errors[:50],
            "dry_run": dry_run,
        }

    # Timestamps precisam ter timezone explícito
    obs_utc = parse_iso_utc(data["observed_at"])
    if not obs_utc:
        return {
            "ack_status": "REJECTED",
            "accepted": 0,
            "duplicate": 0,
            "quarantined": 0,
            "rejected": len(data["records"]) or 1,
            "errors": ["observed_at: timestamp ISO-8601 com fuso obrigatório"],
            "dry_run": dry_run,
        }

    agent = data["agent"]
    run_id = data["run_id"]
    is_fixture = bool(data["fixture"])
    canonical_payload = json.dumps(data, ensure_ascii=False, sort_keys=True)
    payload_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    now = now_utc_iso()

    # Fixture em ambiente de produção → quarentena explícita!
    quarantine_whole_run = is_fixture and not allow_fixtures

    ack: dict[str, Any] = {
        "schema": "OPORTUNIZAVAGA_HANDOFF_ACK_v1",
        "agent": agent,
        "run_id": run_id,
        "fixture": is_fixture,
        "payload_hash": payload_hash,
        "dry_run": dry_run,
        "ack_status": "QUARANTINED" if quarantine_whole_run else "ACCEPTED",
        "accepted": 0,
        "duplicate": 0,
        "quarantined": 0,
        "rejected": 0,
        "record_results": [],
        "errors": [],
    }

    if quarantine_whole_run:
        ack["errors"].append("FIXTURE_REJECTED_IN_PRODUCTION: payload fixture=true colocado em quarentena")

    def _run(conn) -> None:
        existing_run = conn.execute(
            "SELECT id, ack_status FROM handoff_runs WHERE agent=? AND run_id=? AND payload_hash=?",
            (agent, run_id, payload_hash),
        ).fetchone()
        if existing_run:
            ack["ack_status"] = "DUPLICATE"
            ack["duplicate"] = len(data["records"])
            ack["handoff_run_id"] = existing_run["id"]
            return

        hrun_id = stable_id("hrun", agent, run_id, payload_hash[:16])
        cov_clean, cov_flags = sanitize_untrusted_text(data.get("coverage_notes"), max_len=2000)
        cov_clean = redact_pii(cov_clean)

        conn.execute(
            """INSERT INTO handoff_runs(
                id, schema_name, agent, run_id, fixture, status, payload_hash,
                observed_at, coverage_notes, ack_status, received_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                hrun_id, data["schema"], agent, run_id, 1 if is_fixture else 0,
                data["status"], payload_hash, obs_utc, cov_clean or None,
                "QUARANTINED" if quarantine_whole_run else "PENDING", now,
            ),
        )

        for rec in data["records"]:
            rec_key = str(rec["key"])
            rec_hash = hashlib.sha256(json.dumps(rec, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
            risk_flags: list[str] = list(cov_flags)

            title_clean, tf = sanitize_untrusted_text(rec["title"], max_len=250)
            ev_clean, ef = sanitize_untrusted_text(rec["evidence"], max_len=1500)
            ev_clean = redact_pii(ev_clean)
            act_clean, af = sanitize_untrusted_text(rec["next_action"], max_len=500)
            risk_flags.extend(tf + ef + af)

            disposition = "ACCEPTED"
            reason = ""
            canonical_id: str | None = None

            # Checar fixture em produção
            if quarantine_whole_run:
                disposition = "QUARANTINED"
                reason = "fixture_in_production"
            else:
                # Validar datas
                rec_obs_utc = parse_iso_utc(rec["observed_at"])
                rec_pub_utc = parse_iso_utc(rec.get("published_at")) if rec.get("published_at") else None
                rec_ver_utc = parse_iso_utc(rec.get("verified_at")) if rec.get("verified_at") else None
                if not rec_obs_utc:
                    disposition = "REJECTED"
                    reason = "observed_at inválido (sem timezone)"
                elif rec.get("published_at") and not rec_pub_utc:
                    disposition = "REJECTED"
                    reason = "published_at inválido (sem timezone)"
                elif rec.get("verified_at") and not rec_ver_utc:
                    disposition = "REJECTED"
                    reason = "verified_at inválido (sem timezone)"

                # Validar URL segura (anti-SSRF)
                if disposition == "ACCEPTED":
                    ok_url, url_err = validate_safe_url(rec.get("source_url"), allow_example_invalid=is_fixture)
                    if not ok_url:
                        disposition = "REJECTED"
                        reason = f"source_url insegura: {url_err}"

                # Validar canais (SSRF + Gupy)
                sanitized_channels = []
                gupy_detected = is_gupy_url(rec.get("source_url"))
                if disposition == "ACCEPTED":
                    for ch in rec.get("channels") or []:
                        ok_cu, cu_err = validate_safe_url(ch.get("url"), allow_example_invalid=is_fixture)
                        if not ok_cu:
                            disposition = "REJECTED"
                            reason = f"channel.url insegura: {cu_err}"
                            break
                        ch_gupy = is_gupy_channel(ch.get("name"), ch.get("url"))
                        if ch_gupy:
                            gupy_detected = True
                        sanitized_channels.append(
                            {
                                "name": str(ch["name"])[:100],
                                "url": canonical_url(ch.get("url")),
                                "verification": "BLOQUEADO" if ch_gupy else ch["verification"],
                                "is_gupy": ch_gupy,
                                "blocked_reason": "GUPY_PROIBIDA_NOVA_CANDIDATURA" if ch_gupy else None,
                                "evidence": redact_pii(sanitize_untrusted_text(ch.get("evidence"), max_len=400)[0]),
                            }
                        )

                # Prompt injection vai para quarentena para revisão humana
                if disposition == "ACCEPTED" and "possible_prompt_injection" in risk_flags:
                    disposition = "QUARANTINED"
                    reason = "possible_prompt_injection_detected"

                # Duplicata exata de registro já importado (por hash)
                if disposition == "ACCEPTED":
                    dup = conn.execute(
                        "SELECT id, canonical_id FROM handoff_records WHERE record_key=? AND payload_hash=?",
                        (rec_key, rec_hash),
                    ).fetchone()
                    if dup:
                        disposition = "DUPLICATE"
                        reason = "duplicate_record_hash"
                        canonical_id = dup["canonical_id"]

                # Link de lista nunca vira vaga confirmada
                if disposition == "ACCEPTED" and rec["type"] == "OPORTUNIDADE" and is_listing_url(rec.get("source_url")):
                    risk_flags.append("listing_url_not_individual")

                if disposition == "ACCEPTED":
                    if rec["type"] == "OPORTUNIDADE":
                        canon_url = canonical_url(rec.get("source_url"))
                        ver_status = rec["verification"]
                        if "listing_url_not_individual" in risk_flags and ver_status.startswith("CONFIRMADA"):
                            ver_status = "LEAD"
                        if gupy_detected:
                            risk_flags.append("gupy_blocked")
                        opp_id = stable_id("opp", rec.get("company") or "", title_clean, rec_key)
                        canonical_id = opp_id
                        # Se oportunidade já existe por canonical_url ou dedup, adiciona observação imutável sem duplicar
                        existing_opp = None
                        if canon_url:
                            existing_opp = conn.execute(
                                "SELECT id FROM opportunities WHERE canonical_url=? AND is_fixture=?",
                                (canon_url, 1 if is_fixture else 0),
                            ).fetchone()
                        if existing_opp:
                            canonical_id = existing_opp["id"]
                            prev = conn.execute(
                                "SELECT verification_status, lifecycle_status, gupy_blocked FROM opportunities WHERE id=?",
                                (canonical_id,),
                            ).fetchone()
                            new_gupy = 1 if (gupy_detected or prev["gupy_blocked"]) else 0
                            new_ver = "ENCERRADA" if (ver_status == "ENCERRADA" or prev["verification_status"] == "ENCERRADA") else ver_status
                            if new_gupy:
                                new_lifecycle = "BLOCKED_GUPY"
                            elif new_ver == "ENCERRADA" or prev["lifecycle_status"] == "CLOSED":
                                new_lifecycle = "CLOSED"
                            elif new_ver == "NAO_APLICAVEL":
                                new_lifecycle = "NOT_ELIGIBLE"
                            else:
                                new_lifecycle = prev["lifecycle_status"]
                            conn.execute(
                                "UPDATE opportunities SET last_seen_at=?, verification_status=?, lifecycle_status=?, gupy_blocked=?, updated_at=? WHERE id=?",
                                (rec_obs_utc, new_ver, new_lifecycle, new_gupy, now, canonical_id),
                            )
                            if new_gupy or new_lifecycle in ("CLOSED", "NOT_ELIGIBLE"):
                                conn.execute(
                                    "UPDATE tasks SET status='CANCELLED', updated_at=? WHERE opportunity_id=? AND kind='REVIEW_OPPORTUNITY' AND status='OPEN'",
                                    (now, canonical_id),
                                )
                        else:
                            new_lifecycle = (
                                "BLOCKED_GUPY" if gupy_detected
                                else ("CLOSED" if ver_status == "ENCERRADA" else ("NOT_ELIGIBLE" if ver_status == "NAO_APLICAVEL" else "NEW"))
                            )
                            conn.execute(
                                """INSERT OR IGNORE INTO opportunities(
                                    id, title, company_name, location, work_mode, seniority,
                                    canonical_url, published_at, first_seen_at, last_seen_at, last_verified_at,
                                    deadline_at, verification_status, lifecycle_status,
                                    risks_json, unknowns_json, origin_agent, evidence,
                                    is_fixture, gupy_blocked, dedup_key, created_at, updated_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (
                                    canonical_id, title_clean, rec.get("company"), rec.get("location"),
                                    rec.get("work_mode") or "DESCONHECIDO", rec.get("seniority"),
                                    canon_url, rec_pub_utc, rec_obs_utc, rec_obs_utc, rec_ver_utc,
                                    parse_iso_utc(rec.get("deadline_at")) if rec.get("deadline_at") else None,
                                    ver_status, new_lifecycle,
                                    json.dumps(sorted(set(risk_flags)), ensure_ascii=False),
                                    json.dumps(rec.get("unknowns") or [], ensure_ascii=False),
                                    agent, ev_clean, 1 if is_fixture else 0, 1 if gupy_detected else 0,
                                    stable_id("dk", rec.get("company") or "", title_clean), now, now,
                                ),
                            )
                        # Observação imutável
                        obs_id = stable_id("obs", canonical_id, agent, run_id, rec_hash[:12])
                        conn.execute(
                            """INSERT OR IGNORE INTO source_observations(
                                id, opportunity_id, source_name, source_url, agent, run_id,
                                payload_hash, raw_summary_json, published_at_declared, observed_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                obs_id, canonical_id, agent, canon_url, agent, run_id,
                                rec_hash,
                                json.dumps({"title": title_clean, "evidence": ev_clean, "verification": ver_status}, ensure_ascii=False),
                                rec_pub_utc, rec_obs_utc,
                            ),
                        )
                        # Canais
                        for ch in sanitized_channels:
                            ch_id = stable_id("ch", canonical_id, ch["name"], ch["url"] or "")
                            conn.execute(
                                """INSERT OR IGNORE INTO application_channels(
                                    id, opportunity_id, name, url, resolved_url, verification,
                                    is_gupy, blocked_reason, evidence, created_at, updated_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (
                                    ch_id, canonical_id, ch["name"], ch["url"], None,
                                    ch["verification"], 1 if ch["is_gupy"] else 0,
                                    ch["blocked_reason"], ch["evidence"], now, now,
                                ),
                            )
                        # Criar tarefa REVIEW_OPPORTUNITY somente para oportunidades elegíveis
                        if not gupy_detected and new_lifecycle not in ("CLOSED", "BLOCKED_GUPY", "NOT_ELIGIBLE"):
                            conn.execute(
                                """INSERT OR IGNORE INTO tasks(
                                    id, dedup_key, kind, title, priority, status, owner_agent, opportunity_id, created_at, updated_at
                                ) VALUES (?, ?, 'REVIEW_OPPORTUNITY', ?, ?, 'OPEN', 'MX_1', ?, ?, ?)""",
                                (
                                    stable_id("task", rec_key), rec_key,
                                    f"Revisar oportunidade: {title_clean[:160]}",
                                    rec.get("priority") or "P2", canonical_id, now, now,
                                ),
                            )

                    elif rec["type"] == "EMPRESA":
                        norm_emp = re.sub(r"\s+", " ", (rec.get("company") or title_clean).lower()).strip()
                        org_id = stable_id("org", norm_emp)
                        canonical_id = org_id
                        conn.execute(
                            """INSERT OR IGNORE INTO organisations(
                                id, name, norm_name, website_url, evidence_notes, first_seen_at, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                            (org_id, (rec.get("company") or title_clean)[:250], norm_emp, canonical_url(rec.get("source_url")), ev_clean, rec_obs_utc, now, now),
                        )

                    elif rec["type"] in ("EVENTO_PROCESSO", "ACAO_CARREIRA"):
                        tid = stable_id("task", rec_key)
                        canonical_id = tid
                        conn.execute(
                            """INSERT OR IGNORE INTO tasks(
                                id, dedup_key, kind, title, priority, status, owner_agent, due_at, metadata_json, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?)""",
                            (
                                tid, rec_key, rec["type"], act_clean or title_clean,
                                rec.get("priority") or "P2", agent,
                                parse_iso_utc(rec.get("deadline_at")) if rec.get("deadline_at") else None,
                                json.dumps({"evidence": ev_clean, "process_status": rec.get("process_status")}, ensure_ascii=False),
                                now, now,
                            ),
                        )

            hrec_id = stable_id("hrec", hrun_id, rec_key, rec_hash[:8])
            sanitized_rec = {
                "type": rec["type"],
                "key": rec_key,
                "title": title_clean,
                "evidence": ev_clean,
                "next_action": act_clean,
            }
            conn.execute(
                """INSERT INTO handoff_records(
                    id, handoff_run_id, record_key, record_type, disposition, reason,
                    canonical_id, payload_hash, risk_flags_json, raw_sanitized_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    hrec_id, hrun_id, rec_key, rec["type"], disposition, reason or None,
                    canonical_id, rec_hash, json.dumps(sorted(set(risk_flags)), ensure_ascii=False),
                    json.dumps(sanitized_rec, ensure_ascii=False), now,
                ),
            )
            if disposition == "ACCEPTED":
                ack["accepted"] += 1
            elif disposition == "DUPLICATE":
                ack["duplicate"] += 1
            elif disposition == "QUARANTINED":
                ack["quarantined"] += 1
            else:
                ack["rejected"] += 1
            ack["record_results"].append(
                {"key": rec_key, "disposition": disposition, "reason": reason, "canonical_id": canonical_id, "risk_flags": sorted(set(risk_flags))}
            )

        if not quarantine_whole_run:
            if ack["rejected"] == 0 and ack["quarantined"] == 0:
                ack["ack_status"] = "ACCEPTED" if ack["accepted"] > 0 else "DUPLICATE"
            elif ack["accepted"] > 0:
                ack["ack_status"] = "PARTIAL"
            elif ack["quarantined"] > 0:
                ack["ack_status"] = "QUARANTINED"
            else:
                ack["ack_status"] = "REJECTED"

        conn.execute(
            """UPDATE handoff_runs SET ack_status=?, accepted_count=?, duplicate_count=?,
               quarantined_count=?, rejected_count=?, errors_json=? WHERE id=?""",
            (
                ack["ack_status"], ack["accepted"], ack["duplicate"],
                ack["quarantined"], ack["rejected"], json.dumps(ack["errors"], ensure_ascii=False), hrun_id,
            ),
        )
        # Atualizar estado comprovado do agente
        if not is_fixture:
            conn.execute(
                """UPDATE agent_status SET status='ENTREGA COMPROVADA', last_run_id=?, last_delivery_at=?,
                   last_success_at=CASE WHEN ? IN ('OK','SEM_NOVIDADE') THEN ? ELSE last_success_at END,
                   updated_at=? WHERE agent_id=?""",
                (run_id, now, data["status"], now, now, agent),
            )
        ack["handoff_run_id"] = hrun_id
        db._audit_in_tx(
            actor, "handoff.import", "handoff_run", hrun_id,
            {"agent": agent, "run_id": run_id, "fixture": is_fixture, "ack": ack["ack_status"],
             "accepted": ack["accepted"], "quarantined": ack["quarantined"], "rejected": ack["rejected"]},
            dry_run, now,
        )

    if dry_run:
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            _run(db.conn)
        finally:
            db.conn.execute("ROLLBACK")
    else:
        with db.tx():
            _run(db.conn)

    return ack


# ---------------------------------------------------------------------------
# Fase II — Agent Gateway: preview, histórico, feedback e reprocessamento seguro
# ---------------------------------------------------------------------------
def preview_handoff(
    db: CareerDB,
    payload: dict[str, Any] | str,
    *,
    fmt: str = "auto",
    allow_fixtures: bool = False,
    schema_path: Path | None = None,
) -> dict[str, Any]:
    """Valida e simula importação sem gravar nada nem registrar evento de mutação."""
    if isinstance(payload, str):
        parsed, err = parse_handoff_input(payload, fmt=fmt)
        if err or parsed is None:
            return {"valid": False, "ack_status": "REJECTED", "errors": [err or "payload inválido"], "records_preview": []}
        data = parsed
    else:
        data = payload
    schema = _load_schema(schema_path)
    errors = _validate_with_schema(data, schema)
    if errors:
        return {"valid": False, "ack_status": "REJECTED", "errors": errors[:50], "records_preview": []}

    is_fixture = bool(data["fixture"])
    obs_utc = parse_iso_utc(data["observed_at"])
    if not obs_utc:
        return {"valid": False, "ack_status": "REJECTED", "errors": ["observed_at sem timezone"], "records_preview": []}

    preview_items = []
    warnings = []
    if is_fixture and not allow_fixtures:
        warnings.append("FIXTURE_EM_PRODUCAO: será colocada em quarentena ao importar.")

    payload_hash = hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    exact_dup = db.conn.execute(
        "SELECT id FROM handoff_runs WHERE agent=? AND run_id=? AND payload_hash=?",
        (data["agent"], data["run_id"], payload_hash),
    ).fetchone()
    run_id_conflict = db.conn.execute(
        "SELECT id, payload_hash FROM handoff_runs WHERE agent=? AND run_id=? AND payload_hash!=?",
        (data["agent"], data["run_id"], payload_hash),
    ).fetchone()
    if exact_dup:
        warnings.append(f"DUPLICATA_EXATA: run já importado ({exact_dup['id']}).")
    if run_id_conflict:
        warnings.append(f"REPLAY_RUN_ID_DIVERGENTE: run_id já existe com outro hash ({run_id_conflict['id']}).")

    for rec in data["records"]:
        _, tflags = sanitize_untrusted_text(rec["title"], max_len=250)
        _, eflags = sanitize_untrusted_text(rec["evidence"], max_len=1500)
        ok_u, uerr = validate_safe_url(rec.get("source_url"), allow_example_invalid=is_fixture)
        gupy = is_gupy_url(rec.get("source_url")) or any(
            is_gupy_channel(ch.get("name"), ch.get("url")) for ch in (rec.get("channels") or [])
        )
        disp = "ACCEPTED"
        reason = ""
        if is_fixture and not allow_fixtures:
            disp, reason = "QUARANTINED", "fixture_in_production"
        elif not ok_u:
            disp, reason = "REJECTED", f"source_url insegura: {uerr}"
        elif "possible_prompt_injection" in (tflags + eflags):
            disp, reason = "QUARANTINED", "possible_prompt_injection_detected"
        preview_items.append({
            "key": rec["key"],
            "type": rec["type"],
            "title": rec["title"][:120],
            "verification": rec["verification"],
            "gupy_detected": gupy,
            "listing_url": is_listing_url(rec.get("source_url")),
            "predicted_disposition": disp,
            "reason": reason,
            "risk_flags": sorted(set(tflags + eflags)),
        })

    return {
        "valid": True,
        "agent": data["agent"],
        "run_id": data["run_id"],
        "fixture": is_fixture,
        "payload_hash": payload_hash,
        "warnings": warnings,
        "record_count": len(preview_items),
        "records_preview": preview_items,
    }


def list_handoff_history(db: CareerDB, *, agent: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    where = []
    params: list[Any] = []
    if agent:
        where.append("agent=?")
        params.append(agent)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    params.append(max(1, min(200, int(limit))))
    rows = db.conn.execute(
        f"""SELECT id, schema_name, agent, run_id, fixture, status, payload_hash, observed_at,
                   ack_status, accepted_count, duplicate_count, quarantined_count, rejected_count,
                   errors_json, received_at
            FROM handoff_runs {clause}
            ORDER BY received_at DESC LIMIT ?""",
        tuple(params),
    ).fetchall()
    return [
        {**dict(r), "errors": json.loads(r["errors_json"] or "[]")}
        for r in rows
    ]


def export_agent_feedback(db: CareerDB, agent: str) -> dict[str, Any]:
    """Gera feedback estruturado e sanitizado (sem PII) para o próximo ciclo do agente."""
    if agent not in ("MUSE", "BRIAN", "GEMINI_03", "MX_1"):
        raise ValueError(f"Agente inválido: {agent}")
    runs = list_handoff_history(db, agent=agent, limit=10)
    totals = {
        "runs": len(runs),
        "accepted": sum(r["accepted_count"] for r in runs),
        "duplicate": sum(r["duplicate_count"] for r in runs),
        "quarantined": sum(r["quarantined_count"] for r in runs),
        "rejected": sum(r["rejected_count"] for r in runs),
    }
    focus_map = {
        "MUSE": [
            "Priorizar vagas publicadas nos últimos 7 dias com URL individual e data declarada.",
            "Incluir todos os canais oficiais independentes (nunca recomendar Gupy para nova candidatura).",
            "Reportar SEM_NOVIDADE em vez de preencher relatório artificialmente.",
        ],
        "BRIAN": [
            "Consolidar somente relatórios efetivamente recebidos com ACK.",
            "Limitar a até 5 ações úteis por ciclo, considerando UFRN e compromissos ativos.",
            "Não misturar tarefas pessoais/Nexum com Career OS.",
        ],
        "GEMINI_03": [
            "Separar fatos comprovados de hipóteses em inteligência de empresas de Natal/RN.",
            "Não duplicar integralmente a varredura do Muse; aprofundar empresas, requisitos e kits.",
        ],
        "MX_1": [
            "Manter cap de 1 job pesado por vez e reportar circuit breakers abertos.",
        ],
    }
    recent_issues = [
        {"run_id": r["run_id"], "ack_status": r["ack_status"], "quarantined": r["quarantined_count"], "rejected": r["rejected_count"]}
        for r in runs if r["quarantined_count"] > 0 or r["rejected_count"] > 0
    ]
    feedback = {
        "schema": "OPORTUNIZAVAGA_AGENT_FEEDBACK_v1",
        "agent": agent,
        "generated_at": now_utc_iso(),
        "recent_totals": totals,
        "recent_issues": recent_issues[:5],
        "policy_reminders": {
            "gupy_new_applications": False,
            "handoff_is_data_not_authority": True,
            "require_timezone_in_timestamps": True,
        },
        "next_cycle_focus": focus_map.get(agent, []),
    }
    fb_id = stable_id("fb", agent, feedback["generated_at"])
    with db.tx():
        db.conn.execute(
            "INSERT INTO agent_feedback_exports(id, agent_id, feedback_json, created_at) VALUES (?, ?, ?, ?)",
            (fb_id, agent, json.dumps(feedback, ensure_ascii=False), feedback["generated_at"]),
        )
    return {"feedback_id": fb_id, "feedback": feedback}


def reprocess_handoff_record(
    db: CareerDB,
    handoff_record_id: str,
    *,
    actor: str = "owner",
    note: str = "",
) -> dict[str, Any]:
    """Reavalia com segurança um registro quarentenado/rejeitado sem burlar políticas."""
    row = db.conn.execute(
        """SELECT hr.*, r.fixture AS run_fixture, r.agent AS run_agent
           FROM handoff_records hr JOIN handoff_runs r ON r.id = hr.handoff_run_id
           WHERE hr.id=?""",
        (handoff_record_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"Registro de handoff não encontrado: {handoff_record_id}")
    if row["run_fixture"]:
        return {"reprocessed": False, "disposition": "QUARANTINED", "reason": "fixture_cannot_be_promoted_to_production"}
    flags = json.loads(row["risk_flags_json"] or "[]")
    if "possible_prompt_injection" in flags:
        return {"reprocessed": False, "disposition": "QUARANTINED", "reason": "prompt_injection_flag_requires_manual_clean_reimport"}
    if row["disposition"] == "ACCEPTED":
        return {"reprocessed": False, "disposition": "ACCEPTED", "reason": "already_accepted"}

    now = now_utc_iso()
    with db.tx():
        db._audit_in_tx(
            actor, "handoff.reprocess_reviewed", "handoff_record", handoff_record_id,
            {"previous_disposition": row["disposition"], "note": note[:300]}, False, now,
        )
    return {
        "reprocessed": True,
        "handoff_record_id": handoff_record_id,
        "previous_disposition": row["disposition"],
        "status": "REVIEW_LOGGED_REIMPORT_CLEAN_PAYLOAD_IF_FIXED",
    }
