# LeoWorld Control Center

Local-first Linux desktop control center for Minecraft servers on Fedora Linux / KDE Plasma, built with Python (`>= 3.12`), PySide6 (Qt 6), and `systemd --user`.

> **Development & Publication Status:** `v0.2.0` is the baseline release; `v0.3.0` (Stages 1–5) is implemented and currently under review prior to release tagging.
>
> **Repository History:** This public export begins with a reviewed, sanitized repository snapshot. Earlier private local development commits (`v0.1.0`–`v0.2.0`) are retained locally in the original development repository so no pre-sanitization host identifiers enter public Git history.
>
> **License:** Licensed under the **Apache License 2.0** (`Apache-2.0`); see [`LICENSE`](LICENSE). Copyright 2026 LeoWorld Control Center Contributors. (AppStream documentation metadata uses `FSFAP`; third-party runtime/dev dependencies retain their own upstream licenses below.)

---

## Engineering Overview

LeoWorld Control Center monitors and safely manages an existing `systemd --user` Minecraft Java deployment without replacing process managers, modifying backup retention scripts, broadening firewall rules, or exposing authentication secrets.

### Architecture & Key Python/Qt Design Patterns

- **Strict Layer Separation (`models/` → `core/` → `ui/`):** Pure immutable `@dataclass(frozen=True)` models and `StrEnum` state machines in `models/`, asynchronous subprocess and diagnostic services in `core/`, and PySide6 presentation widgets in `ui/`.
- **Allowlisted Non-Shell Subprocess Execution:** [`AsyncCommandRunner`](src/leoworld_control_center/core/process.py) executes external tools (`systemctl`, `journalctl`, `du`, `df`, `findmnt`, `btrfs`, `tailscale`, `ss`, `ps`, `firewall-cmd`) asynchronously via `QProcess` with fixed argument lists (`shell=False`, zero `sudo`).
- **Non-Blocking Workers & Networking:** Non-blocking localhost Server List Ping (`QTcpSocket`), streaming `journalctl --user` follow mode with password redaction, and off-thread snapshot verification (`QThreadPool` / `QRunnable` with monotonic generation cancellation).
- **Filesystem & Security Boundaries:** Symlink-containment verification (`_check_safe_subpath`), descriptor-level `O_NOFOLLOW` + `fstat` bounded reads, metadata-only `lstat`/`stat` inspection for auth config files (`offline-utils-auth.json` is never opened or read), `shlex.quote`-escaped CLI recovery steps, and atomic temp-file + `os.replace()` XDG config persistence.
- **Linux Process Telemetry & Incident Detection:** Monotonic-interval CPU utilization (`time.monotonic()` vs cumulative systemd `CPUUsageNSec`), cgroup memory tracking, multi-sample hysteresis overload + recovery detection, bounded JSONL retention, and cooldown-deduplicated desktop alerts with secret redaction.
- **Automated Verification & CI:** `126` headless `pytest` unit and Qt UI integration tests running under `QT_QPA_PLATFORM=offscreen` using mocks and `tmp_path` fixtures, alongside GitHub Actions workflows (`tests.yml`, `lint.yml`, `build.yml`).

---

## Implemented & In-Review Capabilities

- **Server Lifecycle (`v0.1.0+`):** Read-only `systemd --user` telemetry (`LoadState`, `ActiveState`, `SubState`, `MainPID`, restarts, cgroup memory/CPU), verified Java process inspection (`ps`), localhost SLP player count, and confirmation-gated Start / Graceful Stop / Restart with post-action state verification.
- **Live Console (`v0.1.0+`):** Read-only `journalctl` viewer with history buffering, follow mode, pause/resume, visible-buffer search, and clean process teardown on exit.
- **Storage & Backup Diagnostics (`v0.1.0+`):** Disk capacity (`df`), mount options (`findmnt`), unprivileged Btrfs metrics (`btrfs filesystem usage -b`), and backup timer/service/journal inspection.
- **Remote Access Foundation (`v0.3.0` in review):** Read-only parsing of `ss`, `tailscale status --json`, `tailscale serve status --json` (`--tcp`, `AllowFunnel`), and `firewalld` zones distinguishing loopback listening, private Tailnet Serve forwarding, Funnel exposure risks, and LAN bind hazards.
- **Player & Offline Identity Visibility (`v0.3.0` in review):** Separates live SLP samples from bounded journal session evidence, inspects `whitelist.json` / `ops.json` / `usercache.json` read-only, computes case-sensitive offline UUIDv3 identifiers, and warns on username casing conflicts without modifying server files.
- **Performance History & Overload Alerts (`v0.3.0` in review):** Custom `QPainter` CPU/memory trend charts (`TrendChartWidget`), restart/backup correlation timeline, configurable thresholds, and sustained overload tracking.
- **Backup Verification & Restore Preflight (`v0.3.0` in review):** Asynchronous structural verification (`full_server_nested`, `full_server_direct`, `world_only`) and read-only restore readiness checklist (service stopped, port free, target mount headroom, symlink/file collision checks, non-destructive CLI steps).
- **Desktop Notifications & UX Polish (`v0.3.0` in review):** Cooldown-gated alerts, optional system tray fallback, Overview Recent Alerts card, backward-compatible `AppSettings` migration, and keyboard navigation (`Alt+1`..`Alt+0`, `Ctrl+R`/`F5`).

---

