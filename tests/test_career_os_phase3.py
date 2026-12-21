"""Testes Fase III — Inbox Nível 1, Importador CV Markdown, Relatório Executivo, Watchdog e Allowed Origins."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from career_os.db import CareerDB  # noqa: E402
from career_os.departments import executive_report, import_cv_from_markdown  # noqa: E402
from career_os.inbox import ensure_inbox_dirs, process_inbox  # noqa: E402
from career_os.orchestrator import check_health_anomalies, schedule_tick  # noqa: E402
from career_os.server import create_server  # noqa: E402


class CareerOSPhase3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="career_p3_")
        self.db_path = Path(self.tmp.name) / "career.sqlite3"
        self.db = CareerDB(self.db_path)
        self.db.migrate()

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_inbox_n1_accept_duplicate_and_quarantine(self) -> None:
        dirs = ensure_inbox_dirs(self.tmp.name)
        now_s = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        valid_payload = {
            "schema": "OPORTUNIZAVAGA_HANDOFF_v1",
            "fixture": False,
            "agent": "MUSE",
            "run_id": "inb-001",
            "observed_at": now_s,
            "status": "OK",
            "records": [
                {
                    "type": "OPORTUNIDADE",
                    "key": "inb-k1",
                    "title": "Estagio TI",
                    "company": "Org RN",
                    "location": "Natal/RN",
                    "work_mode": "PRESENCIAL",
                    "seniority": "Estagio",
                    "source_url": "https://orgrn.example.com/vagas/1",
                    "published_at": now_s,
                    "observed_at": now_s,
                    "verified_at": now_s,
                    "verification": "CONFIRMADA_RECENTE",
                    "evidence": "Anuncio oficial.",
                    "channels": [{"name": "Site Oficial", "url": "https://orgrn.example.com/apply/1", "verification": "CONFIRMADO"}],
                    "priority": "P1",
                    "next_action": "Revisar.",
                }
            ],
        }
        (dirs["pending"] / "01_valid.json").write_text(json.dumps(valid_payload), encoding="utf-8")
        fx = (ROOT / "config" / "career-os" / "07_HANDOFF_FIXTURE.json").read_text(encoding="utf-8")
        (dirs["pending"] / "02_fixture.json").write_text(fx, encoding="utf-8")

        res = process_inbox(self.db, self.tmp.name, allow_fixtures=False)
        self.assertEqual(res["scanned"], 2)
        self.assertEqual(res["accepted"], 1)
        self.assertEqual(res["quarantined"], 1)
        self.assertEqual(len(list(dirs["ack"].glob("*.ack.json"))), 2)
        self.assertEqual(len(list(dirs["pending"].iterdir())), 0)

        # Reenvio gera DUPLICATE
        (dirs["pending"] / "03_dup.json").write_text(json.dumps(valid_payload), encoding="utf-8")
        res2 = process_inbox(self.db, self.tmp.name, allow_fixtures=False)
        self.assertEqual(res2["duplicate"], 1)

    def test_import_cv_md_report_and_watchdog(self) -> None:
        cv = Path(self.tmp.name) / "cv_synth.md"
        cv.write_text(
            "# Candidato Sintetico\n\n"
            "## EXPERIÊNCIA PROFISSIONAL\n"
            "### Empresa Alfa\n"
            "- Desenvolveu servico REST.\n"
            "- Implementou testes automatizados.\n\n"
            "## PROJETOS SELECIONADOS\n"
            "### Projeto Demo\n"
            "- Arquitetura modular.\n",
            encoding="utf-8",
        )
        r1 = import_cv_from_markdown(self.db, cv, provenance="synthetic_test")
        self.assertEqual(r1["inserted"], 3)
        self.assertEqual(r1["gaps_to_15_bullets"][0]["gap_to_15"], 13)
        r2 = import_cv_from_markdown(self.db, cv, provenance="synthetic_test")
        self.assertEqual(r2["inserted"], 0)
        self.assertEqual(r2["skipped"], 3)

        schedule_tick(self.db)
        self.db.backup(Path(self.tmp.name) / "bk.sqlite3")
        wd = check_health_anomalies(self.db)
        self.assertTrue(wd["ok"])
        self.assertEqual(wd["anomaly_count"], 0)

        rep = executive_report(self.db, period="weekly")
        self.assertEqual(rep["period"], "weekly")
        self.assertIn("metrics", rep)

    def test_server_allowed_origins_tailscale(self) -> None:
        tok = "tailscale-test-tok-" + ("z" * 16)
        httpd, info = create_server(self.db_path, host="127.0.0.1", port=0, token=tok, allowed_origins=["mx-test.tailnet.ts.net"])
        base = f"http://{info['host']}:{info['port']}"
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            jar = CookieJar()
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            login = urllib.request.Request(f"{base}/api/auth/login", data=json.dumps({"token": tok}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            csrf = json.loads(op.open(login).read().decode())["csrf_token"]

            # Origin autorizado via tailscale serve -> 200
            ok_req = urllib.request.Request(
                f"{base}/api/config/pause", data=b'{"paused":false}',
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": "https://mx-test.tailnet.ts.net"}, method="POST"
            )
            self.assertEqual(op.open(ok_req).status, 200)

            # Origin nao autorizado -> 403
            bad_req = urllib.request.Request(
                f"{base}/api/config/pause", data=b'{"paused":true}',
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": "https://attacker.example"}, method="POST"
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                op.open(bad_req)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
