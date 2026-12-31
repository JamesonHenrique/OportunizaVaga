#!/usr/bin/env python3
"""Deterministic job-description triage: level / experience / work model / stack, from the
DESCRIPTION text and the LinkedIn official "Nivel de experiencia", before any model reasoning.
In the maintainer's private run 58% of the blocks (90 of 158) were "stack outside the profile",
found only AFTER the model opened and read the posting. This decides the obvious ones by script.

  vaga_check.py checar ARQUIVO [TITULO] [NIVEL_OFICIAL]  -> "COMPATIVEL" or "INCOMPATIVEL: motivo (evidencia)"
  (used by descobrir.py on every queue job, and by the model on the saved posting, prompt step c0)
  vaga_check.py explicar ARQUIVO [TITULO] [NIVEL_OFICIAL] [--json]
                                                         -> same verdict + each criterion confirmado/incompativel/desconhecido

CONSERVATIVE by design: it only rejects on clear evidence. Doubt -> COMPATIVEL (the model judges).

Everything is driven by the active profile (perfil.json) and the optional descoberta.json:
  bolsa_min (descoberta.json)  internship stipend must be above this; unknown is kept
  niveis / niveis_recusados   accepted / refused levels (level words come from vagas_filtros)
  experiencia_max_anos        years ceiling; a posting whose lowest requirement is above it is out
                              (null = no ceiling). Years >= 10 are company age, never a requirement.
  modelos                     accepted work models (remoto / hibrido / presencial)
  stack_evitar                foreign-stack words: 2+ of them and NONE of stack_preferida = out
  stack_preferida             the profile stack; empty = the stack rule is off
See config/descoberta.example.json for a filled example.
"""
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vagas_filtros as vf  # noqa: E402


def _n(t):
    """Lowercase, accent-free (punctuation kept: '100%', 'c#', '.net' matter here)."""
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _strip_accents(t):
    """Case-preserving accent removal (keeps uppercase state abbreviations like SP/RJ/PE distinct)."""
    t = unicodedata.normalize("NFKD", str(t or ""))
    return "".join(c for c in t if not unicodedata.combining(c))


# Seniority stated AS the role ("desenvolvedor senior", "nivel pleno", "vaga para pleno"); only the
# unambiguous words of each refused level (the title matcher of vagas_filtros also has "ii", "iv"...).
PAPEL = r"(desenvolvedor\w*|engenheir\w*|analista|programador\w*|developer|engineer|nivel|vaga)"
PALAVRAS_PAPEL = {
    "estagio": r"estagiari[oa]|intern",
    "trainee": r"trainee",
    "junior": r"junior|jr",
    "pleno": r"pleno|pl|mid[- ]?level",
    "senior": r"senior|sr",
    "especialista": r"especialista|staff",
    "lider": r"lead",
}
# LinkedIn "Nivel de experiencia" (job criteria, pt-BR and en) -> canonical levels it may mean.
OFICIAL = {
    "estagio": {"estagio"}, "internship": {"estagio"},
    "assistente": {"junior"}, "junior": {"junior"}, "entry level": {"junior"}, "associate": {"junior"},
    "iniciante": {"junior"},   # 10/10: current pt-BR label of "Entry level"; unmapped, it dropped junior jobs
    "pleno-senior": {"pleno", "senior"}, "mid-senior level": {"pleno", "senior"},
    "diretor": {"diretor"}, "director": {"diretor"}, "executivo": {"diretor"}, "executive": {"diretor"},
}
ANOS = re.compile(r"(\d{1,2})\s*\+?\s*(?:anos?|years?)\s+(?:de\s+experiencia|of\s+(?:[\w-]+\s+){0,3}experience|experience|full[- ]stack|in\b)"
                  r"|experiencia\s+(?:minima\s+)?de\s+(\d{1,2})\s*\+?\s*anos?"
                  # 10/10: "minimo 5 anos em java", "pelo menos 4 anos com", "at least 3 years" slipped through
                  r"|(?:minimo|no minimo|pelo menos|at least|minimum(?: of)?)\s+(?:de\s+)?(\d{1,2})\s*\+?\s*(?:anos?|years?)\b"
                  r"|(\d{1,2})\s*\+?\s*anos?\s+(?:atuando|trabalhando)\s+(?:com|em)\b")
