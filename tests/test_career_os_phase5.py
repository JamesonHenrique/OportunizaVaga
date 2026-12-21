"""Testes Fase V — Agent Hub Bridge isolado, CSP estrita, rate limit login, TTL sessão e assets estáticos."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from career_os.agent_hub_bridge import get_agent_hub_status, pull_oportunizavaga_events, wrap_hub_envelope  # noqa: E402
from career_os.db import CareerDB  # noqa: E402
from career_os.server import create_server  # noqa: E402


class CareerOSPhase5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="career_p5_")
        self.db_path = Path(self.tmp.name) / "career.sqlite3"
        self.db = CareerDB(self.db_path)
        self.db.migrate()

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_agent_hub_bridge_isolates_nexum_and_imports_oportunizavaga(self) -> None:
        # Hub ausente -> fallback local seguro
        miss = get_agent_hub_status(Path(self.tmp.name) / "no_hub")
        self.assertFalse(miss["available"])
        self.assertEqual(miss["mode"], "LOCAL_FALLBACK")

        # Criar Hub sintético com 1 evento NEXUM e 1 evento OPORTUNIZAVAGA
        hub = Path(self.tmp.name) / "hub"
        (hub / "data").mkdir(parents=True)
        (hub / "spool" / "outbox").mkdir(parents=True)
        hdb = sqlite3.connect(str(hub / "data" / "agent_hub.sqlite3"))
        hdb.execute("CREATE TABLE events (recipient TEXT, payload_schema TEXT)")
        hdb.execute("INSERT INTO events VALUES ('NEXUM', 'NEXUM_HANDOFF_v1')")
        hdb.execute("INSERT INTO events VALUES ('OPORTUNIZAVAGA', 'OPORTUNIZAVAGA_HANDOFF_v1')")
        hdb.commit()
        hdb.close()

        st = get_agent_hub_status(hub)
        self.assertTrue(st["available"])
        self.assertEqual(st["oportunizavaga_events"], 1)

        now_s = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ov_env = wrap_hub_envelope({
            "schema": "OPORTUNIZAVAGA_HANDOFF_v1",
            "fixture": False,
            "agent": "MUSE",
            "run_id": "hub-ov-001",
            "observed_at": now_s,
            "status": "OK",
            "records": [{
                "type": "OPORTUNIDADE",
                "key": "hub-k1",
                "title": "Dev Junior",
                "company": "Emp RN",
                "location": "Natal/RN",
                "work_mode": "REMOTO",
                "seniority": "Junior",
                "source_url": "https://emprn.example.com/vagas/1",
                "published_at": now_s,
                "observed_at": now_s,
                "verified_at": now_s,
                "verification": "CONFIRMADA_RECENTE",
                "evidence": "Anuncio oficial.",
                "channels": [{"name": "Site", "url": "https://emprn.example.com/apply/1", "verification": "CONFIRMADO"}],
                "priority": "P1",
                "next_action": "Revisar.",
            }],
        })
        nex_env = {**ov_env, "event_id": "nex_1", "recipient": "NEXUM", "payload_schema": "NEXUM_HANDOFF_v1",
                   "authorization_context": {"namespace": "NEXUM", "requires_human_approval": False, "external_effect": False, "grant_ref": None}}
        (hub / "spool" / "outbox" / "01_nexum.json").write_text(json.dumps(nex_env), encoding="utf-8")
        (hub / "spool" / "outbox" / "02_ov.json").write_text(json.dumps(ov_env), encoding="utf-8")

        res = pull_oportunizavaga_events(self.db, hub)
        self.assertEqual(res["scanned"], 1)  # NEXUM completamente ignorado!
        self.assertEqual(res["accepted"], 1)

    def test_strict_csp_static_assets_session_200_and_login_rate_limit(self) -> None:
        tok = "p5-tok-" + ("x" * 24)
        httpd, info = create_server(self.db_path, host="127.0.0.1", port=0, token=tok)
        base = f"http://{info['host']}:{info['port']}"
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            with urllib.request.urlopen(f"{base}/") as r:
                csp = r.headers.get("Content-Security-Policy", "")
                self.assertIn("script-src 'self'", csp)
                self.assertNotIn("unsafe-inline", csp)
                self.assertIn(b"/static/app.js", r.read())

            for path, ctype in (("/static/app.css", "text/css"), ("/static/app.js", "application/javascript")):
                with urllib.request.urlopen(f"{base}{path}") as r:
                    self.assertIn(ctype, r.headers.get("Content-Type", ""))

            # /api/auth/session retorna 200 {authenticated: false} (zero console error 401 no boot)
            sess = json.loads(urllib.request.urlopen(f"{base}/api/auth/session").read().decode())
            self.assertFalse(sess["authenticated"])

            # Rotas protegidas continuam retornando 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/api/agent-hub/status")
            self.assertEqual(ctx.exception.code, 401)

            # Brute-force rate limit: 10 falhas -> 429 na 11a
            for i in range(10):
                req = urllib.request.Request(f"{base}/api/auth/login", data=b'{"token":"bad"}', headers={"Content-Type": "application/json"}, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as ctx_f:
                    urllib.request.urlopen(req)
                self.assertEqual(ctx_f.exception.code, 401)
            req11 = urllib.request.Request(f"{base}/api/auth/login", data=b'{"token":"bad"}', headers={"Content-Type": "application/json"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as ctx_rl:
                urllib.request.urlopen(req11)
            self.assertEqual(ctx_rl.exception.code, 429)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
