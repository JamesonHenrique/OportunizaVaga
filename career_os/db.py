"""Acesso SQLite WAL seguro, migrations, backup, restore-verify, exportação e auditoria."""
from __future__ import annotations

import contextlib
import csv
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Iterator

from .policies import AGENT_IDS, now_utc_iso, redact_pii
from .schema import MIGRATIONS

DEFAULT_CONFIG: dict[str, Any] = {
    "operation_mode": "shadow",          # shadow | prepare | live_opt_in
    "global_pause": False,               # kill switch global
    "gupy_new_applications": False,      # SEMPRE False por política
    "heavy_job_limit": 1,                # MX-1 4GB RAM: 1 job pesado/Chrome por vez
    "cost_target_brl": 0.0,
    "score_weights": {
        "tecnica": 25,
        "senioridade": 20,
        "localizacao": 20,
        "recencia": 15,
        "horarios": 10,
        "remuneracao": 5,
        "evidencia": 5,
    },
    "priority_thresholds": {"P0": 85, "P1": 75, "P2": 60},
    "recency_days": {"P0": 3, "P1": 7, "RELEVANTE": 14},
    "timezone_ui": "America/Fortaleza",
    "timezone_storage": "UTC",
    "preferences": {
        "primary_cities": ["Natal", "Parnamirim", "RN"],
        "remote_br": True,
        "target_seniorities": ["estagio", "trainee", "junior", "pleno"],
        "blocked_seniorities": ["senior", "especialista", "staff", "diretor"],
        "preferred_stack": ["java", "spring", "angular", "typescript", "react", "aws", "docker", "python", "sql"],
        "exclude_unknown_salary": False,
        "study_schedule_note": "BTI IMD/UFRN — aulas noturnas conforme agenda real; verificar antes de assumir disponibilidade",
    },
    "schedules": {
        "MUSE": ["09:11", "22:40"],
        "BRIAN": ["12:45", "23:15"],
        "GEMINI_03": ["07:00", "17:30"],
        "MX_1_MAINT": ["00:00-06:00"],
    },
}

DEFAULT_AGENTS = [
    ("MUSE", "Muse", "Descoberta e monitoramento de e-mails/processos", "09:11 / 22:40 (America/Fortaleza)", "NÃO CONFIGURADO"),
    ("BRIAN", "Brian", "Chefe de operações pessoais, agenda e priorização", "12:45 / 23:15 (America/Fortaleza)", "NÃO CONFIGURADO"),
    ("GEMINI_03", "Gemini 03", "Inteligência de empresas, qualificação e entrevistas", "07:00 / 17:30 (America/Fortaleza)", "NÃO CONFIGURADO"),
    ("MX_1", "MX-1 Motor", "Execução determinística local, persistência e coleta leve", "00:00–06:00 + tick leve", "NÃO CONFIGURADO"),
    ("DEXTER", "Dexter", "Engenharia e manutenção sob demanda", "sob demanda", "NÃO CONFIGURADO"),
]


