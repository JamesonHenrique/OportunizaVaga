"""City-aware work-model checks in bot/vaga_check.py (Natal/RN area)."""

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bot"))

import perfil_render as pr  # noqa: E402
import vaga_check as vc  # noqa: E402


def _conf(cidades=("Natal", "Parnamirim", "RN"), modelos=("remoto", "hibrido", "presencial")):
    info = pr.resolver({"niveis": ["junior"], "modelos": list(modelos), "cidades": list(cidades)})
    return vc.configurar(info, {})


class WorkModelCityTests(unittest.TestCase):
    def test_presencial_sao_paulo_rejected_when_outside_configured_cities(self):
        c = _conf()
        for text in (
            "Vaga Desenvolvedor Junior. Presencial em São Paulo.",
            "Modelo de trabalho: presencial em Sao Paulo/SP. Java e SQL.",
            "Atuação presencial em SP. Stack: Python.",
            "100% presencial - Curitiba, PR.",
            "On-site in Austin, TX.",
        ):
            ok, motivo = vc.avaliar(text, "Dev Junior", None, c)
            self.assertFalse(ok, f"Expected reject for: {text!r}")
            self.assertTrue(motivo.startswith("modelo"), f"Expected modelo reason, got: {motivo!r}")

    def test_hibrido_outside_cities_rejected(self):
        c = _conf()
        for text in (
            "Vaga híbrida em Recife - PE.",
            "Modelo de trabalho: hibrido em Belo Horizonte.",
            "Hibrido (2x por semana em São Paulo).",
            "Atuacao hibrida em RJ.",
            "Hybrid in Florianópolis.",
        ):
            ok, motivo = vc.avaliar(text, "Dev Junior", None, c)
            self.assertFalse(ok, f"Expected reject for: {text!r}")
            self.assertTrue(motivo.startswith("modelo"), f"Expected modelo reason, got: {motivo!r}")

    def test_on_site_and_hybrid_in_natal_rn_accepted(self):
        c = _conf()
        for text in (
            "Presencial em Natal/RN. Java e Spring.",
            "Modelo híbrido em Parnamirim, RN.",
            "Atuação presencial em Natal.",
        ):
            ok, motivo = vc.avaliar(text, "Dev Junior", None, c)
            self.assertTrue(ok, f"Expected accept for: {text!r}, got: {motivo!r}")

    def test_remote_option_rescues_outside_city(self):
        c = _conf()
        ok, motivo = vc.avaliar(
            "Vaga presencial em São Paulo, mas também aceita 100% remoto.",
            "Dev Junior",
            None,
            c,
        )
        self.assertTrue(ok, motivo)

    def test_negated_remote_does_not_rescue(self):
        c = _conf()
        for text in (
            "Vaga presencial em São Paulo. Não é remoto.",
            "Híbrido em Recife/PE, sem possibilidade de remoto.",
        ):
            ok, motivo = vc.avaliar(text, "Dev Junior", None, c)
            self.assertFalse(ok, f"Expected reject for: {text!r}")
            self.assertTrue(motivo.startswith("modelo"), motivo)

    def test_ambiguous_text_without_city_is_not_rejected(self):
        c = _conf()
        for text in (
            "Modelo de trabalho: presencial.",
            "Atuação híbrida.",
            "Empresa com sede em São Paulo. Venha trabalhar conosco.",
        ):
            ok, motivo = vc.avaliar(text, "Dev Junior", None, c)
            self.assertTrue(ok, f"Expected accept for ambiguous: {text!r}, got: {motivo!r}")

    def test_company_hq_outside_rn_with_natal_onsite_accepted(self):
        c = _conf()
        ok, motivo = vc.avaliar(
            "Empresa com escritório em São Paulo. Vaga presencial em Natal/RN.",
            "Dev Junior",
            None,
            c,
        )
        self.assertTrue(ok, motivo)

    def test_location_field_used_for_evaluation(self):
        c = _conf()
        ok, motivo = vc.avaliar("Modelo de trabalho: presencial. Java.", "Dev Junior", None, c, local="São Paulo, SP")
        self.assertFalse(ok)
        self.assertTrue(motivo.startswith("modelo"), motivo)

        ok, motivo = vc.avaliar("Modelo de trabalho: presencial. Java.", "Dev Junior", None, c, local="Natal, RN")
        self.assertTrue(ok, motivo)

        ok, motivo = vc.avaliar("Vaga 100% remota. Java.", "Dev Junior", None, c, local="São Paulo, SP")
        self.assertTrue(ok, motivo)

        ok, motivo = vc.avaliar("Vaga para Dev Junior em Java.", "Dev Junior", None, c, local="Presencial - Recife, PE")
        self.assertFalse(ok)
        self.assertTrue(motivo.startswith("modelo"), motivo)

    def test_explicar_matches_avaliar_for_city_rejection(self):
        c = _conf()
        text = "Presencial em São Paulo/SP. Java e Spring."
        e = vc.explicar(text, "Dev Junior", None, c, local="São Paulo, SP")
        ok, motivo = vc.avaliar(text, "Dev Junior", None, c, local="São Paulo, SP")
        self.assertEqual(e["compativel"], ok)
        self.assertEqual(e["motivo"], motivo)
        self.assertEqual(e["criterios"]["modelo"]["estado"], "incompativel")

    def test_no_cities_configured_disables_city_rule(self):
        c = _conf(cidades=(), modelos=("remoto", "hibrido", "presencial"))
        ok, motivo = vc.avaliar("Presencial em São Paulo/SP. Java.", "Dev Junior", None, c)
        self.assertTrue(ok, motivo)

    def test_local_flag_accepted_by_cli(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "an.txt"
            p.write_text("Modelo de trabalho: presencial. Java.\n", encoding="utf-8")
            pf = Path(d) / "perfil.json"
            pf.write_text(
                '{"niveis":["junior"],"modelos":["remoto","hibrido","presencial"],"cidades":["Natal","RN"]}',
                encoding="utf-8",
            )
            old_pf = os.environ.get("BOT_PERFIL")
            os.environ["BOT_PERFIL"] = str(pf)
            try:
                rc = vc.main(["checar", str(p), "Dev Junior", "--local", "São Paulo, SP"])
            finally:
                if old_pf is None:
                    os.environ.pop("BOT_PERFIL", None)
                else:
                    os.environ["BOT_PERFIL"] = old_pf
            self.assertEqual(rc, 1)

    def test_common_words_after_work_model_are_not_places(self):
        c = _conf()
        for text in (
            "Trabalho presencial em nosso escritório para desenvolver sistemas. Somos de Natal.",
            "Atuação presencial na sede para atender clientes.",
            "Regime híbrido na empresa Santos Tecnologia.",
            "Presencial em nosso time de Dados, BI e Suporte.",
        ):
            self.assertEqual(vc.avaliar(text, "Dev Junior", None, c), (True, ""), text)

    def test_filler_words_before_the_place_are_skipped(self):
        ok, motivo = vc.avaliar("Atuação presencial em nossa sede em Recife.", "Dev Junior", None, _conf())
        self.assertFalse(ok, motivo)


if __name__ == "__main__":
    unittest.main()
