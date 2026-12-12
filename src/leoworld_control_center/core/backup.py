from datetime import datetime
import os
from pathlib import Path
import re

from PySide6.QtCore import QObject, Signal

from leoworld_control_center.core.process import AsyncCommandRunner, CommandResult
from leoworld_control_center.core.systemd import BACKUP_SERVICE
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupHealthSummary,
    BackupInventory,
    BackupRunRecord,
)

DEFAULT_BACKUP_ROOT = Path.home() / "Minecraft-Server-Backups"
DEFAULT_BACKUP_SCRIPT = Path.home() / ".local" / "bin" / "leoworld-backup"

TIMESTAMP_RE = re.compile(r"(\d{8})-(\d{6})$")
LOW_DISK_THRESHOLD_BYTES = 5 * 1024 ** 3


def parse_backup_timestamp(
    name: str, fallback_mtime: float
) -> tuple[str, float]:
    """Extract a readable timestamp from a backup directory name or mtime."""
    match = TIMESTAMP_RE.search(name)
    if match:
        stamp = f"{match.group(1)}-{match.group(2)}"
        try:
            dt = datetime.strptime(stamp, "%Y%m%d-%H%M%S")
            return dt.strftime("%Y-%m-%d %H:%M:%S"), dt.timestamp()
        except ValueError:
            pass

    if fallback_mtime > 0:
        dt = datetime.fromtimestamp(fallback_mtime)
        return dt.strftime("%Y-%m-%d %H:%M:%S"), fallback_mtime

    return "—", 0.0


def parse_du_output(output: str) -> dict[str, int]:
    """Parse `du -d 1 -B1` output into `{path_str: size_bytes}`."""
    sizes: dict[str, int] = {}
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split(None, 1)
        if len(parts) != 2:
            continue
        size_raw, path_raw = parts
        try:
            sizes[path_raw.rstrip("/")] = int(size_raw)
        except ValueError:
            continue
    return sizes


def _has_world_level(entry_dir: Path) -> bool:
    """Check for world level.dat presence without reading any file contents."""
    return (
        (entry_dir / "server" / "world" / "level.dat").is_file()
        or (entry_dir / "world" / "level.dat").is_file()
        or (entry_dir / "level.dat").is_file()
    )


def discover_backup_entries(
    backup_root: Path,
    sizes: dict[str, int] | None = None,
) -> list[BackupEntry]:
    """Scan existing backup directories in read-only mode."""
    if not backup_root.is_dir():
        return []

    size_map = sizes or {}
    entries: list[BackupEntry] = []

    def add_entry(path: Path, category: str) -> None:
        try:
            stat = path.stat()
            mtime = stat.st_mtime
        except OSError:
            mtime = 0.0

        ts_display, sort_ts = parse_backup_timestamp(path.name, mtime)
        key = str(path).rstrip("/")
        entries.append(
            BackupEntry(
                name=path.name,
                category=category,
                path=str(path),
                timestamp_display=ts_display,
                sort_timestamp=sort_ts,
                size_bytes=size_map.get(key),
                has_world_level=_has_world_level(path),
            )
        )

    automated_dir = backup_root / "automated"
    for subfolder, category in (("daily", "Daily"), ("weekly", "Weekly")):
        target_dir = automated_dir / subfolder
        if target_dir.is_dir():
            try:
                children = sorted(target_dir.iterdir(), key=lambda p: p.name)
            except OSError:
                children = []
            for child in children:
                if child.is_dir() and not child.name.startswith("."):
                    add_entry(child, category)

    try:
        top_children = sorted(backup_root.iterdir(), key=lambda p: p.name)
    except OSError:
        top_children = []

    for child in top_children:
        if (
            child.is_dir()
            and not child.name.startswith(".")
            and child.name != "automated"
        ):
            add_entry(child, "Manual")

    entries.sort(key=lambda item: (item.sort_timestamp, item.name), reverse=True)
    return entries


def read_filesystem_capacity(path: Path) -> tuple[int | None, int | None]:
    """Return (available_bytes, total_bytes) via os.statvfs without blocking."""
    probe = path if path.exists() else path.parent
    try:
        vfs = os.statvfs(probe)
    except OSError:
        return None, None
    total = vfs.f_frsize * vfs.f_blocks
    avail = vfs.f_frsize * vfs.f_bavail
    return avail, total