def stable_id(prefix: str, *parts: str) -> str:
    raw = "|".join(str(p or "").strip().lower() for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class CareerDB:
    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 10000):
        self.path = Path(path)
        self.busy_timeout_ms = busy_timeout_ms
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(
            str(self.path),
            timeout=busy_timeout_ms / 1000.0,
            isolation_level=None,  # controle explícito de transações curtas
            check_same_thread=False,
        )
        self.conn.row_factory = sqlite3.Row
        self._configure_pragmas()

    def _configure_pragmas(self) -> None:
        self.conn.execute(f"PRAGMA busy_timeout = {int(self.busy_timeout_ms)}")
        self.conn.execute("PRAGMA foreign_keys = ON")
        if str(self.path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = NORMAL")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "CareerDB":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @contextlib.contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
            self.conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                self.conn.execute("ROLLBACK")
            raise

    def migrate(self) -> list[int]:
        """Aplica migrations pendentes de forma idempotente e semeia config/agentes padrão."""
        applied: list[int] = []
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        existing = {
            row["version"]
            for row in self.conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        now = now_utc_iso()
        for version, name, sql in MIGRATIONS:
            if version in existing:
                continue
            with self.tx():
                # executescript faz commit implícito; usar execução comando a comando dentro da tx.
                for stmt in sql.split(";"):
                    s = stmt.strip()
                    if s:
                        self.conn.execute(s)
                self.conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, now),
                )
            applied.append(version)

        with self.tx():
            for key, val in DEFAULT_CONFIG.items():
                self.conn.execute(
                    "INSERT OR IGNORE INTO configuration(key, value_json, version, updated_at, updated_by) VALUES (?, ?, 1, ?, 'system')",
                    (key, json.dumps(val, ensure_ascii=False), now),
                )
            for agent_id, display, role, sched, status in DEFAULT_AGENTS:
                self.conn.execute(
                    """INSERT OR IGNORE INTO agent_status(agent_id, display_name, role, schedule_hint, status, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (agent_id, display, role, sched, status, now),
                )
        return applied

    def get_config(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT value_json FROM configuration WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        return json.loads(row["value_json"])

    def set_config(self, key: str, value: Any, *, actor: str = "cli", dry_run: bool = False) -> None:
        if key == "gupy_new_applications" and value:
            raise ValueError("Política não negociável: gupy_new_applications não pode ser habilitado")
        now = now_utc_iso()
        if dry_run:
            self.audit(actor, "config.set", "configuration", key, {"value": value}, dry_run=True)
            return
        with self.tx():
            row = self.conn.execute("SELECT version FROM configuration WHERE key = ?", (key,)).fetchone()
            ver = (row["version"] + 1) if row else 1
            self.conn.execute(
                """INSERT INTO configuration(key, value_json, version, updated_at, updated_by)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                     version=excluded.version, updated_at=excluded.updated_at, updated_by=excluded.updated_by""",
                (key, json.dumps(value, ensure_ascii=False), ver, now, actor),
            )
            self._audit_in_tx(actor, "config.set", "configuration", key, {"version": ver}, False, now)

    def _audit_in_tx(
        self,
        actor: str,
        action: str,
        target_type: str | None,
        target_id: str | None,
        details: dict[str, Any] | None,
        dry_run: bool,
        ts: str,
    ) -> None:
        redacted = redact_pii(json.dumps(details or {}, ensure_ascii=False), redact_emails=False)
        self.conn.execute(
            """INSERT INTO audit_events(actor, action, target_type, target_id, dry_run, details_json, occurred_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (actor, action, target_type, target_id, 1 if dry_run else 0, redacted, ts),
        )

    def audit(
        self,
        actor: str,
        action: str,
        target_type: str | None = None,
        target_id: str | None = None,
        details: dict[str, Any] | None = None,
        *,
        dry_run: bool = False,
    ) -> None:
        ts = now_utc_iso()
        with self.tx():
            self._audit_in_tx(actor, action, target_type, target_id, details, dry_run, ts)

    def integrity_check(self) -> dict[str, Any]:
        ic = self.conn.execute("PRAGMA integrity_check").fetchall()
        fk = self.conn.execute("PRAGMA foreign_key_check").fetchall()
        jm = self.conn.execute("PRAGMA journal_mode").fetchone()
        migs = [r["version"] for r in self.conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        return {
            "integrity": [r[0] for r in ic],
            "foreign_key_violations": len(fk),
            "journal_mode": jm[0] if jm else None,
            "migrations": migs,
            "ok": all(r[0] == "ok" for r in ic) and len(fk) == 0,
        }

    def backup(self, dest_path: str | Path) -> dict[str, Any]:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=str(dest.parent))
        os.close(fd)
        try:
            bconn = sqlite3.connect(tmp)
            try:
                self.conn.backup(bconn)
            finally:
                bconn.close()
            os.chmod(tmp, 0o600)
            os.replace(tmp, dest)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        digest = sha256_file(dest)
        self.audit("cli", "db.backup", "database", str(dest.name), {"sha256": digest, "bytes": dest.stat().st_size})
        return {"backup_path": str(dest), "sha256": digest, "bytes": dest.stat().st_size}

    @staticmethod
    def restore_verify(backup_path: str | Path) -> dict[str, Any]:
        src = Path(backup_path)
        if not src.exists():
            return {"ok": False, "error": f"backup não encontrado: {src}"}
        with tempfile.TemporaryDirectory(prefix="career_restore_verify_") as tmpdir:
            restored = Path(tmpdir) / "restored.sqlite3"
            sconn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
            rconn = sqlite3.connect(str(restored))
            try:
                sconn.backup(rconn)
            finally:
                rconn.close()
                sconn.close()
            with CareerDB(restored) as rdb:
                ic = rdb.integrity_check()
                counts = rdb.table_counts()
            return {
                "ok": ic["ok"],
                "sha256": sha256_file(src),
                "integrity": ic,
                "table_counts": counts,
            }

    def table_counts(self) -> dict[str, int]:
        tables = [
            r["name"]
            for r in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        out: dict[str, int] = {}
        for t in tables:
            out[t] = self.conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        return out

    def export_table(self, table: str, out_path: str | Path, *, fmt: str = "json") -> int:
        allowed = set(self.table_counts().keys())
        if table not in allowed:
            raise ValueError(f"Tabela inválida: {table}")
        rows = [dict(r) for r in self.conn.execute(f'SELECT * FROM "{table}"').fetchall()]
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "json":
            dest.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        elif fmt == "csv":
            cols = list(rows[0].keys()) if rows else [
                r["name"] for r in self.conn.execute(f'PRAGMA table_info("{table}")').fetchall()
            ]
            with dest.open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=cols)
                w.writeheader()
                w.writerows(rows)
        else:
            raise ValueError(f"Formato não suportado: {fmt}")
        return len(rows)

    def ensure_agent(self, agent_id: str) -> None:
        if agent_id not in AGENT_IDS:
            raise ValueError(f"Agente desconhecido: {agent_id}")

    def enforce_retention(self, *, cache_cleanup: bool = True, audit_days: int = 180, dry_run: bool = False) -> dict[str, Any]:
        """Limpa cache expirado e auditoria antiga conforme política de retenção mínima."""
        from datetime import timedelta
        from .policies import now_utc
        now_s = now_utc_iso()
        cutoff = (now_utc() - timedelta(days=max(7, int(audit_days)))).strftime("%Y-%m-%dT%H:%M:%SZ")
        expired_cache = self.conn.execute("SELECT COUNT(*) FROM result_cache WHERE expires_at <= ?", (now_s,)).fetchone()[0] if cache_cleanup else 0
        old_audit = self.conn.execute("SELECT COUNT(*) FROM audit_events WHERE occurred_at < ?", (cutoff,)).fetchone()[0]
        if not dry_run:
            with self.tx():
                if cache_cleanup:
                    self.conn.execute("DELETE FROM result_cache WHERE expires_at <= ?", (now_s,))
                self.conn.execute("DELETE FROM audit_events WHERE occurred_at < ?", (cutoff,))
                self._audit_in_tx("system", "retention.enforced", "database", self.path.name,
                                  {"expired_cache_deleted": expired_cache, "old_audit_deleted": old_audit, "audit_days": audit_days}, False, now_s)
        return {"dry_run": dry_run, "expired_cache_deleted": expired_cache, "old_audit_deleted": old_audit, "audit_days": audit_days}
