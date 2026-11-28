#!/data/data/com.termux/files/usr/bin/sh
# runner-ctl.sh start|stop|restart|status: the GitLab runner (shell executor) inside proot-distro.
#
# --isolated: CI jobs must not see the Termux filesystem (board tokens, sshd host keys, authorized_keys).
# Jobs run with the same Android uid as Termux, so the isolation is by path, not by permission:
# proot is not a security boundary. Only run code you trust, from private repos you control.
#
# Settings come from $MINIRUNNER_HOME/mini-runner.env (see mini-runner.env.example). Files, in MINIRUNNER_RUN
# (default $MINIRUNNER_HOME/run): runner.pid, runner.log.
set -u
MINIRUNNER_HOME=${MINIRUNNER_HOME:-$HOME/mini-runner}
# shellcheck disable=SC1091
[ -f "$MINIRUNNER_HOME/mini-runner.env" ] && . "$MINIRUNNER_HOME/mini-runner.env"
RUN=${MINIRUNNER_RUN:-$MINIRUNNER_HOME/run}
PROOT_DISTRO=${PROOT_DISTRO:-ubuntu}
GITLAB_RUNNER_BIN=${GITLAB_RUNNER_BIN:-/usr/local/bin/gitlab-runner}
GITLAB_RUNNER_CONFIG=${GITLAB_RUNNER_CONFIG:-/etc/gitlab-runner/config.toml}
GITLAB_RUNNER_WORKDIR=${GITLAB_RUNNER_WORKDIR:-/root}
PID=$RUN/runner.pid; LOG=$RUN/runner.log; LOCK=$RUN/runner.lock
mkdir -p "$RUN"

# alive only if the pid is still our proot (a stale pidfile after a reboot may point elsewhere)
alive() {
  [ -f "$PID" ] && p=$(cat "$PID") && [ -n "$p" ] && kill -0 "$p" 2>/dev/null \
    && grep -q proot "/proc/$p/cmdline" 2>/dev/null
}

take_lock() {
  i=0
  until mkdir "$LOCK" 2>/dev/null; do
    if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +1 2>/dev/null)" ]; then rmdir "$LOCK" 2>/dev/null; continue; fi
    i=$((i + 1))
    if [ "$i" -ge 30 ]; then echo "runner-ctl: another call holds $LOCK" >&2; exit 1; fi
    sleep 1
  done
  trap 'rmdir "$LOCK" 2>/dev/null' EXIT
  trap 'exit 1' INT TERM HUP
}

# setsid makes proot a group leader: signal the whole group, wait, then force
stop() {
  if alive; then
    kill -s TERM -- "-$p" 2>/dev/null
    i=0; while kill -0 "$p" 2>/dev/null && [ "$i" -lt 30 ]; do sleep 1; i=$((i + 1)); done
    kill -s KILL -- "-$p" 2>/dev/null
  fi
  rm -f "$PID"
}

start() {
  if alive; then echo "runner already running (pid $p)"; return 0; fi
  setsid nohup proot-distro login --isolated "$PROOT_DISTRO" -- "$GITLAB_RUNNER_BIN" run \
    --config "$GITLAB_RUNNER_CONFIG" --working-directory "$GITLAB_RUNNER_WORKDIR" \
    >"$LOG" 2>&1 </dev/null &
  echo $! >"$PID"
  echo "runner started (pid $!)"
}

case "${1:-}" in
  start) take_lock; start ;;
  stop) take_lock; stop ;;
  restart) take_lock; stop; start ;;
  status) if alive; then echo "runner running (pid $p)"; else echo "runner stopped"; exit 1; fi ;;
  *) echo "usage: $0 start|stop|restart|status" >&2; exit 2 ;;
esac
