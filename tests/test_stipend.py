#!/usr/bin/env python3
"""Internship stipend floor in the description triage (descoberta.json "bolsa_min")."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bot"))
import vaga_check as v  # noqa: E402

info = {"niveis": ["estagio", "junior"], "niveis_recusados": [], "modelos": ["remoto", "presencial"], "experiencia_max_anos": 4}
com, sem = v.configurar(info, {"bolsa_min": 1000}), v.configurar(info, {})
TI = "Estágio em TI"
casos = [
    ("below the floor", "Bolsa: R$ 600,00 + VT.", TI, com, False),
    ("exactly the floor is not above it", "Bolsa-auxílio de R$ 1.000,00.", TI, com, False),
    ("above the floor", "Bolsa: R$ 1.200,00.", TI, com, True),
    ("range reaching above", "Bolsa de R$ 800 a R$ 1.500.", TI, com, True),
    ("unknown stipend is kept", "Bolsa a combinar. Vale transporte R$ 200.", TI, com, True),
    ("only internships", "Bolsa de estudos de R$ 300 como benefício.", "Desenvolvedor Junior", com, True),
    ("off without config", "Bolsa: R$ 600,00.", TI, sem, True),
]
falhas = [n for n, texto, titulo, conf, ok in casos if v.avaliar(texto, titulo, None, conf)[0] != ok]

# The floor must reach the triage through the real path: config file -> descobrir.Ctx -> vaga_check.
with tempfile.TemporaryDirectory() as tmp:
    with open(os.path.join(tmp, "descoberta.json"), "w", encoding="utf-8") as fh:
        json.dump({"bolsa_min": 1000}, fh)
    os.environ.update(OV_DESCOBERTA_CONFIG=os.path.join(tmp, "descoberta.json"), STATE_DIR=tmp,
                      BOT_PERFIL=os.path.join(ROOT, "config/perfis/junior-backend.example.json"))
    import descobrir  # noqa: E402
    if descobrir.Ctx().vaga_conf.get("bolsa_min") != 1000:
        falhas.append("bolsa_min from descoberta.json does not reach the context")
print("FAIL: " + "; ".join(falhas) if falhas else f"stipend: {len(casos)} ok")
sys.exit(1 if falhas else 0)
