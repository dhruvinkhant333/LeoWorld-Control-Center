# Security Policy

## Scope & Security Posture

LeoWorld Control Center manages local Minecraft servers and host diagnostics under normal desktop user privileges. Security is a primary design constraint.

Key security invariants documented in [`docs/SAFETY.md`](docs/SAFETY.md) and [`docs/architecture/SECURITY_MODEL.md`](docs/architecture/SECURITY_MODEL.md):

1. **Allowlisted Subprocess Execution:** External tools (`systemctl`, `journalctl`, `du`, `df`, `findmnt`, `btrfs`, `tailscale`, `ss`, `ps`, `firewall-cmd`) run via `AsyncCommandRunner` using fixed argument arrays (`shell=False`, no user shell interpolation).
2. **No Privilege Escalation:** No `sudo`, PolicyKit escalation, or root daemons.
3. **Secret Isolation:** Authentication stores (such as `config/offline-utils-auth.json`), Tailscale node keys, WAN addresses, and login commands are never read into UI/logs/persisted JSON; backup verification uses metadata-only `stat`/`lstat` checks with symlink-escape rejection.
4. **Network Isolation:** Loopback binding (`127.0.0.1`) is treated as the safe default; `0.0.0.0`/`::` binds and Tailscale Funnel exposure trigger high-severity alerts. Public exposure is never enabled automatically.
5. **Non-Destructive File Handling:** Settings and history persistence write atomically (`NamedTemporaryFile` + `os.replace`) inside XDG directories. Automated restore/overwrite of worlds is disabled.

## Reporting a Vulnerability

If you discover a security or privacy vulnerability (such as command injection, symlink traversal, accidental secret disclosure, or unintended network exposure):

- **Do not open a public GitHub issue with exploit details, host logs, or real configuration payloads.**
- Use GitHub Private Vulnerability Reporting at [`https://github.com/dhruvinkhant333/LeoWorld-Control-Center/security`](https://github.com/dhruvinkhant333/LeoWorld-Control-Center/security) (or contact the repository maintainer privately).
- Include affected file/symbol, reproduction steps with synthetic data, impact assessment, and any suggested mitigation.

## Supported Versions

Currently maintained development line: `v0.2.0` (`feature/v0.3-secure-remote-platform` in review). Older milestones (`v0.1.0`) do not receive patches.
