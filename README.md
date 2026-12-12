# LeoWorld Control Center

Local-first desktop management and diagnostics platform for Minecraft servers on Fedora Linux / KDE Plasma, built with Python, PySide6 (Qt 6), and systemd user services.

> **Current Status:** `v0.2.0` is the prior committed baseline. `v0.3.0` (Stages 1–5: Remote Access Diagnostics, Player & Offline Identity Visibility, Performance History & Overload Alerts, Backup Verification & Restore Preflight, Desktop Notifications & Async UX) is prepared on `main` with reconciled public hardening, pending final release push and tag.
> **License:** MIT ([`LICENSE`](LICENSE), Copyright (c) 2026 LeoWorld). Earlier public repository snapshots (`0d5db21`–`822f485`) were distributed under `Apache-2.0` and retain their original license terms; see [Licensing & Third-Party Dependencies](#licensing--third-party-dependencies) below.

## What It Does

LeoWorld Control Center monitors and safely manages an existing `systemd --user` Minecraft server without duplicating process managers, modifying backup retention scripts, binding servers to public interfaces, or exposing authentication secrets.

- **Server Lifecycle (`v0.1.0+`)**: Read-only telemetry via `systemctl --user`, Java process verification (`ps`), and explicitly confirmed Start / Graceful Stop / Restart controls with post-action state verification.
- **Live Console (`v0.1.0+`)**: Read-only `journalctl` viewer with history buffering, live follow mode, pause/resume, visible-line search, and safe subprocess cleanup on exit.
- **Storage & Backup Diagnostics (`v0.1.0+`)**: Read-only disk capacity (`df`), mount options (`findmnt`), unprivileged Btrfs metrics (`btrfs filesystem usage -b`), and backup timer/service/journal inspection.
- **Remote Access Diagnostics (`v0.3.0` prepared)**: Read-only assessment of local port listeners (`ss`), Tailscale daemon & peers (`tailscale status --json`), Tailscale Serve TCP forwarding (`tailscale serve status --json`), Funnel public-exposure detection, and `firewalld` zones.
- **Player & Offline Identity Visibility (`v0.3.0` prepared)**: Read-only localhost SLP sampling, bounded non-chat journal session parsing, `whitelist.json` / `ops.json` / `usercache.json` inspection, and offline-mode UUIDv3 case-sensitivity diagnostics — strictly excluding authentication mod secret files.
- **Performance History & Overload Alerts (`v0.3.0` prepared)**: Monotonic-interval CPU calculation, cgroup memory tracking, bounded local trend history, Qt sparkline charts, sustained hysteresis overload detection, and recovery tracking.
- **Backup Verification & Restore Preflight (`v0.3.0` prepared)**: Non-destructive snapshot structural verification (metadata-only `stat`/`lstat` on auth config, symlink escape protection, `.mca` checks) and read-only restore readiness checklist with copyable CLI recovery steps.
- **Notifications & Desktop Polish (`v0.3.0` prepared)**: Deduplicated cooldown-gated desktop alerts, optional system tray fallback, secret redaction in alert text, and off-thread snapshot verification.

## Supported Platform & Requirements

- **Tested Platform:** Fedora Linux / KDE Plasma (Wayland desktop integration via `org.leoworld.ControlCenter`).
- **Python:** `>= 3.12` (verified locally on Python `3.15.2` with PySide6 / Qt 6). Windows and macOS are **not** currently supported or tested (`systemd --user`, `journalctl`, `ss`, `firewall-cmd`, and Btrfs tooling assume Linux).
- **Fedora Prerequisites:**
  - `python3 >= 3.12` and `systemd` user session (`systemd --user`, `systemctl`, `journalctl`).
  - `python3-pyside6` (`PySide6 >= 6.6` — recommended via Fedora system packages with `--system-site-packages`).
  - `desktop-file-utils` (optional, for validating `.desktop` installation via `desktop-file-validate` / `update-desktop-database`).
- **Optional Runtime Integrations:**
  - `tailscale` (Tailscale CLI/daemon for tailnet status, peers, and `tailscale serve status --json` checks).
  - `firewalld` (`firewall-cmd` for read-only active zone and port exposure checks).
  - `btrfs-progs` (`btrfs filesystem usage -b` for Btrfs capacity metrics).
  - Standard Linux utilities: `iproute` (`ss`), `procps-ng` (`ps`), `coreutils` (`df`, `du`), and `util-linux` (`findmnt`). Missing optional tools degrade gracefully to unavailable/unknown status states.
- **Compatibility Honesty:** Today's implementation is coupled to the local `systemd --user` Fabric Java deployment (`leoworld-26.4.service` / `leoworld-backup.timer`). Universal multi-engine adapters (Vanilla, Fabric, Paper, Purpur, Forge, NeoForge, Bedrock) are **planned** for `v0.5` and are not implemented yet.

## Installation & Development Setup

On Fedora Linux (reusing Fedora's system Qt 6 / PySide6 installation):

```bash
git clone https://github.com/dhruvinkhant333/LeoWorld-Control-Center.git
cd LeoWorld-Control-Center
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --no-build-isolation --no-deps -e .
```

For development and running tests:

```bash
pip install --no-build-isolation --no-deps -e .
pip install pytest
```

### Keyboard Shortcuts

- `Alt+1`–`Alt+9`, `Alt+0`: Switch across the 10 sidebar pages (`Overview`, `Server`, `Performance`, `Live Console`, `Players`, `Backups`, `Restore`, `Storage`, `Network`, `Settings`).
- `Ctrl+R` / `F5`: Trigger an immediate refresh across diagnostics services.

### Launching & User-Level Desktop Integration

Run from source:

```bash
PYTHONPATH=src .venv/bin/python -m leoworld_control_center
# or, after editable install:
.venv/bin/leoworld-cc
```

Install launcher, SVG icon, and AppStream metadata into `~/.local/share`:

```bash
./scripts/install-desktop.sh
# To remove:
./scripts/uninstall-desktop.sh
```

### Running Tests & Static Checks

All tests run headless using mocks and temporary directories (they never control real systemd units, Tailscale, firewalld, or live worlds):

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
git diff --check
```

### Troubleshooting

- **`ModuleNotFoundError: No module named 'PySide6'`:** Recreate `.venv` with `python3 -m venv --system-site-packages .venv` (with `python3-pyside6` installed on Fedora) or install `PySide6>=6.6` inside the virtual environment.
- **Server / Backup status shows unavailable or missing unit:** By design in `v0.3.0`, defaults target `leoworld-26.4.service`, `leoworld-backup.timer`, and `~/Minecraft-Servers/LeoWorld-26.4` under `systemd --user`. Verify `systemctl --user status` works in your session.
- **Tailscale, `firewalld`, or Btrfs fields show unavailable:** Optional host integrations degrade gracefully when `tailscale`, `firewall-cmd`, or `btrfs` are absent or stopped.
- **Headless / CI Qt plugin errors:** Set `QT_QPA_PLATFORM=offscreen` when running tests without a Wayland/X11 display server.

## Security & Privacy Principles

- **No `shell=True`, no `sudo`, no privilege escalation.** External commands execute exclusively through [`AsyncCommandRunner`](src/leoworld_control_center/core/process.py) against a frozen executable allowlist.
- **Strict Secret Isolation:** Authentication files (including `offline-utils-auth.json`) are never opened, read, logged, or surfaced; alert messages apply redaction patterns before recording.
- **Localhost-By-Default:** Keep Minecraft bound to `127.0.0.1` (`server-ip=127.0.0.1`); never enable Tailscale Funnel automatically; keep game transport separate from host administration.
- **Read-Only Default:** Monitoring never mutates world saves, backup retention, `server.properties`, or player whitelists.

See [`docs/SAFETY.md`](docs/SAFETY.md), [`SECURITY.md`](SECURITY.md), and [`docs/architecture/SECURITY_MODEL.md`](docs/architecture/SECURITY_MODEL.md).

## Roadmap

- **v0.3.0** *(prepared)* — Security diagnostics, observability/performance history, read-only players, backup verification, and notifications.
- **v0.4** *(planned)* — Independent service controls and privacy profiles.
- **v0.5** *(planned)* — Universal server profiles and capability-driven adapter architecture.
- **v0.6** *(planned)* — Gameplay Studio and Hybrid Builder Mode.
- **v0.7** *(planned)* — Advanced server administration and native management integrations (e.g., localhost MSMP).
- **v0.8** *(planned)* — Multi-server operations.
- **v0.9** *(planned)* — Authorized private remote administration.
- **v1.0** *(planned)* — Stable universal platform, documented compatibility matrix, and packaging.

Details: [`docs/PRODUCT_CHARTER.md`](docs/PRODUCT_CHARTER.md) · [`docs/PRODUCT_ROADMAP.md`](docs/PRODUCT_ROADMAP.md) · [`docs/compatibility/SERVER_COMPATIBILITY_MATRIX.md`](docs/compatibility/SERVER_COMPATIBILITY_MATRIX.md)

## Known Limitations

- **Single-Server Coupling:** Default unit names (`leoworld-26.4.service`, `leoworld-backup.service`) and paths remain specialized until `v0.5` multi-profile adapters land.
- **Read-Only Restore & Config:** Restore execution and `whitelist.json` / `server.properties` writes are intentionally disabled; Restore provides a preflight checklist and copyable manual CLI commands.
- **Offline-Mode Identity:** With `online-mode=false`, usernames are unauthenticated at the Minecraft protocol layer; case variations produce distinct offline UUIDv3 identifiers.
- **Linux/systemd Required:** Non-Linux and non-systemd hosts are outside the current verified runtime matrix.

## Documentation Map

- Product: [`docs/PRODUCT_CHARTER.md`](docs/PRODUCT_CHARTER.md) · [`docs/PRODUCT_ROADMAP.md`](docs/PRODUCT_ROADMAP.md) · [`docs/PRODUCT_REQUIREMENTS.md`](docs/PRODUCT_REQUIREMENTS.md)
- Architecture: [`docs/architecture/SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md) · [`docs/architecture/SECURITY_MODEL.md`](docs/architecture/SECURITY_MODEL.md) · [`docs/REMOTE_ACCESS_ARCHITECTURE.md`](docs/REMOTE_ACCESS_ARCHITECTURE.md)
- Development & Portfolio: [`docs/development/PYTHON_SKILL_MATRIX.md`](docs/development/PYTHON_SKILL_MATRIX.md) · [`docs/development/ENGINEERING_JOURNAL.md`](docs/development/ENGINEERING_JOURNAL.md) · [`docs/development/PROJECT_HANDOFF.md`](docs/development/PROJECT_HANDOFF.md)

## Licensing & Third-Party Dependencies

- **Current Release (`v0.3.0+`):** LeoWorld Control Center source code and bundled application assets are licensed under the **MIT License** ([`LICENSE`](LICENSE), Copyright (c) 2026 LeoWorld).
- **Historical Public Snapshots:** Earlier public repository snapshots (`0d5db21`–`822f485`) were distributed under the **Apache License 2.0** (`Apache-2.0`); existing distributions of those snapshots retain their original `Apache-2.0` license terms.
- **AppStream Documentation Metadata:** `packaging/org.leoworld.ControlCenter.metainfo.xml` uses `<metadata_license>FSFAP</metadata_license>` while declaring `<project_license>MIT</project_license>` for the current application release.
- **Third-Party Runtime Dependency (`PySide6` / `shiboken6` / Qt 6):**
  - `PySide6` (`>= 6.6`; verified `6.11.2`) and `shiboken6` are distributed under `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`.
  - LeoWorld Control Center imports Qt modules dynamically (`QtCore`, `QtGui`, `QtWidgets`, `QtNetwork`) and does not bundle Qt binaries or import GPL-only Qt modules.
  - Choosing `MIT` for LeoWorld Control Center does **not** alter or eliminate third-party Qt / PySide6 license obligations. Source-level distribution relies on dynamic system/venv PySide6 imports; if bundled standalone binaries (e.g., AppImage/Flatpak/frozen archives containing Qt libraries) are ever distributed in the future, downstream packaging must satisfy all applicable LGPL-3.0 / Qt notice and relinking obligations.
- **Development & Test Dependencies (not shipped with runtime):** `pytest` (`MIT`), `pluggy` (`MIT`), `iniconfig` (`MIT`), `packaging` (`Apache-2.0 OR BSD-2-Clause`), and `Pygments` (`BSD-2-Clause`).