# Internship stipend stated in the posting ("Bolsa: R$ 600,00", "bolsa-auxilio de R$ 800 a R$ 1.500").
ESTAGIO = re.compile(r"\b(estagi\w+|intern|internship)\b")
VALOR = r"r\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?"
BOLSA = re.compile(r"\bbolsa\b(?:[- ]aux(?:ilio|\.)?)?[^\d\n$.;]{0,30}?" + VALOR + r"(?:\s*(?:a|ate|-)\s*" + VALOR + r")?")
PRESENCIAL = re.compile(r"\b(100%\s+(presencial|on-?site)|trabalho\s+presencial|modelo\s+(de\s+trabalho\s*)?:?\s*presencial|"
                        r"regime\s+presencial|atuacao\s+presencial|work\s+model:?\s*on-?site)")
HIBRIDO = re.compile(r"\b(modelo\s+(de\s+trabalho\s*)?:?\s*hibrido|regime\s+hibrido|atuacao\s+hibrida|hibrido\s*\(\d|"
                     r"work\s+model:?\s*hybrid)")
REMOTO = re.compile(r"\b(100%\s+remot\w*|remot[oa]|remote|home\s*office|anywhere)\b")
_NEG_REMOTO = re.compile(
    r"(?:\bnao\b|\bsem\b|\bno\b|\bnot\b)(?:\s+(?:e|aceita|aceitamos|oferece|oferecemos|ha|possui|tem|existe|opcao|possibilidade|modelo|regime|trabalho|de|para|a|o|um|uma|totalmente|100%)){0,5}\s*$"
)
# Work-model keyword followed by a preposition/delimiter inside the same clause (no sentence crossing).
_MODO_LOCAL_CLAUSE = re.compile(
    r"\b(?P<modo>presencial(?:mente)?|hibrid[oa]|on[- ]?site|hybrid)\b"
    r"[^.;\n]{0,35}?\b(?:em|no|na|in)\s+(?P<rest>[^.;\n]{2,60})"
    r"|\b(?P<modo2>presencial(?:mente)?|hibrid[oa]|on[- ]?site|hybrid)\b"
    r"\s*(?:-|:|/|\()\s*(?P<rest2>[^.;\n)]{2,60})",
    re.I,
)
_BR_UF = r"(?:AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO)"
_UF_STANDALONE = re.compile(rf"(?<![A-Za-z]){_BR_UF}(?![A-Za-z])")
_CITY_UF = re.compile(rf"([A-Z][A-Za-z' -]{{1,35}}?)\s*(?:,|/|\s-\s)\s*({_BR_UF})(?![A-Za-z])")
# Words that may sit between "presencial em" and the place name ("em nossa sede em Recife").
_ENCHIMENTO = re.compile(r"^(?:(?:a|o|as|os|nossa|nosso|cidade|regiao|escritorio|sede|unidade|matriz|filial|centro|bairro|"
                         r"de|da|do|em|na|no)\b[\s,]*)+")
