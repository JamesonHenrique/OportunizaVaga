"""Inbox compartilhada privada (Nível 1) — ingestão idempotente de handoffs via pasta local.

Estrutura em `<base_dir>/inbox/`:
  pending/     <- arquivos .json, .csv ou .md aguardando importação
  processed/   <- arquivos aceitos/duplicados (com hash no nome para evitar sobrescrita)
  quarantine/  <- fixtures, prompt injections ou arquivos rejeitados
  ack/         <- `<stem>.ack.json` com resultado persistido

Isolado de qualquer outro projeto. Nunca executa conteúdo dos arquivos.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from .db import CareerDB
from .handoff import MAX_PAYLOAD_BYTES, import_handoff
from .policies import now_utc_iso

ALLOWED_EXTS = {".json", ".csv", ".md"}


def ensure_inbox_dirs(base_dir: str | Path) -> dict[str, Path]:
    root = Path(base_dir) / "inbox"
    dirs = {
        "root": root,
        "pending": root / "pending",
        "processed": root / "processed",
        "quarantine": root / "quarantine",
        "ack": root / "ack",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
    return dirs


def process_inbox(
    db: CareerDB,
    base_dir: str | Path,
    *,
    allow_fixtures: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Processa todos os arquivos elegíveis em `inbox/pending/` de forma segura e idempotente."""
    dirs = ensure_inbox_dirs(base_dir)
    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "scanned": 0,
        "accepted": 0,
        "duplicate": 0,
        "quarantined": 0,
        "rejected": 0,
        "files": [],
    }
    pending_files = sorted(
        p for p in dirs["pending"].iterdir()
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in ALLOWED_EXTS
    )
    for fp in pending_files:
        summary["scanned"] += 1
        # Evitar path traversal / arquivos gigantes
        if fp.stat().st_size > MAX_PAYLOAD_BYTES:
            ack = {
                "ack_status": "REJECTED",
                "errors": [f"arquivo excede limite de {MAX_PAYLOAD_BYTES} bytes"],
                "file": fp.name,
                "processed_at": now_utc_iso(),
            }
        else:
            raw = fp.read_text(encoding="utf-8", errors="replace")
            fmt = {".json": "json", ".csv": "csv", ".md": "markdown"}.get(fp.suffix.lower(), "auto")
            ack = import_handoff(db, raw, fmt=fmt, allow_fixtures=allow_fixtures, dry_run=dry_run, actor="inbox_n1")
            ack["file"] = fp.name
            ack["processed_at"] = now_utc_iso()

        status = ack.get("ack_status", "REJECTED")
        if status in ("ACCEPTED", "PARTIAL"):
            summary["accepted"] += 1
            dest_dir = dirs["processed"]
        elif status == "DUPLICATE":
            summary["duplicate"] += 1
            dest_dir = dirs["processed"]
        elif status == "QUARANTINED":
            summary["quarantined"] += 1
            dest_dir = dirs["quarantine"]
        else:
            summary["rejected"] += 1
            dest_dir = dirs["quarantine"]

        if not dry_run:
            stamp = now_utc_iso().replace(":", "").replace("-", "")
            target = dest_dir / f"{stamp}_{fp.name}"
            shutil.move(str(fp), str(target))
            ack_path = dirs["ack"] / f"{fp.stem}.{stamp}.ack.json"
            ack_path.write_text(json.dumps(ack, ensure_ascii=False, indent=2), encoding="utf-8")
            os.chmod(ack_path, 0o600)
        summary["files"].append({"file": fp.name, "ack_status": status})

    return summary
