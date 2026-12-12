# Changelog

All notable changes to **LeoWorld Control Center** are documented in this file.

> **Governance Note:** Released entries correspond to committed tags/baselines (`0.1.0`, `0.2.0`). Work under `0.3.0 (Prepared)` reflects the reconciled `v0.3.0` release candidate on `main` licensed under the **MIT License** ([`LICENSE`](LICENSE), Copyright (c) 2026 LeoWorld). Earlier public repository snapshots (`0d5db21`–`822f485`) were distributed under `Apache-2.0` and retain their original license terms for those snapshots.

## [0.3.0] - Prepared (Pending Owner Push & Release Tag)

### Stage 1 — Remote Access Foundation (Read-Only)
- Added `RemoteAccessAssessment` and `RemoteAccessState` typed posture classification in `models/diagnostics.py` and `core/remote_access.py`.
- Extended `NetworkService` to inspect `tailscale serve status --json` (raw TCP forwarding rules, targets, `AllowFunnel` exposure checks) and `firewalld` zones without mutating Tailscale or firewall state.
- Upgraded `NetworkPage` and `OverviewPage` with clear distinction between localhost listening, private tailnet Serve forwarding, unavailable remote access, Funnel public exposure warnings, and LAN bind hazards.

### Stage 2 — Read-Only Player & Access Identity Visibility
- Added `models/players.py`, `core/players.py`, and `PlayersPage` (`Alt+5`) distinguishing live Server List Ping samples from bounded historical journal join/leave sessions.
- Implemented read-only inspection of `whitelist.json`, `ops.json`, and `usercache.json` with offline-mode UUIDv3 computation (`UUID("OfflinePlayer:" + exactCase)`), owner-confirmed identity tracking, and username-casing conflict warnings.
- Enforced strict path exclusion and symlink guards preventing any read of authentication mod files (`offline-utils-auth.json`, `offline-utils.json`) and redacting `/login` / `/register` commands during journal parsing.

### Stage 3 — Performance History & Overload Alerts
- Added `models/performance.py`, `core/performance_history.py`, `ui/components/sparkline.py`, and `PerformancePage` (`Alt+3`).
- Implemented monotonic-interval CPU utilization vs cumulative CPU time, cgroup current/peak memory tracking, restart and backup correlation events, bounded local JSONL retention, configurable thresholds, and sustained hysteresis overload + recovery detection.

### Stage 4 — Backup Intelligence & Restore Preflight (Read-Only)
- Added `core/backup_verify.py` and extended `models/backup_status.py`, `BackupsPage`, and `RestorePage`.
- Implemented read-only snapshot structural inspection (`full_server_nested`, `full_server_direct`, `world_only`) with symlink escape protection, `O_NOFOLLOW`/`fstat` bounded metadata reads, `.mca` file validation, and strict `stat`/`lstat`-only checks for auth config files.
- Built non-destructive restore preflight assessment (verified structure, service stopped, port `25565` free, target filesystem headroom/cross-FS check, destination collision checks including symlinks/files, and `shlex.quote`-escaped non-destructive CLI recovery steps).

### Stage 5 — Desktop Notifications, Async Verification & UX Polish
- Added `models/notifications.py` and `core/notifications.py` (`NotificationService`) with monotonic cooldowns, per-event deduplication, recovery re-arming, secret redaction, optional system tray fallback, and intentional-stop alert suppression.
- Upgraded `BackupVerificationService.verify_entries_async()` to run snapshot checks off the Qt UI thread using a single-worker `QThreadPool`.
- Extended `AppSettings` (`models/settings.py`) and `SettingsPage` with backward-compatible notification preferences, updated page keyboard shortcuts (`Alt+1`–`Alt+0`, `Ctrl+R`, `F5`), and integrated a collapsible Recent Alerts card into `OverviewPage`.

### Repository Foundation, Security Hardening & GitHub Readiness
- Added structured documentation under `docs/` (Product Charter/Roadmap/Requirements, Architecture specs, Compatibility Matrix, Engineering Journal, Python Skill Matrix, and ADRs).
- Added community/CI scaffolding (`CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `AGENTS.md`, GitHub issue/PR templates, and `.github/workflows/{tests,lint,build}.yml` with `contents: read` permissions and SHA-pinned GitHub Actions).
- Added `redact_sensitive_text()` across live and historical `journalctl` output (`core/logs.py`) and hardened `scripts/install-desktop.sh` against symlink targets and `Exec=` metacharacters.
- Replaced hardcoded static server runtime/limit strings in `OverviewPage` and `ServerPage` with dynamic SLP/process/config values, and completed public repository URLs and AppStream metadata (`org.leoworld.ControlCenter.metainfo.xml`).

---

## 0.2.0 - Desktop Experience & Private Remote-Access Design

- **Native Fedora KDE Integration**: Added custom SVG icon (`org.leoworld.ControlCenter.svg`), Wayland/KDE desktop file ID (`org.leoworld.ControlCenter`), XDG `.desktop` launcher, AppStream `.metainfo.xml`, `package-data` configuration, user-only single-instance window activation (`SingleInstanceGuard`), and safe `~/.local/share` install/uninstall scripts.
- **Server & Process Diagnostics**: Added `ServerDiagnosticsService` for read-only Java process health (`ps`), systemd cgroup memory/CPU/task/restart metrics, and non-blocking localhost Server List Ping (`QTcpSocket`) player count.
- **Backup Monitoring Enhancements**: Added read-only `leoworld-backup.service` journal run history parsing, retention breakdown, snapshot storage trends, and backup health diagnostics.
- **UI & Accessibility Polish**: Fixed `MetricTile` subtitle label parenting so subtitle updates stay inside their cards rather than creating floating `QLabel` windows; added server health metric tiles on Overview and Server pages, backup health/history views on Backups, Tailscale Serve & `firewalld` read-only status on Network, and keyboard shortcuts (`Alt+1`..`Alt+8`, `Ctrl+R`, `F5`).
- **Private Remote-Access Architecture**: Documented verified host baseline, Fedora Workstation firewall interaction, backup port-25565 safety interaction, and recommended private tailnet access options in `docs/REMOTE_ACCESS_ARCHITECTURE.md`.

## 0.1.0 - Complete v0.1.0 Implementation

- Added modular `models/`, `core/`, and `ui/` architecture (`navigation.py`, `styles/`, `components/`, and `pages/`).
- Implemented functional sidebar navigation with `QStackedWidget` across Overview, Server, Live Console, Backups, Restore, Storage, Network, and Settings pages.
- Fixed stylesheet label background inheritance and introduced cohesive `Obsidian Dark` and `Slate Dark` themes with status badges, semantic banners, and responsive scrollable pages.
- Added structured `OperationResult` outcomes and `leoworld-backup.service` inspection to `SystemdClient`.
- Added read-only `JournalLogClient` (`journalctl --user -u leoworld-26.4.service`) with history, live follow, pause/resume, search filtering, and safe process cleanup.
- Added read-only `BackupService`, `StorageService` (df/findmnt/Btrfs), `NetworkService` (Tailscale/`ss`), `server.properties` offline-mode security warning, loopback vs remote Tailscale reachability distinction, and atomic `SettingsManager` XDG JSON preferences.
- Expanded automated pytest suite covering parsers, lifecycle safety, navigation, settings persistence, and UI state updates.
