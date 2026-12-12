# Product Requirements

This document defines functional and non-functional requirements across released baselines (`v0.1.0`–`v0.2.0`), current work under review (`v0.3`), and upcoming milestones (`v0.4`–`v1.0`).

---

## 1. Functional Requirements

### FR-1: Server Lifecycle & Supervision
- **[Implemented (`v0.1.0+`)]** Monitor `systemd --user` service state (`LoadState`, `ActiveState`, `SubState`, `UnitFileState`, `MainPID`, restarts, cgroup memory/CPU).
- **[Implemented (`v0.1.0+`)]** Require explicit user confirmation before Start, Graceful Stop, or Restart and verify resulting service state.
- **[Planned (`v0.5`)]** Generalize unit/supervisor bindings into validated `ServerProfile` configurations.

### FR-2: Network & Private Remote-Access Visibility
- **[Implemented (`v0.3` in review)]** Inspect Tailscale state, peers, `tailscale serve status --json`, local listeners (`ss`), and `firewalld` zones without mutating configuration.
- **[Implemented (`v0.3` in review)]** Detect and alert immediately on public Funnel exposure (`AllowFunnel`) or non-loopback binds (`0.0.0.0`, `::`, LAN IP).
- **[Planned (`v0.4`)]** Add declared Privacy Profiles comparing desired vs observed exposure without automatic unapproved edits.

### FR-3: Player & Offline-Identity Transparency
- **[Implemented (`v0.3` in review)]** Distinguish live localhost Server List Ping samples from historical journal join/leave sessions.
- **[Implemented (`v0.3` in review)]** Inspect `whitelist.json`, `ops.json`, and `usercache.json` read-only, compute offline UUIDv3 per exact case, and warn on username case mismatches or open un-whitelisted access.
- **[Planned (`v0.6`–`v0.7`)]** Capability-gated live/offline whitelist & operator updates using diff preview and atomic writes.

### FR-4: Performance Observability & Overload Detection
- **[Implemented (`v0.3` in review)]** Compute instantaneous CPU using monotonic elapsed intervals, track cgroup current/peak memory, correlate restarts and backup runs, and detect sustained overload + recovery with hysteresis.
- **[Planned (`v0.7`)]** Optional localhost MSMP or companion metrics (tick time / MSPT) when supported by the detected adapter.

### FR-5: Backup Verification & Non-Destructive Recovery
- **[Implemented (`v0.3` in review)]** Inspect snapshot structure asynchronously off the UI thread (`level.dat`, `.mca` region files, `server.properties`, JSON lists, metadata-only `lstat` on auth config) with symlink-escape rejection.
- **[Implemented (`v0.3` in review)]** Generate restore preflight checks and `shlex.quote`-escaped non-destructive CLI steps without automated world overwrite.

### FR-6: Desktop UX, Notifications & Accessibility
- **[Implemented (`v0.3` in review)]** Emit cooldown-deduplicated desktop/in-app alerts for unexpected crashes/stops, backup failures, low disk space (`< 5 GiB`), network exposure hazards, and overload incidents, with secret redaction and headless fallback.
- **[Planned (`v0.5`+)]** Multi-profile navigation, onboarding discovery wizard, and capability-driven Gameplay Studio (`v0.6`).

---

## 2. Non-Functional Requirements

| Category | Requirement | Status |
|---|---|---|
| **Least Privilege** | Run strictly as normal desktop user; never invoke `sudo` or root daemons. | **Enforced (`v0.1.0+`)** |
| **Command Safety** | Zero `shell=True`; frozen executable/argument allowlists via `AsyncCommandRunner`. | **Enforced (`v0.1.0+`)** |
| **Secret Isolation** | Never read auth mod credentials (`offline-utils-auth.json`), Tailscale keys, or player passwords. | **Enforced (`v0.1.0+`)** |
| **Non-Blocking UI** | Use `QProcess` and bounded `QThreadPool` workers so diagnostics never freeze Qt UI. | **Enforced (`v0.1.0+` / async verify in `v0.3`)** |
| **Accessibility** | Accessible widget names/descriptions, `Alt+1`..`Alt+0` page shortcuts, `Ctrl+R`/`F5` refresh, focus-navigable controls. | **Enforced (`v0.2.0`–`v0.3`)** |
| **Schema Safety** | Atomic temp-file + `os.replace` writes and backward-compatible deserialization (`AppSettings.from_mapping`). | **Enforced (`v0.1.0+`)** |
| **Honest Reporting** | Explicit unknown/unavailable/partial states; never inflate capabilities or test coverage. | **Enforced (`v0.1.0+`)** |