def parse_backup_journal(output: str) -> tuple[BackupRunRecord, ...]:
    """Parse `journalctl --user -u leoworld-backup.service -o short-iso` runs."""
    runs: list[BackupRunRecord] = []
    current_ts = ""
    current_status = ""
    current_msg = ""
    current_size = ""

    def flush() -> None:
        nonlocal current_ts, current_status, current_msg, current_size
        if current_ts:
            runs.append(
                BackupRunRecord(
                    timestamp=current_ts,
                    status=current_status or "Completed",
                    summary=current_msg or "Backup run finished",
                    reported_size=current_size,
                )
            )
        current_ts = ""
        current_status = ""
        current_msg = ""
        current_size = ""

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        ts_raw, _host, _unit_tag, msg = parts
        ts_display = ts_raw.replace("T", " ")[:19]

        if "Starting " in msg and "leoworld-backup.service" in msg:
            flush()
            current_ts = ts_display
            current_status = "Running"
            current_msg = "Backup started"
        elif "===== BACKUP SUCCESS =====" in msg:
            if not current_ts:
                current_ts = ts_display
            current_status = "Success"
            current_msg = "Verified backup completed"
        elif "Another backup is already running" in msg:
            if not current_ts:
                current_ts = ts_display
            current_status = "Skipped (locked)"
            current_msg = msg
        elif "ERROR:" in msg or "WARNING:" in msg or "Failed with result" in msg:
            if not current_ts:
                current_ts = ts_display
            current_status = "Failed" if ("ERROR:" in msg or "Failed" in msg) else "Warning"
            current_msg = msg
        elif "Finished " in msg and "leoworld-backup.service" in msg:
            if not current_ts:
                current_ts = ts_display
            if current_status in {"", "Running"}:
                current_status = "Success"
            flush()
        elif current_ts and msg and msg[0].isdigit() and "/" in msg:
            # e.g. `2.3G        /srv/minecraft/backups/...`
            current_size = msg.split()[0]

    flush()
    runs.reverse()
    return tuple(runs[:15])


def compute_backup_health(
    entries: list[BackupEntry] | tuple[BackupEntry, ...],
    script_exists: bool,
    available_bytes: int | None,
    runs: tuple[BackupRunRecord, ...],
) -> BackupHealthSummary:
    """Compute read-only backup health diagnostics and storage trends."""
    daily = [e for e in entries if e.category == "Daily"]
    weekly = [e for e in entries if e.category == "Weekly"]
    manual = [e for e in entries if e.category == "Manual"]

    automated = [e for e in entries if e.category in {"Daily", "Weekly"}]
    sized_auto = [e for e in automated if e.size_bytes is not None]
    sized_all = [e for e in entries if e.size_bytes is not None]
    sized_pool = sized_auto or sized_all

    latest_size = sized_pool[0].size_bytes if sized_pool else None
    avg_size = (
        sum(e.size_bytes for e in sized_pool if e.size_bytes is not None)
        // len(sized_pool)
        if sized_pool
        else None
    )

    trend = "No snapshots"
    if len(sized_pool) == 1:
        trend = "Single snapshot (baseline)"
    elif len(sized_pool) >= 2:
        newest = sized_pool[0].size_bytes or 0
        previous = sized_pool[1].size_bytes or 0
        delta = newest - previous
        if previous > 0:
            pct = (delta / previous) * 100.0
            sign = "+" if delta >= 0 else ""
            trend = f"{sign}{pct:.1f}% vs previous snapshot"
        else:
            trend = "Stable"

    newest_ts = entries[0].timestamp_display if entries else "—"
    oldest_ts = entries[-1].timestamp_display if entries else "—"

    issues: list[str] = []
    warnings: list[str] = []

    if not script_exists:
        issues.append("Backup script missing")
    if not entries:
        warnings.append("No backup snapshots found")
    if runs and runs[0].status == "Failed":
        issues.append(f"Latest service run failed: {runs[0].summary}")
    if available_bytes is not None:
        if available_bytes < LOW_DISK_THRESHOLD_BYTES:
            issues.append("Low free disk space (< 5 GiB)")
        elif latest_size is not None and available_bytes < latest_size * 2:
            warnings.append("Free space below 2x latest snapshot size")

    if issues:
        health_state = "Attention Needed"
        summary_text = " · ".join(issues + warnings)
    elif warnings:
        health_state = "Warning"
        summary_text = " · ".join(warnings)
    else:
        health_state = "Healthy"
        summary_text = (
            f"{len(daily)} daily / {len(weekly)} weekly automated snapshots; "
            "sufficient disk headroom."
        )

    return BackupHealthSummary(
        health_state=health_state,
        summary_text=summary_text,
        daily_count=len(daily),
        weekly_count=len(weekly),
        manual_count=len(manual),
        newest_timestamp=newest_ts,
        oldest_timestamp=oldest_ts,
        latest_size_bytes=latest_size,
        average_size_bytes=avg_size,
        size_trend_text=trend,
    )


