# Product Roadmap

> **Status Key:**
> - **Completed** — Committed baseline and verified tests.
> - **In Review** — Implemented on `feature/v0.3-secure-remote-platform`, passing local tests, awaiting owner acceptance, governance cleanup, and release tagging.
> - **Planned / Proposed** — Scoped future milestones; not yet implemented.

---

## Released Baselines

### `v0.1.0` — Core Control Center & Read-Only Host Diagnostics *(Completed)*
- Modular `models/` → `core/` → `ui/` architecture with PySide6 sidebar navigation (`Overview`, `Server`, `Live Console`, `Backups`, `Restore`, `Storage`, `Network`, `Settings`).
- Guarded `systemd --user` Start/Stop/Restart controls with structured `OperationResult` verification.
- Read-only `journalctl` log stream, backup inventory, `df`/`findmnt`/Btrfs storage telemetry, Tailscale/`ss` inspection, and atomic JSON preferences.

### `v0.2.0` — Native Fedora KDE Desktop Experience & Remote-Access Design *(Completed)*
- Bundled SVG icon, Freedesktop `.desktop` and AppStream metadata, `SingleInstanceGuard`, and user install/uninstall scripts.
- Java process health (`ps`), cgroup metrics, localhost Server List Ping (`QTcpSocket`), backup run history & health trends, `firewalld` zone inspection, and private remote-access architecture design (`docs/REMOTE_ACCESS_ARCHITECTURE.md`).

---

## Current Milestone Under Review

### `v0.3` — Security, Observability, Players, Backups & Notifications *(In Review)*
Implemented across Stages 1–5 on `feature/v0.3-secure-remote-platform` (uncommitted pending owner review):
1. **Stage 1 (Remote Access Foundation):** Read-only Tailscale Serve TCP parsing, Funnel public-exposure alerts, LAN bind checks, and `RemoteAccessAssessment`.
2. **Stage 2 (Player & Access Visibility):** Live SLP vs historical journal sessions, `whitelist.json` / `ops.json` / `usercache.json` read-only inspection, offline UUIDv3 computation, and username-case conflict detection without opening auth secret files.
3. **Stage 3 (Performance History & Overload Alerts):** Monotonic-interval CPU sampling, cgroup memory tracking, bounded JSONL retention, Qt sparkline charts, and sustained hysteresis overload + recovery detection.
4. **Stage 4 (Backup Verification & Restore Preflight):** Non-destructive structural snapshot checks (symlink escape checks, `O_NOFOLLOW`/`fstat`, metadata-only auth check) and restore preflight checklist with `shlex.quote`-escaped CLI recovery steps.
5. **Stage 5 (Notifications & Desktop UX):** Cooldown-gated `NotificationService`, optional tray support with headless fallback, secret redaction, Overview alert panel, accessible widget naming, and off-thread `BackupVerificationService.verify_entries_async()`.

---

## Future Milestones *(Planned)*

| Version | Milestone Scope | Key Deliverables |
|---|---|---|
| **`v0.4`** | **Independent Service Controls & Privacy Profiles** | Separate local lifecycle, Tailscale transport posture, and declared privacy profiles (desired vs observed comparison without silent system mutations); activation readiness gates. |
| **`v0.5`** | **Universal Profiles & Server Adapter Architecture** | `ServerProfile` registry (eliminating single-server path/unit hardcoding via validated discovery + explicit confirmation), capability-driven `ServerAdapter` interface, and initial engine adapters. |
| **`v0.6`** | **Gameplay Studio & Hybrid Builder Mode** | Capability-gated gameplay settings (game modes, difficulty, gamerules, resource packs, validated diff-and-confirm config writer) and companion-verified Hybrid Builder Mode (`mayfly` without destructive Creative instabreak). |
| **`v0.7`** | **Advanced Server Administration & Management Integrations** | Localhost-only MSMP (`1.21.9+` JSON-RPC over WebSocket with `rpc.discover`), mod/plugin metadata inspection, and structured audit trail for admin operations. |
| **`v0.8`** | **Multi-Server Operations** | Concurrent monitoring, isolated per-profile backup schedules, port collision prevention, and dynamic unit allowlisting across multiple independent profiles. |
| **`v0.9`** | **Authorized Private Remote Administration** | Strictly scoped, explicitly authorized remote management transport options separated from game-traffic forwarding, threat-modeled and audited before activation. |
| **`v1.0`** | **Stable Universal Platform & Packaging** | Documented engine compatibility matrix verified by integration tests, reproducible packaging/CI release pipeline, and stable public API/config schemas. |

Every milestone requires implementation, automated headless tests, independent acceptance review, security review, and explicit owner authorization before commit/tag/release.
