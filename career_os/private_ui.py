"""Carrega o HTML estático do painel privado (career_os/static/index.html)."""
from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"
PRIVATE_UI_HTML = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
