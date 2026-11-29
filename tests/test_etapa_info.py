#!/usr/bin/env python3
"""Testes para persistencia de etapa_info, classificacao de entrevistas e kit-entrevista."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOT = os.path.join(ROOT, "bot")
sys.path.insert(0, BOT)


def load_mod(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, os.path.join(BOT, arquivo))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


estado = load_mod("estado", "estado.py")
gmail_status = load_mod("gmail_status", "gmail-status.py")
kit_entrevista = load_mod("kit_entrevista", "kit-entrevista.py")


class TestEtapaInfo(unittest.TestCase):
    def test_estado_status_persists_meta(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = os.path.join(tmp, "aplicadas.json")
            with open(arq, "w", encoding="utf-8") as f:
                json.dump({
                    "aplicadas": [{
                        "chave": "acme_dev",
                        "empresa": "Acme",
                        "vaga": "Dev Python",
                        "status": "enviada",
                    }],
                    "rodizio": {"proximo": "gupy"},
                }, f)

            meta = {
                "etapa_nome": "Entrevista confirmada por e-mail",
                "onde": "Gmail",
                "onde_url": "https://mail.google.com/mail/u/0/#search/Acme",
                "como_detectado": "gmail-status (caixa recente)",
                "evidencia": "Convite para entrevista dia 02/12 as 14:00 via meet.google.com/abc-defg-hij",
                "confirmacao": "confirmada",
            }
            rc = estado.main([
                "--file", arq, "status", "acme_dev", "entrevista",
                "Entrevista agendada", "2026-11-29", "--meta", json.dumps(meta),
            ])
            self.assertEqual(rc, 0)

            dados = json.load(open(arq, encoding="utf-8"))
            rec = dados["aplicadas"][0]
            self.assertEqual(rec["status"], "entrevista")
            self.assertEqual(rec["etapa_info"], meta)
            self.assertEqual(rec["historico_status"][-1]["etapa_info"], meta)

            # Re-enriching metadata without changing status keeps working
            meta2 = dict(meta, evidencia="Atualizado com novo link zoom.us/j/123")
            rc2 = estado.main([
                "--file", arq, "status", "acme_dev", "entrevista",
                "--meta", json.dumps(meta2),
            ])
            self.assertEqual(rc2, 0)
            dados2 = json.load(open(arq, encoding="utf-8"))
            self.assertEqual(dados2["aplicadas"][0]["etapa_info"]["evidencia"], meta2["evidencia"])

    def test_gmail_classificar_entrevista_confirmada_e_possivel(self):
        meta_conf, aviso_conf = gmail_status.classificar_etapa_gmail(
            "entrevista",
            "Ola, gostariamos de agendar sua entrevista via https://meet.google.com/xyz-123 amanha 14:00",
            "Acme Tech",
            "2026-11-29",
        )
        self.assertEqual(meta_conf["confirmacao"], "confirmada")
        self.assertIn("ENTREVISTA CONFIRMADA", aviso_conf)
        self.assertEqual(meta_conf["como_detectado"], "gmail-status (caixa recente)")

        meta_poss, aviso_poss = gmail_status.classificar_etapa_gmail(
            "entrevista",
            "Recebemos seu perfil e queremos conversar sobre uma entrevista tecnica em breve",
            "Beta Corp",
            "2026-11-29",
        )
        self.assertEqual(meta_poss["confirmacao"], "possivel")
        self.assertIn("possível convite de entrevista", aviso_poss)

        meta_teste, aviso_teste = gmail_status.classificar_etapa_gmail(
            "etapa_teste",
            "Seu teste pratico na plataforma foi liberado",
            "Gamma",
            "2026-11-29",
        )
        self.assertEqual(meta_teste["confirmacao"], "confirmada")
        self.assertIn("TESTES", aviso_teste)

    def test_kit_entrevista_exibe_etapa_info(self):
        app = {
            "chave": "acme_dev",
            "empresa": "Acme",
            "vaga": "Dev Backend",
            "status": "entrevista",
            "url": "https://acme.gupy.io/jobs/1",
            "como": "Gupy",
            "data": "2026-11-25",
            "etapa_info": {
                "etapa_nome": "Entrevista confirmada por e-mail (data/link detectado)",
                "confirmacao": "confirmada",
                "onde": "Gmail",
                "onde_url": "https://mail.google.com/mail/u/0/#search/Acme",
                "como_detectado": "gmail-status (caixa recente)",
                "evidencia": "Meet dia 01/12 as 10:00",
            },
        }
        texto = kit_entrevista.kit(app, "2026-12-01")
        self.assertIn("Etapa: Entrevista confirmada por e-mail", texto)
        self.assertIn("Confirmação: ✅ entrevista com data/link detectado", texto)
        self.assertIn("Onde fazer: Gmail", texto)
        self.assertIn("Detectado por: gmail-status (caixa recente)", texto)
        self.assertIn("Evidência: Meet dia 01/12 as 10:00", texto)
        self.assertIn("Link da vaga: https://acme.gupy.io/jobs/1", texto)


if __name__ == "__main__":
    unittest.main()
