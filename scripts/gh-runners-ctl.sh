#!/data/data/com.termux/files/usr/bin/sh
# gh-runners-ctl.sh start|stop|restart|status: GitHub Actions self-hosted runners (linux-arm64) in proot-distro.
#
# One actions-runner checkout and one process per repo, at $GH_RUNNER_ROOT/actions-runner-<id> inside proot.
# GH_RUNNER_IDS lists the ids (space-separated), set in $MINIRUNNER_HOME/mini-runner.env.
# --isolated: jobs must not see the Termux filesystem (see runner-ctl.sh). RUNNER_ALLOW_RUNASROOT=1 because
# the proot user is "root". Files, in MINIRUNNER_RUN (default $MINIRUNNER_HOME/run): gh-<id>.pid, gh-<id>.log.
set -u
MINIRUNNER_HOME=${MINIRUNNER_HOME:-$HOME/mini-runner}
# shellcheck disable=SC1091
[ -f "$MINIRUNNER_HOME/mini-runner.env" ] && . "$MINIRUNNER_HOME/mini-runner.env"
RUN=${MINIRUNNER_RUN:-$MINIRUNNER_HOME/run}
PROOT_DISTRO=${PROOT_DISTRO:-ubuntu}
GH_RUNNER_ROOT=${GH_RUNNER_ROOT:-/root}
GH_RUNNER_IDS=${GH_RUNNER_IDS:-}
LOCK=$RUN/gh-runners.lock
mkdir -p "$RUN"

alive() {
  [ -f "$PID" ] && p=$(cat "$PID") && [ -n "$p" ] && kill -0 "$p" 2>/dev/null \
    && grep -q proot "/proc/$p/cmdline" 2>/dev/null
}

take_lock() {
  i=0
  until mkdir "$LOCK" 2>/dev/null; do
    if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +1 2>/dev/null)" ]; then rmdir "$LOCK" 2>/dev/null; continue; fi
    i=$((i + 1))
    if [ "$i" -ge 30 ]; then echo "gh-runners-ctl: another call holds $LOCK" >&2; exit 1; fi
    sleep 1
  done
  trap 'rmdir "$LOCK" 2>/dev/null' EXIT
  trap 'exit 1' INT TERM HUP
}

stop() {
  if alive; then
    kill -s TERM -- "-$p" 2>/dev/null
    i=0; while kill -0 "$p" 2>/dev/null && [ "$i" -lt 30 ]; do sleep 1; i=$((i + 1)); done
    kill -s KILL -- "-$p" 2>/dev/null
  fi
  rm -f "$PID"
}

start() {
  if alive; then echo "gh-$d already running (pid $p)"; return 0; fi
  setsid nohup proot-distro login --isolated "$PROOT_DISTRO" -- /bin/bash -c \
    "cd '$GH_RUNNER_ROOT/actions-runner-$d' && RUNNER_ALLOW_RUNASROOT=1 exec ./run.sh" >"$LOG" 2>&1 </dev/null &
  echo $! >"$PID"
  echo "gh-$d started (pid $!)"
}

case "${1:-}" in
  start | stop | restart | status) ;;
  *) echo "usage: $0 start|stop|restart|status" >&2; exit 2 ;;
esac
if [ -z "$GH_RUNNER_IDS" ]; then
  echo "gh-runners-ctl: GH_RUNNER_IDS is empty (set it in $MINIRUNNER_HOME/mini-runner.env); nothing to do"
  exit 0
fi
[ "$1" = status ] || take_lock
rc=0
for d in $GH_RUNNER_IDS; do
  PID=$RUN/gh-$d.pid; LOG=$RUN/gh-$d.log
  case "$1" in
    start) start ;;
    stop) stop ;;
    restart) stop; start ;;
    status) if alive; then echo "gh-$d running (pid $p)"; else echo "gh-$d stopped"; rc=1; fi ;;
  esac
done
exit "$rc"
