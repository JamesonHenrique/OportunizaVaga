#!/usr/bin/env bash
# Supervisor idempotente do painel privado Career OS (SysVinit/cron, sem systemd).
# Mantém `career serve` vivo em 127.0.0.1:8787 com flock, nohup e rotação leve de log.
set -euo pipefail

BASE="${CAREER_OS_HOME:-$HOME/.local/share/oportunizavaga}"
RT="${CAREER_OS_RUNTIME:-$BASE/runtime}"
DB="${CAREER_OS_DB:-$BASE/career_os.sqlite3}"
HOST="${CAREER_OS_HOST:-127.0.0.1}"
PORT="${CAREER_OS_PORT:-8787}"
ORIGINS="${CAREER_OS_ALLOWED_ORIGINS:-}"
LOG="$BASE/logs/server.log"
PIDFILE="$BASE/logs/server.pid"
LOCK="$BASE/logs/keepalive.lock"

mkdir -p "$BASE/logs"
exec 9>"$LOCK"
flock -n 9 || exit 0

# Rotação simples se log passar de 2 MiB
if [ -f "$LOG" ] && [ "$(stat -c%s "$LOG" 2>/dev/null || echo 0)" -gt 2097152 ]; then
  mv -f "$LOG" "$LOG.1"
fi

# Checar se já responde no health endpoint
if command -v curl >/dev/null 2>&1 && curl -fsS --max-time 2 "http://${HOST}:${PORT}/api/health" >/dev/null 2>&1; then
  exit 0
fi

# Encerrar PID órfão antigo, se existir
if [ -f "$PIDFILE" ]; then
  OLD_PID="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    kill "$OLD_PID" 2>/dev/null || true
    sleep 1
  fi
fi

# No @reboot, aguardar interface privada (ex: Tailscale) ficar disponivel antes do bind
if [ "$HOST" != "127.0.0.1" ] && [ "$HOST" != "localhost" ] && command -v ip >/dev/null 2>&1; then
  for _ in $(seq 1 45); do
    ip -o addr show 2>/dev/null | grep -Fq " $HOST/" && break
    sleep 2
  done
fi

ARGS=(--db "$DB" serve --host "$HOST" --port "$PORT")
if [ -n "$ORIGINS" ]; then
  ARGS+=(--allowed-origins "$ORIGINS")
fi

nohup "$RT/scripts/career" "${ARGS[@]}" >>"$LOG" 2>&1 </dev/null &
echo $! >"$PIDFILE"
sleep 1
curl -fsS --max-time 3 "http://${HOST}:${PORT}/api/health" >/dev/null 2>&1 && echo "[$(date -Is)] career-keepalive started pid=$(cat "$PIDFILE")" >>"$LOG" || echo "[$(date -Is)] career-keepalive health check pending pid=$(cat "$PIDFILE")" >>"$LOG"