_KNOWN_PLACES = re.compile(
    r"\b("
    r"sao paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|recife|fortaleza|salvador|"
    r"brasilia|campinas|florianopolis|goiania|manaus|belem|joao pessoa|maceio|aracaju|vitoria|"
    r"cuiaba|campo grande|teresina|sao luis|guarulhos|osasco|barueri|alphaville|santo andre|"
    r"sao bernardo|sao jose dos campos|ribeirao preto|sorocaba|uberlandia|contagem|niteroi|"
    r"londrina|maringa|joinville|blumenau|caxias do sul|porto velho|palmas|macapa|boa vista|"
    r"rio branco|juiz de fora|feira de santana|caruaru|olinda|jaboatao|"
    r"sao jose do rio preto|piracicaba|bauru|jundiai|santos|sao vicente|praia grande|"
    r"ceara|pernambuco|paraiba|bahia|minas gerais|parana|santa catarina|rio grande do sul|"
    r"espirito santo|distrito federal|goias|amazonas|maranhao|piaui|alagoas|sergipe|"
    r"mato grosso|mato grosso do sul|tocantins|rondonia|roraima|amapa|acre|"
    r"austin|new york|san francisco|seattle|london|lisbon|lisboa|berlin|dublin|toronto"
    r")\b"
)


def _tem_remoto(t):
    """True when text mentions remote without a close preceding negation ('nao e remoto', 'sem opcao remota')."""
    for m in REMOTO.finditer(t):
        prefix = t[max(0, m.start() - 40):m.start()]
        if not _NEG_REMOTO.search(prefix):
            return True
    return False


def _extrair_lugar(raw_fragment):
    """Return a clean place evidence string when raw_fragment looks like a city/state, else ''."""
    frag = str(raw_fragment or "").strip(" \t,;:-/")
    m_cu = _CITY_UF.search(frag)
    if m_cu:
        return m_cu.group(0).strip()
    frag_low = _n(frag)
    m_kp = _KNOWN_PLACES.match(_ENCHIMENTO.sub("", frag_low))   # the place must follow the preposition
    if m_kp:
        return m_kp.group(0)
    # Match standalone uppercase state code (e.g. "SP", "RJ") only at the start of the fragment.
    m_uf = _UF_STANDALONE.match(frag)
    if m_uf:
        return m_uf.group(0)
    return ""


def _cidade_fora(texto, local, conf):
    """Return (modelo_nome, evidence) when an on-site/hybrid posting clearly points outside conf['cidades'].
    Conservative: ambiguous text with no identifiable place returns None."""
    cidades = conf.get("cidades")
    if not cidades:
        return None
    raw = _strip_accents(texto)
    for m in _MODO_LOCAL_CLAUSE.finditer(raw):
        modo_raw = (m.group("modo") or m.group("modo2") or "").lower()
        rest = m.group("rest") or m.group("rest2") or ""
        # Truncate before contrasting conjunctions that start a different clause.
        rest = re.split(r"\b(?:mas|porem|contudo|ou|e tambem|but|or)\b", rest, maxsplit=1, flags=re.I)[0]
        lugar = _extrair_lugar(rest)
        if not lugar:
            continue
        if cidades.search(_n(lugar)):
            return None  # Explicitly inside an accepted city/state.
        nome = "hibrido" if modo_raw.startswith(("hibrid", "hybrid")) else "presencial"
        return nome, f"{nome} em {lugar}"
    # Fallback: check the structured job location field when provided.
    loc_raw = _strip_accents(local).strip()
    loc_n = _n(local).strip()
    if loc_n and not cidades.search(loc_n) and not _tem_remoto(loc_n):
        lugar_loc = _extrair_lugar(loc_raw)
        if lugar_loc:
            loc_modo = re.search(r"\b(presencial|on[- ]?site|hibrid[oa]|hybrid)\b", loc_n)
            t_n = _n(texto)
            if loc_modo:
                nome = "hibrido" if loc_modo.group(1).startswith(("hibrid", "hybrid")) else "presencial"
                return nome, f"{nome} em {lugar_loc}"
            if PRESENCIAL.search(t_n):
                return "presencial", f"presencial ({lugar_loc})"
            if HIBRIDO.search(t_n):
                return "hibrido", f"hibrido ({lugar_loc})"
    return None


