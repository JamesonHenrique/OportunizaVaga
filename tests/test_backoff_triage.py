"""Empty collections double the wait; dead links are closed by script; read descriptions are kept for the model."""
import os
import sys
import tempfile
import types
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))

import descobrir  # noqa: E402


class Backoff(unittest.TestCase):
    def test_wait_doubles_and_is_capped(self):
        cfg = {"intervalo_min": 60, "intervalo_max_min": 480}
        self.assertEqual([descobrir.intervalo_coleta(cfg, n) for n in (0, 1, 2, 3, 9)], [60, 120, 240, 480, 480])

    def test_cap_never_shrinks_the_base(self):
        self.assertEqual(descobrir.intervalo_coleta({"intervalo_min": 600, "intervalo_max_min": 480}, 2), 600)


class Triage(unittest.TestCase):
    def run_triage(self, reader, **job_fields):
        with tempfile.TemporaryDirectory() as folder:
            ctx = types.SimpleNamespace(fila_path=os.path.join(folder, "vagas_fila.json"),
                                        paths={"aplicadas": os.path.join(folder, "aplicadas.json")},
                                        cfg={"embargo_dias": {}}, vaga_conf=None)
            descobrir.vf.save_json(ctx.fila_path, {"vagas": {"a": {
                "id": "a", "status": "nova", "fonte": "solides", "titulo": "Desenvolvedor Junior",
                "url": "https://example.com/vaga/1", "empresa": "ACME", "local": "remoto", **job_fields}}})
            saved = descobrir.texto_generico, descobrir.vaga_check.avaliar, descobrir.time.sleep
            descobrir.texto_generico = reader
            descobrir.vaga_check.avaliar = lambda *a, **k: (True, "")
            descobrir.time.sleep = lambda s: None
            try:
                descobrir.triar(ctx, 5)
            finally:
                descobrir.texto_generico, descobrir.vaga_check.avaliar, descobrir.time.sleep = saved
            job = descobrir.vf.load_json(ctx.fila_path, {})["vagas"]["a"]
            text = ""
            if job.get("desc_arquivo"):
                with open(job["desc_arquivo"], encoding="utf-8") as fh:
                    text = fh.read()
            return job, text

    def test_missing_page_is_closed_without_the_model(self):
        def gone(url):
            raise urllib.error.HTTPError(url, 404, "gone", {}, None)
        job, _ = self.run_triage(gone)
        self.assertEqual((job["status"], job["motivo"]), ("filtrada", "encerrada (triagem HTTP 404)"))

    def test_forbidden_page_is_not_treated_as_closed(self):
        def forbidden(url):
            raise urllib.error.HTTPError(url, 403, "no", {}, None)
        job, _ = self.run_triage(forbidden)
        self.assertEqual(job["status"], "nova")

    def test_description_is_kept_for_the_model(self):
        job, text = self.run_triage(lambda url: ("Vaga junior   com Java. " * 20, False))
        self.assertEqual(job["status"], "nova")
        self.assertIn("Vaga junior com Java.", text)

    def test_agent_feed_post_is_left_for_the_model(self):
        def never(url):
            raise AssertionError("a post page must not be fetched by the triage")
        url = "https://www.linkedin.com/posts/someone_vaga-activity-1"
        job, _ = self.run_triage(never, fonte="agente", url=url)
        self.assertEqual(job["status"], "nova")
        job, _ = self.run_triage(never, fonte="telegram", url=url)
        self.assertEqual((job["status"], job["motivo"]), ("filtrada", "url nao e vaga (triagem)"))


if __name__ == "__main__":
    unittest.main()
