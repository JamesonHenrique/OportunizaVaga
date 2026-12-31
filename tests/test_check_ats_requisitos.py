"""Rule-based mandatory requirements decision in bot/check_ats.py."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot"))
import check_ats  # noqa: E402


def _run(anuncio_texto, cv_texto, dados):
    with tempfile.TemporaryDirectory() as d:
        an = os.path.join(d, "anuncio.txt")
        cv = os.path.join(d, "cv.pdf")
        dj = os.path.join(d, "dados.json")
        with open(an, "w", encoding="utf-8") as fh:
            fh.write(anuncio_texto)
        open(cv, "w").close()
        with open(dj, "w", encoding="utf-8") as fh:
            json.dump(dados, fh)
        old_dj, old_pdf = check_ats.DADOS_JSON, check_ats._texto_pdf
        check_ats.DADOS_JSON, check_ats._texto_pdf = dj, (lambda _p: cv_texto)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = check_ats.main(["check_ats.py", an, cv])
        finally:
            check_ats.DADOS_JSON, check_ats._texto_pdf = old_dj, old_pdf
        return rc, out.getvalue()


PERFIL_BASE = {
    "local": "Natal, RN",
    "experiencia": {
        "anos": 1,
        "tecnologias": ["Java", "Spring Boot", "PostgreSQL", "Docker"],
    },
    "formacao": {"status": "cursando", "curso": "Bacharelado em TI"},
    "idiomas": {"ingles": "intermediario"},
}


class MandatoryRequirementsTests(unittest.TestCase):
    def test_no_coloque_no_resumo_hint(self):
        an = "Requisitos:\n- Java\n- Spring Boot\n- PostgreSQL\n- Docker\n"
        rc, out = _run(an, "java spring boot postgresql", PERFIL_BASE)
        self.assertNotIn("coloque no resumo", out.lower())
        self.assertIn("FALTA no CV", out)
        self.assertIn("Docker", out)

    def test_desirable_requirements_not_counted_as_mandatory(self):
        an = (
            "Requisitos obrigatórios:\n"
            "- Java\n"
            "- Spring Boot\n"
            "Diferenciais:\n"
            "- Kubernetes\n"
            "- Inglês fluente\n"
            "- Ensino superior completo\n"
        )
        rc, out = _run(an, "java spring boot", PERFIL_BASE)
        self.assertEqual(rc, 0, out)
        self.assertIn("OK:", out)
        self.assertNotIn("Kubernetes", self._line(out, "requisitos obrigatorios faltando"))
        self.assertNotIn("eliminatorio", out.lower())

    def test_eliminatory_completed_degree_rejected(self):
        an = (
            "Requisitos:\n"
            "- Java\n"
            "- Spring Boot\n"
            "- Ensino superior completo em Computação ou áreas afins\n"
        )
        rc, out = _run(an, "java spring boot", PERFIL_BASE)
        self.assertEqual(rc, 1, out)
        self.assertIn("eliminatorio", out.lower())
        self.assertIn("superior completo", out.lower())

    def test_eliminatory_min_years_rejected(self):
        an = (
            "Requisitos:\n"
            "- Java\n"
            "- Mínimo de 5 anos de experiência em desenvolvimento backend\n"
        )
        rc, out = _run(an, "java", PERFIL_BASE)
        self.assertEqual(rc, 1, out)
        self.assertIn("eliminatorio", out.lower())
        self.assertIn("5", out)

    def test_eliminatory_language_level_rejected(self):
        an = (
            "Requisitos obrigatórios:\n"
            "- Java\n"
            "- Inglês avançado obrigatório\n"
        )
        rc, out = _run(an, "java", PERFIL_BASE)
        self.assertEqual(rc, 1, out)
        self.assertIn("eliminatorio", out.lower())
        self.assertIn("ingles", check_ats.norm(out))

    def test_eliminatory_required_city_outside_profile_rejected(self):
        an = (
            "Requisitos:\n"
            "- Java\n"
            "- Residir em São Paulo/SP (presencial)\n"
        )
        rc, out = _run(an, "java", PERFIL_BASE)
        self.assertEqual(rc, 1, out)
        self.assertIn("eliminatorio", out.lower())
        self.assertIn("sao paulo", check_ats.norm(out))

    def test_eliminatory_required_city_inside_profile_passes(self):
        an = (
            "Requisitos:\n"
            "- Java\n"
            "- Residir em Natal/RN (presencial)\n"
        )
        rc, out = _run(an, "java", PERFIL_BASE)
        self.assertEqual(rc, 0, out)
        self.assertIn("OK:", out)

    def test_no_recognisable_requirements_section_does_not_reject(self):
        an = "Venha trabalhar com Java, Spring Boot, PostgreSQL e Docker na nossa equipe."
        rc, out = _run(an, "java spring boot postgresql docker", PERFIL_BASE)
        self.assertEqual(rc, 0, out)
        self.assertIn("secao nao reconhecida", out.lower())
        self.assertIn("OK:", out)

    def test_inline_desirable_marker_skipped(self):
        an = (
            "Requisitos:\n"
            "- Java\n"
            "- Spring Boot\n"
            "- Inglês fluente (diferencial)\n"
        )
        rc, out = _run(an, "java spring boot", PERFIL_BASE)
        self.assertEqual(rc, 0, out)
        self.assertIn("OK:", out)

    def test_lists_met_and_missing_mandatory_items(self):
        an = (
            "Requisitos:\n"
            "- Java\n"
            "- Spring Boot\n"
            "- Docker\n"
            "Diferencial:\n"
            "- Kubernetes\n"
        )
        rc, out = _run(an, "java spring boot", PERFIL_BASE)
        met = self._line(out, "requisitos obrigatorios atendidos")
        missing = self._line(out, "requisitos obrigatorios faltando")
        self.assertIn("Java", met)
        self.assertIn("Spring Boot", met)
        self.assertIn("Docker", missing)
        self.assertNotIn("Kubernetes", missing)

    def test_preserves_existing_coverage_lines(self):
        an = "Requisitos: Java, Spring Boot, PostgreSQL, Docker."
        rc, out = _run(an, "java spring boot postgresql docker", PERFIL_BASE)
        self.assertIn("cobertura geral do CV:", out)
        self.assertIn("cobertura dos termos DO PERFIL:", out)

    @staticmethod
    def _line(out, prefix):
        for line in out.splitlines():
            if line.lower().startswith(prefix.lower()):
                return line
        return ""


class HeadingVariants(unittest.TestCase):
    def test_requisitos_e_qualificacoes_is_a_requirements_section(self):
        import check_ats
        found, items = check_ats._extrair_requisitos_obrigatorios("Requisitos e Qualificações:\n- Cursando TI\nBenefícios:\n- VT")
        self.assertEqual((found, items), (True, ["Cursando TI"]))


class DegreeInProgressAccepted(unittest.TestCase):
    def test_complete_or_in_progress_is_not_eliminatory(self):
        import check_ats
        d = {"formacao": [{"status": "cursando"}]}
        self.assertIsNone(check_ats._eliminatory_reason("Ensino superior completo ou cursando em TI", d, False))
        self.assertIsNone(check_ats._eliminatory_reason("Superior completo ou em andamento", d, False))
        self.assertIsNotNone(check_ats._eliminatory_reason("Graduação completa em Computação", d, False))


if __name__ == "__main__":
    unittest.main()
