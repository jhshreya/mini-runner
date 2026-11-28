#!/data/data/com.termux/files/usr/bin/sh
# board-ctl.sh start|stop|restart|status: runs the board server (server.py next to this script) in the background.
#
# - start refuses a second copy: the pidfile counts only while its pid is alive and is our server.py
#   (a stale pidfile after a reboot may point at an unrelated process);
# - the server starts under setsid, so it leads its own process group, and stop signals the whole group
#   (TERM, up to 10 s, then KILL), never just one pid;
# - a lock directory serialises concurrent calls (Termux:Boot and an SSH session at the same moment).
#
# Files, in MINIRUNNER_RUN (default $MINIRUNNER_HOME/run, MINIRUNNER_HOME default $HOME/mini-runner):
#   board.pid  pid of the server (the process group leader)
#   board.out  raw stdout/stderr of the process (crashes before logging starts), truncated on each start
#   board.log  written by server.py (source errors, tracebacks; rotates at 256 KB, one backup)
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
MINIRUNNER_HOME=${MINIRUNNER_HOME:-$HOME/mini-runner}
# shellcheck disable=SC1091
[ -f "$MINIRUNNER_HOME/mini-runner.env" ] && . "$MINIRUNNER_HOME/mini-runner.env"
RUN=${MINIRUNNER_RUN:-$MINIRUNNER_HOME/run}
PY=${MINIRUNNER_PYTHON:-python3}
PID=$RUN/board.pid; OUT=$RUN/board.out; LOCK=$RUN/board.lock
mkdir -p "$RUN"

alive() {
  [ -f "$PID" ] && p=$(cat "$PID") && [ -n "$p" ] && kill -0 "$p" 2>/dev/null \
    && grep -q server.py "/proc/$p/cmdline" 2>/dev/null
}

take_lock() {
  i=0
  until mkdir "$LOCK" 2>/dev/null; do
    # a lock older than a minute was left by a call that got killed
    if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +1 2>/dev/null)" ]; then rmdir "$LOCK" 2>/dev/null; continue; fi
    i=$((i + 1))
    if [ "$i" -ge 30 ]; then echo "board-ctl: another call holds $LOCK" >&2; exit 1; fi
    sleep 1
  done
  trap 'rmdir "$LOCK" 2>/dev/null' EXIT
  trap 'exit 1' INT TERM HUP
}

stop() {
  if alive; then
    kill -s TERM -- "-$p" 2>/dev/null || kill -s TERM "$p" 2>/dev/null
    i=0; while kill -0 "$p" 2>/dev/null && [ "$i" -lt 10 ]; do sleep 1; i=$((i + 1)); done
    kill -s KILL -- "-$p" 2>/dev/null  # whatever is left in the group, children included
  fi
  rm -f "$PID"
}

start() {
  if alive; then echo "board already running (pid $p)"; return 0; fi
  cd "$HERE" || exit 1
  MINIRUNNER_LOG=${MINIRUNNER_LOG:-$RUN/board.log} setsid nohup "$PY" server.py >"$OUT" 2>&1 </dev/null &
  echo $! >"$PID"
  echo "board started (pid $!)"
}

case "${1:-}" in
  start) take_lock; start ;;
  stop) take_lock; stop ;;
  restart) take_lock; stop; start ;;
  status) if alive; then echo "board running (pid $p)"; else echo "board stopped"; exit 1; fi ;;
  *) echo "usage: $0 start|stop|restart|status" >&2; exit 2 ;;
esac
