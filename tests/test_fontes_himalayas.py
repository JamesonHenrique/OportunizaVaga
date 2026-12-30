"""Himalayas collector."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bot"))

import fontes_boards as fb  # noqa: E402

JOB = {"title": "Desenvolvedor Backend Junior", "companyName": "Acme", "locationRestrictions": ["Brazil"],
       "pubDate": 1798668140, "guid": "https://himalayas.app/companies/acme/jobs/dev-junior",
       "applicationLink": "https://himalayas.app/companies/acme/jobs/dev-junior", "description": "<p>Java</p>",
       "seniority": ["Entry-level"]}


class HimalayasTests(unittest.TestCase):
    def test_maps_a_remote_job(self):
        [job] = fb.parse_himalayas(json.dumps({"jobs": [JOB]}))
        self.assertEqual(job["id"], "himalayas:acme/jobs/dev-junior")
        self.assertEqual((job["local"], job["publicada"], job["empresa"]), ("remoto", "2026-12-30", "Acme"))
        self.assertEqual(job["_descricao"], "nivel: Entry-level; Java")

    def test_skips_jobs_closed_to_brazil_or_without_link(self):
        other = {**JOB, "locationRestrictions": ["United States"]}
        nolink = {**JOB, "guid": "", "applicationLink": ""}
        self.assertEqual(fb.parse_himalayas(json.dumps({"jobs": [other, nolink]})), [])

    def test_fetch_asks_for_brazil_once(self):
        seen = []
        fb.BOARDS["himalayas"]("java junior", lambda u: seen.append(u) or '{"jobs": []}')
        self.assertEqual(len(seen), 1)
        self.assertIn("country=BR", seen[0])
        self.assertIn("q=java+junior", seen[0])


if __name__ == "__main__":
    unittest.main()
