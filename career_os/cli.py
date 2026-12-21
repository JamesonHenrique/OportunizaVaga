"""CLI principal do OportunizaVaga Career OS (`career ...`).

Toda operação mutadora suporta `--dry-run`, registra em `audit_events` e produz saída legível (ou `--json`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .db import CareerDB
from .departments import (
    add_cv_fact,
    approve_action,
    build_interview_kit,
    career_intelligence_ranking,
    companies_radar,
    compute_analytics_detailed,
    diff_cv_versions,
    executive_report,
    import_cv_from_markdown,
    list_companies,
    list_cv_versions,
    prepare_application_package,
    render_resume_markdown,
    save_cv_version,
    score_opportunity,
    search_opportunities,
    set_contact_opt_out,
    today_briefing,
    upsert_company,
)
from .notifier import send_notification, telegram_status
from .handoff import export_agent_feedback, import_handoff, list_handoff_history, preview_handoff, reprocess_handoff_record
from .importer import import_legacy_state, reconcile
from .inbox import process_inbox
from .orchestrator import (
    check_health_anomalies,
    doctor,
    enqueue_job,
    get_budget_summary,
    get_observability_metrics,
    list_dlq,
    queue_status,
    recover_expired_leases,
    replay_dlq,
    schedule_tick,
    startup_recover,
)
from .policies import to_fortaleza

DEFAULT_DB = os.environ.get("CAREER_OS_DB") or str(Path.home() / ".local" / "share" / "oportunizavaga" / "career_os.sqlite3")


def _out(obj: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
        return
    if isinstance(obj, dict):
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        print(obj)


def _export_digest(db: CareerDB) -> dict[str, Any]:
    an = compute_analytics(db)
    pending = db.conn.execute(
        "SELECT id, action_type, opportunity_id, payload_hash, requested_at FROM approvals WHERE status='WAIT_APPROVAL' ORDER BY requested_at ASC LIMIT 5"
    ).fetchall()
    tasks = db.conn.execute(
        "SELECT id, kind, title, priority, status, due_at FROM tasks WHERE status='OPEN' ORDER BY priority ASC, created_at ASC LIMIT 5"
    ).fetchall()
    agents = db.conn.execute(
        "SELECT agent_id, status, last_delivery_at FROM agent_status ORDER BY agent_id"
    ).fetchall()
    return {
        "timezone": "America/Fortaleza",
        "operation_mode": db.get_config("operation_mode", "shadow"),
        "global_pause": bool(db.get_config("global_pause", False)),
        "top_decisions_wait_approval": [
            {**dict(r), "requested_at_local": to_fortaleza(r["requested_at"])} for r in pending
        ],
        "top_open_tasks": [dict(r) for r in tasks],
        "agents": [
            {**dict(r), "last_delivery_local": to_fortaleza(r["last_delivery_at"])} for r in agents
        ],
        "analytics": an,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="career", description="OportunizaVaga Career OS CLI")
    p.add_argument("--db", default=DEFAULT_DB, help=f"Caminho do SQLite (padrão: {DEFAULT_DB})")
    p.add_argument("--json", action="store_true", help="Saída em JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Inicializa banco SQLite e migrations")
    sub.add_parser("doctor", help="Diagnóstico de integridade, agentes, filas e políticas")

    p_il = sub.add_parser("import-legacy", help="Importa aplicadas.json e fila legada de forma idempotente")
    p_il.add_argument("--aplicadas", required=True)
    p_il.add_argument("--vagas-fila", default=None)
    p_il.add_argument("--state-dir", default=None)
    p_il.add_argument("--dry-run", action="store_true")

    p_ih = sub.add_parser("import-handoff", help="Importa handoff v1 (JSON/CSV/Markdown)")
    p_ih.add_argument("--file", required=True)
    p_ih.add_argument("--format", default="auto", choices=("auto", "json", "csv", "markdown"))
    p_ih.add_argument("--allow-fixtures", action="store_true", help="Somente para DB de teste")
    p_ih.add_argument("--dry-run", action="store_true")

    p_rec = sub.add_parser("reconcile", help="Reconcilia JSON legado vs SQLite (shadow dual-read)")
    p_rec.add_argument("--aplicadas", required=True)
    p_rec.add_argument("--vagas-fila", default=None)

    p_opp = sub.add_parser("opportunities", help="Operações em oportunidades")
    opp_sub = p_opp.add_subparsers(dest="opp_cmd", required=True)
    p_ol = opp_sub.add_parser("list", help="Lista oportunidades")
    p_ol.add_argument("--limit", type=int, default=20)
    p_ol.add_argument("--status", default=None)
    p_ol.add_argument("--include-gupy", action="store_true")
    p_os = opp_sub.add_parser("score", help="Pontua uma oportunidade com regras eliminatórias")
    p_os.add_argument("--id", required=True)
    p_os.add_argument("--persist", action="store_true")

    p_sch = sub.add_parser("schedule", help="Orquestração leve")
    sch_sub = p_sch.add_subparsers(dest="sch_cmd", required=True)
    p_tick = sch_sub.add_parser("tick", help="Executa tick determinístico leve")
    p_tick.add_argument("--dry-run", action="store_true")

    p_q = sub.add_parser("queue", help="Fila durável de jobs")
    q_sub = p_q.add_subparsers(dest="q_cmd", required=True)
    q_sub.add_parser("status", help="Mostra resumo da fila")
    q_sub.add_parser("recover", help="Recupera leases expirados")
    p_qe = q_sub.add_parser("enqueue", help="Enfileira job idempotente")
    p_qe.add_argument("--kind", required=True)
    p_qe.add_argument("--key", required=True)
    p_qe.add_argument("--heavy", action="store_true")
    p_qe.add_argument("--priority", type=int, default=50)

    p_ap = sub.add_parser("approve", help="Aprova pacote WAIT_APPROVAL com verificação de hash")
    p_ap.add_argument("--id", required=True)
    p_ap.add_argument("--hash", default=None)
    p_ap.add_argument("--note", default="")
    p_ap.add_argument("--dry-run", action="store_true")

    p_pkg = sub.add_parser("prepare-package", help="Prepara pacote WAIT_APPROVAL (sem envio)")
    p_pkg.add_argument("--opportunity-id", required=True)
    p_pkg.add_argument("--channel-id", default=None)
    p_pkg.add_argument("--dry-run", action="store_true")

    sub.add_parser("export-digest", help="Exporta digest curto (até 5 ações) para coordenador/titular")
    sub.add_parser("analytics", help="Métricas com denominadores explícitos")

    p_res = sub.add_parser("resume", help="Resume Studio factual")
    res_sub = p_res.add_subparsers(dest="res_cmd", required=True)
    p_rr = res_sub.add_parser("render", help="Renderiza CV factual sem resumo")
    p_rr.add_argument("--keywords", default="", help="Palavras-chave separadas por vírgula")
    p_rr.add_argument("--out", default=None)

    p_bk = sub.add_parser("backup", help="Backup atômico do SQLite")
    p_bk.add_argument("--dest", required=True)

    p_rv = sub.add_parser("restore-verify", help="Verifica restore do backup em diretório isolado")
    p_rv.add_argument("--file", required=True)

    p_pause = sub.add_parser("pause", help="Ativa kill switch global")
    p_pause.add_argument("--dry-run", action="store_true")

    p_unpause = sub.add_parser("resume-ops", help="Desativa kill switch global")
    p_unpause.add_argument("--dry-run", action="store_true")

    p_ct = sub.add_parser("contacts", help="Contatos profissionais públicos")
    ct_sub = p_ct.add_subparsers(dest="ct_cmd", required=True)
    p_co = ct_sub.add_parser("opt-out", help="Registra opt-out de contato")
    p_co.add_argument("--id", required=True)

    p_ik = sub.add_parser("interview", help="Interview Lab")
    ik_sub = p_ik.add_subparsers(dest="ik_cmd", required=True)
    p_iki = ik_sub.add_parser("kit", help="Gera kit factual de entrevista")
    p_iki.add_argument("--company", required=True)
    p_iki.add_argument("--role", required=True)

    # Fase II — Agent Gateway, DLQ, Observabilidade, Startup Recover, Empresas, Fatos, Serve
    p_hg = sub.add_parser("handoff", help="Agent Gateway v1 (preview, histórico, feedback, reprocess)")
    hg_sub = p_hg.add_subparsers(dest="hg_cmd", required=True)
    p_hp = hg_sub.add_parser("preview", help="Valida e simula importação sem gravar")
    p_hp.add_argument("--file", required=True)
    p_hp.add_argument("--format", default="auto", choices=("auto", "json", "csv", "markdown"))
    p_hh = hg_sub.add_parser("history", help="Lista histórico de importações")
    p_hh.add_argument("--agent", default=None)
    p_hf = hg_sub.add_parser("feedback", help="Exporta feedback sanitizado para o agente")
    p_hf.add_argument("--agent", required=True, choices=("MUSE", "BRIAN", "GEMINI_03", "MX_1"))
    p_hr = hg_sub.add_parser("reprocess", help="Registra revisão segura de registro quarentenado/rejeitado")
    p_hr.add_argument("--id", required=True)
    p_hr.add_argument("--note", default="")

    p_dlq = sub.add_parser("dlq", help="Dead-Letter Queue")
    dlq_sub = p_dlq.add_subparsers(dest="dlq_cmd", required=True)
    dlq_sub.add_parser("list", help="Lista itens abertos na DLQ")
    p_dr = dlq_sub.add_parser("replay", help="Reenfileira job interno da DLQ (bloqueia external_action)")
    p_dr.add_argument("--id", required=True)
    p_dr.add_argument("--dry-run", action="store_true")

    sub.add_parser("startup-recover", help="Recuperação pós-reboot (leases + retenção)")
    sub.add_parser("observability", help="Métricas de fila, DLQ, cache, circuitos e budget")
    sub.add_parser("budget", help="Resumo de orçamento e tokens")

    p_ret = sub.add_parser("retention", help="Aplica política de retenção mínima")
    p_ret.add_argument("--audit-days", type=int, default=180)
    p_ret.add_argument("--dry-run", action="store_true")

    p_srv = sub.add_parser("serve", help="Inicia painel privado HTTP local/Tailscale")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8787)
    p_srv.add_argument("--allowed-origins", default="", help="Hostnames extras permitidos para CSRF (ex: mx.tail.ts.net)")

    p_inb = sub.add_parser("inbox", help="Caixa de entrada privada Nível 1")
    inb_sub = p_inb.add_subparsers(dest="inb_cmd", required=True)
    p_ip = inb_sub.add_parser("process", help="Processa arquivos em inbox/pending/")
    p_ip.add_argument("--base-dir", default=None)
    p_ip.add_argument("--dry-run", action="store_true")
    p_ip.add_argument("--allow-fixtures", action="store_true")

    p_icv = sub.add_parser("import-cv-md", help="Importa bullets verificados de CV Markdown privado")
    p_icv.add_argument("--file", required=True)
    p_icv.add_argument("--provenance", default="cv_base_privado")
    p_icv.add_argument("--dry-run", action="store_true")

    p_rep = sub.add_parser("report", help="Relatório executivo diário/semanal")
    p_rep.add_argument("--period", default="daily", choices=("daily", "weekly"))

    sub.add_parser("watchdog", help="Detecta anomalias reais além de heartbeat")

    p_nt = sub.add_parser("notify", help="Notificador Telegram isolado do Career OS")
    nt_sub = p_nt.add_subparsers(dest="nt_cmd", required=True)
    nt_sub.add_parser("status", help="Status da configuração Telegram (sem exibir segredos)")
    p_nts = nt_sub.add_parser("send", help="Envia alerta operacional redigido com dedup/rate-limit")
    p_nts.add_argument("--message", required=True)
    p_nts.add_argument("--category", default="OPERATIONS")
    p_nts.add_argument("--urgency", default="INFO", choices=("INFO", "WARN", "CRITICAL"))
    p_nts.add_argument("--dry-run", action="store_true")

    p_int = sub.add_parser("intelligence", help="Career Intelligence Engine")
    int_sub = p_int.add_subparsers(dest="int_cmd", required=True)
    p_ir = int_sub.add_parser("rank", help="Ranking explicado de oportunidades elegíveis")
    p_ir.add_argument("--natal", action="store_true")
    p_ir.add_argument("--limit", type=int, default=20)

    p_comp = sub.add_parser("companies", help="Banco de empresas")
    comp_sub = p_comp.add_subparsers(dest="comp_cmd", required=True)
    p_cl = comp_sub.add_parser("list", help="Lista empresas")
    p_cl.add_argument("--local", action="store_true")
    comp_sub.add_parser("radar", help="Radar de empresas separado por localização comprovada")
    p_cu = comp_sub.add_parser("add", help="Cadastra/atualiza empresa")
    p_cu.add_argument("--name", required=True)
    p_cu.add_argument("--city", default=None)
    p_cu.add_argument("--sector", default=None)
    p_cu.add_argument("--careers-url", default=None)
    p_cu.add_argument("--local", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "restore-verify":
        res = CareerDB.restore_verify(args.file)
        _out(res, args.json)
        return 0 if res.get("ok") else 1

    with CareerDB(args.db) as db:
        db.migrate()
        if args.cmd == "init":
            _out({"ok": True, "db_path": str(db.path), "integrity": db.integrity_check()}, args.json)
            return 0
        if args.cmd == "doctor":
            res = doctor(db)
            _out(res, args.json)
            return 0 if res.get("ok") else 1
        if args.cmd == "import-legacy":
            res = import_legacy_state(
                db, args.aplicadas, vagas_fila_path=args.vagas_fila,
                state_dir=args.state_dir, dry_run=args.dry_run,
            )
            _out(res, args.json)
            return 0
        if args.cmd == "import-handoff":
            raw = Path(args.file).read_text(encoding="utf-8")
            res = import_handoff(
                db, raw, fmt=args.format, allow_fixtures=args.allow_fixtures, dry_run=args.dry_run
            )
            _out(res, args.json)
            return 0 if res.get("ack_status") in ("ACCEPTED", "DUPLICATE", "PARTIAL") else 2
        if args.cmd == "reconcile":
            res = reconcile(db, args.aplicadas, vagas_fila_path=args.vagas_fila)
            _out(res, args.json)
            return 0 if res.get("ok") else 1
        if args.cmd == "opportunities":
            if args.opp_cmd == "list":
                where = ["is_fixture=0"]
                params: list[Any] = []
                if not args.include_gupy:
                    where.append("gupy_blocked=0")
                if args.status:
                    where.append("lifecycle_status=?")
                    params.append(args.status)
                params.append(args.limit)
                rows = db.conn.execute(
                    f"""SELECT id, title, company_name, location, work_mode, verification_status,
                               lifecycle_status, published_at, canonical_url, gupy_blocked
                        FROM opportunities WHERE {' AND '.join(where)}
                        ORDER BY last_seen_at DESC LIMIT ?""",
                    tuple(params),
                ).fetchall()
                _out({"count": len(rows), "items": [dict(r) for r in rows]}, args.json)
                return 0
            if args.opp_cmd == "score":
                row = db.conn.execute("SELECT * FROM opportunities WHERE id=?", (args.id,)).fetchone()
                if not row:
                    _out({"error": f"oportunidade não encontrada: {args.id}"}, args.json)
                    return 1
                _out(score_opportunity(db, dict(row), persist=args.persist), args.json)
                return 0
        if args.cmd == "schedule" and args.sch_cmd == "tick":
            _out(schedule_tick(db, dry_run=args.dry_run), args.json)
            return 0
        if args.cmd == "queue":
            if args.q_cmd == "status":
                _out(queue_status(db), args.json)
                return 0
            if args.q_cmd == "recover":
                _out(recover_expired_leases(db), args.json)
                return 0
            if args.q_cmd == "enqueue":
                _out(enqueue_job(db, args.kind, args.key, is_heavy=args.heavy, priority=args.priority), args.json)
                return 0
        if args.cmd == "approve":
            res = approve_action(db, args.id, expected_hash=args.hash, note=args.note, dry_run=args.dry_run)
            _out(res, args.json)
            return 0
        if args.cmd == "prepare-package":
            res = prepare_application_package(db, args.opportunity_id, channel_id=args.channel_id, dry_run=args.dry_run)
            _out(res, args.json)
            return 0
        if args.cmd == "export-digest":
            _out(_export_digest(db), args.json)
            return 0
        if args.cmd == "analytics":
            _out(compute_analytics_detailed(db), args.json)
            return 0
        if args.cmd == "resume" and args.res_cmd == "render":
            kws = [k.strip() for k in args.keywords.split(",") if k.strip()]
            res = render_resume_markdown(db, role_keywords=kws)
            if args.out:
                Path(args.out).write_text(res["markdown"], encoding="utf-8")
                res["written_to"] = args.out
            _out(res if args.json else res["markdown"], args.json)
            return 0
        if args.cmd == "backup":
            _out(db.backup(args.dest), args.json)
            return 0
        if args.cmd == "pause":
            db.set_config("global_pause", True, actor="cli", dry_run=args.dry_run)
            _out({"global_pause": True, "dry_run": args.dry_run}, args.json)
            return 0
        if args.cmd == "resume-ops":
            db.set_config("global_pause", False, actor="cli", dry_run=args.dry_run)
            _out({"global_pause": False, "dry_run": args.dry_run}, args.json)
            return 0
        if args.cmd == "contacts" and args.ct_cmd == "opt-out":
            _out(set_contact_opt_out(db, args.id), args.json)
            return 0
        if args.cmd == "interview" and args.ik_cmd == "kit":
            _out(build_interview_kit(db, args.company, args.role), args.json)
            return 0
        if args.cmd == "handoff":
            if args.hg_cmd == "preview":
                raw = Path(args.file).read_text(encoding="utf-8")
                _out(preview_handoff(db, raw, fmt=args.format), args.json)
                return 0
            if args.hg_cmd == "history":
                _out({"items": list_handoff_history(db, agent=args.agent)}, args.json)
                return 0
            if args.hg_cmd == "feedback":
                _out(export_agent_feedback(db, args.agent), args.json)
                return 0
            if args.hg_cmd == "reprocess":
                _out(reprocess_handoff_record(db, args.id, note=args.note), args.json)
                return 0
        if args.cmd == "dlq":
            if args.dlq_cmd == "list":
                _out({"items": list_dlq(db)}, args.json)
                return 0
            if args.dlq_cmd == "replay":
                _out(replay_dlq(db, args.id, dry_run=args.dry_run), args.json)
                return 0
        if args.cmd == "startup-recover":
            _out(startup_recover(db), args.json)
            return 0
        if args.cmd == "observability":
            _out(get_observability_metrics(db), args.json)
            return 0
        if args.cmd == "budget":
            _out(get_budget_summary(db), args.json)
            return 0
        if args.cmd == "retention":
            _out(db.enforce_retention(audit_days=args.audit_days, dry_run=args.dry_run), args.json)
            return 0
        if args.cmd == "companies":
            if args.comp_cmd == "list":
                _out({"items": list_companies(db, only_local_rn=args.local)}, args.json)
                return 0
            if args.comp_cmd == "radar":
                _out(companies_radar(db), args.json)
                return 0
            if args.comp_cmd == "add":
                _out(upsert_company(db, args.name, city=args.city, sector=args.sector, careers_url=args.careers_url, is_local_rn=args.local), args.json)
                return 0
        if args.cmd == "notify":
            if args.nt_cmd == "status":
                _out(telegram_status(), args.json)
                return 0
            if args.nt_cmd == "send":
                _out(send_notification(db, args.message, category=args.category, urgency=args.urgency, dry_run=args.dry_run), args.json)
                return 0
        if args.cmd == "intelligence" and args.int_cmd == "rank":
            _out(career_intelligence_ranking(db, limit=args.limit, only_natal=args.natal), args.json)
            return 0
        if args.cmd == "serve":
            from .server import create_server
            origins = [o.strip() for o in (args.allowed_origins or os.environ.get("CAREER_OS_ALLOWED_ORIGINS", "")).split(",") if o.strip()]
            httpd, info = create_server(args.db, host=args.host, port=args.port, allowed_origins=origins)
            print(json.dumps({"serving": True, "url": f"http://{info['host']}:{info['port']}", "token_file": info["token_file"], "db_path": info["db_path"], "allowed_origins": origins}, ensure_ascii=False))
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                httpd.server_close()
            return 0
        if args.cmd == "inbox" and args.inb_cmd == "process":
            base = args.base_dir or str(Path(args.db).parent)
            _out(process_inbox(db, base, allow_fixtures=args.allow_fixtures, dry_run=args.dry_run), args.json)
            return 0
        if args.cmd == "import-cv-md":
            _out(import_cv_from_markdown(db, args.file, provenance=args.provenance, dry_run=args.dry_run), args.json)
            return 0
        if args.cmd == "report":
            _out(executive_report(db, period=args.period), args.json)
            return 0
        if args.cmd == "watchdog":
            res = check_health_anomalies(db)
            _out(res, args.json)
            return 0 if res.get("ok") else 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
