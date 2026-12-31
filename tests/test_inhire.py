#!/usr/bin/env python3
"""InHire collector (offline)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))
import descobrir as d  # noqa: E402

pedidos = []
PAGINA = {"jobsPage": [
    {"jobId": "a1", "displayName": " Desenvolvedor Java Junior", "workplaceType": "Remote", "location": "BR", "status": "published"},
    {"jobId": "a2", "displayName": "DevOps Sênior", "workplaceType": "Remote", "location": "BR", "status": "published"},
    {"jobId": "a3", "displayName": "Vaga fechada Junior", "workplaceType": "Remote", "status": "closed"},
    {"jobId": "a4", "displayName": "Analista Junior", "workplaceType": "On-site", "locationCity": "Porto Alegre", "locationState": "RS", "status": "published"},
]}


def falso_get(url, timeout=20, tentativas=3, cabecalhos=None):
    pedidos.append((url, cabecalhos["X-Tenant"]))
    if url == d.INHIRE_API:
        return json.dumps(PAGINA)
    return json.dumps({"tenantName": "Acme", "description": "<p>Java &amp; Spring</p>", "publishedAt": "2026-12-01T10:00:00Z"})


d.get = falso_get
d.motivo_filtro = lambda ctx, v, pular: "nivel" if "Sênior" in v["titulo"] else ("modelo" if "Porto" in v["local"] else None)
ctx = SimpleNamespace(cfg={"inhire_tenants": ["acme", "beta", "gama"], "inhire_por_coleta": 1, "boards_intervalo_min": 180})
vagas = d.inhire(ctx, agora_s=0, pausa=0)
primeiro = {t for _, t in pedidos}
pedidos.clear()
d.inhire(ctx, agora_s=180 * 60, pausa=0)
segundo = {t for _, t in pedidos}
ok_vaga = next(v for v in vagas if v["id"] == "inhire:a1")
falhas = [n for n, ok in [
    ("closed jobs are left out", sorted(v["id"] for v in vagas) == ["inhire:a1", "inhire:a2", "inhire:a4"]),
    ("detail only for jobs that pass the filter", ok_vaga["_descricao"] == "Java & Spring" and ok_vaga["publicada"] == "2026-12-01"
     and all("_descricao" not in v for v in vagas if v["id"] != "inhire:a1")),
    ("url, company and location", ok_vaga["url"] == "https://acme.inhire.app/vagas/a1/vaga" and ok_vaga["empresa"] == "Acme"
     and ok_vaga["local"] == "remoto" and vagas[-1]["local"] == "presencial - Porto Alegre, RS"),
    ("tenants rotate between collections", primeiro == {"acme"} and segundo == {"beta"}),
    ("no tenants, no requests", d.inhire(SimpleNamespace(cfg={"inhire_tenants": []})) == []),
] if not ok]
print("FAIL: " + "; ".join(falhas) if falhas else "inhire: 0 falha(s)")
sys.exit(1 if falhas else 0)
