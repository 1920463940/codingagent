#!/usr/bin/env bash
set -euo pipefail

BACKEND_PORT=8000
FRONTEND_PORT=5173
NODE_VERSION="20.18.1"
NODE_MIN_MAJOR=18

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT_DIR="$SCRIPT_DIR"
FRONTEND_DIR="$ROOT_DIR/web/frontend"
RUN_DIR="$ROOT_DIR/.run"
TOOLS_DIR="$ROOT_DIR/.tools"
VENV_DIR="$ROOT_DIR/.venv"
REQ_FILE="$ROOT_DIR/requirements.txt"
BACKEND_PID_FILE="$RUN_DIR/backend.pid"
FRONTEND_PID_FILE="$RUN_DIR/frontend.pid"
BACKEND_LOG="$RUN_DIR/backend.log"
FRONTEND_LOG="$RUN_DIR/frontend.log"
FRONTEND_ALLOWED_HOSTS_FILE="$RUN_DIR/frontend.allowed-hosts"
PYTHON_BIN="$VENV_DIR/bin/python"
PIP_BIN="$VENV_DIR/bin/pip"

log() {
  printf '%s\n' "$*" >&2
}

die() {
  log "ERROR: $*"
  exit 1
}

hash_files() {
  sha256sum "$@" | sha256sum | awk '{print $1}'
}

find_bootstrap_python() {
  if command -v python3 >/dev/null 2>&1; then
    command -v python3
    return 0
  fi
  if command -v python >/dev/null 2>&1; then
    command -v python
    return 0
  fi
  return 1
}

check_python_version() {
  local python_cmd="$1"
  "$python_cmd" - <<'PY'
import sys
raise SystemExit(0 if sys.version_info >= (3, 10) else 1)
PY
}

check_model_env() {
  if [ -n "${BASE_URL:-}" ] && [ -n "${API_KEY:-}" ]; then
    return 0
  fi
  if [ -n "${CNB_API_ENDPOINT:-}" ] && [ -n "${CNB_REPO_SLUG:-}" ] && [ -n "${CNB_TOKEN:-}" ]; then
    return 0
  fi

  log "Model environment is incomplete. Provide BASE_URL + API_KEY, or CNB_API_ENDPOINT + CNB_REPO_SLUG + CNB_TOKEN."
  [ -n "${BASE_URL:-}" ] || log "BASE_URL is missing"
  [ -n "${API_KEY:-}" ] || log "API_KEY is missing"
  [ -n "${CNB_API_ENDPOINT:-}" ] || log "CNB_API_ENDPOINT is missing"
  [ -n "${CNB_REPO_SLUG:-}" ] || log "CNB_REPO_SLUG is missing"
  [ -n "${CNB_TOKEN:-}" ] || log "CNB_TOKEN is missing"
  exit 1
}

ensure_python_env() {
  local bootstrap_python
  bootstrap_python="$(find_bootstrap_python)" || die "Python 3.10+ was not found"
  check_python_version "$bootstrap_python" || die "Python 3.10+ is required"

  if [ ! -x "$PYTHON_BIN" ]; then
    log "Creating Python virtual environment..."
    "$bootstrap_python" -m venv "$VENV_DIR" >&2
  fi

  [ -x "$PYTHON_BIN" ] || die "Virtual environment Python was not created: $PYTHON_BIN"
  [ -x "$PIP_BIN" ] || die "Virtual environment pip was not created: $PIP_BIN"
}

install_python_deps() {
  [ -f "$REQ_FILE" ] || die "requirements.txt not found"
  mkdir -p "$RUN_DIR"
  local marker="$RUN_DIR/requirements.sha256"
  local current_hash
  current_hash="$(hash_files "$REQ_FILE")"
  if [ -f "$marker" ] && [ "$(cat "$marker")" = "$current_hash" ]; then
    return 0
  fi

  log "Installing Python dependencies..."
  "$PYTHON_BIN" -m pip install -r "$REQ_FILE" >&2
  printf '%s\n' "$current_hash" > "$marker"
}