## Supported Platform & Honest Limitations

- **Verified Environment:** Fedora Linux / KDE Plasma (Wayland integration via `org.leoworld.ControlCenter`), Python `>= 3.12`, `PySide6 >= 6.6`. Windows and macOS are **not** supported or tested (`systemd --user`, `journalctl`, `ss`, `firewall-cmd`, and Btrfs tools are Linux-specific).
- **Current Server Scope:** Defaults target a single local `systemd --user` Fabric Java deployment (`leoworld-26.4.service` / `leoworld-backup.timer`). Multi-server profiles and multi-engine adapters (Vanilla, Fabric, Paper, Purpur, Forge, NeoForge, Bedrock) are **planned** (`v0.5+`) and not yet implemented.
- **Strictly Read-Only Config & Restore:** Automated restore execution and `whitelist.json` / `server.properties` writes remain intentionally disabled.

---

## Development Setup & Verification

On Fedora Linux (reusing system-installed `python3-pyside6` in a venv):

```bash
git clone https://github.com/dhruvinkhant333/LeoWorld-Control-Center.git
cd LeoWorld-Control-Center
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --no-build-isolation --no-deps -e .
pip install pytest
```

Run headless tests and static checks (never modifies real systemd units, Tailscale, firewalld, or world data):

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
desktop-file-validate packaging/org.leoworld.ControlCenter.desktop
```

Launch the desktop UI locally:

```bash
PYTHONPATH=src .venv/bin/python -m leoworld_control_center
```

Optional user-level desktop integration (`~/.local/share`):

```bash
./scripts/install-desktop.sh
./scripts/uninstall-desktop.sh
```

---

## Roadmap

- **v0.3** *(in review)* — Remote-access posture, offline-identity visibility, performance history, async backup verification, desktop alerts.
- **v0.4** *(planned)* — Independent service controls and privacy profiles.
- **v0.5** *(planned)* — Universal `ServerProfile` registry and capability-driven `ServerAdapter` architecture.
- **v0.6** *(planned)* — Gameplay Studio and Hybrid Builder Mode.
- **v0.7** *(planned)* — Advanced server administration and localhost MSMP (`1.21.9+`) integrations.
- **v0.8** *(planned)* — Multi-server operations.
- **v0.9** *(planned)* — Authorized private remote administration.
- **v1.0** *(planned)* — Stable universal platform, verified compatibility matrix, and packaging.

---

## Key Documentation

- **Product & Requirements:** [`docs/PRODUCT_CHARTER.md`](docs/PRODUCT_CHARTER.md) · [`docs/PRODUCT_ROADMAP.md`](docs/PRODUCT_ROADMAP.md) · [`docs/PRODUCT_REQUIREMENTS.md`](docs/PRODUCT_REQUIREMENTS.md)
- **Architecture & Security:** [`docs/architecture/SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md) · [`docs/architecture/SECURITY_MODEL.md`](docs/architecture/SECURITY_MODEL.md) · [`docs/SAFETY.md`](docs/SAFETY.md) · [`docs/REMOTE_ACCESS_ARCHITECTURE.md`](docs/REMOTE_ACCESS_ARCHITECTURE.md)
- **Engineering & Portfolio Record:** [`docs/development/PYTHON_SKILL_MATRIX.md`](docs/development/PYTHON_SKILL_MATRIX.md) · [`docs/development/ENGINEERING_JOURNAL.md`](docs/development/ENGINEERING_JOURNAL.md) · [`docs/development/ARCHITECTURE_DECISIONS.md`](docs/development/ARCHITECTURE_DECISIONS.md) · [`docs/compatibility/SERVER_COMPATIBILITY_MATRIX.md`](docs/compatibility/SERVER_COMPATIBILITY_MATRIX.md)

---

## Licensing & Third-Party Dependencies

- **Project Software & Assets:** LeoWorld Control Center source code and bundled application assets are licensed under the **Apache License 2.0** ([`LICENSE`](LICENSE)). Copyright 2026 LeoWorld Control Center Contributors.
- **AppStream Documentation Metadata:** `packaging/org.leoworld.ControlCenter.metainfo.xml` uses `<metadata_license>FSFAP</metadata_license>` while declaring `<project_license>Apache-2.0</project_license>` for the application itself.
- **Third-Party Runtime Dependency (`PySide6` / `shiboken6` / Qt 6):**
  - `PySide6` (`>= 6.6`; verified `6.11.2`) and `shiboken6` are distributed under `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`.
  - LeoWorld Control Center imports Qt modules dynamically (`QtCore`, `QtGui`, `QtWidgets`, `QtNetwork`) and does not bundle Qt binaries or import GPL-only Qt modules.
  - Choosing `Apache-2.0` for LeoWorld Control Center does **not** alter or eliminate third-party Qt / PySide6 license obligations. Source-level distribution relies on dynamic system/venv PySide6 imports; if bundled standalone binaries (e.g., AppImage/Flatpak/frozen archives containing Qt libraries) are ever distributed in the future, downstream packaging must satisfy all applicable LGPL-3.0 / Qt notice and relinking obligations.
- **Development & Test Dependencies (not shipped with runtime):** `pytest` (`MIT`), `pluggy` (`MIT`), `iniconfig` (`MIT`), `packaging` (`Apache-2.0 OR BSD-2-Clause`), and `Pygments` (`BSD-2-Clause`).
