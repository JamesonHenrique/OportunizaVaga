"""Importação idempotente dos JSONs legados e reconciliação (shadow dual-read)."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .db import CareerDB, stable_id
from .policies import (
    canonical_url,
    is_gupy_url,
    now_utc_iso,
    parse_legacy_date_utc,
)

STATUS_MAP = {
    "enviada": "APPLIED",
    "em_analise": "IN_REVIEW",
    "proxima_etapa": "NEXT_STAGE",
    "entrevista": "INTERVIEW",
    "etapa_teste": "ASSESSMENT",
    "oferta": "OFFER",
    "encerrada": "CLOSED",
    "sem_resposta": "NO_RESPONSE",
    "desistiu": "WITHDRAWN",
}


def _norm_company(name: str | None) -> str:
    s = re.sub(r"\s+", " ", (name or "").strip().lower())
    s = re.sub(r"[^a-z0-9áéíóúâêôãõç ]+", "", s)
    return re.sub(r"\s+(ltda|sa|s a|eireli|me|epp|inc|llc|ltd|corp)$", "", s).strip()


def _upsert_org(conn, name: str | None, now: str) -> str | None:
    if not name or not str(name).strip():
        return None
    norm = _norm_company(name)
    if not norm:
        return None
    org_id = stable_id("org", norm)
    conn.execute(
        """INSERT OR IGNORE INTO organisations(id, name, norm_name, first_seen_at, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (org_id, str(name).strip()[:250], norm, now, now, now),
    )
    return org_id


def _record_is_gupy(rec: dict[str, Any]) -> bool:
    for field in ("url", "link", "url_vaga", "url_formulario", "como", "canal", "origem", "caminho"):
        val = str(rec.get(field) or "")
        if "gupy" in val.lower() or is_gupy_url(val):
            return True
    return False


