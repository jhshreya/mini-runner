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
# GITLAB_RUNNER_PROJECTS ("group/project ...") names the projects this runner serves. start then asks
# check-repo.sh about each one and refuses when one is unsafe. The last good answer is kept in
# runner.checked, so a boot without network still starts a runner that passed before.
GITLAB_RUNNER_PROJECTS=${GITLAB_RUNNER_PROJECTS:-}
CHECK=${MINIRUNNER_CHECK_REPO:-$(dirname "$0")/check-repo.sh}
CHECKED=$RUN/runner.checked

# safe to start? 0 yes, 1 no (the reason is printed)
projects_safe() {
  if [ -z "$GITLAB_RUNNER_PROJECTS" ]; then
    echo "runner: no projects in GITLAB_RUNNER_PROJECTS, not checked (see README, Public repositories)"
    return 0
  fi
  targets=
  for pr in $GITLAB_RUNNER_PROJECTS; do targets="$targets gitlab:$pr"; done
  # shellcheck disable=SC2086
  out=$(sh "$CHECK" $targets 2>&1); crc=$?
  case $crc in
    0) echo "$GITLAB_RUNNER_PROJECTS" >"$CHECKED"; return 0 ;;
    1) rm -f "$CHECKED"; echo "$out"; echo "runner not started: a project is not safe for a self-hosted runner"; return 1 ;;
    *)
      if [ -f "$CHECKED" ] && [ "$(cat "$CHECKED")" = "$GITLAB_RUNNER_PROJECTS" ]; then
        echo "runner: could not re-check the projects now; they passed before, starting"; return 0
      fi
      echo "$out"; echo "runner not started: the projects were never verified (run scripts/check-repo.sh$targets)"; return 1 ;;
  esac
}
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
  if ! projects_safe; then return 1; fi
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
