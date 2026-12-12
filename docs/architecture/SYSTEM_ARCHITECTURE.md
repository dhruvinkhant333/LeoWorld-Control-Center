# System Architecture

LeoWorld Control Center follows a layered local-first desktop architecture under `src/leoworld_control_center/`.

---

## 1. Current Layered Architecture (`v0.2.0` Committed + `v0.3` In Review)

```text
src/leoworld_control_center/
├── app.py / __main__.py        # SingleInstanceGuard, QApplication setup, desktop icon/ID
├── models/                     # Pure immutable dataclasses & typed enums (zero Qt dependencies)
├── core/                       # Async QProcess runners, parsers, diagnostics, thread-pool checks, persistence
└── ui/                         # PySide6 MainWindow, SidebarNav, reusable components, 10 pages, dark themes
```

### Layer Responsibilities
1. **`models/` (Domain Models):**
   - `server_status.py`, `diagnostics.py`, `backup_status.py`, `settings.py`, and (`v0.3`) `players.py`, `performance.py`, `notifications.py`.
   - Frozen dataclasses (`@dataclass(frozen=True)`) and `StrEnum` states parse properties safely and never perform I/O or subprocess calls.
2. **`core/` (Services & Parsing):**
   - [`AsyncCommandRunner`](../../src/leoworld_control_center/core/process.py) executes allowlisted binaries (`systemctl`, `journalctl`, `du`, `df`, `findmnt`, `btrfs`, `tailscale`, `ss`, `ps`, `firewall-cmd`) asynchronously without `shell=True`.
   - Service classes (`SystemdClient`, `JournalLogClient`, `BackupService`, `StorageService`, `NetworkService`, `ServerDiagnosticsService`, and `v0.3` services `PlayerInventoryService`, `PerformanceHistoryService`, `BackupVerificationService`, `NotificationService`) emit Qt signals with typed snapshots.
   - All host writes stay inside `$XDG_CONFIG_HOME` (`settings.json`) and `$XDG_STATE_HOME` (`perf_history.jsonl` planned persistence path) using atomic write-and-replace.
3. **`ui/` (Presentation Layer):**
   - [`MainWindow`](../../src/leoworld_control_center/ui/main_window.py) coordinates service refreshes, lifecycle confirmation dialogs (`QMessageBox`), theme stylesheets, and graceful shutdown (`closeEvent`).
   - Pages render typed models cleanly and never execute external commands directly.

---

## 2. Target Universal Architecture (`v0.4`–`v1.0` Planned)

```mermaid
flowchart TB
    UI["PySide6 Presentation Layer (Capability-Gated Views)"]
    Services["Independent Application Services (Lifecycle, Backups, Players, Telemetry, Privacy, Alerts)"]
    Policy["Security & Authorization Policy Engine (Validation, Diff Preview, Confirmation, Audit Log)"]
    Registry["ServerProfile Registry (Validated Local Profiles)"]
    Adapter["ServerAdapter Contract (Declared Capabilities & Constraints)"]
    Transports["Management Transports (MSMP WS, Unix IPC, Offline Files, Supervisor)"]

    UI --> Services
    Services --> Policy
    Policy --> Registry
    Registry --> Adapter
    Adapter --> Transports
```

See [`SERVER_ADAPTERS.md`](SERVER_ADAPTERS.md), [`MANAGEMENT_TRANSPORTS.md`](MANAGEMENT_TRANSPORTS.md), [`SECURITY_MODEL.md`](SECURITY_MODEL.md), and [`DATA_MODEL.md`](DATA_MODEL.md).
