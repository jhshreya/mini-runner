# Security

## Model

- The board holds **read-only** forge tokens in `~/.config/mini-runner/config.json` (`chmod 600`, outside any
  repo), listens on `127.0.0.1` only, and never writes to a forge.
- CI jobs run inside `proot-distro login --isolated`, which hides the Termux home (board config, SSH keys)
  from them. They still run with the same Android uid as Termux: proot isolates by path and is **not** a
  security boundary. Only run code you trust.
- **Public repos need the fork approval gate.** A fork's pull request can run its own code on the phone.
  Follow "Public repositories" in the README before attaching the runner to a public repo.
- sshd accepts public keys only and is reachable over a private overlay network only.

## Reporting

Please report a vulnerability privately through GitHub's "Report a vulnerability" (Security tab of this
repo) rather than in a public issue. Do not include tokens, hostnames or other private values in reports.
