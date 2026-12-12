# Milestone Report: `v0.3` Implementation Review (Stages 1–5)

- **Release Stage:** `v0.3.0` public staging preparation (`main` initialized without private history)
- **Review Status:** **Prepared** (Stage 5 accepted; MIT `LICENSE` and `LeoWorld` developer metadata aligned; pending homepage URL, commit, and tag)
- **Automated Test Verification:** `QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q` → **127 passed** (0 failures, 0 skipped); `.venv/bin/python -m compileall -q src tests` → exit `0`; `git diff --check` → exit `0`.

---

## Stage Summary

| Stage | Scope | Key Modules / Files | Verification Evidence |
|---|---|---|---|
| **Stage 1** | Remote Access Foundation (Read-Only) | `core/network.py`, `core/remote_access.py`, `models/diagnostics.py`, `ui/pages/network_page.py`, `ui/pages/overview_page.py` | 15 tests in `tests/test_remote_access.py` + 6 in `tests/test_network.py` (Funnel detection, wildcard binds, malformed JSON, zero peers, missing CLI) |
| **Stage 2** | Player & Offline Identity Visibility | `core/players.py`, `models/players.py`, `ui/pages/players_page.py`, owner-username matching in `settings.py` | Comprehensive tests in `tests/test_players.py` (SLP vs journal separation, UUIDv3 exact-casing checks, `/login` redaction, auth-file exclusion & audit) |
| **Stage 3** | Performance History & Overload Alerts | `core/performance_history.py`, `models/performance.py`, `ui/components/sparkline.py`, `ui/pages/performance_page.py` | 6 test suites in `tests/test_performance_history.py` (monotonic CPU delta, sustained hysteresis, recovery, bounded JSONL, restart/backup correlation) |
| **Stage 4** | Backup Verification & Restore Preflight | `core/backup_verify.py`, `models/backup_status.py`, `ui/pages/backups_page.py`, `ui/pages/restore_page.py` | 10 tests in `tests/test_backup_verify.py` (all 3 snapshot layouts, `O_NOFOLLOW`/`fstat`, metadata-only auth checks, symlink/file collisions, `shlex.quote` CLI steps, stale UI reset, async rapid calls & shutdown) |
| **Stage 5** | Notifications, Async Verify & UX Polish | `core/notifications.py`, `models/notifications.py`, async `QThreadPool` verifier in `core/backup_verify.py`, `SettingsPage`, `OverviewPage`, `MainWindow`, `app.py` | 8 tests in `tests/test_notifications.py` (secret redaction, monotonic cooldown/recovery, tray fallback, v0.2.0 migration, async worker, lifecycle & tray quit guard) |

---

## Remaining Limitations & Release Gates

1. **Live KDE Wayland Tray Interaction:** Headless Qt tests pass under `QT_QPA_PLATFORM=offscreen`; live Plasma `StatusNotifierItem` popup rendering has not been visually exercised.
2. **Pending Homepage URL Gate:** `packaging/org.leoworld.ControlCenter.metainfo.xml` omits `<url type="homepage">` until the public repository URL is finalized (`appstreamcli validate --no-net` reports `url-homepage-missing`).
3. **Host Infrastructure Gates Unexecuted:** Tailscale Serve TCP activation (`--tcp=25565`), `leoworld-backup` `:25565` live compatibility test, Tailnet Grants policy, and `white-list=true` enforcement remain intentionally disabled until explicit owner execution.
