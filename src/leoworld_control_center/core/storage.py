import json
from pathlib import Path
import re

from PySide6.QtCore import QObject, Signal

from leoworld_control_center.core.backup import DEFAULT_BACKUP_ROOT
from leoworld_control_center.core.process import AsyncCommandRunner, CommandResult
from leoworld_control_center.models.diagnostics import StorageStatus

BTRFS_BYTES_RE = re.compile(r":\s+(\d+)\b")


def parse_df_output(output: str) -> dict[str, object]:
    """Parse `df -B1 -T` output into filesystem capacity fields."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if len(lines) < 2:
        return {}

    # Join wrapped lines after the header if df wrapped a long device path.
    data_tokens = " ".join(lines[1:]).split()
    if len(data_tokens) < 7:
        return {}

    source, fstype, total_s, used_s, avail_s, pct_s = data_tokens[:6]
    mount_point = " ".join(data_tokens[6:])

    try:
        total_bytes = int(total_s)
        used_bytes = int(used_s)
        available_bytes = int(avail_s)
    except ValueError:
        return {}

    usage_percent: float | None = None
    if pct_s.endswith("%"):
        try:
            usage_percent = float(pct_s[:-1])
        except ValueError:
            usage_percent = None
    if usage_percent is None and total_bytes > 0:
        usage_percent = round((used_bytes / total_bytes) * 100.0, 1)

    return {
        "source_device": source,
        "filesystem_type": fstype,
        "total_bytes": total_bytes,
        "used_bytes": used_bytes,
        "available_bytes": available_bytes,
        "usage_percent": usage_percent,
        "mount_point": mount_point,
    }


def parse_findmnt_json(output: str) -> dict[str, str]:
    """Parse `findmnt -J` JSON output into mount, subvolume, and compression fields."""
    if not output.strip():
        return {}

    try:
        payload = json.loads(output)
    except ValueError:
        return {}

    filesystems = payload.get("filesystems")
    if not isinstance(filesystems, list) or not filesystems:
        return {}

    entry = filesystems[0]
    if not isinstance(entry, dict):
        return {}

    options = str(entry.get("options", "") or "")
    compression = "none"
    subvolume = ""
    for opt in options.split(","):
        if opt.startswith("compress="):
            compression = opt.split("=", 1)[1]
        elif opt.startswith("compress-force="):
            compression = f"{opt.split('=', 1)[1]} (forced)"
        elif opt == "compress":
            compression = "zlib (default)"
        elif opt.startswith("subvol="):
            subvolume = opt.split("=", 1)[1]

    return {
        "mount_point": str(entry.get("target", "") or ""),
        "source_device": str(entry.get("source", "") or ""),
        "filesystem_type": str(entry.get("fstype", "") or ""),
        "mount_options": options,
        "compression": compression,
        "subvolume": subvolume,
    }


def parse_btrfs_usage(output: str) -> dict[str, object]:
    """Parse `btrfs filesystem usage -b` output for read-only Btrfs metrics."""
    if not output.strip():
        return {}

    data: dict[str, object] = {}

    def extract_int(line: str) -> int | None:
        match = BTRFS_BYTES_RE.search(line)
        return int(match.group(1)) if match else None

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line.startswith("Device size:"):
            data["btrfs_device_size"] = extract_int(line)
        elif line.startswith("Device allocated:"):
            data["btrfs_allocated"] = extract_int(line)
        elif line.startswith("Device unallocated:"):
            data["btrfs_unallocated"] = extract_int(line)
        elif line.startswith("Used:"):
            data["btrfs_used"] = extract_int(line)
        elif line.startswith("Free (estimated):"):
            data["btrfs_free_estimated"] = extract_int(line)
        elif line.startswith("Data,"):
            data["btrfs_data_profile"] = line.split(":", 1)[0].split(",", 1)[1]
        elif line.startswith("Metadata,"):
            data["btrfs_metadata_profile"] = line.split(":", 1)[0].split(",", 1)[1]

    return data


def parse_du_summary(output: str) -> int | None:
    """Parse `du -sB1 <dir>` output into byte count."""
    for line in output.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            try:
                return int(parts[0])
            except ValueError:
                return None
    return None


class StorageService(QObject):
    """Read-only storage and Btrfs inspection service."""

    storage_received = Signal(object)

    def __init__(
        self,
        target_path: Path | None = None,
        backup_dir: Path | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._target_path = Path(target_path) if target_path else Path.home()
        self._backup_dir = Path(backup_dir) if backup_dir else DEFAULT_BACKUP_ROOT
        self._runner = AsyncCommandRunner(self)
        self._in_flight = False

    @property
    def has_running_processes(self) -> bool:
        return self._runner.has_running_processes

    def refresh(self) -> bool:
        if self._in_flight:
            return False

        self._in_flight = True
        target = str(self._target_path)

        pending = {"df": None, "findmnt": None, "btrfs": None, "backup_du": None}
        remaining = 4 if self._backup_dir.is_dir() else 3
        if remaining == 3:
            pending["backup_du"] = CommandResult(
                program="du",
                args=(),
                exit_code=0,
                exit_status=None,
                stdout="",
                stderr="",
            )

        def maybe_finish() -> None:
            nonlocal remaining
            remaining -= 1
            if remaining > 0:
                return

            self._in_flight = False
            df_data = (
                parse_df_output(pending["df"].stdout)
                if pending["df"] and pending["df"].succeeded
                else {}
            )
            mnt_data = (
                parse_findmnt_json(pending["findmnt"].stdout)
                if pending["findmnt"] and pending["findmnt"].succeeded
                else {}
            )
            btrfs_data = (
                parse_btrfs_usage(pending["btrfs"].stdout)
                if pending["btrfs"] and pending["btrfs"].stdout
                else {}
            )
            backup_bytes = (
                parse_du_summary(pending["backup_du"].stdout)
                if pending["backup_du"] and pending["backup_du"].succeeded
                else None
            )

            fs_type = str(
                mnt_data.get("filesystem_type")
                or df_data.get("filesystem_type")
                or "unavailable"
            )
            is_btrfs = fs_type == "btrfs" and bool(btrfs_data)

            error = ""
            if not df_data and pending["df"] and not pending["df"].succeeded:
                error = pending["df"].stderr.strip()

            status = StorageStatus(
                mount_point=str(
                    mnt_data.get("mount_point")
                    or df_data.get("mount_point")
                    or target
                ),
                source_device=str(
                    mnt_data.get("source_device")
                    or df_data.get("source_device")
                    or "unavailable"
                ),
                filesystem_type=fs_type,
                total_bytes=df_data.get("total_bytes"),  # type: ignore[arg-type]
                used_bytes=df_data.get("used_bytes"),  # type: ignore[arg-type]
                available_bytes=df_data.get("available_bytes"),  # type: ignore[arg-type]
                usage_percent=df_data.get("usage_percent"),  # type: ignore[arg-type]
                compression=str(mnt_data.get("compression") or "unavailable"),
                subvolume=str(mnt_data.get("subvolume") or ""),
                mount_options=str(mnt_data.get("mount_options") or ""),
                btrfs_available=is_btrfs,
                btrfs_device_size=btrfs_data.get("btrfs_device_size"),  # type: ignore[arg-type]
                btrfs_allocated=btrfs_data.get("btrfs_allocated"),  # type: ignore[arg-type]
                btrfs_unallocated=btrfs_data.get("btrfs_unallocated"),  # type: ignore[arg-type]
                btrfs_used=btrfs_data.get("btrfs_used"),  # type: ignore[arg-type]
                btrfs_free_estimated=btrfs_data.get("btrfs_free_estimated"),  # type: ignore[arg-type]
                btrfs_data_profile=str(btrfs_data.get("btrfs_data_profile") or ""),
                btrfs_metadata_profile=str(
                    btrfs_data.get("btrfs_metadata_profile") or ""
                ),
                backup_dir_path=str(self._backup_dir),
                backup_dir_bytes=backup_bytes,
                error=error,
            )
            self.storage_received.emit(status)

        def on_df(res: CommandResult) -> None:
            pending["df"] = res
            maybe_finish()

        def on_findmnt(res: CommandResult) -> None:
            pending["findmnt"] = res
            maybe_finish()

        def on_btrfs(res: CommandResult) -> None:
            pending["btrfs"] = res
            maybe_finish()

        def on_du(res: CommandResult) -> None:
            pending["backup_du"] = res
            maybe_finish()

        self._runner.run("df", ["-B1", "-T", target], on_df)
        self._runner.run("findmnt", ["-J", "-T", target], on_findmnt)
        self._runner.run("btrfs", ["filesystem", "usage", "-b", target], on_btrfs)
        if remaining == 4:
            self._runner.run("du", ["-sB1", str(self._backup_dir)], on_du)

        return True

    def cleanup(self) -> None:
        self._runner.terminate_all()