def _lista(palavras):
    ps = [re.escape(_n(p).strip()) for p in palavras or [] if _n(p).strip()]
    return re.compile(r"(?<![a-z0-9])(" + "|".join(sorted(ps)) + r")(?![a-z0-9])") if ps else None


def configurar(info, cfg=None):
    """Compile the profile (perfil_render.resolver output) + descoberta.json tuning."""
    cfg = cfg or {}
    aceitos = list(info["niveis"])
    baixos = {"estagio", "trainee", "junior"}
    bom = [vf.NIVEL_PALAVRAS[n] for n in aceitos]
    if "junior" in aceitos:
        bom.append(r"entry[- ]level")
    fora_palavras = [PALAVRAS_PAPEL[n] for n in info["niveis_recusados"] if n in PALAVRAS_PAPEL]
    cids = [_n(c).strip() for c in info.get("cidades") or [] if _n(c).strip()]
    cidades_rx = (re.compile(r"(?<![a-z0-9])(" + "|".join(sorted(map(re.escape, cids), key=len, reverse=True)) + r")(?![a-z0-9])")
                  if cids else None)
    return {
        "aceitos_oficial": set(aceitos) | ({"estagio"} if baixos & set(aceitos) else set()),
        "bom": re.compile(r"\b(" + "|".join(bom) + r")\b"),
        "papel_fora": re.compile(r"\b" + PAPEL + r"(\(a\))?\s+(de\s+\w+\s+)?(" + "|".join(fora_palavras) + r")\b")
                      if fora_palavras else None,
        "estrito": set(aceitos) <= baixos,   # title without an accepted level word is a signal only for entry-level profiles
        "max_anos": info.get("experiencia_max_anos"),
        "modelos": info["modelos"],
        "cidades": cidades_rx,
        "bolsa_min": cfg.get("bolsa_min"),
        "stack_fora": _lista(cfg.get("stack_evitar")),
        "stack_boa": _lista(cfg.get("stack_preferida")),
    }


def avaliar(texto, titulo="", nivel_oficial=None, conf=None, local=""):
    """(True, "") when compatible or doubtful; (False, 'motivo (evidencia)') on clear evidence.
    nivel_oficial = LinkedIn "Nivel de experiencia" when known (e.g. "Pleno-senior", "Junior").
    local = optional structured location field from the job card/API (e.g. "São Paulo, SP").
    conf = configurar(...) result; default = the active profile."""
    conf = conf or carregar_conf()
    t, ti = _n(texto), _n(titulo)
    of = _n(nivel_oficial).strip() if nivel_oficial else ""
    titulo_bom = bool(conf["bom"].search(ti))
    # The OFFICIAL level beats the title ("Junior Java Developer" listed as Pleno-senior is out), and
    # for entry-level profiles a title without a level word needs a compatible official level.
    canon = OFICIAL.get(of)
    if of and canon is not None and not (canon & conf["aceitos_oficial"]):
        return False, f"nivel oficial LinkedIn: {nivel_oficial}"
    teto = conf["max_anos"]
    anos = [n for n in (int(next(g for g in x.groups() if g)) for x in ANOS.finditer(t)) if n < 10]   # >=10 is company age
    # 10/10: "Nao aplicavel" is what most Brazilian recruiters leave in the field (175 queue drops in 7 days);
    # it says nothing, so the description decides: an accepted level word near the top or a years ask within
    # the ceiling keeps the job, anything else is still out.
    if of and canon is None and conf["estrito"] and not titulo_bom and not (
            conf["bom"].search(t[:600]) or (teto is not None and anos and max(anos) <= teto)):
        return False, f"titulo sem nivel aceito e nivel oficial '{nivel_oficial}'"
    aceito = titulo_bom or bool(canon and canon & conf["aceitos_oficial"]) or bool(conf["bom"].search(t[:600]))
    m = conf["papel_fora"].search(t) if conf["papel_fora"] else None
    if m and not aceito:
        return False, f"nivel ({m.group(0)[:40]})"
    if teto is not None and anos and min(anos) > teto:
        return False, f"experiencia ({min(anos)}+ anos exigidos, teto do perfil {teto})"
    minimo = conf.get("bolsa_min")
    if minimo and ESTAGIO.search(ti):   # unknown stipend is kept; only a stated one at or below the floor drops
        valores = [int(g.replace(".", "")) for x in BOLSA.finditer(t) for g in x.groups() if g]
        if valores and max(valores) <= minimo:
            return False, f"bolsa (R$ {max(valores)}, precisa ser acima de {minimo})"
    modelos = conf["modelos"]
    escape = "remoto" in modelos and _tem_remoto(t)
    for nome, rx in (("presencial", PRESENCIAL), ("hibrido", HIBRIDO)):
        m = rx.search(t)
        if m and nome not in modelos and not escape:
            return False, f"modelo ({m.group(0)[:40]})"
    if not escape:
        fora_cid = _cidade_fora(texto, local, conf)
        if fora_cid:
            return False, f"modelo ({fora_cid[1][:40]} fora das cidades do perfil)"
    if conf["stack_fora"] and conf["stack_boa"]:   # both lists empty/one empty = rule off
        fora = {x.group(0) for x in conf["stack_fora"].finditer(t)}
        boa = {x.group(0) for x in conf["stack_boa"].finditer(t)}
        if len(fora) >= 2 and not boa:
            return False, f"stack ({', '.join(sorted(fora))[:60]}; nada do perfil)"
    return True, ""


