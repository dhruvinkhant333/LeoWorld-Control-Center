# Domain & Persistence Data Model

All domain objects live in `src/leoworld_control_center/models/` as immutable frozen dataclasses or `StrEnum` types with zero Qt UI dependencies.

---

## 1. Current Domain Modules

| Module | Key Types | Purpose |
|---|---|---|
| [`server_status.py`](../../src/leoworld_control_center/models/server_status.py) | `ServerStatus`, `ServerProcessHealth`, `OperationOutcome`, `OperationResult` | Parsed `systemctl show` fields, `ps`/cgroup metrics, SLP player counts, post-control verification states |
| [`diagnostics.py`](../../src/leoworld_control_center/models/diagnostics.py) | `RemoteAccessState`, `TailscaleServeStatus`, `RemoteAccessAssessment`, `StorageStatus`, `NetworkStatus`, `TailscalePeer` | Typed remote-access posture classification, Serve rule parsing, Btrfs/mount metrics |
| [`players.py`](../../src/leoworld_control_center/models/players.py) | `PlayerDataState`, `OnlinePlayerRecord`, `WhitelistEntry`, `OperatorEntry`, `CachedPlayerEntry`, `OwnerIdentityStatus`, `IdentityWarning`, `PlayerInventory` | Offline-mode UUIDv3 visibility, SLP vs journal session attribution, case-conflict detection *(v0.3 in review)* |
| [`performance.py`](../../src/leoworld_control_center/models/performance.py) | `OverloadSeverity`, `PerformanceThresholds`, `PerformanceSample`, `RestartEvent`, `OverloadIncident`, `PerformanceSnapshot` | Monotonic CPU %, cgroup peak memory, bounded ring history, sustained hysteresis incidents *(v0.3 in review)* |
| [`backup_status.py`](../../src/leoworld_control_center/models/backup_status.py) | `BackupTimerStatus`, `BackupServiceStatus`, `BackupEntry`, `BackupInventory`, `BackupVerificationState`, `BackupVerificationResult`, `RestoreCheckItem`, `RestorePreflightReport` | Snapshot inventory, health retention, read-only verification states, restore readiness *(v0.3 extends Stage 4)* |
| [`notifications.py`](../../src/leoworld_control_center/models/notifications.py) | `AlertEvent`, `NotificationPreferences`, `AlertSeverity`, `AlertCategory` | Sanitized alert records & tray/cooldown preferences *(v0.3 Stage 5 in review)* |
| [`settings.py`](../../src/leoworld_control_center/models/settings.py) | `AppSettings` | Schema-validated local JSON config with backward-compatible `from_mapping()` |

---

## 2. Local Persistence Rules

1. **Preferences (`$XDG_CONFIG_HOME/leoworld-control-center/settings.json`):**
   - Stores only non-secret UI/monitoring thresholds (`theme`, refresh intervals, log limits, CPU/RAM thresholds, notification preferences, owner username).
   - Written atomically via `tempfile.NamedTemporaryFile` + `flush()` + `os.replace()`.
   - Corrupt JSON or out-of-range fields fall back safely per key without losing unrelated valid preferences.
2. **Performance History (`perf_history.jsonl`, optional local cache):**
   - Bounded by `perf_history_max_samples` (`120`–`1440`) to guarantee no unbounded disk growth.
3. **Planned Multi-Profile Store (`profiles.json`, target `v0.5`):**
   - Will store verified `ServerProfile` descriptors (install path, unit name, edition, software, backup root, ports) with zero credentials.