node_is_usable() {
  command -v node >/dev/null 2>&1 || return 1
  command -v npm >/dev/null 2>&1 || return 1
  local major
  major="$(node -p "Number(process.versions.node.split('.')[0])" 2>/dev/null || printf '0')"
  [ "$major" -ge "$NODE_MIN_MAJOR" ]
}

node_arch() {
  case "$(uname -m)" in
    x86_64 | amd64) printf 'x64' ;;
    aarch64 | arm64) printf 'arm64' ;;
    *) return 1 ;;
  esac
}

download_file() {
  local url="$1"
  local dest="$2"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$url" -o "$dest"
    return 0
  fi
  if command -v wget >/dev/null 2>&1; then
    wget -q "$url" -O "$dest"
    return 0
  fi
  return 1
}

install_private_node() {
  local arch
  arch="$(node_arch)" || die "Unsupported CPU architecture for Node.js: $(uname -m)"

  local node_name="node-v${NODE_VERSION}-linux-${arch}"
  local node_home="$TOOLS_DIR/$node_name"
  local node_link="$TOOLS_DIR/node"
  local archive="$TOOLS_DIR/${node_name}.tar.xz"
  local url="https://nodejs.org/dist/v${NODE_VERSION}/${node_name}.tar.xz"

  mkdir -p "$TOOLS_DIR"
  if [ ! -x "$node_home/bin/node" ]; then
    log "Installing private Node.js ${NODE_VERSION}..."
    rm -rf "$node_home" "$archive"
    download_file "$url" "$archive" || die "Failed to download Node.js from $url"
    tar -xJf "$archive" -C "$TOOLS_DIR" || die "Failed to extract $archive"
  fi

  ln -sfn "$node_home" "$node_link"
  export PATH="$node_link/bin:$PATH"
  node_is_usable || die "Private Node.js installation is not usable"
}

ensure_node() {
  if node_is_usable; then
    return 0
  fi
  install_private_node
}

install_frontend_deps() {
  [ -f "$FRONTEND_DIR/package.json" ] || die "web/frontend/package.json not found"
  mkdir -p "$RUN_DIR"

  local marker="$RUN_DIR/frontend-deps.sha256"
  local current_hash
  if [ -f "$FRONTEND_DIR/package-lock.json" ]; then
    current_hash="$(hash_files "$FRONTEND_DIR/package.json" "$FRONTEND_DIR/package-lock.json")"
  else
    current_hash="$(hash_files "$FRONTEND_DIR/package.json")"
  fi

  if [ -d "$FRONTEND_DIR/node_modules" ] && [ -f "$marker" ] && [ "$(cat "$marker")" = "$current_hash" ]; then
    return 0
  fi

  log "Installing frontend dependencies..."
  if [ -f "$FRONTEND_DIR/package-lock.json" ]; then
    (cd "$FRONTEND_DIR" && npm ci) >&2
  else
    (cd "$FRONTEND_DIR" && npm install) >&2
  fi
  printf '%s\n' "$current_hash" > "$marker"
}

build_frontend_url() {
  if [ -n "${CNB_VSCODE_PROXY_URI:-}" ]; then
    printf '%s\n' "${CNB_VSCODE_PROXY_URI//\{\{port\}\}/$FRONTEND_PORT}"
  else
    printf 'http://127.0.0.1:%s\n' "$FRONTEND_PORT"
  fi
}

extract_hostname() {
  local url="$1"
  local python_helper="${PYTHON_BIN:-}"
  if [ ! -x "$python_helper" ]; then
    python_helper="$(find_bootstrap_python)" || die "Python is required to parse URL host"
  fi
  "$python_helper" - "$url" <<'PY'
import sys
from urllib.parse import urlparse

parsed = urlparse(sys.argv[1])
if not parsed.hostname:
    raise SystemExit("Unable to parse host from CNB_VSCODE_PROXY_URI")
print(parsed.hostname)
PY
}

build_allowed_hosts() {
  local cnb_host="$1"
  if [ -n "${__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS:-}" ]; then
    printf '%s,%s\n' "$cnb_host" "$__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS"
  else
    printf '%s\n' "$cnb_host"
  fi
}

pid_alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" >/dev/null 2>&1
}

