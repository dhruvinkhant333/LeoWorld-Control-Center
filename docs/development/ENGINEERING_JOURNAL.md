# Engineering Journal

Chronological record of real milestones, technical problems encountered, defects uncovered during independent audits, solutions implemented, and engineering lessons learned.

---

## Baseline (`v0.1.0` – `v0.2.0`)
- **Architecture Setup:** Established `models/` → `core/` → `ui/` separation to keep Qt widgets free of subprocess logic and enable headless unit testing (`pytest` under `QT_QPA_PLATFORM=offscreen`).
- **Defect Caught (`v0.2.0`):** `MetricTile` subtitle labels initially could spawn detached top-level `QLabel` windows when parented improperly; resolved and locked down with an explicit `app.topLevelWidgets()` regression check in `tests/test_ui_navigation.py`.
- **Host Integration Discovery:** `firewalld`'s default workstation zone permits `1025-65535/tcp`, making wildcard `0.0.0.0` Minecraft binds dangerous on LANs; documented the `127.0.0.1` loopback invariant + `tailscale serve --tcp` architecture and `leoworld-backup`'s port-`25565` guard in [`../REMOTE_ACCESS_ARCHITECTURE.md`](../REMOTE_ACCESS_ARCHITECTURE.md).

---

## `v0.3` Stage 1–3 Engineering Notes
- **Stage 1 (Remote Access Diagnostics):** Parsed `tailscale serve status --json` and separated configuration evidence from verified remote reachability (`is_tested_reachable=False`), failing closed on malformed JSON and alerting on `AllowFunnel: true` or `0.0.0.0`/`::` binds.
- **Stage 2 (Offline Identity Case Sensitivity):** Investigated and verified Java offline UUIDv3 hashing (`"OfflinePlayer:" + exactCase`), proving exact-case sensitivity between mixed-case and lowercase variants. Added owner-confirmed identity matching without ever normalizing, merging, or modifying `whitelist.json` / `ops.json`, and strictly blocked reads of `offline-utils-auth.json`.
- **Stage 3 (Performance Monitoring):** Used `time.monotonic()` deltas against cumulative systemd `CPUUsageNSec` rather than wall-clock timestamps, implemented multi-sample hysteresis so single CPU spikes do not trigger false alerts, and added bounded JSONL history retention (`perf_history_max_samples`).

---

## `v0.3` Stage 4 & Independent Audit Lessons
- **Stage 4 Implementation:** Built read-only backup structural verification (`full_server_nested`, `full_server_direct`, `world_only`) and non-destructive restore preflight checklists.
- **Audit Defects Found & Fixed:**
  1. **Destination Collision Blind Spots:** `Path.exists()` returned `False` for dangling symlinks and failed to catch existing regular files at `check_dest` (`is_dir()` returned `False` -> falsely reported empty directory `"pass"`). Fixed by checking `is_symlink()` and `not is_dir()` before inspecting directory contents.
  2. **Shell Quoting in Recovery Instructions:** Replaced naive double-quoted path interpolation with `shlex.quote()`, `--`, `-T`, and `[ -e ... ] || [ -L ... ]` guards so paths containing `$` or spaces cannot expand unsafely or fail `mv` on clean targets.
  3. **Leaf TOCTOU & `.mca` Validation:** Added descriptor-based `lstat` + `O_NOFOLLOW` + `fstat` bounded reads (`MAX_METADATA_JSON_BYTES`) and checked `.mca` files for zero-byte size, permissions, and escaping symlinks.
  4. **Cross-Filesystem & Stale UI Sync:** Added `os.statvfs` target-mount probing (`read_path_available_bytes`) and `_UNSET` sentinel semantics so unavailable storage/backups clear previously cached preflight numbers instead of showing stale `"pass"` space.

---

## `v0.3` Stage 5 & Independent Review Lessons
- **Implementation:** Added `NotificationService` (monotonic cooldowns, recovery latches, secret redaction, headless tray fallback), `AppSettings` v0.2.0 backward compatibility, and off-thread `QThreadPool` snapshot verification (`verify_entries_async`).
- **Defects Caught During Integration & Review:**
  1. **Enum & API Verification Failure Lesson:** Initial Stage 5 integration hit `AttributeError` on assumed field names (`RemoteAccessState.PUBLIC_EXPOSURE`, `OverloadSeverity.WARNING`, `snapshot.overload_severity`, `configure_readonly_table(..., stretch_cols=...)`). Re-reading exact definitions in `models/diagnostics.py`, `models/performance.py`, and `ui/pages/helpers.py` eliminated every mismatch.
  2. **Qt Cross-Thread `deleteLater()` Segfault (`SIGSEGV` exit 139):** Allocating a per-call `_VerificationWorkerSignals(self)` with `signals.deleteLater()` inside a short-lived test object triggered a `DeferredDelete` use-after-free when a subsequent test pumped `QEventLoop`. Fixed cleanly by reusing a single parented `self._signals` instance on `BackupVerificationService` and similarly reusing `self._notify_tray` in `NotificationService` — zero segfaults, `122 passed in 1.96s`.

---

## GitHub Readiness & Security Audit
- Preflight `rg` scanning during pre-publication review surfaced host-specific Tailscale IPs (`docs/REMOTE_ACCESS_ARCHITECTURE.md`), local filesystem paths/usernames in early defaults/tests, earlier private commit history containing those strings, and an unresolved license conflict (`pyproject.toml` / AppStream XML stating `MIT` while licensing was undecided). Resolved for public release via sanitized staging, explicit `MIT` [`LICENSE`](../../LICENSE) adoption, and a clean initial `v0.3.0` public repository.
- **Public Export Hardening & `v0.3.0` History Reconciliation:** Integrated live/historical journal credential redaction (`redact_sensitive_text`), reduced UI/docs operational fingerprinting, SHA-pinned GitHub Actions with `contents: read` permissions, and symlink/`Exec=`-hardened `scripts/install-desktop.sh` from the earlier `Apache-2.0` public snapshots (`0d5db21`–`822f485`) with the `v0.3.0` Stage 5 release candidate under the owner-approved `MIT` license (`Copyright (c) 2026 LeoWorld`; earlier `0d5db21`–`822f485` snapshots retain their original `Apache-2.0` terms).
