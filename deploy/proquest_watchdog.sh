#!/usr/bin/env bash
# ProQuest demo watchdog: checks the three components of the public demo and restarts any that is down.
#   backend  : FastAPI/uvicorn on 127.0.0.1:8000      (check: GET /health)
#   frontend : React development server on port 3000  (check: GET /)
#   tunnel   : ngrok agent for https://proquest.ngrok.app (check: local agent API on 127.0.0.1:4040)
# Run from cron every 5 minutes and at reboot (see deploy/DEPLOYMENT.md). Safe to run repeatedly.
set -u
PROQUEST_DIR="${PROQUEST_DIR:-/home/g1-bbm-project/melike2/PROQUEST}"
PYTHON_ENV_BIN="${PYTHON_ENV_BIN:-/home/g1-bbm-project/anaconda3/envs/env/bin}"
NODE_BIN="${NODE_BIN:-/home/g1-bbm-project/.nvm/versions/node/v23.8.0/bin}"
NGROK="${NGROK:-/home/g1-bbm-project/ngrok}"
NGROK_DOMAIN="${NGROK_DOMAIN:-proquest.ngrok.app}"
LOG_DIR="${LOG_DIR:-$PROQUEST_DIR/logs}"
ALERT_EMAIL="${ALERT_EMAIL:-}"          # optional: address for restart notifications (needs a working 'mail' command)
mkdir -p "$LOG_DIR"
exec 9>"$LOG_DIR/.watchdog.lock"; flock -n 9 || exit 0      # never run two watchdogs at once
export PATH="$PYTHON_ENV_BIN:$NODE_BIN:$PATH"
ts() { date '+%Y-%m-%d %H:%M:%S'; }
note() { echo "$(ts) $*" >> "$LOG_DIR/watchdog.log"; [ -n "$ALERT_EMAIL" ] && command -v mail >/dev/null && echo "$*" | mail -s "ProQuest watchdog" "$ALERT_EMAIL"; }
ok() { curl -s -o /dev/null -m 10 -w '%{http_code}' "$1" | grep -q '^2'; }

# Cron has no user runtime directory by default. Honor the systemd unit when installed.
backend_managed_by_systemd() {
  local runtime_dir="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  XDG_RUNTIME_DIR="$runtime_dir" systemctl --user --quiet is-enabled proquest-backend.service 2>/dev/null ||
    XDG_RUNTIME_DIR="$runtime_dir" systemctl --user --quiet is-active proquest-backend.service 2>/dev/null
}

# Backend: two failed checks 20 s apart before restarting (avoids restarting during a long request).
# After a restart, the backend needs several minutes to load its models and indices; during this grace period
# (STARTUP_GRACE seconds, default 900) a running but not yet responding backend is left alone.
STARTUP_GRACE="${STARTUP_GRACE:-900}"
last=$(cat "$LOG_DIR/.backend_started" 2>/dev/null || echo 0)
starting=0
if pgrep -u "$(id -u)" -f "uvicorn main:app" >/dev/null && [ $(( $(date +%s) - last )) -lt "$STARTUP_GRACE" ]; then starting=1; fi
if [ "$starting" = 0 ] && ! backend_managed_by_systemd && ! ok http://127.0.0.1:8000/health; then
  sleep 20
  if ! backend_managed_by_systemd && ! ok http://127.0.0.1:8000/health; then
    pkill -u "$(id -u)" -f "uvicorn main:app" ; sleep 3
    (cd "$PROQUEST_DIR/backend" && nohup "$PYTHON_ENV_BIN/uvicorn" main:app --host 127.0.0.1 --port 8000 \
        >> "$LOG_DIR/backend.log" 2>&1 &)
    date +%s > "$LOG_DIR/.backend_started"
    note "backend was down; restarted"
  fi
fi
# Frontend
if ! ok http://127.0.0.1:3000/; then
  (cd "$PROQUEST_DIR/frontend" && BROWSER=none nohup "$NODE_BIN/npm" start >> "$LOG_DIR/frontend.log" 2>&1 &)
  note "frontend was down; restarted"
fi
# Tunnel
if ! curl -s -m 10 http://127.0.0.1:4040/api/tunnels | grep -q "$NGROK_DOMAIN"; then
  pkill -u "$(id -u)" -f "ngrok http" ; sleep 2
  (cd "$(dirname "$NGROK")" && nohup "$NGROK" http --domain="$NGROK_DOMAIN" 3000 --log=stdout >> "$LOG_DIR/ngrok.log" 2>&1 &)
  note "ngrok tunnel was down; restarted"
fi
