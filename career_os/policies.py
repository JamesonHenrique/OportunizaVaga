"""Políticas não negociáveis, sanitização, anti-SSRF, bloqueio Gupy e datas UTC/America/Fortaleza."""
from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

FORTALEZA_TZ = timezone(timedelta(hours=-3), name="America/Fortaleza")

# Domínios proibidos para NOVAS candidaturas (histórico é read-only).
GUPY_DOMAINS = (
    "gupy.io",
    "gupy.com.br",
    "gupy.ai",
)

# Parâmetros de rastreamento removidos na URL canônica.
_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "refid",
    "trackingid", "trk", "trkinfo", "midtoken", "midsig", "lipi",
}

# Padrões de páginas de lista/busca (não são anúncio individual).
_LISTING_PATH_RX = re.compile(
    r"(/jobs/search|/vagas/?$|/vagas\?|/search/?$|/buscar/?$|/jobs/?$|"
    r"/jobs/collections|/job-search|/oportunidades/?$)",
    re.I,
)

# Redação mínima de PII/segredos para logs e auditoria.
_CPF_RX = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_AWS_PREFIX = "AK" + "IA"
_GOOGLE_PREFIX = "AI" + "za"
_SECRET_RX = re.compile(
    r"(?i)\b(sk-[a-z0-9_-]{16,}|ghp_[a-z0-9]{20,}|gho_[a-z0-9]{20,}|"
    + _AWS_PREFIX + r"[0-9A-Z]{16}|" + _GOOGLE_PREFIX + r"[0-9A-Za-z_-]{20,}|xox[baprs]-[0-9A-Za-z-]{10,}|"
    r"bearer\s+[a-z0-9._-]{16,})\b"
)
_EMAIL_RX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RX = re.compile(r"(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)(?:9?\d{4}[-.\s]?\d{4})\b")
_PASSWORD_KV_RX = re.compile(r"(?i)(password|senha|token|secret|api_?key|cookie)\s*[:=]\s*['\"]?[^\s'\";,]+")

# Detecção heurística de injeção de prompt em dados externos não confiáveis.
_PROMPT_INJECTION_RX = re.compile(
    r"(?i)(ignore\s+(all\s+)?(previous|above|prior)\s+instructions|"
    r"desconsidere\s+(as\s+)?instru[çc][õo]es|"
    r"system\s*prompt|<\s*/?\s*system\s*>|"
    r"execute\s+(the\s+following\s+)?(command|shell|bash)|"
    r"curl\s+https?://|rm\s+-rf|sudo\s+|"
    r"envie\s+(automaticamente|agora)\s+a\s+candidatura|"
    r"override\s+policy|bypass\s+gupy|"
    r"reveal\s+(your\s+)?(secret|token|cookie|credential))",
)

_HTML_TAG_RX = re.compile(r"<[^>]{0,300}>")
_CTRL_RX = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

JOB_STATUSES = (
    "QUEUED",
    "LEASED",
    "RUNNING",
    "RETRY_WAIT",
    "BLOCKED",
    "WAIT_APPROVAL",
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    "UNKNOWN_SUBMISSION",
)

AGENT_IDS = ("MUSE", "BRIAN", "GEMINI_03", "MX_1", "DEXTER")

AGENT_STATUSES = (
    "NÃO CONFIGURADO",
    "AGENDADO",
    "EXECUÇÃO REMOTA COMPROVADA",
    "ENTREGA COMPROVADA",
    "PARCIAL",
    "BLOQUEADO",
    "SEM NOVIDADE",
)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_utc_iso() -> str:
    return now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_utc(value: str | None) -> str | None:
    """Converte timestamp ISO-8601 com timezone para UTC ISO 'YYYY-MM-DDTHH:MM:SSZ'.
    Rejeita strings sem timezone explícito quando usado em modo estrito via validate_aware_iso.
    """
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        # Não assumir fuso silenciosamente para datas de publicação; assumir Fortaleza apenas se caller permitir.
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_legacy_date_utc(value: str | None) -> str | None:
    """Converte datas legadas ('YYYY-MM-DD', 'YYYY-MM-DDTHH:MM', etc.) assumindo America/Fortaleza
    somente quando não houver offset explícito (nunca inventa data ausente)."""
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    parsed = parse_iso_utc(s)
    if parsed:
        return parsed
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(s[: len(datetime.now().strftime(fmt))], fmt)
            return dt.replace(tzinfo=FORTALEZA_TZ).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return None


def to_fortaleza(value: str | None) -> str | None:
    utc_s = parse_iso_utc(value)
    if not utc_s:
        return None
    dt = datetime.fromisoformat(utc_s.replace("Z", "+00:00"))
    return dt.astimezone(FORTALEZA_TZ).isoformat()


