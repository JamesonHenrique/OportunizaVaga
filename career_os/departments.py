"""Departamentos determinísticos do Career OS (Fase 2).

Cobre: Discovery/Verification, Matching (score 100 + eliminatórios), Company Intelligence,
Resume Studio factual (sem invenção), Application Ops (shadow/WAIT_APPROVAL/UNKNOWN_SUBMISSION),
Process Tracking read-only (Gupy histórico preservado), Interview Lab, Networking opt-out e Analytics.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import CareerDB, stable_id
from .policies import is_gupy_channel, is_gupy_url, is_listing_url, now_utc, now_utc_iso, parse_iso_utc

CV_SECTIONS_ORDER = [
    "EXPERIÊNCIA PROFISSIONAL",
    "PROJETOS SELECIONADOS",
    "COMPETÊNCIAS TÉCNICAS",
    "FORMAÇÃO ACADÊMICA, CURSOS E IDIOMAS",
]


# ---------------------------------------------------------------------------
# 1 & 2. Discovery / Verification
# ---------------------------------------------------------------------------
def classify_recency(published_at: str | None, *, ref_time: datetime | None = None) -> tuple[str, int | None]:
    """Nunca deduz published_at de first_seen. Retorna (bucket, dias_atras)."""
    if not published_at:
        return "WATCH_LEAD_SEM_DATA", None
    utc_s = parse_iso_utc(published_at)
    if not utc_s:
        return "WATCH_LEAD_DATA_INVALIDA", None
    dt = datetime.fromisoformat(utc_s.replace("Z", "+00:00"))
    ref = ref_time or now_utc()
    age_days = max(0, int((ref - dt).total_seconds() // 86400))
    if age_days <= 3:
        return "P0_RECENTE_72H", age_days
    if age_days <= 7:
        return "P1_RECENTE_7D", age_days
    if age_days <= 14:
        return "RELEVANTE_14D", age_days
    return "WATCH_LEAD_ANTIGA", age_days


# ---------------------------------------------------------------------------
# 3. Matching (eliminatórios antes da nota; score 100 configurável)
# ---------------------------------------------------------------------------
def score_opportunity(db: CareerDB, opp: dict[str, Any], *, persist: bool = False) -> dict[str, Any]:
    weights = db.get_config("score_weights") or {
        "tecnica": 25, "senioridade": 20, "localizacao": 20,
        "recencia": 15, "horarios": 10, "remuneracao": 5, "evidencia": 5,
    }
    thresholds = db.get_config("priority_thresholds") or {"P0": 85, "P1": 75, "P2": 60}
    prefs = db.get_config("preferences") or {}

    eliminators: list[str] = []
    review_flags: list[str] = []

    url = opp.get("canonical_url") or ""
    title_l = str(opp.get("title") or "").lower()
    sen_l = str(opp.get("seniority") or "").lower()
    loc_l = str(opp.get("location") or "").lower()
    mode = str(opp.get("work_mode") or "DESCONHECIDO").upper()
    ev_l = str(opp.get("evidence") or "").lower()
    ver_status = str(opp.get("verification_status") or "LEAD").upper()
    lifecycle = str(opp.get("lifecycle_status") or "NEW").upper()
    risks = opp.get("risks") if isinstance(opp.get("risks"), list) else json.loads(opp.get("risks_json") or "[]")
    req_text = " ".join(
        json.loads(opp.get("required_reqs_json") or "[]")
        if isinstance(opp.get("required_reqs_json"), str)
        else (opp.get("required_reqs") or [])
    ).lower()
    combined = f"{title_l} {req_text} {ev_l}"

    # Filtros eliminatórios antes da nota
    if opp.get("gupy_blocked") or is_gupy_url(url):
        eliminators.append("GUPY_BLOQUEADA_NOVA_CANDIDATURA")
    if ver_status == "ENCERRADA" or lifecycle == "CLOSED":
        eliminators.append("ANUNCIO_ENCERRADO")
    if ver_status == "NAO_APLICAVEL" or lifecycle == "NOT_ELIGIBLE":
        eliminators.append("NAO_APLICAVEL_PARA_CANDIDATURA")
    if is_listing_url(url):
        eliminators.append("LINK_DE_LISTA_NAO_INDIVIDUAL")
    if "fraude" in combined or "taxa para entrevista" in combined or "pague para" in combined:
        eliminators.append("RISCO_DE_FRAUDE")
    if re.search(r"\b(pcd\s+exclusiv[ao]|exclusiv[ao]\s+para\s+pcd|vaga\s+afirmativa\s+pcd)\b", combined):
        eliminators.append("PCD_EXCLUSIVA_SEM_ELEGIBILIDADE_CONFIRMADA")
    if any(b in title_l or b in sen_l for b in ("sênior", "senior", "especialista", "staff", "principal", "diretor")):
        eliminators.append("SENIORIDADE_FORA_DO_PERFIL")

    # Duplicata já aplicada
    if opp.get("company_name") and opp.get("title"):
        dup = db.conn.execute(
            """SELECT id FROM applications WHERE lower(coalesce(company_name,''))=lower(?)
               AND lower(coalesce(role_title,''))=lower(?) AND is_fixture=0 LIMIT 1""",
            (opp["company_name"], opp["title"]),
        ).fetchone()
        if dup:
            eliminators.append(f"DUPLICATA_JA_APLICADA:{dup['id']}")

    # Modalidade/localização inviável confirmada
    primary_cities = [c.lower() for c in prefs.get("primary_cities", ["natal", "parnamirim", "rn"])]
    is_local = any(c in loc_l for c in primary_cities)
    if mode in ("PRESENCIAL", "HIBRIDO") and loc_l and not is_local:
        if any(x in loc_l for x in ("são paulo", "sao paulo", "sp", "rio de janeiro", "rj", "curitiba", "porto alegre", "bh", "belo horizonte", "recife")):
            eliminators.append("MODALIDADE_CIDADE_INVIAVEL")
        else:
            review_flags.append("LOCALIZACAO_INCERTA_REVISAR")

    # Checar se existem canais válidos
    channels = db.conn.execute(
        "SELECT verification, is_gupy FROM application_channels WHERE opportunity_id=?",
        (opp["id"],),
    ).fetchall() if opp.get("id") else []
    has_valid_channel = any((not c["is_gupy"]) and c["verification"] == "CONFIRMADO" for c in channels)
    if channels and all(c["is_gupy"] for c in channels):
        eliminators.append("UNICO_CANAL_GUPY")

    # Pontuação 100 (dados ausentes = 0 pts, nunca falso negativo automático)
    breakdown: dict[str, dict[str, Any]] = {}

    # Técnica (25)
    pref_stack = [s.lower() for s in prefs.get("preferred_stack", [])]
    hits = [s for s in pref_stack if re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", combined)]
    tech_pts = min(weights["tecnica"], len(hits) * 6) if hits else 0
    breakdown["tecnica"] = {"score": tech_pts, "max": weights["tecnica"], "reason": f"hits={hits}" if hits else "sem evidência de stack"}

    # Senioridade (20)
    if any(k in title_l or k in sen_l for k in ("estágio", "estagio", "trainee", "júnior", "junior", "jr")):
        sen_pts, sen_reason = weights["senioridade"], "nível alvo (estágio/trainee/júnior)"
    elif "pleno" in title_l or "pleno" in sen_l:
        sen_pts, sen_reason = int(weights["senioridade"] * 0.65), "pleno (avaliar requisitos)"
        review_flags.append("PLENO_VALIDAR_REQUISITOS")
    elif not sen_l:
        sen_pts, sen_reason = 0, "senioridade ausente"
    else:
        sen_pts, sen_reason = 0, f"senioridade={sen_l}"
    breakdown["senioridade"] = {"score": sen_pts, "max": weights["senioridade"], "reason": sen_reason}

    # Localização (20)
    if is_local:
        loc_pts, loc_reason = weights["localizacao"], "Natal/Parnamirim/RN"
    elif mode == "REMOTO":
        loc_pts, loc_reason = weights["localizacao"], "remoto"
    elif mode == "DESCONHECIDO" and not loc_l:
        loc_pts, loc_reason = 0, "local/modalidade ausentes"
        review_flags.append("MODALIDADE_DESCONHECIDA")
    else:
        loc_pts, loc_reason = int(weights["localizacao"] * 0.4), f"local={loc_l or 'n/d'} mode={mode}"
    breakdown["localizacao"] = {"score": loc_pts, "max": weights["localizacao"], "reason": loc_reason}

    # Recência (15)
    bucket, age_days = classify_recency(opp.get("published_at"))
    rec_map = {
        "P0_RECENTE_72H": weights["recencia"],
        "P1_RECENTE_7D": int(weights["recencia"] * 0.8),
        "RELEVANTE_14D": int(weights["recencia"] * 0.5),
    }
    rec_pts = rec_map.get(bucket, 0)
    breakdown["recencia"] = {"score": rec_pts, "max": weights["recencia"], "reason": f"{bucket} (dias={age_days})"}

    # Horários (10)
    sched = str(opp.get("schedule_text") or "").lower()
    if sched:
        if any(k in sched for k in ("flexível", "flexivel", "manhã", "manha", "tarde")):
            hor_pts, hor_reason = weights["horarios"], f"compatível ({sched[:60]})"
        elif "noturno" in sched or "noite" in sched:
            hor_pts, hor_reason = 0, "conflito potencial com aulas noturnas BTI/UFRN"
            review_flags.append("CONFLITO_HORARIO_NOTURNO")
        else:
            hor_pts, hor_reason = int(weights["horarios"] * 0.5), sched[:60]
    else:
        hor_pts, hor_reason = 0, "horário não informado (não penaliza como eliminatório)"
    breakdown["horarios"] = {"score": hor_pts, "max": weights["horarios"], "reason": hor_reason}

    # Remuneração/benefícios (5) — ausente não exclui
    sal = opp.get("salary_text") or opp.get("benefits_text")
    rem_pts = weights["remuneracao"] if sal else 0
    breakdown["remuneracao"] = {"score": rem_pts, "max": weights["remuneracao"], "reason": "informado" if sal else "não informado (não exclui)"}

    # Evidência (5)
    ev_pts = 0
    if ver_status == "CONFIRMADA_RECENTE":
        ev_pts = weights["evidencia"]
    elif ver_status == "CONFIRMADA_SEM_DATA":
        ev_pts = int(weights["evidencia"] * 0.6)
    elif opp.get("canonical_url") and not is_listing_url(url):
        ev_pts = int(weights["evidencia"] * 0.4)
    breakdown["evidencia"] = {"score": ev_pts, "max": weights["evidencia"], "reason": f"verification={ver_status}"}

    eligible = len(eliminators) == 0
    total = sum(v["score"] for v in breakdown.values()) if eligible else 0

    if not eligible:
        priority = "BLOQUEADA"
    elif total >= thresholds["P0"] and ver_status == "CONFIRMADA_RECENTE" and has_valid_channel:
        priority = "P0"
    elif total >= thresholds["P0"]:
        # P0 exige verificação suficiente e canal válido; sem isso rebaixa para P1 + revisão.
        priority = "P1"
        review_flags.append("P0_SEM_VERIFICACAO_OU_CANAL_CONFIRMADO")
    elif total >= thresholds["P1"]:
        priority = "P1"
    elif total >= thresholds["P2"]:
        priority = "P2"
    else:
        priority = "P3"

    result = {
        "opportunity_id": opp.get("id"),
        "eligible": eligible,
        "review_required": len(review_flags) > 0,
        "eliminators": eliminators,
        "review_flags": sorted(set(review_flags)),
        "total_score": total,
        "priority": priority,
        "recency_bucket": bucket,
        "breakdown": breakdown,
    }

    if persist and opp.get("id"):
        now = now_utc_iso()
        with db.tx():
            db.conn.execute(
                """INSERT INTO match_scores(
                    opportunity_id, profile_version, eligible, review_required,
                    eliminator_reasons_json, total_score, priority, breakdown_json, scored_at
                ) VALUES (?, 'v1', ?, ?, ?, ?, ?, ?, ?)""",
                (
                    opp["id"], 1 if eligible else 0, 1 if result["review_required"] else 0,
                    json.dumps(eliminators, ensure_ascii=False), total, priority,
                    json.dumps(breakdown, ensure_ascii=False), now,
                ),
            )
    return result


# ---------------------------------------------------------------------------
# 5. Resume Studio (factual, sem resumo privado, sem invenção)
# ---------------------------------------------------------------------------
def render_resume_markdown(
    db: CareerDB,
    *,
    role_keywords: list[str] | None = None,
    min_bullets_target: int = 15,
    header_label: str = "CANDIDATO (MODO PRIVADO — NÃO EXPORTAR PARA OSS)",
) -> dict[str, Any]:
    rows = db.conn.execute(
        "SELECT * FROM verified_cv_facts WHERE verified=1 ORDER BY section, experience_key, id"
    ).fetchall()
    kws = [k.lower().strip() for k in (role_keywords or []) if k.strip()]

    by_section: dict[str, list[dict[str, Any]]] = {s: [] for s in CV_SECTIONS_ORDER}
    exp_counts: Counter[str] = Counter()
    for r in rows:
        item = dict(r)
        if item["section"] not in by_section:
            by_section[item["section"]] = []
        by_section[item["section"]].append(item)
        if item["section"] == "EXPERIÊNCIA PROFISSIONAL" and item.get("experience_key"):
            exp_counts[item["experience_key"]] += 1

    # Ordena bullets por relevância textual (sem inventar fatos)
    def _kw_score(item: dict[str, Any]) -> int:
        if not kws:
            return 0
        txt = (item["statement"] + " " + item.get("tags_json", "")).lower()
        return sum(1 for k in kws if k in txt)

    lines = [f"# {header_label}", ""]
    for sec in CV_SECTIONS_ORDER:
        lines.append(f"## {sec}")
        items = sorted(by_section.get(sec, []), key=_kw_score, reverse=True)
        if not items:
            lines.append("- *(Sem fatos verificados cadastrados nesta seção — nenhuma invenção adicionada)*")
        else:
            current_exp = None
            for it in items:
                ek = it.get("experience_key")
                if sec == "EXPERIÊNCIA PROFISSIONAL" and ek and ek != current_exp:
                    lines.append(f"### {ek}")
                    current_exp = ek
                lines.append(f"- {it['statement']} `[prov:{it['provenance']}]`")
        lines.append("")

    evidence_gaps = [
        {"experience_key": ek, "bullets": cnt, "gap_to_target": max(0, min_bullets_target - cnt)}
        for ek, cnt in sorted(exp_counts.items())
        if cnt < min_bullets_target
    ]

    md = "\n".join(lines).strip() + "\n"
    sha = hashlib.sha256(md.encode("utf-8")).hexdigest()
    # Checagem ATS heurística
    ats_hits = [k for k in kws if k in md.lower()]
    ats_pct = round(100.0 * len(ats_hits) / len(kws), 1) if kws else None

    return {
        "markdown": md,
        "sha256": sha,
        "sections_order": CV_SECTIONS_ORDER,
        "has_summary_section": False,
        "total_facts": len(rows),
        "experience_bullet_counts": dict(exp_counts),
        "evidence_gaps_request_user": evidence_gaps,
        "ats_heuristic": {"keywords": kws, "matched": ats_hits, "coverage_pct": ats_pct},
    }


# ---------------------------------------------------------------------------
# 6. Application Ops (shadow / WAIT_APPROVAL / UNKNOWN_SUBMISSION)
# ---------------------------------------------------------------------------
def prepare_application_package(
    db: CareerDB,
    opportunity_id: str,
    *,
    channel_id: str | None = None,
    cv_artifact_id: str | None = None,
    cover_note: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    opp = db.conn.execute("SELECT * FROM opportunities WHERE id=?", (opportunity_id,)).fetchone()
    if not opp:
        raise ValueError(f"Oportunidade não encontrada: {opportunity_id}")
    if opp["gupy_blocked"] or is_gupy_url(opp["canonical_url"]):
        raise ValueError("BLOQUEIO DE POLÍTICA: Gupy proibida para novas candidaturas")
    score_info = score_opportunity(db, dict(opp))
    if not score_info.get("eligible"):
        raise ValueError(f"BLOQUEIO DE ELEGIBILIDADE: {', '.join(score_info.get('eliminators') or ['INELEGIVEL'])}")

    if channel_id:
        ch = db.conn.execute(
            "SELECT * FROM application_channels WHERE id=? AND opportunity_id=?",
            (channel_id, opportunity_id),
        ).fetchone()
        if not ch:
            raise ValueError(f"Canal não encontrado: {channel_id}")
        if ch["is_gupy"] or is_gupy_channel(ch["name"], ch["url"], ch["resolved_url"]):
            raise ValueError("BLOQUEIO DE POLÍTICA: canal Gupy proibido")
        chosen_channel = dict(ch)
    else:
        chs = db.conn.execute(
            "SELECT * FROM application_channels WHERE opportunity_id=? AND is_gupy=0",
            (opportunity_id,),
        ).fetchall()
        chosen_channel = dict(chs[0]) if chs else None

    pkg = {
        "opportunity_id": opportunity_id,
        "company_name": opp["company_name"],
        "title": opp["title"],
        "channel": chosen_channel,
        "cv_artifact_id": cv_artifact_id,
        "cover_note": cover_note,
        "mode": db.get_config("operation_mode", "shadow"),
    }
    pkg_json = json.dumps(pkg, ensure_ascii=False, sort_keys=True)
    pkg_hash = hashlib.sha256(pkg_json.encode("utf-8")).hexdigest()
    approval_id = stable_id("apr", opportunity_id, pkg_hash[:12])
    now = now_utc_iso()

    if not dry_run:
        with db.tx():
            db.conn.execute(
                """INSERT OR IGNORE INTO approvals(
                    id, action_type, opportunity_id, channel_id, payload_hash,
                    package_json, status, requested_at
                ) VALUES (?, 'APPLICATION_SUBMIT', ?, ?, ?, ?, 'WAIT_APPROVAL', ?)""",
                (
                    approval_id, opportunity_id,
                    chosen_channel["id"] if chosen_channel else None,
                    pkg_hash, pkg_json, now,
                ),
            )
            db._audit_in_tx("ops", "approval.requested", "approval", approval_id, {"opportunity_id": opportunity_id}, False, now)

    return {"approval_id": approval_id, "status": "WAIT_APPROVAL", "payload_hash": pkg_hash, "dry_run": dry_run}


def approve_action(
    db: CareerDB,
    approval_id: str,
    *,
    expected_hash: str | None = None,
    actor: str = "owner",
    note: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    if db.get_config("global_pause", False):
        raise ValueError("KILL_SWITCH_ACTIVE: pausa global habilitada; aprovações bloqueadas")
    row = db.conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
    if not row:
        raise ValueError(f"Aprovação não encontrada: {approval_id}")
    if expected_hash and row["payload_hash"] != expected_hash:
        raise ValueError("payload_hash divergente: pacote foi alterado desde a solicitação")
    pkg = json.loads(row["package_json"])
    if pkg.get("channel") and is_gupy_channel(pkg["channel"].get("name"), pkg["channel"].get("url")):
        raise ValueError("BLOQUEIO DE POLÍTICA: canal Gupy proibido")

    now = now_utc_iso()
    if not dry_run:
        with db.tx():
            db.conn.execute(
                """UPDATE approvals SET status='APPROVED', decided_at=?, decided_by=?, decision_note=?
                   WHERE id=?""",
                (now, actor, note[:300] or None, approval_id),
            )
            db._audit_in_tx(actor, "approval.approved", "approval", approval_id, {"payload_hash": row["payload_hash"]}, False, now)
    return {"approval_id": approval_id, "status": "APPROVED", "payload_hash": row["payload_hash"], "dry_run": dry_run}


def record_submission_outcome(
    db: CareerDB,
    approval_id: str,
    *,
    receipt_ref: str | None,
    uncertain: bool = False,
) -> dict[str, Any]:
    """Só confirma candidatura com recibo verificável. Resultado incerto -> UNKNOWN_SUBMISSION (sem retry cego)."""
    row = db.conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
    if not row:
        raise ValueError(f"Aprovação não encontrada: {approval_id}")
    if row["status"] != "APPROVED":
        raise ValueError(f"Aprovação ainda não liberada (status={row['status']})")
    pkg = json.loads(row["package_json"])
    now = now_utc_iso()
    if uncertain or not receipt_ref:
        job_id = stable_id("job", "sub", approval_id)
        with db.tx():
            db.conn.execute(
                """INSERT INTO jobs(
                    id, kind, status, idempotency_key, payload_json, external_action, last_error, created_at, updated_at
                ) VALUES (?, 'APPLICATION_SUBMIT', 'UNKNOWN_SUBMISSION', ?, ?, 1, 'Recibo ausente: reconciliação manual obrigatória', ?, ?)
                ON CONFLICT(idempotency_key) DO UPDATE SET status='UNKNOWN_SUBMISSION', updated_at=excluded.updated_at""",
                (job_id, f"submit:{approval_id}", row["package_json"], now, now),
            )
            db._audit_in_tx("ops", "submission.unknown", "approval", approval_id, {"job_id": job_id}, False, now)
        return {"status": "UNKNOWN_SUBMISSION", "confirmed": False, "retry_allowed": False, "job_id": job_id}

    app_id = stable_id("app", "confirmed", approval_id)
    with db.tx():
        db.conn.execute(
            """INSERT OR IGNORE INTO applications(
                id, opportunity_id, company_name, role_title, channel_id,
                status, receipt_ref, submitted_at, origin, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'APPLIED', ?, ?, 'CAREER_OS_APPROVED', ?, ?)""",
            (
                app_id, pkg.get("opportunity_id"), pkg.get("company_name"), pkg.get("title"),
                (pkg.get("channel") or {}).get("id"), receipt_ref, now, now, now,
            ),
        )
        db.conn.execute(
            """INSERT INTO application_events(application_id, event_type, previous_status, new_status, source, evidence, occurred_at, recorded_at)
               VALUES (?, 'SUBMITTED_CONFIRMED', NULL, 'APPLIED', 'receipt', ?, ?, ?)""",
            (app_id, f"receipt={receipt_ref}", now, now),
        )
        db._audit_in_tx("ops", "submission.confirmed", "application", app_id, {"receipt_ref": receipt_ref}, False, now)
    return {"status": "APPLIED", "confirmed": True, "application_id": app_id, "receipt_ref": receipt_ref}


# ---------------------------------------------------------------------------
# 8. Interview Lab
# ---------------------------------------------------------------------------
def build_interview_kit(db: CareerDB, company: str, role: str, *, opportunity_id: str | None = None) -> dict[str, Any]:
    facts = [
        dict(r)
        for r in db.conn.execute(
            "SELECT section, experience_key, statement, provenance FROM verified_cv_facts WHERE verified=1 LIMIT 15"
        ).fetchall()
    ]
    kit = {
        "company": company,
        "role": role,
        "star_prompts": [
            "Descreva um bug/gargalo real resolvido usando apenas fatos verificados do banco de fatos.",
            "Explique uma decisão técnica de arquitetura/segurança e como validou o resultado.",
            "Conte uma situação de colaboração/priorização entre demandas concorrentes (trabalho/BTI).",
        ],
        "verified_facts_subset": facts,
        "checklist": [
            "Confirmar data, hora (America/Fortaleza), link ou trajeto",
            "Revisar requisitos da vaga e lacunas explícitas",
            "Preparar 3 perguntas para a empresa/equipe",
            "Validar compatibilidade de horário com aulas noturnas e contratos ativos",
        ],
        "practice_note": "Kit de prática e preparação — não automatiza respostas em provas/testes reais.",
    }
    kit_id = stable_id("kit", company, role)
    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT INTO interview_kits(id, opportunity_id, company_name, role_title, kit_json, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET kit_json=excluded.kit_json, updated_at=excluded.updated_at""",
            (kit_id, opportunity_id, company, role, json.dumps(kit, ensure_ascii=False), now, now),
        )
    return {"kit_id": kit_id, "kit": kit}


