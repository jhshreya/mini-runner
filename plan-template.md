# Plan template: Mini Runner (Android phone as a CI runner + status board)

Paste the plan below as the payload of `/start-project` in a repo with Mission Kit installed (see the README,
How Mission Kit fits), then adjust the forges, repos and jobs. Each to-do marked **HITL** stops for an
operator answer; never skip one in a headless run. Tokens are typed by the operator on the device, never
pasted into the chat.

```markdown
---
name: mini-runner
overview: Turn an idle Android phone into a self-hosted CI runner (Termux + proot-distro, no root) with a local status board, following the mission-kit/mini-runner README; accepted after a 24 h soak.
todos:
  - id: device-and-path
    content: "HITL 1: confirm the device (arm64, Android version, free storage) and the no-root path (Termux + proot-distro Ubuntu). If the bootloader unlocks and native Linux is wanted, stop: this recipe does not apply. Record the device model and Android version."
    status: pending
  - id: termux-and-survival
    content: Install Termux, Termux:Boot and Termux:API from one source (F-Droid or GitHub releases, never mixed); Termux battery usage Unrestricted; phantom process killer off; optional charge limit.
    status: pending
  - id: remote-access
    content: Termux sshd on port 8022, key-only (PasswordAuthentication no), reachable only over the private overlay network; adb over USB for bootstrap only.
    status: pending
  - id: proot-base
    content: proot-distro Ubuntu with the toolchain the routed jobs need (no Docker); official arm64 gitlab-runner and linux-arm64 actions-runner downloads verified against their published checksums.
    status: pending
  - id: register-runners
    content: "HITL 2: the operator issues one registration token per forge and types it at the prompt on the device. First confirm no attached repo is public. GitLab: shell executor, tag android-arm64, run_untagged=false, concurrent=1. GitHub: linux-arm64 runner, label android-arm64, RUNNER_ALLOW_RUNASROOT=1, one process per repo."
    status: pending
  - id: route-jobs
    content: "HITL 3: decide which repos and jobs target the phone (GitLab tags: [android-arm64]; GitHub runs-on: [self-hosted, android-arm64]). Light jobs first (lint, unit tests, docs); raise test timeouts for this runner; no container jobs. This changes CI for everyone on those repos."
    status: pending
  - id: control-and-boot
    content: Clone the recipe to ~/mini-runner, fill mini-runner.env (GH_RUNNER_IDS, OVERLAY_IP_PREFIX), install the Termux:Boot script; check start/stop/status of runner-ctl.sh, gh-runners-ctl.sh and board-ctl.sh.
    status: pending
  - id: board-tokens
    content: "HITL 4: the operator creates ~/.config/mini-runner/config.json (chmod 600) on the device with read-only tokens only: GitLab read_api; GitHub fine-grained read-only Actions (Administration optional, for the runner list). Start the board and add it to the home screen."
    status: pending
  - id: soak-acceptance
    content: "HITL 5: 24 h soak with real jobs routed and no manual restarts: runners stayed online, jobs passed, temperature under 45 degrees on the board chart, a reboot brought everything back. Only then the phone joins the fleet."
    status: pending
isProject: true
---

# Mini Runner

Follow `mission-kit/mini-runner` (README, Quick start). Known limits to keep in view: no container
jobs, one job at a time, Node suites with tight timeouts fail under proot, Android may kill processes, and
proot is path isolation, not a security boundary. Before any runner is registered, check each repository with `scripts/check-repo.sh` (HITL: a public repository needs fork pull request approval turned on by the operator; README, Public repositories).
```

## Acceptance

A 24 h soak with no manual restarts (HITL 5). Until it passes, the phone is not part of the fleet.