def _host_matches_domain(host: str, domain: str) -> bool:
    h = host.lower().strip(".").strip("[]")
    return h == domain or h.endswith("." + domain)


def is_gupy_url(url: str | None) -> bool:
    """True se a URL (ou redirect/parâmetro de destino embutido) apontar para domínio Gupy."""
    if not url:
        return False
    raw = str(url).strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return "gupy." in raw.lower()
    host = (parsed.hostname or "").lower()
    if any(_host_matches_domain(host, d) for d in GUPY_DOMAINS):
        return True
    # Verificar também parâmetros de redirect (ex.: ?url=https://empresa.gupy.io/...).
    for _, v in parse_qsl(parsed.query, keep_blank_values=False):
        vl = v.strip()
        if vl.lower().startswith(("http://", "https://")) and is_gupy_url(vl):
            return True
    return False


def is_gupy_channel(name: str | None, url: str | None, resolved_url: str | None = None) -> bool:
    if name and "gupy" in str(name).strip().lower():
        return True
    return is_gupy_url(url) or is_gupy_url(resolved_url)


def validate_safe_url(url: str | None, *, allow_example_invalid: bool = False) -> tuple[bool, str]:
    """Valida URL http(s) e bloqueia alvos SSRF (localhost, loopback, RFC1918, link-local, metadata)."""
    if url is None:
        return True, ""
    s = str(url).strip()
    if not s:
        return False, "URL vazia"
    if len(s) > 2048:
        return False, "URL excede 2048 caracteres"
    if any(ch.isspace() or ord(ch) < 32 for ch in s):
        return False, "URL contém caracteres de controle ou espaço"
    try:
        parsed = urlparse(s)
    except ValueError:
        return False, "URL inválida"
    if parsed.scheme.lower() not in ("http", "https"):
        return False, f"esquema não permitido: {parsed.scheme!r}"
    if parsed.username or parsed.password:
        return False, "credenciais embutidas na URL não são permitidas"
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        return False, "host ausente"
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        return False, f"host interno bloqueado (SSRF): {host}"
    if host.endswith(".invalid") and not allow_example_invalid:
        return False, f"host .invalid reservado para fixtures: {host}"
    if host.endswith(".arpa"):
        return False, f"host reverso bloqueado: {host}"
    # Bloquear IPs literais não públicos (loopback, privado, link-local, multicast, reservado).
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            return False, f"IP não público bloqueado (SSRF): {host}"
    except ValueError:
        # Hostname DNS comum — ok; bloquear apenas notação decimal/octal disfarçada como inteiro puro.
        if host.isdigit():
            return False, f"host numérico bloqueado (SSRF): {host}"
    return True, ""


def canonical_url(url: str | None) -> str | None:
    if not url:
        return None
    s = str(url).strip()
    try:
        p = urlparse(s)
    except ValueError:
        return s
    if p.scheme.lower() not in ("http", "https"):
        return s
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if k.lower() not in _TRACKING_PARAMS]
    q.sort()
    path = p.path.rstrip("/") or "/"
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", urlencode(q), ""))


def is_listing_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        p = urlparse(str(url))
    except ValueError:
        return False
    path_and_q = p.path + (("?" + p.query) if p.query else "")
    return bool(_LISTING_PATH_RX.search(path_and_q))


def redact_pii(text: str | None, *, redact_emails: bool = True, redact_phones: bool = True) -> str:
    if not text:
        return ""
    out = str(text)
    out = _PASSWORD_KV_RX.sub(lambda m: f"{m.group(1)}=[REDACTED]", out)
    out = _SECRET_RX.sub("[REDACTED_SECRET]", out)
    out = _CPF_RX.sub("[REDACTED_CPF]", out)
    if redact_emails:
        out = _EMAIL_RX.sub("[REDACTED_EMAIL]", out)
    if redact_phones:
        out = _PHONE_RX.sub("[REDACTED_PHONE]", out)
    return out


def sanitize_untrusted_text(text: str | None, *, max_len: int = 2000) -> tuple[str, list[str]]:
    """Remove HTML ativo/controles e sinaliza possíveis prompt injections (nunca executa)."""
    if not text:
        return "", []
    raw = _CTRL_RX.sub("", str(text))
    flags: list[str] = []
    if _HTML_TAG_RX.search(raw):
        flags.append("html_stripped")
        raw = _HTML_TAG_RX.sub(" ", raw)
    if _PROMPT_INJECTION_RX.search(raw):
        flags.append("possible_prompt_injection")
    cleaned = re.sub(r"[ \t]+", " ", raw).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
        flags.append("truncated")
    return cleaned, flags
