#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mede a cobertura do CV pelos termos tecnicos do anuncio (sanidade ATS).

Uso:
    python3 check_ats.py <anuncio.txt> <cv.pdf>

- Extrai o texto do PDF com pdftotext (mesma visao de um ATS que faz parsing).
- Extrai os termos tecnicos do anuncio (fora da lista de palavras genericas).
- Imprime % de cobertura e o que FALTA, separando:
    * no perfil    -> da pra colocar no CV (acao do agente)
    * fora do perfil -> nao da pra inventar (sinal de desalinhamento da vaga)
- Exit 0 se a cobertura dos termos do perfil for >= 75%; senao exit 1 (acao).
  Exit 1 tambem quando o anuncio nao tem NENHUM termo do perfil (vaga desalinhada).
  Exit 2 quando a cobertura nao e verificavel: perfil (dados_candidato.json) ilegivel,
  anuncio/PDF ausente ou PDF sem texto extraivel. Isso nunca conta como "OK".
- Termo presente = palavra inteira no CV ("java" nao e coberto por "javascript").
- A % mede so cobertura de palavras-chave; nao e nota de qualidade do CV nem
  chance de aprovacao em ATS.

NUNCA use texto invisivel/branco para "encher" keyword — ATS moderno (Workday,
Greenhouse) detecta e sinaliza fraude.
"""
import json
import os
import re
import subprocess
import sys
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
# loop.sh exports DADOS_CANDIDATO_FILE; standalone runs fall back to bot/dados_candidato.json
DADOS_JSON = os.environ.get("DADOS_CANDIDATO_FILE") or os.path.join(AQUI, "dados_candidato.json")

COBERTURA_MINIMA = 75
# Short tech names only count when capitalized ("Go", "QA"), so "go" in prose stays out; one-letter languages
# (R, C) only when the profile lists them — a stray "C)" in a list is not the C language.
CURTOS_TECNICOS = {"go", "qa", "ui", "ux", "ml", "ai", "bi", "ia"}


class NaoVerificavel(Exception):
    """Coverage cannot be measured (missing input, unreadable PDF): exit 2, never an OK."""

STOPWORDS = set("""
a o as os um uma uns umas de do da dos das em no na nos nas por para pelo pela
com sem sobre entre ate apos ante contra desde perante e ou mas que se como
quando onde qual quais quem cujo porque pois mais menos muito muitos muitas
pouco poucas todo toda todos todas outro outra outros outras mesmo mesma
este esta estes estas esse essa esses essas aquele aquela isto isso aquilo
ser estar ter haver fazer ficar poder dever precisar querer dizer terem
vaga vagas candidato candidatos empresa empresas grupo area areas cargo cargos
requisito requisitos obrigatorio obrigatoria obrigatorios obrigatorias
desejavel diferencial diferenciais bonus plus excelente otima otimo boa bom
experiencia experiencia anos ano vez dia dias mes meses equipe time trabalhar
trabalho atuar atuacao atuacao desenvolvimento desenvolvedor dev analista
programador estagio trainee júnior junior pleno senior senioridade
remoto remota hibrido presencial modelo modalidade beneficios beneficio
salario remuneracao contratacao processo seletivo selecionar candidatura
inscricao prazo adicionais desejamos buscamos procuramos precisamos
nivel níveis niveis conhecimento conhecimentos habilidade habilidades
ingles espanhol portugues idioma idiomas formacao formado formada curso
superior tecnologico faculdade universidade
conhecimento familiaridade dominio dominio nocoes noções basico básico
diferencial obrigatorio: desejavel: diferencial: bonus: essencial:
vamos nosso nossa seus suas ele ela eles elas
day force transmission nubank picpay ifood totvs ciandt
oferecemos oportunidade posicao posicoes descricao descricaoismo
""".split())

# vocabulario tecnico comum (mesmo fora do perfil) p/ sinalizar desalinhamento
TECH_VOCAB = set("""
python java javascript typescript angular react vue next nuxt nodejs node
spring springboot boot security mvc rest soap graphql grpc websocket
kafka rabbitmq activemq redis memcached mongodb postgres postgresql mysql
sqlite oracle sqlserver dynamodb elasticsearch opensearch
docker kubernetes openshift terraform ansible jenkins github gitlab bitbucket
aws azure gcp cloudflare linux windows unix bash powershell
php ruby rails go golang rust kotlin swift scala dart
html css sass tailwind bootstrap material angularjs jquery
jwt oauth2 sso saml keycloak okta
unittest junit mockito pytest jest cypress selenium
agile scrum kanban jira notion
rpa uipath automation anywhere blueprism power automate zapier make n8n
gemini openai gpt llm ia inteligencia
microservicos microsservicos mensageria eventdriven soa mvc etl elt
ci/cd devops sre
""".split())


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", s).strip().lower()


def _carregar_dados():
    """Load candidate profile JSON; None when missing, corrupt, or not an object."""
    try:
        with open(DADOS_JSON, encoding="utf-8") as fh:
            dados = json.load(fh)
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def _allowlist_from_dados(dados):
    exp = dados.get("experiencia", {}) if isinstance(dados.get("experiencia"), dict) else {}
    partes = list(exp.get("tecnologias", []))
    partes += list(exp.get("stacks_similares_jr", []) or [])
    partes += list(exp.get("stacks_similares", []) or [])
    partes += [p for p in str(dados.get("palavras_chave_ats", "")).split(",") if p.strip()]
    allow = set()
    for p in partes:
        p = p.strip()
        if not p:
            continue
        allow.add(norm(p))
        for pedaco in re.split(r"[/,;(]| \+ ", p):
            if len(norm(pedaco)) >= 3:
                allow.add(norm(pedaco))
    return allow


def _allowlist_perfil():
    """Profile terms; None when the profile cannot be read (missing, corrupt, not an object)."""
    dados = _carregar_dados()
    return None if dados is None else _allowlist_from_dados(dados)


def _texto_pdf(path):
    txt = None
    try:
        out = subprocess.run(["pdftotext", path, "-"], capture_output=True,
                             text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            txt = out.stdout
    except (OSError, subprocess.TimeoutExpired):
        txt = None
    if not txt:  # fallback pypdf (mesma base instalada p/ gerar_cv)
        try:
            from pypdf import PdfReader
            txt = "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
        except Exception:
            raise NaoVerificavel("sem extrator de texto (pdftotext/pypdf) — nao da para avaliar o CV")
    if not txt.strip():
        raise NaoVerificavel("nao extraiu texto de %s (PDF invalido?)" % path)
    return txt


def presente(termo, texto):
    """Whole-term match: 'java' is not covered by 'javascript', 'go' not by 'google'.
    Terms of up to 2 letters also treat '-' as part of a word, so 'go' is not covered by 'go-live'."""
    borda = "a-z0-9+#" + ("-" if len(termo) <= 2 else "")
    return re.search("(?<![%s])" % borda + re.escape(termo) + "(?![%s])" % borda, texto) is not None


def termos_tecnicos(texto, allow):
    """Tokens tecnicos do anuncio: no perfil, no vocabulario tecnico, ou
    claramente tecnico (digito/simbolo/caixa mista). Genericos caem fora."""
    vistos, ordem = set(), []
    for m in re.finditer(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9+#./_-]*", texto):
        orig = m.group(0).strip("._-")
        n = norm(orig)
        if len(orig) < 3 and not (orig[:1].isupper() and (n in allow or n in CURTOS_TECNICOS)):
            continue
        if n in STOPWORDS or n in vistos:
            continue
        tecnico = (n in allow or n in TECH_VOCAB
                   or re.search(r"[0-9+#./]", orig)
                   or any(c.isupper() for c in orig[1:]))
        if not tecnico:
            continue
        vistos.add(n)
        ordem.append((n, orig))
    return ordem


_REQ_HEADINGS = re.compile(
    r"^(?:(?:principais\s+)?requisitos(?:\s+(?:obrigatorios|basicos|minimos|tecnicos|essenciais|da vaga|e\s+qualificacoes))?"
    r"|pre[- ]?requisitos"
    r"|qualificacoes(?:\s+(?:obrigatorias|minimas|basicas|necessarias))?"
    r"|o que (?:voce precisa|esperamos|buscamos)"
    r"|requirements|required qualifications|mandatory requirements|must[- ]have|minimum qualifications|basic qualifications)$"
)
_DES_HEADINGS = re.compile(
    r"^(?:diferencia(?:l|is)|requisitos\s+desejaveis|desejave(?:l|is)|sera\s+(?:um\s+|considerado\s+)?diferencial"
    r"|e\s+um\s+diferencial|o que conta como diferencial|bonus|plus|nice[- ]to[- ]have"
    r"|preferred qualifications|good[- ]to[- ]have|extras?)$"
)
_END_HEADINGS = re.compile(
    r"^(?:responsabilidades|atividades|o que voce vai fazer|beneficios|sobre a empresa|sobre nos"
    r"|etapas|processo seletivo|como se candidatar|regime|modelo de trabalho|remuneracao|salario"
    r"|localizacao|local de trabalho|informacoes adicionais|responsibilities|benefits|about us"
    r"|what you will do|how to apply|compensation|location)$"
)
_INLINE_REQ = re.compile(
    r"\b(requisitos(?:\s+(?:obrigatorios|basicos|minimos))?|pre[- ]?requisitos|requirements|must[- ]have)\s*:\s*(.+)",
    re.I,
)
_INLINE_STOP = re.compile(
    r"\b(?:diferencia(?:l|is)|desejave(?:l|is)|nice[- ]to[- ]have|preferred|bonus|beneficios|responsabilidades|benefits)\s*:",
    re.I,
)
_INLINE_DES_MARK = re.compile(
    r"\(\s*(?:diferencial|desejavel|opcional|plus|nice[- ]to[- ]have)\s*\)"
    r"|\b(?:sera um diferencial|como diferencial|nao obrigatori[oa]|nice[- ]to[- ]have)\b"
)
_BULLET = re.compile(r"^\s*(?:[-*•–—]|\d+[.)])\s*")

_DEGREE_REQ = re.compile(
    r"\b(?:ensino\s+superior\s+completo|formacao\s+(?:superior|academica)?\s*completa"
    r"|graduacao\s+completa|superior\s+completo|bachelor'?s?\s+degree\s+required"
    r"|degree\s+(?:completed|required))\b"
)
_YEARS_REQ = re.compile(
    r"(?:minimo|no minimo|pelo menos|at least|minimum(?: of)?)\s+(?:de\s+)?(\d{1,2})\s*\+?\s*(?:anos?|years?)\b"
    r"|(\d{1,2})\s*\+?\s*(?:anos?|years?)\s+(?:de\s+experiencia|of\s+(?:[\w-]+\s+){0,3}experience|experience)\b"
)
_LANG_REQ = re.compile(
    r"\b(ingles|english|espanhol|spanish)\b[^.;,\n]{0,25}?\b(fluente|fluent|nativo|native|avancado|advanced|c2|c1|b2|intermediario)\b"
    r"|\b(fluente|fluent|nativo|native|avancado|advanced|c2|c1|b2|intermediario)\b[^.;,\n]{0,15}?\b(ingles|english|espanhol|spanish)\b"
)
_CITY_REQ = re.compile(
    r"\b(?:residir|morar|presencial(?:mente)?|hibrid[oa]|on[- ]?site|hybrid)\b[^.;\n]{0,30}?\b(?:em|no|na|in)\s+([^.;\n()]{2,50})",
    re.I,
)
_LANG_LEVEL = {
    "basico": 1, "basic": 1, "a1": 1, "a2": 1,
    "intermediario": 2, "intermediate": 2, "b1": 2,
    "b2": 3,
    "avancado": 4, "advanced": 4, "c1": 4,
    "fluente": 5, "fluent": 5, "nativo": 5, "native": 5, "c2": 5,
}
_LANG_KEY = {
    "ingles": "ingles", "english": "ingles",
    "espanhol": "espanhol", "spanish": "espanhol",
}
_NEG_REMOTO_ATS = re.compile(r"\b(?:nao|sem|no)\b[^.;\n]{0,25}\bremot\w*")
_REMOTO_ATS = re.compile(r"\b(?:remot[oa]|remote|home\s*office|anywhere)\b")


def _clean_heading(line):
    return norm(_BULLET.sub("", line).strip(" :#*_-"))


def _split_inline_items(chunk):
    parts = []
    for seg in re.split(r"[;\n]+", chunk):
        seg = seg.strip(" .")
        if not seg:
            continue
        if "," in seg and len(seg.split()) <= 18:
            parts.extend(p.strip(" .") for p in seg.split(",") if p.strip(" ."))
        else:
            parts.append(seg)
    return parts


def _extrair_requisitos_obrigatorios(texto):
    """Extract mandatory requirement items from a job posting.
    Returns (section_found: bool, items: list[str]). Desirable sections/markers are excluded."""
    lines = texto.splitlines()
    found = False
    mode = None  # "req" | "des" | None
    items = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        h = _clean_heading(stripped)
        if _DES_HEADINGS.match(h):
            mode = "des"
            continue
        if _REQ_HEADINGS.match(h):
            found = True
            mode = "req"
            continue
        if _END_HEADINGS.match(h):
            mode = None
            continue
        m_inline = _INLINE_REQ.search(stripped)
        if m_inline:
            found = True
            chunk = m_inline.group(2)
            stop = _INLINE_STOP.search(chunk)
            if stop:
                chunk = chunk[:stop.start()]
            for p in _split_inline_items(chunk):
                if not _INLINE_DES_MARK.search(norm(p)):
                    items.append(p)
            continue
        if mode == "req":
            item = _BULLET.sub("", stripped).strip()
            if item and not _INLINE_DES_MARK.search(norm(item)):
                items.append(item)
    return found, items


def _candidate_degree_incomplete(dados):
    form = dados.get("formacao")
    if isinstance(form, dict):
        status = norm(form.get("status") or "")
        if any(w in status for w in ("cursando", "em andamento", "andamento", "incompleto", "previsao")):
            return True
        if any(w in status for w in ("concluido", "concluida", "completo", "completa", "formado", "formada")):
            return False
    elif isinstance(form, str):
        fn = norm(form)
        if any(w in fn for w in ("cursando", "em andamento", "previsao")):
            return True
    elif isinstance(form, list):
        has_complete = False
        has_progress = False
        for entry in form:
            fn = norm(json.dumps(entry, ensure_ascii=False))
            if any(w in fn for w in ("concluido", "concluida", "completo", "completa", "formado")):
                has_complete = True
            if any(w in fn for w in ("cursando", "em andamento", "previsao")):
                has_progress = True
        if has_progress and not has_complete:
            return True
    return False


def _candidate_years(dados):
    exp = dados.get("experiencia") if isinstance(dados.get("experiencia"), dict) else {}
    for val in (exp.get("anos"), dados.get("experiencia_max_anos")):
        if isinstance(val, (int, float)):
            return val
    return None


def _candidate_lang_level(dados, lang_key):
    idiomas = dados.get("idiomas")
    if isinstance(idiomas, dict):
        for k, v in idiomas.items():
            if _LANG_KEY.get(norm(k)) == lang_key:
                vn = norm(v)
                for lbl, lvl in _LANG_LEVEL.items():
                    if re.search(r"\b" + re.escape(lbl) + r"\b", vn):
                        return lvl
    elif isinstance(idiomas, (list, str)):
        text = " ".join(str(x) for x in idiomas) if isinstance(idiomas, list) else idiomas
        tn = norm(text)
        for m in _LANG_REQ.finditer(tn):
            lk = _LANG_KEY.get(m.group(1) or m.group(4))
            lbl = m.group(2) or m.group(3)
            if lk == lang_key and lbl in _LANG_LEVEL:
                return _LANG_LEVEL[lbl]
    return None


def _candidate_cities(dados):
    cids = []
    if isinstance(dados.get("cidades"), list):
        cids.extend(norm(c) for c in dados["cidades"] if norm(c))
    if dados.get("local"):
        for part in re.split(r"[,/\-]", str(dados["local"])):
            p = norm(part)
            if len(p) >= 2:
                cids.append(p)
    return list(dict.fromkeys(cids))


def _posting_has_remote(texto):
    tn = norm(texto)
    for m in _REMOTO_ATS.finditer(tn):
        prefix = tn[max(0, m.start() - 35):m.start()]
        if not _NEG_REMOTO_ATS.search(prefix):
            return True
    return False


def _eliminatory_reason(item, dados, has_remote):
    """Return a short Portuguese reason string if a mandatory item is eliminatory and unmet, else None."""
    inorm = norm(item)
    if (_DEGREE_REQ.search(inorm) and not re.search(r"\b(?:cursando|andamento|in progress)\b", inorm)
            and _candidate_degree_incomplete(dados)):
        return "formacao superior completa exigida (perfil em andamento)"
    cand_years = _candidate_years(dados)
    if cand_years is not None:
        years = [int(next(g for g in m.groups() if g)) for m in _YEARS_REQ.finditer(inorm)]
        years = [y for y in years if y < 10]
        if years and min(years) > cand_years:
            return f"minimo de {min(years)} anos exigido (perfil: {cand_years})"
    for m in _LANG_REQ.finditer(inorm):
        lang_raw = m.group(1) or m.group(4)
        lvl_raw = m.group(2) or m.group(3)
        lang_key = _LANG_KEY.get(lang_raw)
        req_lvl = _LANG_LEVEL.get(lvl_raw)
        cand_lvl = _candidate_lang_level(dados, lang_key) if lang_key else None
        if req_lvl and cand_lvl is not None and cand_lvl < req_lvl:
            return f"{lang_key} {lvl_raw} exigido (abaixo do perfil)"
    if not has_remote:
        cidades = _candidate_cities(dados)
        if cidades:
            cid_rx = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(c) for c in cidades) + r")(?![a-z0-9])")
            m_city = _CITY_REQ.search(item)
            if m_city:
                req_place = re.split(r"\b(?:ou|mas|or|but)\b", m_city.group(1), maxsplit=1, flags=re.I)[0].strip(" ,;:-/")
                req_place_n = norm(req_place)
                if req_place_n and not cid_rx.search(req_place_n):
                    # Ensure fragment looks like a city/state (capitalized word or City/UF), not prose.
                    if re.search(r"[A-Z][a-z]+|[A-Z]{2}\b", req_place):
                        return f"cidade exigida ({req_place[:35]}) fora do perfil"
    return None


def avaliar_requisitos(texto_anuncio, texto_cv, dados, allow):
    """Rule-based mandatory requirements decision (no LLM calls)."""
    encontrada, itens = _extrair_requisitos_obrigatorios(texto_anuncio)
    if not encontrada:
        return {"encontrada": False, "atendidos": [], "faltando": [], "eliminatorios": []}
    has_remote = _posting_has_remote(texto_anuncio)
    atendidos, faltando, eliminatorios = [], [], []
    for item in itens:
        elim = _eliminatory_reason(item, dados, has_remote)
        if elim:
            eliminatorios.append((item, elim))
            continue
        ts = termos_tecnicos(item, allow)
        if ts:
            if all(presente(n, texto_cv) for n, _ in ts):
                atendidos.append(item)
            else:
                faltando.append(item)
    return {
        "encontrada": True,
        "atendidos": atendidos,
        "faltando": faltando,
        "eliminatorios": eliminatorios,
    }


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    anuncio_path, cv_path = argv[1], argv[2]
    for p in (anuncio_path, cv_path):
        if not os.path.exists(p):
            print("NAO VERIFICAVEL: arquivo nao encontrado: %s — isto nao conta como aprovado." % p)
            return 2

    dados = _carregar_dados()
    if dados is None:
        print("NAO VERIFICAVEL: perfil ilegivel ou ausente (%s) — sem ele a cobertura do perfil nao "
              "pode ser medida. Corrija o arquivo; isto nao conta como aprovado." % DADOS_JSON)
        return 2
    allow = _allowlist_from_dados(dados)
    try:
        texto_cv = norm(_texto_pdf(cv_path))
    except NaoVerificavel as e:
        print("NAO VERIFICAVEL: %s — isto nao conta como aprovado." % e)
        return 2
    with open(anuncio_path, encoding="utf-8", errors="replace") as fh:
        texto_an = fh.read()

    termos = termos_tecnicos(texto_an, allow)
    if not termos:
        print("Nenhum termo tecnico encontrado no anuncio — confira o arquivo.")
        return 1

    no_perfil, fora_perfil = [], []
    for n, orig in termos:
        (no_perfil if n in allow else fora_perfil).append((n, orig))

    presentes = [(n, o) for n, o in termos if presente(n, texto_cv)]
    faltando_perfil = [(n, o) for n, o in no_perfil if not presente(n, texto_cv)]
    faltando_fora = [(n, o) for n, o in fora_perfil if not presente(n, texto_cv)]

    cob_geral = round(100.0 * len(presentes) / len(termos))
    cob_perfil = (round(100.0 * (len(no_perfil) - len(faltando_perfil))
                        / len(no_perfil)) if no_perfil else None)

    print("termos tecnicos no anuncio: %d (perfil: %d | fora do perfil: %d)"
          % (len(termos), len(no_perfil), len(fora_perfil)))
    print("cobertura geral do CV: %d%%" % cob_geral)
    if cob_perfil is not None:
        print("cobertura dos termos DO PERFIL: %d%%" % cob_perfil)
    if faltando_perfil:
        print("FALTA no CV (presente no perfil — confira se faz sentido no CV real): "
              + ", ".join(o for _, o in faltando_perfil))
    if faltando_fora:
        print("fora do perfil (NAO invente; sinal de desalinhamento da vaga): "
              + ", ".join(o for _, o in faltando_fora))

    req = avaliar_requisitos(texto_an, texto_cv, dados, allow)
    if not req["encontrada"]:
        print("requisitos obrigatorios: secao nao reconhecida — nao reprovado por esse criterio.")
    else:
        if req["atendidos"]:
            print("requisitos obrigatorios atendidos: " + "; ".join(req["atendidos"]))
        if req["faltando"]:
            print("requisitos obrigatorios faltando: " + "; ".join(req["faltando"]))
        if req["eliminatorios"]:
            print("requisitos eliminatorios nao atendidos: "
                  + "; ".join(f"{item} ({motivo})" for item, motivo in req["eliminatorios"]))

    if req["eliminatorios"]:
        print("REPROVADO: requisito eliminatorio nao atendido — "
              + "; ".join(motivo for _, motivo in req["eliminatorios"]))
        return 1
    if cob_perfil is None:
        print("REPROVADO: nenhum termo tecnico do anuncio esta no perfil — vaga desalinhada; "
              "reavalie se vale candidatar (nao invente termos).")
        return 1
    if cob_perfil < COBERTURA_MINIMA:
        print("REPROVADO: cobertura do perfil < %d%% — ajuste o spec e gere de novo."
              % COBERTURA_MINIMA)
        return 1
    print("OK: cobertura suficiente para anexar.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