class BackupService(QObject):
    """Read-only inspector for the existing LeoWorld backup infrastructure."""

    inventory_received = Signal(object)
    error_occurred = Signal(str)

    def __init__(
        self,
        backup_root: Path | None = None,
        script_path: Path | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._backup_root = Path(backup_root) if backup_root else DEFAULT_BACKUP_ROOT
        self._script_path = Path(script_path) if script_path else DEFAULT_BACKUP_SCRIPT
        self._runner = AsyncCommandRunner(self)
        self._in_flight = False

    @property
    def backup_root(self) -> Path:
        return self._backup_root

    @property
    def script_path(self) -> Path:
        return self._script_path

    @property
    def has_running_processes(self) -> bool:
        return self._runner.has_running_processes

    def refresh_inventory(self) -> bool:
        if self._in_flight:
            return False

        root_exists = self._backup_root.is_dir()
        script_exists = self._script_path.is_file()
        avail_bytes, fs_total = read_filesystem_capacity(self._backup_root)

        if not root_exists:
            health = compute_backup_health((), script_exists, avail_bytes, ())
            inventory = BackupInventory(
                backup_root=str(self._backup_root),
                script_path=str(self._script_path),
                script_exists=script_exists,
                root_exists=False,
                entries=(),
                total_size_bytes=None,
                available_bytes=avail_bytes,
                filesystem_total_bytes=fs_total,
                recent_runs=(),
                health=health,
                error="Backup directory does not exist.",
            )
            self.inventory_received.emit(inventory)
            return True

        targets = [str(self._backup_root)]
        for sub in ("daily", "weekly"):
            sub_dir = self._backup_root / "automated" / sub
            if sub_dir.is_dir():
                targets.append(str(sub_dir))

        self._in_flight = True
        pending: dict[str, CommandResult | None] = {"du": None, "journal": None}
        remaining = 2

        def maybe_finish() -> None:
            nonlocal remaining
            remaining -= 1
            if remaining > 0:
                return

            self._in_flight = False
            du_res = pending["du"]
            journal_res = pending["journal"]

            sizes = (
                parse_du_output(du_res.stdout)
                if du_res and du_res.stdout
                else {}
            )
            entries = discover_backup_entries(self._backup_root, sizes)
            total_size = sizes.get(str(self._backup_root).rstrip("/"))
            runs = (
                parse_backup_journal(journal_res.stdout)
                if journal_res and journal_res.succeeded
                else ()
            )
            health = compute_backup_health(
                entries, script_exists, avail_bytes, runs
            )

            error = ""
            if du_res and not du_res.succeeded and not sizes:
                error = du_res.stderr.strip() or "Unable to inspect backup sizes."
                self.error_occurred.emit(error)

            inventory = BackupInventory(
                backup_root=str(self._backup_root),
                script_path=str(self._script_path),
                script_exists=script_exists,
                root_exists=True,
                entries=tuple(entries),
                total_size_bytes=total_size,
                available_bytes=avail_bytes,
                filesystem_total_bytes=fs_total,
                recent_runs=runs,
                health=health,
                error=error,
            )
            self.inventory_received.emit(inventory)

        def on_du(result: CommandResult) -> None:
            pending["du"] = result
            maybe_finish()

        def on_journal(result: CommandResult) -> None:
            pending["journal"] = result
            maybe_finish()

        self._runner.run("du", ["-d", "1", "-B1", *targets], on_du)
        self._runner.run(
            "journalctl",
            [
                "--user",
                "-u",
                BACKUP_SERVICE,
                "-n",
                "80",
                "--no-pager",
                "-o",
                "short-iso",
            ],
            on_journal,
        )
        return True

    def cleanup(self) -> None:
        self._runner.terminate_all()
