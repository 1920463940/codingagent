#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT_DIR="$SCRIPT_DIR"
FRONTEND_DIR="$ROOT_DIR/web/frontend"
RUN_DIR="$ROOT_DIR/.run"
FRONTEND_PORT=5173
BACKEND_PID_FILE="$RUN_DIR/backend.pid"
FRONTEND_PID_FILE="$RUN_DIR/frontend.pid"
FRONTEND_ALLOWED_HOSTS_FILE="$RUN_DIR/frontend.allowed-hosts"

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

stop_service() {
  local name="$1"
  local pid_file="$2"
  local expected_cwd="$3"
  shift 3

  if [ ! -f "$pid_file" ]; then
    printf '%s: not running\n' "$name"
    return 0
  fi

  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if ! pid_alive "$pid"; then
    rm -f "$pid_file"
    printf '%s: stale pid removed\n' "$name"
    return 0
  fi

  if ! process_matches "$pid" "$expected_cwd" "$@"; then
    printf '%s: pid %s does not match this project, not stopping\n' "$name" "$pid" >&2
    return 1
  fi

  terminate_process_tree "$pid"
  rm -f "$pid_file"
  printf '%s: stopped\n' "$name"
}

stop_service "backend" "$BACKEND_PID_FILE" "$ROOT_DIR" "web.backend.app:app"
stop_service "frontend" "$FRONTEND_PID_FILE" "$FRONTEND_DIR" "npm run dev" "--host 0.0.0.0 --port $FRONTEND_PORT"
rm -f "$FRONTEND_ALLOWED_HOSTS_FILE"