CONTRATO = re.compile(r"\b(clt|pj|pessoa juridica|cooperad\w*|estagio|temporari[oa]|freela\w*|contractor|full[- ]time)\b")
SALARIO = re.compile(r"(r\$|us\$|usd|brl)\s*\d[\d.,]*(\s*(mil|k))?")
ESTADOS = ("confirmado", "incompativel", "desconhecido")


def explicar(texto, titulo="", nivel_oficial=None, conf=None, local=""):
    """Explainable view of the SAME rules as avaliar() (10/10). Never changes the verdict: avaliar() decides.

    Returns {"compativel": bool, "motivo": str, "criterios": {...}, "cobertura": "c/t"} where each criterio is
    {"estado": confirmado | incompativel | desconhecido, "evidencia": str}:
      nivel        accepted level word in title/description or LinkedIn official level
      experiencia  years required vs. the profile ceiling (experiencia_max_anos)
      modelo       remote / hybrid / on-site stated vs. accepted modelos and cidades
      stack        profile stack (stack_preferida) and foreign stack (stack_evitar) found in the text
      contrato     contract type stated (informational: the profile has no contract rule)
      salario      salary stated (informational)
    Missing information is "desconhecido", never "confirmado". cobertura = confirmed criteria / criteria that
    have a rule (nivel, experiencia, modelo, stack when configured). It is NOT a probability of being hired."""
    conf = conf or carregar_conf()
    ok, motivo = avaliar(texto, titulo, nivel_oficial, conf, local=local)
    t, ti = _n(texto), _n(titulo)
    of = _n(nivel_oficial).strip() if nivel_oficial else ""
    c = {}
    m = conf["bom"].search(ti) or conf["bom"].search(t[:600])
    canon = OFICIAL.get(of)
    if motivo.startswith(("nivel", "titulo sem nivel")):
        c["nivel"] = ("incompativel", motivo)
    elif m:
        c["nivel"] = ("confirmado", m.group(0))
    elif canon and canon & conf["aceitos_oficial"]:
        c["nivel"] = ("confirmado", f"nivel oficial {nivel_oficial}")
    else:
        c["nivel"] = ("desconhecido", "nenhum nivel aceito citado")
    anos = [n for n in (int(next(g for g in x.groups() if g)) for x in ANOS.finditer(t)) if n < 10]
    teto = conf["max_anos"]
    if not anos:
        c["experiencia"] = ("desconhecido", "anos exigidos nao informados")
    elif teto is not None and min(anos) > teto:
        c["experiencia"] = ("incompativel", f"{min(anos)}+ anos, teto {teto}")
    else:
        c["experiencia"] = ("confirmado", f"{min(anos)} ano(s)" + ("" if teto is None else f", teto {teto}"))
    achados = [n for n, rx in (("remoto", REMOTO), ("hibrido", HIBRIDO), ("presencial", PRESENCIAL)) if rx.search(t)]
    if motivo.startswith("modelo"):
        c["modelo"] = ("incompativel", motivo)
    elif any(n in conf["modelos"] for n in achados):
        c["modelo"] = ("confirmado", ", ".join(n for n in achados if n in conf["modelos"]))
    else:
        c["modelo"] = ("desconhecido", "modelo de trabalho nao informado")
    boa = sorted({x.group(0) for x in conf["stack_boa"].finditer(t)}) if conf["stack_boa"] else []
    fora = sorted({x.group(0) for x in conf["stack_fora"].finditer(t)}) if conf["stack_fora"] else []
    if motivo.startswith("stack"):
        c["stack"] = ("incompativel", motivo)
    elif boa:
        c["stack"] = ("confirmado", ", ".join(boa[:8]) + (f" (fora: {', '.join(fora[:4])})" if fora else ""))
    elif conf["stack_boa"]:
        c["stack"] = ("desconhecido", "nenhuma tecnologia do perfil citada" + (f" (fora: {', '.join(fora[:4])})" if fora else ""))
    mc, ms = CONTRATO.search(t), SALARIO.search(t)
    c["contrato"] = ("confirmado", mc.group(0)) if mc else ("desconhecido", "tipo de contrato nao informado")
    c["salario"] = ("confirmado", ms.group(0).rstrip(".,")) if ms else ("desconhecido", "salario nao informado")
    com_regra = [k for k in ("nivel", "experiencia", "modelo", "stack") if k in c]
    conf_n = sum(1 for k in com_regra if c[k][0] == "confirmado")
    return {"compativel": ok, "motivo": motivo,
            "criterios": {k: {"estado": e, "evidencia": ev[:120]} for k, (e, ev) in c.items()},
            "cobertura": f"{conf_n}/{len(com_regra)}"}