child_pids() {
  local parent_pid="$1"
  local proc pid ppid
  for proc in /proc/[0-9]*; do
    [ -r "$proc/stat" ] || continue
    pid="${proc##*/}"
    ppid="$(awk '{print $4}' "$proc/stat" 2>/dev/null || true)"
    if [ "$ppid" = "$parent_pid" ]; then
      printf '%s\n' "$pid"
    fi
  done
}

collect_descendants() {
  local parent_pid="$1"
  local child
  while IFS= read -r child; do
    [ -n "$child" ] || continue
    collect_descendants "$child"
    printf '%s\n' "$child"
  done < <(child_pids "$parent_pid")
}

terminate_process_tree() {
  local pid="$1"
  local target deadline still_running
  local targets=()
  mapfile -t targets < <(collect_descendants "$pid" || true)
  targets+=("$pid")

  for target in "${targets[@]}"; do
    kill "$target" >/dev/null 2>&1 || true
  done

  deadline=$((SECONDS + 10))
  while [ "$SECONDS" -lt "$deadline" ]; do
    still_running=0
    for target in "${targets[@]}"; do
      if pid_alive "$target"; then
        still_running=1
        break
      fi
    done
    [ "$still_running" -eq 0 ] && return 0
    sleep 1
  done

  for target in "${targets[@]}"; do
    kill -9 "$target" >/dev/null 2>&1 || true
  done
}

process_matches() {
  local pid="$1"
  local expected_cwd="$2"
  shift 2
  [ -r "/proc/$pid/cmdline" ] || return 1
  [ -e "/proc/$pid/cwd" ] || return 1

  local actual_cwd cmdline marker
  actual_cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  [ "$actual_cwd" = "$expected_cwd" ] || return 1

  cmdline="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  for marker in "$@"; do
    if [[ "$cmdline" == *"$marker"* ]]; then
      return 0
    fi
  done
  return 1
}

find_project_pid() {
  local expected_cwd="$1"
  shift
  local proc pid
  for proc in /proc/[0-9]*; do
    pid="${proc##*/}"
    if process_matches "$pid" "$expected_cwd" "$@"; then
      printf '%s\n' "$pid"
      return 0
    fi
  done
  return 1
}

ensure_pid_state() {
  local name="$1"
  local pid_file="$2"
  local expected_cwd="$3"
  shift 3

  if [ -f "$pid_file" ]; then
    local pid
    pid="$(cat "$pid_file" 2>/dev/null || true)"
    if pid_alive "$pid"; then
      if process_matches "$pid" "$expected_cwd" "$@"; then
        return 0
      fi
      die "$name pid file points to a live process that does not belong to this project: $pid"
    fi
    rm -f "$pid_file"
  fi

  local existing_pid
  existing_pid="$(find_project_pid "$expected_cwd" "$@" || true)"
  if [ -n "$existing_pid" ]; then
    printf '%s\n' "$existing_pid" > "$pid_file"
    return 0
  fi
  return 1
}

stop_pid_file_process() {
  local name="$1"
  local pid_file="$2"
  local expected_cwd="$3"
  shift 3

  [ -f "$pid_file" ] || return 0
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if ! pid_alive "$pid"; then
    rm -f "$pid_file"
    return 0
  fi
  process_matches "$pid" "$expected_cwd" "$@" || die "$name pid file points to a live process that does not belong to this project: $pid"
  terminate_process_tree "$pid"
  rm -f "$pid_file"
}

start_backend() {
  if ensure_pid_state "backend" "$BACKEND_PID_FILE" "$ROOT_DIR" "web.backend.app:app"; then
    return 0
  fi

  log "Starting backend..."
  (
    cd "$ROOT_DIR"
    nohup "$PYTHON_BIN" -m uvicorn web.backend.app:app \
      --host 0.0.0.0 \
      --port "$BACKEND_PORT" \
      --log-level info \
      > "$BACKEND_LOG" 2>&1 &
    printf '%s\n' "$!" > "$BACKEND_PID_FILE"
  )
}

