#!/usr/bin/env python3
"""Jerimum Jobs collector (offline)."""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "bot"))
import descobrir  # noqa: E402
import fontes_boards as fb  # noqa: E402

lista = (RAIZ / "tests/fixtures/boards/jerimum.html").read_text(encoding="utf-8")
vaga = ('<meta content="ACME LTDA publicou essa oportunidade no JerimumJobs">'
        '<button>Tenho Interesse</button><p>Estágio presencial, bolsa R$ 1.200.</p><h3>Sobre a empresa</h3><p>x</p>')
pedidos = []


def get(url):
    pedidos.append(url)
    return lista if url.endswith("/listar") else vaga


fb.time.sleep = lambda s: None
jobs = fb.fetch_jerimum("", get)
falhas = [n for n, ok in [
    ("two cards parsed", sorted(j["id"] for j in jobs) == ["jerimum:1654", "jerimum:1672"]),
    ("local is Natal without a work model", all(j["local"] == "Natal, RN" for j in jobs)),
    ("company and description come from the job page", jobs and jobs[0]["empresa"] == "ACME LTDA"
     and jobs[0]["_descricao"] == "Estágio presencial, bolsa R$ 1.200."),
    ("listing plus one request per job", len(pedidos) == 3),
    ("extra certificate only for that host", descobrir.contexto_tls("jerimumjobs.imd.ufrn.br") is not None
     and descobrir.contexto_tls("www.linkedin.com") is None),
    ("registered as a board", fb.BOARDS["jerimum"] is fb.fetch_jerimum),
] if not ok]
print("FAIL: " + "; ".join(falhas) if falhas else "jerimum: 0 falha(s)")
sys.exit(1 if falhas else 0)