def carregar_conf():
    """Active profile + descoberta.json, the same lookup as descobrir.py."""
    paths = vf.resolve_paths()
    return configurar(vf.perfil_resolvido(paths["perfil_file"]), vf.descoberta_config(paths))


def main(argv):
    if len(argv) >= 2 and argv[0] in ("checar", "explicar"):
        try:
            with open(argv[1], encoding="utf-8", errors="ignore") as fh:
                texto = fh.read()
        except OSError as e:
            print(f"erro: {e}")
            return 2
        args = []
        local = ""
        i = 2
        while i < len(argv):
            if argv[i] == "--json":
                i += 1
                continue
            if argv[i] == "--local" and i + 1 < len(argv):
                local = argv[i + 1]
                i += 2
                continue
            args.append(argv[i])
            i += 1
        titulo, oficial = (args[0] if args else ""), (args[1] if len(args) > 1 else None)
        if argv[0] == "explicar":
            e = explicar(texto, titulo, oficial, local=local)
            if "--json" in argv:
                print(json.dumps(e, ensure_ascii=False))
            else:
                print(("COMPATIVEL" if e["compativel"] else f"INCOMPATIVEL: {e['motivo']}") + f" | criterios confirmados {e['cobertura']}")
                for k, v in e["criterios"].items():
                    print(f"  {k:<12} {v['estado']:<13} {v['evidencia']}")
            return 0 if e["compativel"] else 1
        ok, motivo = avaliar(texto, titulo, oficial, local=local)
        print("COMPATIVEL" if ok else f"INCOMPATIVEL: {motivo}")
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