# ---------------------------------------------------------------------------
# 9. Networking (contatos públicos + opt-out)
# ---------------------------------------------------------------------------
def set_contact_opt_out(db: CareerDB, contact_id: str, *, actor: str = "cli") -> dict[str, Any]:
    now = now_utc_iso()
    with db.tx():
        cur = db.conn.execute(
            "UPDATE contacts SET opt_out=1, opt_out_at=?, permission_status='OPT_OUT', updated_at=? WHERE id=?",
            (now, now, contact_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"Contato não encontrado: {contact_id}")
        db._audit_in_tx(actor, "contact.opt_out", "contact", contact_id, {}, False, now)
    return {"contact_id": contact_id, "opt_out": True, "opt_out_at": now}


# ---------------------------------------------------------------------------
# 10. Analytics (denominadores explícitos, sem contar lista como vaga)
# ---------------------------------------------------------------------------
def compute_analytics(db: CareerDB) -> dict[str, Any]:
    apps = db.conn.execute(
        "SELECT status, legacy_status, portal_name, is_gupy_historical, submitted_at FROM applications WHERE is_fixture=0"
    ).fetchall()
    total_apps = len(apps)
    by_status = Counter((r["legacy_status"] or r["status"] or "UNKNOWN") for r in apps)
    by_portal = Counter((r["portal_name"] or "DESCONHECIDO") for r in apps)
    gupy_hist = sum(1 for r in apps if r["is_gupy_historical"])
    interviews = sum(1 for r in apps if str(r["status"] or "") in ("INTERVIEW", "OFFER") or str(r["legacy_status"] or "") == "entrevista")
    next_stage = sum(1 for r in apps if str(r["status"] or "") in ("NEXT_STAGE", "INTERVIEW", "ASSESSMENT", "OFFER"))

    opps_row = db.conn.execute(
        """SELECT
             COUNT(*) AS total,
             SUM(CASE WHEN verification_status='CONFIRMADA_RECENTE' THEN 1 ELSE 0 END) AS recent_verified,
             SUM(CASE WHEN published_at IS NULL THEN 1 ELSE 0 END) AS date_unknown,
             SUM(CASE WHEN gupy_blocked=1 THEN 1 ELSE 0 END) AS gupy_blocked
           FROM opportunities WHERE is_fixture=0"""
    ).fetchone()

    runs = db.conn.execute("SELECT agent, ack_status, COUNT(*) AS n FROM handoff_runs WHERE fixture=0 GROUP BY agent, ack_status").fetchall()
    handoff_summary: dict[str, dict[str, int]] = {}
    for r in runs:
        handoff_summary.setdefault(r["agent"], {})[r["ack_status"]] = r["n"]

    return {
        "applications": {
            "total": total_apps,
            "gupy_historical_readonly": gupy_hist,
            "by_status": dict(by_status.most_common()),
            "by_portal_top10": dict(by_portal.most_common(10)),
            "interview_rate_pct": round(100.0 * interviews / total_apps, 2) if total_apps else None,
            "interview_rate_denominator": total_apps,
            "progression_count": next_stage,
            "progression_rate_pct": round(100.0 * next_stage / total_apps, 2) if total_apps else None,
        },
        "opportunities": {
            "total": opps_row["total"] or 0,
            "recent_verified": opps_row["recent_verified"] or 0,
            "date_unknown": opps_row["date_unknown"] or 0,
            "gupy_blocked": opps_row["gupy_blocked"] or 0,
        },
        "handoffs_real": handoff_summary,
        "data_note": "Sem dados reais suficientes" if total_apps == 0 and (opps_row["total"] or 0) == 0 else "Denominadores explícitos aplicados",
    }


# ---------------------------------------------------------------------------
# Fase II — Consultas e CRUD completos para Painel Privado & CLI
# ---------------------------------------------------------------------------
def search_opportunities(
    db: CareerDB,
    *,
    q: str = "",
    status: str = "",
    work_mode: str = "",
    seniority: str = "",
    include_gupy: bool = False,
    only_recent_verified: bool = False,
    only_date_unknown: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    where = ["o.is_fixture=0"]
    params: list[Any] = []
    if not include_gupy:
        where.append("o.gupy_blocked=0")
    if status:
        where.append("o.lifecycle_status=?")
        params.append(status.upper())
    if work_mode:
        where.append("o.work_mode=?")
        params.append(work_mode.upper())
    if seniority:
        where.append("lower(coalesce(o.seniority,'')) LIKE ?")
        params.append(f"%{seniority.lower()}%")
    if only_recent_verified:
        where.append("o.verification_status='CONFIRMADA_RECENTE'")
    if only_date_unknown:
        where.append("o.published_at IS NULL")
    if q.strip():
        like = f"%{q.strip().lower()}%"
        where.append("(lower(o.title) LIKE ? OR lower(coalesce(o.company_name,'')) LIKE ? OR lower(coalesce(o.location,'')) LIKE ?)")
        params.extend([like, like, like])

    wsql = " AND ".join(where)
    total = db.conn.execute(f"SELECT COUNT(*) FROM opportunities o WHERE {wsql}", tuple(params)).fetchone()[0]
    lim = max(1, min(200, int(limit)))
    off = max(0, int(offset))
    rows = db.conn.execute(
        f"""SELECT o.id, o.title, o.company_name, o.location, o.work_mode, o.seniority,
                   o.verification_status, o.lifecycle_status, o.published_at, o.first_seen_at,
                   o.last_seen_at, o.canonical_url, o.portal_name, o.gupy_blocked, o.evidence,
                   (SELECT total_score FROM match_scores ms WHERE ms.opportunity_id=o.id ORDER BY ms.id DESC LIMIT 1) AS score,
                   (SELECT priority FROM match_scores ms WHERE ms.opportunity_id=o.id ORDER BY ms.id DESC LIMIT 1) AS priority
            FROM opportunities o
            WHERE {wsql}
            ORDER BY COALESCE(score, -1) DESC, o.last_seen_at DESC
            LIMIT ? OFFSET ?""",
        tuple(params + [lim, off]),
    ).fetchall()
    return {"total": total, "limit": lim, "offset": off, "items": [dict(r) for r in rows]}


def list_companies(db: CareerDB, *, q: str = "", only_local_rn: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    where = ["1=1"]
    params: list[Any] = []
    if only_local_rn:
        where.append("o.is_local_rn=1")
    if q.strip():
        like = f"%{q.strip().lower()}%"
        where.append("(lower(o.name) LIKE ? OR lower(coalesce(o.city,'')) LIKE ? OR lower(coalesce(o.sector,'')) LIKE ?)")
        params.extend([like, like, like])
    params.append(max(1, min(300, int(limit))))
    rows = db.conn.execute(
        f"""SELECT o.*,
                   (SELECT COUNT(*) FROM opportunities op WHERE op.organisation_id=o.id AND op.is_fixture=0) AS opp_count,
                   (SELECT COUNT(*) FROM contacts c WHERE c.organisation_id=o.id) AS contact_count
            FROM organisations o
            WHERE {' AND '.join(where)}
            ORDER BY opp_count DESC, o.name ASC
            LIMIT ?""",
        tuple(params),
    ).fetchall()
    return [dict(r) for r in rows]


def upsert_company(
    db: CareerDB,
    name: str,
    *,
    sector: str | None = None,
    city: str | None = None,
    state: str | None = None,
    website_url: str | None = None,
    careers_url: str | None = None,
    is_local_rn: bool = False,
    hiring_hypothesis: str | None = None,
    evidence_notes: str | None = None,
    actor: str = "owner",
) -> dict[str, Any]:
    from .policies import canonical_url, validate_safe_url
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Nome da empresa obrigatório")
    for u in (website_url, careers_url):
        if u:
            ok, err = validate_safe_url(u)
            if not ok:
                raise ValueError(f"URL inválida: {err}")
    norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9áéíóúâêôãõç ]+", "", clean_name.lower())).strip()
    org_id = stable_id("org", norm)
    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT INTO organisations(
                id, name, norm_name, sector, city, state, website_url, careers_url,
                is_local_rn, hiring_hypothesis, evidence_notes, first_seen_at, last_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(norm_name) DO UPDATE SET
                sector=COALESCE(excluded.sector, sector),
                city=COALESCE(excluded.city, city),
                state=COALESCE(excluded.state, state),
                website_url=COALESCE(excluded.website_url, website_url),
                careers_url=COALESCE(excluded.careers_url, careers_url),
                is_local_rn=MAX(is_local_rn, excluded.is_local_rn),
                hiring_hypothesis=COALESCE(excluded.hiring_hypothesis, hiring_hypothesis),
                evidence_notes=COALESCE(excluded.evidence_notes, evidence_notes),
                last_verified_at=excluded.last_verified_at,
                updated_at=excluded.updated_at""",
            (
                org_id, clean_name[:250], norm, sector, city, state,
                canonical_url(website_url), canonical_url(careers_url),
                1 if is_local_rn else 0, hiring_hypothesis, evidence_notes,
                now, now, now, now,
            ),
        )
        db._audit_in_tx(actor, "company.upsert", "organisation", org_id, {"name": clean_name}, False, now)
    return dict(db.conn.execute("SELECT * FROM organisations WHERE norm_name=?", (norm,)).fetchone())


def list_contacts(db: CareerDB, *, organisation_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    where = ["organisation_id=?"] if organisation_id else ["1=1"]
    params: list[Any] = [organisation_id] if organisation_id else []
    params.append(max(1, min(300, int(limit))))
    rows = db.conn.execute(
        f"SELECT * FROM contacts WHERE {' AND '.join(where)} ORDER BY opt_out ASC, name ASC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [dict(r) for r in rows]


def add_contact(
    db: CareerDB,
    name: str,
    contact_type: str,
    source: str,
    *,
    organisation_id: str | None = None,
    role: str | None = None,
    channel: str | None = None,
    public_url: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    from .policies import validate_safe_url
    if public_url:
        ok, err = validate_safe_url(public_url)
        if not ok:
            raise ValueError(f"URL inválida: {err}")
    cid = stable_id("ct", name, source, organisation_id or "")
    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT OR IGNORE INTO contacts(
                id, organisation_id, name, role, contact_type, channel, public_url,
                source, permission_status, opt_out, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PUBLIC_READONLY', 0, ?, ?, ?)""",
            (cid, organisation_id, name.strip()[:200], role, contact_type[:60], channel, public_url, source[:200], notes, now, now),
        )
    return dict(db.conn.execute("SELECT * FROM contacts WHERE id=?", (cid,)).fetchone())


def list_applications_kanban(db: CareerDB, *, include_gupy_historical: bool = True, limit: int = 300) -> dict[str, Any]:
    clause = "" if include_gupy_historical else "AND is_gupy_historical=0"
    rows = db.conn.execute(
        f"""SELECT id, opportunity_id, company_name, role_title, portal_name, application_url,
                   status, legacy_status, is_gupy_historical, readonly_historical, receipt_ref,
                   submitted_at, applied_date_raw, ats_summary_json, origin
            FROM applications WHERE is_fixture=0 {clause}
            ORDER BY COALESCE(submitted_at, created_at) DESC LIMIT ?""",
        (max(1, min(1000, int(limit))),),
    ).fetchall()
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        item = dict(r)
        st = item["status"] or "UNKNOWN"
        buckets.setdefault(st, []).append(item)
    return {"total": len(rows), "columns": buckets}


def list_application_timeline(db: CareerDB, application_id: str) -> list[dict[str, Any]]:
    rows = db.conn.execute(
        "SELECT * FROM application_events WHERE application_id=? ORDER BY occurred_at DESC, id DESC",
        (application_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def prepare_followup_draft(db: CareerDB, application_id: str, message_text: str) -> dict[str, Any]:
    app = db.conn.execute("SELECT * FROM applications WHERE id=?", (application_id,)).fetchone()
    if not app:
        raise ValueError(f"Candidatura não encontrada: {application_id}")
    if app["readonly_historical"]:
        raise ValueError("BLOQUEIO: candidatura histórica Gupy é read-only")
    pkg = {"application_id": application_id, "company": app["company_name"], "role": app["role_title"], "draft_message": message_text[:2000]}
    pkg_json = json.dumps(pkg, ensure_ascii=False, sort_keys=True)
    pkg_hash = hashlib.sha256(pkg_json.encode("utf-8")).hexdigest()
    apr_id = stable_id("apr", "followup", application_id, pkg_hash[:10])
    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT OR IGNORE INTO approvals(
                id, action_type, application_id, opportunity_id, payload_hash, package_json, status, requested_at
            ) VALUES (?, 'FOLLOWUP_MESSAGE', ?, ?, ?, ?, 'WAIT_APPROVAL', ?)""",
            (apr_id, application_id, app["opportunity_id"], pkg_hash, pkg_json, now),
        )
    return {"approval_id": apr_id, "status": "WAIT_APPROVAL", "payload_hash": pkg_hash}


def add_cv_fact(
    db: CareerDB,
    section: str,
    statement: str,
    provenance: str,
    *,
    experience_key: str | None = None,
    tags: list[str] | None = None,
    period_start: str | None = None,
    period_end: str | None = None,
) -> dict[str, Any]:
    if not statement.strip() or not provenance.strip():
        raise ValueError("Fato e proveniência são obrigatórios")
    fid = stable_id("fact", section, experience_key or "", statement[:120])
    now = now_utc_iso()
    with db.tx():
        db.conn.execute(
            """INSERT OR IGNORE INTO verified_cv_facts(
                id, section, experience_key, statement, tags_json, provenance, verified, period_start, period_end, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
            (fid, section.strip(), experience_key, statement.strip(), json.dumps(tags or [], ensure_ascii=False), provenance.strip(), period_start, period_end, now),
        )
    return dict(db.conn.execute("SELECT * FROM verified_cv_facts WHERE id=?", (fid,)).fetchone())


def list_cv_facts(db: CareerDB) -> list[dict[str, Any]]:
    rows = db.conn.execute("SELECT * FROM verified_cv_facts ORDER BY section, experience_key, created_at").fetchall()
    return [dict(r) for r in rows]


def save_cv_version(
    db: CareerDB,
    version_label: str,
    markdown_text: str,
    *,
    opportunity_id: str | None = None,
    ats_pct: float | None = None,
) -> dict[str, Any]:
    sha = hashlib.sha256(markdown_text.encode("utf-8")).hexdigest()
    art_id = stable_id("cv", version_label, sha[:12])
    now = now_utc_iso()
    meta = {"markdown": markdown_text, "ats_pct": ats_pct, "label": version_label, "has_summary": False}
    with db.tx():
        db.conn.execute(
            """INSERT OR IGNORE INTO artifacts(
                id, kind, opportunity_id, sha256, version, metadata_json, approval_status, created_at
            ) VALUES (?, 'RESUME_MARKDOWN', ?, ?, ?, ?, 'DRAFT', ?)""",
            (art_id, opportunity_id, sha, version_label[:80], json.dumps(meta, ensure_ascii=False), now),
        )
    return {"artifact_id": art_id, "version": version_label, "sha256": sha, "approval_status": "DRAFT"}


def list_cv_versions(db: CareerDB) -> list[dict[str, Any]]:
    rows = db.conn.execute(
        "SELECT id, opportunity_id, sha256, version, approval_status, metadata_json, created_at FROM artifacts WHERE kind='RESUME_MARKDOWN' ORDER BY created_at DESC"
    ).fetchall()
    out = []
    for r in rows:
        meta = json.loads(r["metadata_json"] or "{}")
        out.append({
            "id": r["id"], "version": r["version"], "sha256": r["sha256"],
            "opportunity_id": r["opportunity_id"], "approval_status": r["approval_status"],
            "ats_pct": meta.get("ats_pct"), "created_at": r["created_at"],
        })
    return out


def diff_cv_versions(db: CareerDB, artifact_id_a: str, artifact_id_b: str) -> dict[str, Any]:
    import difflib
    ra = db.conn.execute("SELECT version, metadata_json FROM artifacts WHERE id=? AND kind='RESUME_MARKDOWN'", (artifact_id_a,)).fetchone()
    rb = db.conn.execute("SELECT version, metadata_json FROM artifacts WHERE id=? AND kind='RESUME_MARKDOWN'", (artifact_id_b,)).fetchone()
    if not ra or not rb:
        raise ValueError("Versão(ões) de currículo não encontrada(s)")
    ma = json.loads(ra["metadata_json"] or "{}").get("markdown", "").splitlines(keepends=True)
    mb = json.loads(rb["metadata_json"] or "{}").get("markdown", "").splitlines(keepends=True)
    diff = "".join(difflib.unified_diff(ma, mb, fromfile=ra["version"] or artifact_id_a, tofile=rb["version"] or artifact_id_b))
    return {"from": artifact_id_a, "to": artifact_id_b, "unified_diff": diff}


def list_interview_kits(db: CareerDB, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.conn.execute(
        "SELECT id, opportunity_id, application_id, company_name, role_title, kit_json, updated_at FROM interview_kits ORDER BY updated_at DESC LIMIT ?",
        (max(1, min(100, int(limit))),),
    ).fetchall()
    return [{**dict(r), "kit": json.loads(r["kit_json"] or "{}")} for r in rows]


def compute_analytics_detailed(db: CareerDB) -> dict[str, Any]:
    base = compute_analytics(db)
    # Cobertura Natal/RN
    rn_opps = db.conn.execute(
        "SELECT COUNT(*) FROM opportunities WHERE is_fixture=0 AND (lower(coalesce(location,'')) LIKE '%natal%' OR lower(coalesce(location,'')) LIKE '%parnamirim%' OR lower(coalesce(location,'')) LIKE '%rn%')"
    ).fetchone()[0]
    by_company = db.conn.execute(
        "SELECT coalesce(company_name, 'DESCONHECIDA') AS company, COUNT(*) AS n FROM applications WHERE is_fixture=0 GROUP BY company ORDER BY n DESC LIMIT 10"
    ).fetchall()
    by_week = db.conn.execute(
        """SELECT strftime('%Y-W%W', coalesce(submitted_at, created_at)) AS week, COUNT(*) AS n
           FROM applications WHERE is_fixture=0 GROUP BY week ORDER BY week DESC LIMIT 12"""
    ).fetchall()
    failures = db.conn.execute(
        "SELECT coalesce(error_category, 'UNSPECIFIED') AS cat, COUNT(*) AS n FROM dead_letter_jobs GROUP BY cat"
    ).fetchall()
    return {
        **base,
        "natal_rn_coverage": rn_opps,
        "top_companies": {r["company"]: r["n"] for r in by_company},
        "weekly_applications": [{"week": r["week"], "count": r["n"]} for r in reversed(by_week)],
        "dlq_failures_by_category": {r["cat"]: r["n"] for r in failures},
    }


# ---------------------------------------------------------------------------
# Fase III — Importador genérico de CV Markdown + Relatório Executivo
# ---------------------------------------------------------------------------
def import_cv_from_markdown(
    db: CareerDB,
    md_path: str | Path,
    *,
    provenance: str = "cv_base_privado",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Importa bullets estruturados (## Seção / ### Subseção / - Bullet) sem inventar fatos."""
    text = Path(md_path).read_text(encoding="utf-8")
    sec: str | None = None
    sub: str | None = None
    parsed: list[tuple[str, str | None, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            sec = line[3:].strip()
            sub = None
        elif line.startswith("### "):
            sub = line[4:].strip()
        elif line.startswith(("- ", "* ")) and sec:
            stmt = line[2:].strip()
            if stmt:
                parsed.append((sec, sub, stmt))

    inserted = 0
    skipped = 0
    now = now_utc_iso()
    if not dry_run:
        with db.tx():
            for s, sb, stmt in parsed:
                fid = stable_id("fact", s, sb or "", stmt[:120])
                cur = db.conn.execute(
                    """INSERT OR IGNORE INTO verified_cv_facts(
                        id, section, experience_key, statement, tags_json, provenance, verified, created_at
                    ) VALUES (?, ?, ?, ?, '[]', ?, 1, ?)""",
                    (fid, s, sb, stmt, provenance, now),
                )
                if cur.rowcount:
                    inserted += 1
                else:
                    skipped += 1
            db._audit_in_tx("owner", "cv_facts.import_md", "verified_cv_facts", Path(md_path).name,
                              {"parsed": len(parsed), "inserted": inserted, "skipped": skipped}, False, now)
    else:
        inserted = len(parsed)

    # Contagem por experiência para apontar lacunas (<15 bullets) sem inventar
    exp_counts: Counter[str] = Counter(sb for s, sb, _ in parsed if "EXPERIÊNCIA" in s.upper() and sb)
    gaps = [
        {"experience_key": ek, "bullets": cnt, "gap_to_15": max(0, 15 - cnt)}
        for ek, cnt in sorted(exp_counts.items())
        if cnt < 15
    ]
    return {
        "dry_run": dry_run,
        "parsed": len(parsed),
        "inserted": inserted,
        "skipped": skipped,
        "experience_counts": dict(exp_counts),
        "gaps_to_15_bullets": gaps,
    }


def executive_report(db: CareerDB, *, period: str = "daily") -> dict[str, Any]:
    """Relatório executivo diário ou semanal (qualidade, conversão, recursos e próximas ações)."""
    from datetime import timedelta
    days = 7 if period == "weekly" else 1
    cutoff = (now_utc() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    an = compute_analytics_detailed(db)

    new_opps = db.conn.execute("SELECT COUNT(*) FROM opportunities WHERE is_fixture=0 AND first_seen_at >= ?", (cutoff,)).fetchone()[0]
    new_verified = db.conn.execute(
        "SELECT COUNT(*) FROM opportunities WHERE is_fixture=0 AND verification_status='CONFIRMADA_RECENTE' AND first_seen_at >= ?",
        (cutoff,),
    ).fetchone()[0]
    new_apps = db.conn.execute("SELECT COUNT(*) FROM applications WHERE is_fixture=0 AND created_at >= ?", (cutoff,)).fetchone()[0]
    handoffs_period = db.conn.execute(
        "SELECT agent, ack_status, COUNT(*) AS n FROM handoff_runs WHERE fixture=0 AND received_at >= ? GROUP BY agent, ack_status",
        (cutoff,),
    ).fetchall()
    pending_approvals = db.conn.execute("SELECT COUNT(*) FROM approvals WHERE status='WAIT_APPROVAL'").fetchone()[0]
    open_deadlines = db.conn.execute("SELECT COUNT(*) FROM deadlines WHERE status='OPEN'").fetchone()[0]
    open_tasks = db.conn.execute("SELECT id, title, priority, owner_agent FROM tasks WHERE status='OPEN' ORDER BY priority ASC LIMIT 5").fetchall()
    dlq_open = db.conn.execute("SELECT COUNT(*) FROM dead_letter_jobs WHERE resolved_at IS NULL").fetchone()[0]
    orgs_total = db.conn.execute("SELECT COUNT(*) FROM organisations").fetchone()[0]
    orgs_local = db.conn.execute("SELECT COUNT(*) FROM organisations WHERE is_local_rn=1").fetchone()[0]

    return {
        "schema": "CAREER_OS_EXECUTIVE_REPORT_v1",
        "period": period,
        "window_days": days,
        "generated_at_utc": now_utc_iso(),
        "operation_mode": db.get_config("operation_mode", "shadow"),
        "metrics": {
            "new_opportunities_period": new_opps,
            "new_verified_recent_period": new_verified,
            "new_applications_period": new_apps,
            "applications_total": an["applications"]["total"],
            "gupy_historical_readonly": an["applications"]["gupy_historical_readonly"],
            "interview_rate_pct": an["applications"]["interview_rate_pct"],
            "interview_rate_denominator": an["applications"]["interview_rate_denominator"],
            "natal_rn_opportunities": an["natal_rn_coverage"],
            "organisations_total": orgs_total,
            "organisations_local_rn": orgs_local,
            "pending_approvals": pending_approvals,
            "open_deadlines": open_deadlines,
            "dlq_open": dlq_open,
        },
        "handoffs_period": [dict(r) for r in handoffs_period],
        "top_next_actions": [dict(r) for r in open_tasks],
        "quality_note": "Métricas priorizam qualidade, verificação e entrevistas — não volume bruto.",
    }


# ---------------------------------------------------------------------------
# Fase IV — Career Intelligence Engine, Radar Empresarial RN & Briefing Hoje
# ---------------------------------------------------------------------------
def career_intelligence_ranking(db: CareerDB, *, limit: int = 25, only_natal: bool = False) -> dict[str, Any]:
    """Ranqueia oportunidades elegíveis (excluindo Gupy e encerradas) com explicação critério a critério."""
    where = ["is_fixture=0", "gupy_blocked=0", "lifecycle_status NOT IN ('CLOSED','BLOCKED','BLOCKED_GUPY','EXPIRED','FILTERED')"]
    params: list[Any] = []
    if only_natal:
        where.append("(lower(coalesce(location,'')) LIKE '%natal%' OR lower(coalesce(location,'')) LIKE '%parnamirim%' OR lower(coalesce(location,'')) LIKE '%rn%')")
    rows = db.conn.execute(
        f"SELECT * FROM opportunities WHERE {' AND '.join(where)} ORDER BY last_seen_at DESC LIMIT 200",
        tuple(params),
    ).fetchall()
    ranked: list[dict[str, Any]] = []
    for r in rows:
        opp = dict(r)
        sc = score_opportunity(db, opp, persist=False)
        if not sc["eligible"]:
            continue
        ranked.append({
            "id": opp["id"],
            "title": opp["title"],
            "company_name": opp["company_name"],
            "location": opp["location"],
            "work_mode": opp["work_mode"],
            "verification_status": opp["verification_status"],
            "published_at": opp["published_at"],
            "canonical_url": opp["canonical_url"],
            "score": sc["total_score"],
            "priority": sc["priority"],
            "recency_bucket": sc["recency_bucket"],
            "review_required": sc["review_required"],
            "review_flags": sc["review_flags"],
            "breakdown": sc["breakdown"],
            "confidence_label": "CONFIRMADA" if opp["verification_status"].startswith("CONFIRMADA") else "HIPOTESE_LEAD",
        })
    ranked.sort(key=lambda x: (x["score"], 1 if x["confidence_label"] == "CONFIRMADA" else 0), reverse=True)
    return {
        "evaluated": len(rows),
        "eligible_count": len(ranked),
        "items": ranked[:max(1, min(100, int(limit)))],
        "note": "Scores explicados por critério; não representam probabilidade de contratação.",
    }


def companies_radar(db: CareerDB) -> dict[str, Any]:
    """Separa explicitamente empresas verificadas de Natal/RM, remotas e sem local confirmado.
    Nunca trata automaticamente organizações importadas como empresas locais de Natal.
    """
    rows = db.conn.execute(
        """SELECT o.id, o.name, o.city, o.state, o.sector, o.website_url, o.careers_url,
                  o.is_local_rn, o.hiring_hypothesis, o.last_verified_at,
                  (SELECT COUNT(*) FROM opportunities op WHERE op.organisation_id=o.id AND op.is_fixture=0) AS opp_count,
                  (SELECT COUNT(*) FROM opportunities op WHERE op.organisation_id=o.id AND op.is_fixture=0 AND op.verification_status='CONFIRMADA_RECENTE') AS recent_count
           FROM organisations o"""
    ).fetchall()
    buckets: dict[str, list[dict[str, Any]]] = {
        "natal_verificada": [],
        "rm_verificada": [],
        "remota_nacional": [],
        "sem_local_confirmado": [],
    }
    with_careers = 0
    with_recent = 0
    for r in rows:
        item = dict(r)
        if item["careers_url"]:
            with_careers += 1
        if item["recent_count"] > 0:
            with_recent += 1
        city = str(item["city"] or "").lower()
        state = str(item["state"] or "").lower()
        if item["is_local_rn"] and ("natal" in city or not city):
            buckets["natal_verificada"].append(item)
        elif item["is_local_rn"] or any(c in city for c in ("parnamirim", "macaiba", "macaíba", "sao goncalo", "são gonçalo", "extremoz")):
            buckets["rm_verificada"].append(item)
        elif state and state != "rn":
            buckets["remota_nacional"].append(item)
        else:
            buckets["sem_local_confirmado"].append(item)
    return {
        "total": len(rows),
        "counts": {k: len(v) for k, v in buckets.items()},
        "with_careers_url": with_careers,
        "with_recent_opportunities": with_recent,
        "buckets": {k: sorted(v, key=lambda x: (-x["recent_count"], -x["opp_count"], x["name"]))[:50] for k, v in buckets.items()},
        "note": "Organizações sem cidade/estado verificados permanecem em 'sem_local_confirmado'.",
    }


def today_briefing(db: CareerDB) -> dict[str, Any]:
    """Responde objetivamente às 9 perguntas da tela Hoje."""
    from .orchestrator import check_health_anomalies
    an = compute_analytics_detailed(db)
    rank = career_intelligence_ranking(db, limit=5)
    rank_natal = career_intelligence_ranking(db, limit=5, only_natal=True)
    wd = check_health_anomalies(db)
    pending_approvals = [
        dict(r) for r in db.conn.execute(
            "SELECT id, action_type, opportunity_id, payload_hash, requested_at FROM approvals WHERE status='WAIT_APPROVAL' ORDER BY requested_at ASC LIMIT 5"
        ).fetchall()
    ]
    open_deadlines = [
        dict(r) for r in db.conn.execute(
            "SELECT id, kind, title, due_at FROM deadlines WHERE status='OPEN' ORDER BY due_at ASC LIMIT 5"
        ).fetchall()
    ]
    upcoming_interviews = [
        dict(r) for r in db.conn.execute(
            "SELECT id, stage, scheduled_at, location_or_mode, status FROM interviews WHERE status='SCHEDULED' ORDER BY scheduled_at ASC LIMIT 5"
        ).fetchall()
    ]
    active_processes = db.conn.execute(
        "SELECT COUNT(*) FROM applications WHERE is_fixture=0 AND status IN ('IN_REVIEW','NEXT_STAGE','INTERVIEW','ASSESSMENT')"
    ).fetchone()[0]
    agents = [
        dict(r) for r in db.conn.execute(
            "SELECT agent_id, status, last_delivery_at, last_error FROM agent_status ORDER BY agent_id"
        ).fetchall()
    ]
    next_action = (
        f"Revisar {len(pending_approvals)} aprovação(ões) WAIT_APPROVAL"
        if pending_approvals
        else (
            f"Verificar {len(upcoming_interviews)} entrevista(s) agendada(s)"
            if upcoming_interviews
            else (
                "Ativar entregas reais de MUSE, BRIAN e GEMINI_03 (G6 pendente)"
                if not any(a["status"] == "ENTREGA COMPROVADA" for a in agents if a["agent_id"] in ("MUSE", "BRIAN", "GEMINI_03"))
                else "Revisar top oportunidades elegíveis no Radar"
            )
        )
    )
    return {
        "what_to_do_today": pending_approvals,
        "new_verified_opportunities": an["opportunities"]["recent_verified"],
        "priority_opportunities": rank["items"],
        "natal_priority_opportunities": rank_natal["items"],
        "active_processes_count": active_processes,
        "applications_summary": an["applications"],
        "upcoming_interviews": upcoming_interviews,
        "open_deadlines": open_deadlines,
        "agents": agents,
        "health": wd,
        "next_action": next_action,
    }