ensure_frontend_host_state() {
  local next_hosts="${VITE_ALLOWED_HOSTS:-}"
  local previous_hosts=""
  [ -f "$FRONTEND_ALLOWED_HOSTS_FILE" ] && previous_hosts="$(cat "$FRONTEND_ALLOWED_HOSTS_FILE" 2>/dev/null || true)"

  if [ -f "$FRONTEND_PID_FILE" ] && [ "$next_hosts" != "$previous_hosts" ]; then
    log "Restarting frontend for updated allowed hosts..."
    stop_pid_file_process "frontend" "$FRONTEND_PID_FILE" "$FRONTEND_DIR" "npm run dev" "--host 0.0.0.0 --port $FRONTEND_PORT"
  fi
}

start_frontend() {
  ensure_frontend_host_state
  if ensure_pid_state "frontend" "$FRONTEND_PID_FILE" "$FRONTEND_DIR" "npm run dev" "--host 0.0.0.0 --port $FRONTEND_PORT"; then
    printf '%s\n' "${VITE_ALLOWED_HOSTS:-}" > "$FRONTEND_ALLOWED_HOSTS_FILE"
    return 0
  fi

  log "Starting frontend..."
  (
    cd "$FRONTEND_DIR"
    if [ -n "${VITE_ALLOWED_HOSTS:-}" ]; then
      nohup env \
        __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS="$VITE_ALLOWED_HOSTS" \
        npm run dev -- --host 0.0.0.0 --port "$FRONTEND_PORT" \
        > "$FRONTEND_LOG" 2>&1 &
    else
      nohup npm run dev -- --host 0.0.0.0 --port "$FRONTEND_PORT" \
        > "$FRONTEND_LOG" 2>&1 &
    fi
    printf '%s\n' "$!" > "$FRONTEND_PID_FILE"
    printf '%s\n' "${VITE_ALLOWED_HOSTS:-}" > "$FRONTEND_ALLOWED_HOSTS_FILE"
  )
}

http_200() {
  local url="$1"
  "$PYTHON_BIN" - "$url" <<'PY' >/dev/null 2>&1
import sys
from urllib.request import urlopen

with urlopen(sys.argv[1], timeout=3) as response:
    raise SystemExit(0 if response.status == 200 else 1)
PY
}

print_log_tail() {
  local label="$1"
  local file="$2"
  log "----- ${label} log tail -----"
  if [ -f "$file" ]; then
    tail -n 80 "$file" >&2 || true
  else
    log "$file does not exist"
  fi
}

check_frontend_blocked_logs() {
  if [ -f "$FRONTEND_LOG" ] && grep -E "Blocked request|is not allowed|server\\.allowedHosts" "$FRONTEND_LOG" >/dev/null 2>&1; then
    log "Vite blocked the CNB preview host. Check __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS."
    print_log_tail "frontend" "$FRONTEND_LOG"
    exit 1
  fi
}

fail_health() {
  local message="$1"
  log "$message"
  check_frontend_blocked_logs
  print_log_tail "backend" "$BACKEND_LOG"
  print_log_tail "frontend" "$FRONTEND_LOG"
  exit 1
}

wait_for_http_200() {
  local url="$1"
  local label="$2"
  local deadline=$((SECONDS + 60))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if http_200 "$url"; then
      return 0
    fi
    check_frontend_blocked_logs
    sleep 1
  done
  fail_health "$label did not become healthy: $url"
}

main() {
  mkdir -p "$RUN_DIR"
  check_model_env
  ensure_python_env
  install_python_deps
  ensure_node
  install_frontend_deps

  local frontend_url cnb_frontend_host
  frontend_url="$(build_frontend_url)"
  if [ -n "${CNB_VSCODE_PROXY_URI:-}" ]; then
    cnb_frontend_host="$(extract_hostname "$frontend_url")"
    VITE_ALLOWED_HOSTS="$(build_allowed_hosts "$cnb_frontend_host")"
    export VITE_ALLOWED_HOSTS
  fi

  start_backend
  start_frontend

  wait_for_http_200 "http://127.0.0.1:${BACKEND_PORT}/api/health" "Backend"
  wait_for_http_200 "http://127.0.0.1:${FRONTEND_PORT}/api/health" "Frontend proxy"
  if [ -n "${CNB_VSCODE_PROXY_URI:-}" ]; then
    wait_for_http_200 "$frontend_url" "CNB frontend"
  fi

  printf '%s\n' "$frontend_url"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
