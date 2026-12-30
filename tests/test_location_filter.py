"""On-site accepted only inside the profile cities."""

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("BOT_PERFIL", str(ROOT / "config/perfis/junior-backend.example.json"))
sys.path.insert(0, str(ROOT / "bot"))

import descobrir as d  # noqa: E402

TITLE = "Desenvolvedor Backend Junior"


class OnSiteCityTests(unittest.TestCase):
    def reason(self, local, fonte="linkedin", modelos=("remoto", "hibrido", "presencial")):
        ctx = d.Ctx()
        ctx.info = {**ctx.info, "modelos": list(modelos)}
        ctx.cidades = d.re.compile(r"\b(natal|parnamirim|rn)\b")
        ctx.cfg = {**ctx.cfg, "linkedin_cidade_fora": True}
        return d.motivo_filtro(ctx, {"titulo": TITLE, "local": local, "fonte": fonte}, [])

    def test_on_site_inside_the_cities_passes(self):
        self.assertIsNone(self.reason("Natal/RN (presencial)", fonte="agente"))
        self.assertIsNone(self.reason("Parnamirim, RN", fonte="linkedin"))

    def test_on_site_outside_the_cities_is_still_dropped(self):
        self.assertEqual(self.reason("São Paulo, SP (presencial)", fonte="agente"), "modelo")
        self.assertEqual(self.reason("São Paulo, SP", fonte="linkedin"), "modelo")
        self.assertEqual(self.reason("São Paulo/SP", fonte="solides"), "modelo")

    def test_remote_outside_the_cities_passes(self):
        self.assertIsNone(self.reason("São Paulo (Remoto)"))


if __name__ == "__main__":
    unittest.main()
