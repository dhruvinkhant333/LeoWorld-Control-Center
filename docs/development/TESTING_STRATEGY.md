# Testing Strategy

LeoWorld Control Center treats automated testing as a safety and correctness gate.

---

## 1. Test Isolation Principles

1. **Zero Real Infrastructure Effects:** Tests must **never** start, stop, or restart live systemd units, alter Tailscale/firewalld state, read live world/backup directories, or open real authentication secret files.
2. **Mocks & `tmp_path` Fixtures:** Subprocess parsers test representative captured payloads; filesystem verifiers use temporary `tmp_path` directories (`chmod`, symlinks, truncated JSON/properties); Qt widgets run under `QT_QPA_PLATFORM=offscreen`.
3. **Invariant Tests:** Security rules require explicit tests proving negative invariants—for example, patching `builtins.open`/`os.open` to assert `offline-utils-auth.json` is never opened during backup verification.

## 2. Suite Organization

| Test Module | Coverage Scope |
|---|---|
| `tests/test_systemd.py`, `test_lifecycle.py` | Property parsing, allowlisted controls, confirmation guard, timeout verification, close-guard when processes run |
| `tests/test_logs_and_settings.py` | Incremental chunk splitting, buffer clamping, pause/search UI, atomic settings persistence, backward compatibility |
| `tests/test_network.py`, `test_remote_access.py` | Tailscale status secret stripping, Serve JSON (`--tcp`, `AllowFunnel`, malformed payloads), firewall zones, LAN bind posture *(v0.3)* |
| `tests/test_players.py`, `test_server_config.py` | Allowlisted `server.properties` parsing, SLP vs journal session attribution, offline UUIDv3 exact casing, credential redaction *(v0.3)* |
| `tests/test_performance_history.py`, `test_server_diagnostics.py` | Monotonic CPU calculation, cgroup metrics, sustained hysteresis, recovery alerts, bounded JSONL retention *(v0.3)* |
| `tests/test_backup.py`, `test_backup_verify.py` | Discovery, journal health trends, snapshot layouts (`full_server_nested`/`full_server_direct`/`world_only`), `O_NOFOLLOW`, symlink/file/BROKEN collisions, `shlex.quote`, stale UI clearing *(v0.3)* |
| `tests/test_notifications.py` | Secret redaction, monotonic deduplication & cooldowns, tray-unavailable fallback, v0.2.0 settings migration, async `verify_entries_async()` integration *(v0.3)* |
| `tests/test_desktop_integration.py`, `test_single_instance.py`, `test_ui_navigation.py`, `test_storage.py` | `.desktop`/AppStream validation, install/uninstall scripts, `QLocalServer` single instance, navigation & top-level leak checks |

## 3. Standard Verification Commands

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
git diff --check
```