def _legacy_key(rec: dict[str, Any], idx: int) -> str:
    for k in ("chave", "id"):
        if rec.get(k):
            return str(rec[k])
    raw = f"{rec.get('empresa','')}|{rec.get('vaga') or rec.get('titulo','')}|{rec.get('data','')}|{rec.get('url','')}|{idx}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def import_legacy_state(
    db: CareerDB,
    aplicadas_path: str | Path,
    *,
    vagas_fila_path: str | Path | None = None,
    state_dir: str | Path | None = None,
    dry_run: bool = False,
    actor: str = "importer",
) -> dict[str, Any]:
    """Importa aplicadas.json (+ vagas_fila.json e arquivos de saúde opcionais) de forma idempotente."""
    ap_path = Path(aplicadas_path)
    data = json.loads(ap_path.read_text(encoding="utf-8"))
    now = now_utc_iso()

    report: dict[str, Any] = {
        "dry_run": dry_run,
        "source_aplicadas": str(ap_path.name),
        "aplicadas_total": len(data.get("aplicadas") or []),
        "aplicadas_inserted": 0,
        "aplicadas_skipped": 0,
        "gupy_historical": 0,
        "bloqueados_total": len(data.get("bloqueados") or {}),
        "bloqueados_imported": 0,
        "quase_la_total": len(data.get("quase_la") or {}),
        "quase_la_imported": 0,
        "envios_cancelados_total": len(data.get("envios_cancelados") or []),
        "vagas_fila_total": 0,
        "vagas_fila_imported": 0,
        "vagas_fila_skipped": 0,
        "sources_health_imported": 0,
        "discrepancies": [],
    }

    aplicadas = data.get("aplicadas") or []
    bloqueados = data.get("bloqueados") or {}
    quase_la = data.get("quase_la") or {}
    envios_cancelados = data.get("envios_cancelados") or []

    def _run(conn) -> None:
        # 1. Aplicadas
        for idx, rec in enumerate(aplicadas):
            if not isinstance(rec, dict):
                report["discrepancies"].append(f"aplicadas[{idx}] não é dict")
                continue
            lkey = _legacy_key(rec, idx)
            exists = conn.execute(
                "SELECT canonical_id FROM legacy_id_map WHERE legacy_source='aplicadas.json' AND legacy_key=? AND entity_type='application'",
                (lkey,),
            ).fetchone()
            is_gupy = _record_is_gupy(rec)
            if is_gupy:
                report["gupy_historical"] += 1
            if exists:
                report["aplicadas_skipped"] += 1
                continue

            company = str(rec.get("empresa") or "").strip() or None
            role = str(rec.get("vaga") or rec.get("titulo") or "").strip() or "Sem título"
            raw_url = rec.get("url") or rec.get("url_vaga") or rec.get("link") or None
            canon = canonical_url(raw_url)
            legacy_status = str(rec.get("status") or "enviada").strip().lower()
            mapped_status = STATUS_MAP.get(legacy_status, legacy_status.upper())
            date_raw = rec.get("data") or rec.get("enviada_em") or rec.get("enviada_em_aprox")
            submitted_utc = parse_legacy_date_utc(str(date_raw) if date_raw else None)
            portal = str(rec.get("como") or rec.get("canal") or rec.get("origem") or "").strip()[:100] or None

            org_id = _upsert_org(conn, company, now)
            opp_id = stable_id("opp", "legacy_app", lkey)
            app_id = stable_id("app", "legacy_app", lkey)
            dedup_key = stable_id("dk", _norm_company(company), role.lower())

            conn.execute(
                """INSERT OR IGNORE INTO opportunities(
                    id, organisation_id, title, company_name, work_mode,
                    canonical_url, portal_name, published_at, first_seen_at, last_seen_at,
                    verification_status, lifecycle_status, origin_agent, evidence,
                    gupy_blocked, dedup_key, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 'LEGACY_IMPORT', ?, ?, ?, ?, ?)""",
                (
                    opp_id, org_id, role[:250], company,
                    "REMOTO" if rec.get("remota") else "DESCONHECIDO",
                    canon, portal, submitted_utc or now, submitted_utc or now,
                    "CONFIRMADA_SEM_DATA" if canon else "LEAD",
                    "APPLIED",
                    str(rec.get("evidencia") or "")[:500] or "Importado de aplicadas.json",
                    1 if is_gupy else 0,
                    dedup_key, now, now,
                ),
            )
            ats_json = json.dumps(rec["ats"], ensure_ascii=False) if rec.get("ats") is not None else None
            conn.execute(
                """INSERT OR IGNORE INTO applications(
                    id, opportunity_id, company_name, role_title, portal_name,
                    application_url, status, legacy_status, is_gupy_historical, readonly_historical,
                    receipt_ref, submitted_at, applied_date_raw, ats_summary_json,
                    origin, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    app_id, opp_id, company, role[:250], portal,
                    canon, mapped_status, legacy_status,
                    1 if is_gupy else 0,
                    1 if is_gupy else 0,
                    str(rec.get("evidencia") or "")[:300] or None,
                    submitted_utc, str(date_raw) if date_raw else None, ats_json,
                    str(rec.get("origem") or rec.get("descoberta") or "legacy")[:100],
                    str(rec.get("notas") or rec.get("obs") or "")[:500] or None,
                    now, now,
                ),
            )
            conn.execute(
                """INSERT INTO application_events(application_id, event_type, previous_status, new_status, source, evidence, occurred_at, recorded_at)
                   VALUES (?, 'LEGACY_IMPORT', NULL, ?, 'aplicadas.json', ?, ?, ?)""",
                (app_id, mapped_status, f"status_original={legacy_status}; gupy_hist={int(is_gupy)}", submitted_utc or now, now),
            )
            # Preservar histórico_status se existir
            hist = rec.get("historico_status")
            if isinstance(hist, list):
                for h in hist[:50]:
                    if isinstance(h, dict):
                        hs = str(h.get("para") or h.get("status") or "").strip()
                        hprev = str(h.get("de") or "").strip() or None
                        hoc = parse_legacy_date_utc(h.get("em") or h.get("data")) or submitted_utc or now
                        conn.execute(
                            """INSERT INTO application_events(application_id, event_type, previous_status, new_status, source, evidence, occurred_at, recorded_at)
                               VALUES (?, 'STATUS_HISTORY', ?, ?, 'aplicadas.json', ?, ?, ?)""",
                            (app_id, hprev, hs or mapped_status, str(h.get("evidencia") or h.get("motivo") or "")[:400], hoc, now),
                        )
            conn.execute(
                """INSERT INTO legacy_id_map(legacy_source, legacy_key, entity_type, canonical_id, original_status, imported_at)
                   VALUES ('aplicadas.json', ?, 'application', ?, ?, ?)""",
                (lkey, app_id, legacy_status, now),
            )
            report["aplicadas_inserted"] += 1

        # 2. Bloqueados & quase_la
        for bucket, target_status, counter_key in (
            (bloqueados, "BLOCKED", "bloqueados_imported"),
            (quase_la, "NEAR_MISS", "quase_la_imported"),
        ):
            if not isinstance(bucket, dict):
                continue
            for bkey, bval in bucket.items():
                exists = conn.execute(
                    "SELECT 1 FROM legacy_id_map WHERE legacy_source='aplicadas.json' AND legacy_key=? AND entity_type=?",
                    (str(bkey), target_status.lower()),
                ).fetchone()
                if exists:
                    continue
                val = bval if isinstance(bval, dict) else {"motivo": str(bval)}
                company = str(val.get("empresa") or "").strip() or None
                title = str(val.get("vaga") or val.get("titulo") or bkey)[:250]
                raw_url = val.get("url") or val.get("link") or None
                canon = canonical_url(raw_url)
                opp_id = stable_id("opp", target_status.lower(), str(bkey))
                org_id = _upsert_org(conn, company, now)
                reason = str(val.get("motivo") or val.get("falta") or "")[:500]
                is_gupy = _record_is_gupy(val) or "gupy" in str(bkey).lower()
                conn.execute(
                    """INSERT OR IGNORE INTO opportunities(
                        id, organisation_id, title, company_name, canonical_url,
                        published_at, first_seen_at, last_seen_at, verification_status,
                        lifecycle_status, risks_json, origin_agent, evidence, gupy_blocked,
                        dedup_key, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, 'LEAD', ?, ?, 'LEGACY_IMPORT', ?, ?, ?, ?, ?)""",
                    (
                        opp_id, org_id, title, company, canon, now, now,
                        target_status, json.dumps([reason] if reason else [], ensure_ascii=False),
                        reason or f"Importado de {target_status}",
                        1 if is_gupy else 0,
                        stable_id("dk", _norm_company(company), title.lower()), now, now,
                    ),
                )
                conn.execute(
                    """INSERT INTO legacy_id_map(legacy_source, legacy_key, entity_type, canonical_id, original_status, imported_at)
                       VALUES ('aplicadas.json', ?, ?, ?, ?, ?)""",
                    (str(bkey), target_status.lower(), opp_id, target_status, now),
                )
                report[counter_key] += 1

        # 3. Envios cancelados (auditoria)
        for idx, ec in enumerate(envios_cancelados):
            if not isinstance(ec, dict):
                continue
            lkey = _legacy_key(ec, idx)
            exists = conn.execute(
                "SELECT 1 FROM legacy_id_map WHERE legacy_source='aplicadas.json' AND legacy_key=? AND entity_type='cancelled_submission'",
                (lkey,),
            ).fetchone()
            if exists:
                continue
            cid = stable_id("csub", lkey)
            conn.execute(
                """INSERT INTO audit_events(actor, action, target_type, target_id, dry_run, details_json, occurred_at)
                   VALUES ('LEGACY_IMPORT', 'submission.cancelled', 'legacy', ?, 0, ?, ?)""",
                (
                    cid,
                    json.dumps(
                        {"empresa": ec.get("empresa"), "motivo": str(ec.get("motivo") or "")[:300]},
                        ensure_ascii=False,
                    ),
                    parse_legacy_date_utc(ec.get("cancelada_em") or ec.get("em")) or now,
                ),
            )
            conn.execute(
                """INSERT INTO legacy_id_map(legacy_source, legacy_key, entity_type, canonical_id, original_status, imported_at)
                   VALUES ('aplicadas.json', ?, 'cancelled_submission', ?, 'CANCELLED', ?)""",
                (lkey, cid, now),
            )

        # 4. vagas_fila.json (opcional)
        if vagas_fila_path and Path(vagas_fila_path).exists():
            vf = json.loads(Path(vagas_fila_path).read_text(encoding="utf-8"))
            vagas = vf.get("vagas") or {}
            items = vagas.items() if isinstance(vagas, dict) else [(str(i), v) for i, v in enumerate(vagas)]
            report["vagas_fila_total"] = len(vagas)
            for vkey, v in items:
                if not isinstance(v, dict):
                    continue
                exists = conn.execute(
                    "SELECT 1 FROM legacy_id_map WHERE legacy_source='vagas_fila.json' AND legacy_key=? AND entity_type='queue_job'",
                    (str(vkey),),
                ).fetchone()
                if exists:
                    report["vagas_fila_skipped"] += 1
                    continue
                company = str(v.get("empresa") or "").strip() or None
                title = str(v.get("titulo") or vkey)[:250]
                raw_url = v.get("url") or None
                canon = canonical_url(raw_url)
                seen_utc = parse_legacy_date_utc(v.get("visto_em")) or now
                # Não inventar data de publicação; usar somente se explicitamente presente.
                pub_utc = parse_legacy_date_utc(v.get("publicada"))
                qstatus = str(v.get("status") or "nova").lower()
                is_gupy = "gupy" in str(v.get("fonte") or "").lower() or is_gupy_url(raw_url)
                lifecycle = {
                    "nova": "NEW",
                    "processada": "PROCESSED",
                    "expirada": "EXPIRED",
                    "filtrada": "FILTERED",
                }.get(qstatus, "LEAD")
                opp_id = stable_id("opp", "queue", str(vkey))
                org_id = _upsert_org(conn, company, now)
                conn.execute(
                    """INSERT OR IGNORE INTO opportunities(
                        id, organisation_id, title, company_name, location,
                        canonical_url, portal_name, portal_job_id, published_at,
                        first_seen_at, last_seen_at, verification_status, lifecycle_status,
                        risks_json, origin_agent, evidence, gupy_blocked, dedup_key, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'LEAD', ?, ?, 'MX_1', ?, ?, ?, ?, ?)""",
                    (
                        opp_id, org_id, title, company, v.get("local"),
                        canon, str(v.get("fonte") or "")[:100] or None, str(v.get("id") or "")[:100] or None,
                        pub_utc, seen_utc, seen_utc, lifecycle,
                        json.dumps([v["motivo"]] if v.get("motivo") else [], ensure_ascii=False),
                        f"Fila legada status={qstatus}" + (f"; motivo={v.get('motivo')}" if v.get("motivo") else ""),
                        1 if is_gupy else 0,
                        stable_id("dk", _norm_company(company), title.lower()),
                        now, now,
                    ),
                )
                conn.execute(
                    """INSERT INTO legacy_id_map(legacy_source, legacy_key, entity_type, canonical_id, original_status, imported_at)
                       VALUES ('vagas_fila.json', ?, 'queue_job', ?, ?, ?)""",
                    (str(vkey), opp_id, qstatus, now),
                )
                report["vagas_fila_imported"] += 1

        # 5. saude_portais.json (opcional)
        if state_dir:
            sd = Path(state_dir)
            sp = sd / "saude_portais.json"
            if sp.exists():
                sp_data = json.loads(sp.read_text(encoding="utf-8"))
                portais = sp_data.get("portais") or {}
                for pname, info in portais.items():
                    if not isinstance(info, dict):
                        continue
                    sid = stable_id("src", pname)
                    policy = "HISTORICAL_READONLY" if "gupy" in pname.lower() else "ALLOWED"
                    conn.execute(
                        """INSERT OR IGNORE INTO sources(id, name, kind, policy_status, enabled, created_at, updated_at)
                           VALUES (?, ?, 'PORTAL', ?, ?, ?, ?)""",
                        (sid, pname, policy, 0 if "gupy" in pname.lower() else 1, now, now),
                    )
                    obs = parse_legacy_date_utc(info.get("em")) or now
                    conn.execute(
                        """INSERT INTO source_health(source_id, state, evidence, observed_at)
                           VALUES (?, ?, ?, ?)""",
                        (sid, str(info.get("estado") or "desconhecido"), str(info.get("evidencia") or "")[:400], obs),
                    )
                    report["sources_health_imported"] += 1

            ms = sd / "modelos_saude.json"
            if ms.exists():
                ms_data = json.loads(ms.read_text(encoding="utf-8"))
                conn.execute(
                    """INSERT INTO configuration(key, value_json, version, updated_at, updated_by)
                       VALUES ('legacy_modelos_saude', ?, 1, ?, 'importer')
                       ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                         version=version+1, updated_at=excluded.updated_at""",
                    (json.dumps(ms_data, ensure_ascii=False), now),
                )

            # Atualizar timestamp de entrega comprovada do MX-1
            conn.execute(
                """UPDATE agent_status SET status='ENTREGA COMPROVADA', last_delivery_at=?, updated_at=?
                   WHERE agent_id='MX_1'""",
                (now, now),
            )

        db._audit_in_tx(
            actor,
            "legacy.import",
            "database",
            ap_path.name,
            {
                "aplicadas_inserted": report["aplicadas_inserted"],
                "aplicadas_skipped": report["aplicadas_skipped"],
                "gupy_historical": report["gupy_historical"],
                "vagas_fila_imported": report["vagas_fila_imported"],
            },
            dry_run,
            now,
        )

    if dry_run:
        # Executa e faz rollback para reportar números reais sem persistir.
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            _run(db.conn)
        finally:
            db.conn.execute("ROLLBACK")
    else:
        with db.tx():
            _run(db.conn)

    return report


def reconcile(
    db: CareerDB,
    aplicadas_path: str | Path,
    *,
    vagas_fila_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compara estado legado JSON vs SQLite Career Core (shadow dual-read)."""
    data = json.loads(Path(aplicadas_path).read_text(encoding="utf-8"))
    leg_apps = data.get("aplicadas") or []
    leg_status = Counter(str(r.get("status") or "SEM_STATUS").lower() for r in leg_apps if isinstance(r, dict))
    leg_gupy = sum(1 for r in leg_apps if isinstance(r, dict) and _record_is_gupy(r))

    db_apps_rows = db.conn.execute(
        "SELECT legacy_status, is_gupy_historical FROM applications WHERE is_fixture=0"
    ).fetchall()
    db_status = Counter((r["legacy_status"] or "SEM_STATUS").lower() for r in db_apps_rows)
    db_gupy = sum(1 for r in db_apps_rows if r["is_gupy_historical"])

    discrepancies: list[str] = []
    if len(leg_apps) != len(db_apps_rows):
        discrepancies.append(f"Total aplicadas diverge: legado={len(leg_apps)} vs db={len(db_apps_rows)}")
    if leg_gupy != db_gupy:
        discrepancies.append(f"Gupy histórico diverge: legado={leg_gupy} vs db={db_gupy}")
    for st in sorted(set(leg_status) | set(db_status)):
        if leg_status.get(st, 0) != db_status.get(st, 0):
            discrepancies.append(f"status '{st}': legado={leg_status.get(st,0)} vs db={db_status.get(st,0)}")

    result: dict[str, Any] = {
        "ok": len(discrepancies) == 0,
        "legacy_aplicadas": len(leg_apps),
        "db_aplicadas": len(db_apps_rows),
        "legacy_gupy_historical": leg_gupy,
        "db_gupy_historical": db_gupy,
        "legacy_status_dist": dict(leg_status.most_common()),
        "db_status_dist": dict(db_status.most_common()),
        "discrepancies": discrepancies,
    }

    if vagas_fila_path and Path(vagas_fila_path).exists():
        vf = json.loads(Path(vagas_fila_path).read_text(encoding="utf-8"))
        leg_q = len(vf.get("vagas") or {})
        db_q = db.conn.execute(
            "SELECT COUNT(*) FROM legacy_id_map WHERE legacy_source='vagas_fila.json' AND entity_type='queue_job'"
        ).fetchone()[0]
        result["legacy_vagas_fila"] = leg_q
        result["db_vagas_fila_mapped"] = db_q
        if leg_q != db_q:
            result["ok"] = False
            result["discrepancies"].append(f"vagas_fila diverge: legado={leg_q} vs db_mapped={db_q}")

    return result
