"""Testes Fase IV — Notifier Telegram, Exemplos Reais dos Prompts, Intelligence, Radar RN e Activation Center."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from career_os.db import CareerDB  # noqa: E402
from career_os.departments import career_intelligence_ranking, companies_radar, today_briefing, upsert_company  # noqa: E402
from career_os.handoff import import_handoff, preview_handoff  # noqa: E402
from career_os.notifier import send_notification, telegram_status  # noqa: E402
from career_os.server import create_server  # noqa: E402


class CareerOSPhase4Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="career_p4_")
        self.db_path = Path(self.tmp.name) / "career.sqlite3"
        self.db = CareerDB(self.db_path)
        self.db.migrate()

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_all_prompt_examples_pass_schema_and_importer(self) -> None:
        pdir = ROOT / "docs" / "career-os" / "prompts"
        found = 0
        for name in ("MUSE.md", "BRIAN.md", "GEMINI_03.md"):
            text = (pdir / name).read_text(encoding="utf-8")
            blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S)
            self.assertGreaterEqual(len(blocks), 2, f"{name} deve conter exemplo valido e SEM_NOVIDADE")
            for idx, raw in enumerate(blocks):
                prev = preview_handoff(self.db, raw, fmt="json")
                self.assertTrue(prev["valid"], f"{name} bloco {idx} invalido: {prev}")
                ack = import_handoff(self.db, raw, fmt="json", allow_fixtures=False)
                self.assertIn(ack["ack_status"], ("ACCEPTED", "DUPLICATE"), f"{name} bloco {idx}: {ack}")
                found += 1
        self.assertGreaterEqual(found, 6)

    def test_notifier_dedup_rate_limit_and_pii_redaction(self) -> None:
        env_file = Path(self.tmp.name) / "telegram.env"
        env_file.write_text("TG_BOT_TOKEN=fake-tok-123456\nTG_CHAT_ID=99999\nCAREER_OS_TELEGRAM_ENABLED=1\n", encoding="utf-8")
        st = telegram_status(env_file)
        self.assertTrue(st["enabled"])
        self.assertNotIn("fake-tok", json.dumps(st))

        sent_texts: list[bytes] = []
        def fake_post(url: str, payload: bytes):
            sent_texts.append(payload)
            return True, 200, 42

        r1 = send_notification(self.db, "Entrevista marcada email=user@example.com", category="INTERVIEW", urgency="WARN", env_path=env_file, _http_post=fake_post)
        self.assertTrue(r1["sent"])
        self.assertNotIn(b"user%40example.com", sent_texts[0])

        # Dedup bloqueia repeticao imediata
        r2 = send_notification(self.db, "Entrevista marcada email=user@example.com", category="INTERVIEW", urgency="WARN", env_path=env_file, _http_post=fake_post)
        self.assertFalse(r2["sent"])
        self.assertEqual(r2["reason"], "deduplicated")

        # Rate limit bloqueia INFO acima do teto
        r3 = send_notification(self.db, "Outra msg", category="OPS", urgency="INFO", max_per_hour=1, env_path=env_file, _http_post=fake_post)
        self.assertFalse(r3["sent"])
        self.assertEqual(r3["reason"], "rate_limited")

    def test_intelligence_radar_and_activation_center_api(self) -> None:
        upsert_company(self.db, "Local RN Tech", city="Natal", state="RN", is_local_rn=True)
        upsert_company(self.db, "Unknown Co")
        rad = companies_radar(self.db)
        self.assertEqual(rad["counts"]["natal_verificada"], 1)
        self.assertEqual(rad["counts"]["sem_local_confirmado"], 1)

        rank = career_intelligence_ranking(self.db)
        self.assertIn("items", rank)
        tb = today_briefing(self.db)
        self.assertIn("next_action", tb)

        tok = "p4-api-tok-" + ("a" * 24)
        httpd, info = create_server(self.db_path, host="127.0.0.1", port=0, token=tok)
        base = f"http://{info['host']}:{info['port']}"
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            hdr = {"Authorization": f"Bearer {tok}"}
            ac = json.loads(urllib.request.urlopen(urllib.request.Request(f"{base}/api/agents/center", headers=hdr)).read().decode())
            self.assertEqual(len(ac["agents"]), 3)
            self.assertTrue(all(a["prompt_available"] for a in ac["agents"]))

            td = json.loads(urllib.request.urlopen(urllib.request.Request(f"{base}/api/today", headers=hdr)).read().decode())
            self.assertIn("priority_opportunities", td)

            # Cookie Secure quando X-Forwarded-Proto: https
            login_req = urllib.request.Request(
                f"{base}/api/auth/login", data=json.dumps({"token": tok}).encode(),
                headers={"Content-Type": "application/json", "X-Forwarded-Proto": "https"}, method="POST"
            )
            with urllib.request.urlopen(login_req) as resp:
                sc = resp.headers.get("Set-Cookie", "")
                self.assertIn("Secure", sc)
                self.assertIn("HttpOnly", sc)
                self.assertIn("SameSite=Strict", sc)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
