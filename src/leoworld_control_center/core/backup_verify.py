import json
import os
import shlex
import stat
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from leoworld_control_center.core.backup import LOW_DISK_THRESHOLD_BYTES
from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.core.server_config import (
    DEFAULT_SERVER_DIR,
    parse_server_properties,
)
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupVerificationResult,
    BackupVerificationState,
    RestoreCheckItem,
    RestorePreflightReport,
)
from leoworld_control_center.models.diagnostics import NetworkStatus
from leoworld_control_center.models.server_status import ServerStatus

MAX_METADATA_JSON_BYTES = 5 * 1024 * 1024
MIN_RESTORE_HEADROOM_BYTES = 2 * 1024 ** 3


def _is_within_root(resolved_root: Path, resolved_target: Path) -> bool:
    try:
        resolved_target.relative_to(resolved_root)
        return True
    except ValueError:
        return False


def _check_safe_subpath(root: Path, target: Path) -> tuple[bool, str]:
    """Ensure no symlink along `target` escapes `root`."""
    try:
        resolved_root = root.resolve(strict=True)
    except OSError:
        return False, "unreadable"

    try:
        rel = target.relative_to(root)
    except ValueError:
        return False, "suspicious_symlink"

    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        try:
            st = cursor.lstat()
        except FileNotFoundError:
            return True, "ok"
        except PermissionError:
            return False, "unreadable"
        except OSError:
            return False, "unreadable"

        if stat.S_ISLNK(st.st_mode):
            try:
                resolved = cursor.resolve(strict=False)
            except (OSError, RuntimeError):
                return False, "suspicious_symlink"
            if not _is_within_root(resolved_root, resolved):
                return False, "suspicious_symlink"

    return True, "ok"


def read_path_available_bytes(path: Path) -> int | None:
    """Return available bytes on the filesystem hosting `path` (or nearest existing parent)."""
    candidate = Path(path)
    while not candidate.exists() and not candidate.is_symlink():
        parent = candidate.parent
        if parent == candidate:
            return None
        candidate = parent
    try:
        st = os.statvfs(candidate)
    except OSError:
        return None
    if st.f_frsize <= 0 or st.f_bavail < 0:
        return None
    return st.f_frsize * st.f_bavail


def _device_id_for_path(path: Path) -> int | None:
    """Return filesystem st_dev for `path` or its nearest existing ancestor."""
    candidate = Path(path)
    while not candidate.exists() and not candidate.is_symlink():
        parent = candidate.parent
        if parent == candidate:
            return None
        candidate = parent
    try:
        return candidate.stat().st_dev
    except OSError:
        return None


def _read_safe_regular_text(
    root: Path, target: Path, max_bytes: int
) -> tuple[str, str | None, bool, bool]:
    """Safely open and read a bounded UTF-8 text file inside `root`.

    Uses lstat + O_NOFOLLOW (resolving only verified intra-snapshot symlinks)
    and fstat checks to reduce TOCTOU exposure and prevent oversized reads.
    Returns (status_label, text_or_none, is_missing, is_unreadable).
    """
    safe, reason = _check_safe_subpath(root, target)
    if not safe:
        label = (
            "suspicious symlink outside snapshot"
            if reason == "suspicious_symlink"
            else "unreadable (permission denied)"
        )
        return label, None, False, True

    try:
        lst = target.lstat()
    except FileNotFoundError:
        return "missing", None, True, False
    except PermissionError:
        return "unreadable (permission denied)", None, False, True
    except OSError:
        return "unreadable", None, False, True

    open_target = target
    if stat.S_ISLNK(lst.st_mode):
        try:
            resolved_root = root.resolve(strict=True)
            resolved_target = target.resolve(strict=True)
        except FileNotFoundError:
            return "broken symlink", None, False, True
        except PermissionError:
            return "unreadable (permission denied)", None, False, True
        except (OSError, RuntimeError):
            return "unreadable", None, False, True
        if not _is_within_root(resolved_root, resolved_target):
            return "suspicious symlink outside snapshot", None, False, True
        open_target = resolved_target

    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(open_target, open_flags)
    except FileNotFoundError:
        return "missing", None, True, False
    except PermissionError:
        return "unreadable (permission denied)", None, False, True
    except OSError:
        return "unreadable", None, False, True

    try:
        try:
            fst = os.fstat(fd)
        except OSError:
            return "unreadable", None, False, True

        if not stat.S_ISREG(fst.st_mode):
            return "not a regular file", None, False, True
        if fst.st_size > max_bytes:
            return "oversized (exceeds size limit)", None, False, True

        chunks: list[bytes] = []
        total = 0
        while True:
            try:
                chunk = os.read(fd, min(65536, max_bytes + 1 - total))
            except PermissionError:
                return "unreadable (permission denied)", None, False, True
            except OSError:
                return "unreadable", None, False, True
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                return "oversized (exceeds size limit)", None, False, True
    finally:
        os.close(fd)

    return "ok", b"".join(chunks).decode("utf-8", errors="replace"), False, False


def _inspect_auth_metadata_only(
    root: Path, auth_path: Path
) -> tuple[str, bool, bool]:
    """Inspect authentication file existence and size via stat ONLY (never open/read)."""
    safe, reason = _check_safe_subpath(root, auth_path)
    if not safe:
        if reason == "suspicious_symlink":
            return "suspicious symlink outside snapshot", False, True
        return "unreadable (permission denied)", False, True

    try:
        lst = auth_path.lstat()
    except FileNotFoundError:
        return "missing", False, False
    except PermissionError:
        return "unreadable (permission denied)", False, True
    except OSError:
        return "unreadable", False, True

    if stat.S_ISLNK(lst.st_mode):
        try:
            resolved_root = root.resolve(strict=True)
            resolved_auth = auth_path.resolve(strict=True)
        except FileNotFoundError:
            return "broken symlink", False, True
        except PermissionError:
            return "unreadable (permission denied)", False, True
        except (OSError, RuntimeError):
            return "unreadable", False, True
        if not _is_within_root(resolved_root, resolved_auth):
            return "suspicious symlink outside snapshot", False, True
        try:
            st = resolved_auth.lstat()
        except OSError:
            return "unreadable", False, True
    else:
        st = lst

    if not stat.S_ISREG(st.st_mode):
        return "not a regular file", False, True
    if st.st_size <= 0:
        return "empty (0 bytes)", False, False

    return f"present ({st.st_size} B, metadata-only stat check)", True, False


def _check_level_dat(root: Path, level_path: Path) -> tuple[str, bool, bool]:
    safe, reason = _check_safe_subpath(root, level_path)
    if not safe:
        return (
            "suspicious symlink outside snapshot"
            if reason == "suspicious_symlink"
            else "unreadable (permission denied)",
            False,
            True,
        )
    try:
        lst = level_path.lstat()
    except FileNotFoundError:
        return "missing", False, False
    except PermissionError:
        return "unreadable (permission denied)", False, True
    except OSError:
        return "unreadable", False, True

    check_target = level_path
    if stat.S_ISLNK(lst.st_mode):
        try:
            resolved_root = root.resolve(strict=True)
            check_target = level_path.resolve(strict=True)
        except FileNotFoundError:
            return "broken symlink", False, True
        except PermissionError:
            return "unreadable (permission denied)", False, True
        except (OSError, RuntimeError):
            return "unreadable", False, True
        if not _is_within_root(resolved_root, check_target):
            return "suspicious symlink outside snapshot", False, True
        try:
            st = check_target.lstat()
        except OSError:
            return "unreadable", False, True
    else:
        st = lst

    if not stat.S_ISREG(st.st_mode):
        return "not a regular file", False, True
    if not os.access(check_target, os.R_OK):
        return "unreadable (permission denied)", False, True
    if st.st_size <= 0:
        return "empty (0 bytes)", False, False
    return f"present ({format_bytes(st.st_size)})", True, False


def _check_region_dir(root: Path, region_dir: Path) -> tuple[str, int, bool, bool]:
    safe, reason = _check_safe_subpath(root, region_dir)
    if not safe:
        return (
            "suspicious symlink outside snapshot"
            if reason == "suspicious_symlink"
            else "unreadable (permission denied)",
            0,
            False,
            True,
        )
    try:
        lst = region_dir.lstat()
    except FileNotFoundError:
        return "missing", 0, False, False
    except PermissionError:
        return "unreadable (permission denied)", 0, False, True
    except OSError:
        return "unreadable", 0, False, True

    if stat.S_ISLNK(lst.st_mode) and not region_dir.exists():
        return "broken symlink", 0, False, True

    try:
        st = region_dir.stat()
    except PermissionError:
        return "unreadable (permission denied)", 0, False, True
    except OSError:
        return "unreadable", 0, False, True

    if not stat.S_ISDIR(st.st_mode):
        return "not a directory", 0, False, True
    if not os.access(region_dir, os.R_OK | os.X_OK):
        return "unreadable (permission denied)", 0, False, True

    mca_count = 0
    empty_mca_count = 0
    unreadable_mca_count = 0
    try:
        resolved_root = root.resolve(strict=True)
        with os.scandir(region_dir) as it:
            for item in it:
                if not item.name.endswith(".mca"):
                    continue
                item_path = Path(item.path)
                try:
                    if item.is_symlink():
                        sub_ok, sub_reason = _check_safe_subpath(root, item_path)
                        if not sub_ok:
                            return (
                                "suspicious .mca symlink outside snapshot"
                                if sub_reason == "suspicious_symlink"
                                else "unreadable .mca symlink",
                                0,
                                False,
                                True,
                            )
                        try:
                            resolved_item = item_path.resolve(strict=True)
                        except FileNotFoundError:
                            return "broken .mca symlink", 0, False, True
                        except (OSError, RuntimeError):
                            unreadable_mca_count += 1
                            continue
                        if not _is_within_root(resolved_root, resolved_item):
                            return "suspicious .mca symlink outside snapshot", 0, False, True
                        ist = resolved_item.lstat()
                        read_target = resolved_item
                    elif item.is_file(follow_symlinks=False):
                        ist = item.stat(follow_symlinks=False)
                        read_target = item_path
                    else:
                        continue

                    if not stat.S_ISREG(ist.st_mode):
                        continue
                    if not os.access(read_target, os.R_OK):
                        unreadable_mca_count += 1
                    elif ist.st_size <= 0:
                        empty_mca_count += 1
                    else:
                        mca_count += 1
                except PermissionError:
                    unreadable_mca_count += 1
                except OSError:
                    unreadable_mca_count += 1
    except PermissionError:
        return "unreadable (permission denied)", 0, False, True
    except OSError:
        return "unreadable", 0, False, True

    if unreadable_mca_count > 0:
        return (
            f"unreadable ({unreadable_mca_count} .mca file(s) permission denied)",
            mca_count,
            False,
            True,
        )
    if mca_count == 0 and empty_mca_count > 0:
        return f"empty ({empty_mca_count} zero-byte .mca file(s))", 0, False, False
    if mca_count == 0:
        return "empty (no .mca region files)", 0, False, False
    if empty_mca_count > 0:
        return (
            f"present ({mca_count} non-empty, {empty_mca_count} empty .mca file(s))",
            mca_count,
            True,
            False,
        )
    return f"present ({mca_count} .mca file(s))", mca_count, True, False


def _check_server_properties(root: Path, props_path: Path) -> tuple[str, bool, bool]:
    status, text, is_missing, is_unreadable = _read_safe_regular_text(
        root, props_path, MAX_METADATA_JSON_BYTES
    )
    if is_missing:
        return "missing", False, False
    if is_unreadable or text is None:
        return status, False, True
    if not text:
        return "empty (0 bytes)", False, False

    parsed = parse_server_properties(text)
    if not parsed:
        return "present (no recognized keys)", True, False
    return f"valid ({len(parsed)} non-secret keys)", True, False


def _check_json_list_metadata(root: Path, json_path: Path) -> tuple[str, bool, bool]:
    """Validate optional whitelist/ops JSON array structure without modifying anything.

    Returns (status_text, is_valid_or_missing, is_unreadable).
    """
    status, raw, is_missing, is_unreadable = _read_safe_regular_text(
        root, json_path, MAX_METADATA_JSON_BYTES
    )
    if is_missing:
        return "missing (optional)", True, False
    if is_unreadable or raw is None:
        return status, False, True

    if not raw.strip():
        return "malformed (empty JSON)", False, False

    try:
        parsed = json.loads(raw)
    except ValueError:
        return "malformed JSON", False, False

    if not isinstance(parsed, list):
        return "malformed (expected JSON list)", False, False

    for item in parsed:
        if not isinstance(item, dict) or (
            not isinstance(item.get("name"), str)
            and not isinstance(item.get("uuid"), str)
        ):
            return "malformed entry in list", False, False

    return f"valid ({len(parsed)} entry/entries)", True, False


def _detect_layout(
    snapshot_dir: Path,
) -> tuple[str, Path | None, Path | None]:
    """Detect snapshot directory layout without crossing unsafe symlinks."""
    nested_server = snapshot_dir / "server"
    if nested_server.is_dir() or nested_server.is_symlink():
        return "full_server_nested", nested_server, nested_server / "world"

    direct_world = snapshot_dir / "world"
    props = snapshot_dir / "server.properties"
    if (
        direct_world.is_dir()
        or direct_world.is_symlink()
        or props.exists()
        or props.is_symlink()
    ):
        return "full_server_direct", snapshot_dir, direct_world

    lvl = snapshot_dir / "level.dat"
    reg = snapshot_dir / "region"
    if lvl.exists() or lvl.is_symlink() or reg.is_dir() or reg.is_symlink():
        return "world_only", None, snapshot_dir

    return "unknown", None, None


def verify_backup_snapshot(
    snapshot_dir: Path,
    backup_name: str | None = None,
    size_bytes: int | None = None,
) -> BackupVerificationResult:
    """Perform read-only structural verification of a backup snapshot directory."""
    name = backup_name or snapshot_dir.name
    path_str = str(snapshot_dir)

    try:
        lst = snapshot_dir.lstat()
    except FileNotFoundError:
        return BackupVerificationResult(
            backup_path=path_str,
            backup_name=name,
            state=BackupVerificationState.UNKNOWN,
            size_bytes=size_bytes,
            issues=("Snapshot directory does not exist.",),
            summary="Unknown (snapshot directory not found)",
        )
    except PermissionError:
        return BackupVerificationResult(
            backup_path=path_str,
            backup_name=name,
            state=BackupVerificationState.UNREADABLE,
            size_bytes=size_bytes,
            issues=("Snapshot directory is unreadable (permission denied).",),
            summary="Unreadable (permission denied)",
        )
    except OSError:
        return BackupVerificationResult(
            backup_path=path_str,
            backup_name=name,
            state=BackupVerificationState.UNREADABLE,
            size_bytes=size_bytes,
            issues=("Unable to inspect snapshot directory.",),
            summary="Unreadable",
        )

    if stat.S_ISLNK(lst.st_mode):
        return BackupVerificationResult(
            backup_path=path_str,
            backup_name=name,
            state=BackupVerificationState.UNREADABLE,
            size_bytes=size_bytes,
            issues=("Snapshot root itself is a symlink; refused for safety.",),
            summary="Unreadable (suspicious symlink root)",
        )

    if not stat.S_ISDIR(lst.st_mode) or not os.access(snapshot_dir, os.R_OK | os.X_OK):
        return BackupVerificationResult(
            backup_path=path_str,
            backup_name=name,
            state=BackupVerificationState.UNREADABLE,
            size_bytes=size_bytes,
            issues=("Snapshot directory is not readable or not a directory.",),
            summary="Unreadable",
        )

    layout, server_root, world_root = _detect_layout(snapshot_dir)
    issues: list[str] = []
    warnings: list[str] = []
    unreadable_found = False

    if layout == "unknown" or world_root is None:
        return BackupVerificationResult(
            backup_path=path_str,
            backup_name=name,
            state=BackupVerificationState.INCOMPLETE,
            layout_type=layout,
            size_bytes=size_bytes,
            level_dat_status="missing",
            region_status="missing",
            issues=("Recognized world/server backup layout not found.",),
            summary="Incomplete (missing world/server structure)",
        )

    level_status, level_ok, level_unreadable = _check_level_dat(
        snapshot_dir, world_root / "level.dat"
    )
    if level_unreadable:
        unreadable_found = True
        issues.append(f"world/level.dat: {level_status}")
    elif not level_ok:
        issues.append(f"world/level.dat: {level_status}")

    region_status, region_count, region_ok, region_unreadable = _check_region_dir(
        snapshot_dir, world_root / "region"
    )
    if region_unreadable:
        unreadable_found = True
        issues.append(f"world/region/: {region_status}")
    elif not region_ok:
        issues.append(f"world/region/: {region_status}")

    props_status = "n/a (world-only snapshot)"
    wl_status = "n/a (world-only snapshot)"
    ops_status = "n/a (world-only snapshot)"
    auth_status = "n/a (world-only snapshot)"

    if server_root is not None:
        props_status, props_ok, props_unreadable = _check_server_properties(
            snapshot_dir, server_root / "server.properties"
        )
        if props_unreadable:
            unreadable_found = True
            issues.append(f"server.properties: {props_status}")
        elif not props_ok:
            issues.append(f"server.properties: {props_status}")

        wl_status, wl_ok, wl_unreadable = _check_json_list_metadata(
            snapshot_dir, server_root / "whitelist.json"
        )
        if wl_unreadable:
            unreadable_found = True
            issues.append(f"whitelist.json: {wl_status}")
        elif not wl_ok:
            issues.append(f"whitelist.json: {wl_status}")

        ops_status, ops_ok, ops_unreadable = _check_json_list_metadata(
            snapshot_dir, server_root / "ops.json"
        )
        if ops_unreadable:
            unreadable_found = True
            issues.append(f"ops.json: {ops_status}")
        elif not ops_ok:
            issues.append(f"ops.json: {ops_status}")

        auth_status, auth_ok, auth_unreadable = _inspect_auth_metadata_only(
            snapshot_dir, server_root / "config" / "offline-utils-auth.json"
        )
        if auth_unreadable:
            unreadable_found = True
            issues.append(f"config/offline-utils-auth.json: {auth_status}")
        elif not auth_ok:
            if layout == "full_server_nested":
                issues.append(f"config/offline-utils-auth.json: {auth_status}")
            else:
                warnings.append(f"config/offline-utils-auth.json: {auth_status}")
    else:
        warnings.append(
            "World-only snapshot: server.properties, whitelist, ops, and auth config are not included."
        )

    if unreadable_found:
        state = BackupVerificationState.UNREADABLE
        summary = "Unreadable: " + "; ".join(issues)
    elif issues:
        state = BackupVerificationState.INCOMPLETE
        summary = "Incomplete: " + "; ".join(issues)
    else:
        state = BackupVerificationState.VERIFIED_STRUCTURE
        if server_root is not None:
            summary = (
                "Verified structure (level.dat, region/*.mca, server.properties, and metadata present; "
                "not a live boot/restorability guarantee)."
            )
        else:
            summary = (
                "Verified world-only structure (level.dat and region/*.mca present; "
                "server configs excluded)."
            )

    return BackupVerificationResult(
        backup_path=path_str,
        backup_name=name,
        state=state,
        layout_type=layout,
        size_bytes=size_bytes,
        level_dat_status=level_status,
        region_status=region_status,
        region_file_count=region_count,
        server_properties_status=props_status,
        whitelist_status=wl_status,
        ops_status=ops_status,
        auth_metadata_status=auth_status,
        issues=tuple(issues),
        warnings=tuple(warnings),
        summary=summary,
    )


def build_manual_recovery_instructions(
    entry: BackupEntry | None,
    verification: BackupVerificationResult | None,
    target_dir: Path,
) -> str:
    """Generate safe non-destructive manual CLI recovery steps for the owner."""
    if entry is None:
        return "Select a backup snapshot to view manual recovery steps."

    if verification and verification.layout_type == "full_server_nested":
        src_raw = f"{entry.path}/server"
    else:
        src_raw = entry.path

    if verification and verification.layout_type == "world_only":
        dest_raw = f"{target_dir}/world"
        cmp_line = (
            f"cmp -s -- {shlex.quote(f'{src_raw}/level.dat')} "
            f"{shlex.quote(f'{dest_raw}/level.dat')}"
        )
    else:
        dest_raw = str(target_dir)
        cmp_line = (
            f"cmp -s -- {shlex.quote(f'{src_raw}/world/level.dat')} "
            f"{shlex.quote(f'{dest_raw}/world/level.dat')}"
        )

    src_q = shlex.quote(src_raw)
    dest_q = shlex.quote(dest_raw)
    dest_backup_prefix_q = shlex.quote(f"{dest_raw}.pre-restore-")

    return "\n".join([
        "# 1. Stop Minecraft safely and confirm port 25565 is free:",
        "systemctl --user stop leoworld-26.4.service",
        "ss -H -ltn 'sport = :25565'",
        "",
        "# 2. Preserve existing destination if present (NEVER overwrite in place):",
        'STAMP="$(date +%Y%m%d-%H%M%S)"',
        f'if [ -e {dest_q} ] || [ -L {dest_q} ]; then mv -T -- {dest_q} {dest_backup_prefix_q}"$STAMP"; fi',
        "",
        "# 3. Copy verified snapshot into place (read-only copy from backup):",
        f"cp -a --reflink=auto -T -- {src_q} {dest_q}",
        "",
        "# 4. Verify world level.dat matches before restarting:",
        cmp_line,
        "",
        "# 5. Start Minecraft and verify logs:",
        "systemctl --user start leoworld-26.4.service",
        "journalctl --user -u leoworld-26.4.service -n 50 --no-pager",
    ])


def assess_restore_preflight(
    entry: BackupEntry | None,
    verification: BackupVerificationResult | None,
    server_status: ServerStatus | None,
    network_status: NetworkStatus | None,
    available_bytes: int | None,
    target_dir: Path | None = None,
    manual_steps_acknowledged: bool = False,
    dest_available_bytes: int | None = None,
) -> RestorePreflightReport:
    """Produce a read-only restore readiness checklist without touching any files."""
    dest_dir = Path(target_dir) if target_dir is not None else DEFAULT_SERVER_DIR
    if entry is None:
        return RestorePreflightReport(
            target_dir=str(dest_dir),
            readiness_state="blocked",
            readiness_label="No Snapshot Selected",
            available_bytes=available_bytes,
            checks=(
                RestoreCheckItem(
                    key="snapshot_integrity",
                    label="Snapshot Structural Integrity",
                    status="blocked",
                    detail="Select a backup snapshot to evaluate recovery readiness.",
                ),
            ),
            manual_instructions="Select a backup snapshot to view manual recovery steps.",
        )

    checks: list[RestoreCheckItem] = []

    # 1. Snapshot structural integrity
    if verification is None or verification.state == BackupVerificationState.UNKNOWN:
        checks.append(
            RestoreCheckItem(
                key="snapshot_integrity",
                label="Snapshot Structural Integrity",
                status="blocked",
                detail="Snapshot has not passed structural verification yet.",
            )
        )
    elif verification.state == BackupVerificationState.VERIFIED_STRUCTURE:
        detail = verification.summary
        if verification.warnings:
            detail += " " + " ".join(verification.warnings)
        checks.append(
            RestoreCheckItem(
                key="snapshot_integrity",
                label="Snapshot Structural Integrity",
                status="pass",
                detail=detail,
            )
        )
    else:
        checks.append(
            RestoreCheckItem(
                key="snapshot_integrity",
                label="Snapshot Structural Integrity",
                status="blocked",
                detail=verification.summary,
            )
        )

    # 2. Minecraft systemd service stopped
    if server_status is None or server_status.active_state == "unknown":
        checks.append(
            RestoreCheckItem(
                key="server_stopped",
                label="Minecraft Service Stopped",
                status="warning",
                detail="Systemd service state is unknown; verify leoworld-26.4.service is inactive before recovery.",
            )
        )
    elif server_status.is_active or server_status.active_state in {
        "activating",
        "deactivating",
        "reloading",
    }:
        checks.append(
            RestoreCheckItem(
                key="server_stopped",
                label="Minecraft Service Stopped",
                status="blocked",
                detail=(
                    f"{server_status.unit_name} is {server_status.active_state}/{server_status.sub_state}. "
                    "Server must be stopped before replacing world or server files."
                ),
            )
        )
    else:
        checks.append(
            RestoreCheckItem(
                key="server_stopped",
                label="Minecraft Service Stopped",
                status="pass",
                detail=f"{server_status.unit_name} is {server_status.active_state}.",
            )
        )

    # 3. Port 25565 free
    if network_status is None or network_status.server_listening is None:
        checks.append(
            RestoreCheckItem(
                key="port_25565_free",
                label="Port 25565 Free",
                status="warning",
                detail="Unable to inspect local port 25565 listener via ss.",
            )
        )
    elif network_status.server_listening is True:
        binds = ", ".join(network_status.server_bind_addresses) or "25565"
        checks.append(
            RestoreCheckItem(
                key="port_25565_free",
                label="Port 25565 Free",
                status="blocked",
                detail=f"Port 25565 has an active listener ({binds}); restore cannot proceed safely.",
            )
        )
    else:
        checks.append(
            RestoreCheckItem(
                key="port_25565_free",
                label="Port 25565 Free",
                status="pass",
                detail="No active process is listening on port 25565.",
            )
        )

    # 4. Available disk space & estimated required headroom
    snap_size = entry.size_bytes
    estimated_required: int | None = None
    if snap_size is not None and snap_size >= 0:
        estimated_required = snap_size + max(snap_size, MIN_RESTORE_HEADROOM_BYTES)

    effective_available = (
        dest_available_bytes if dest_available_bytes is not None else available_bytes
    )
    src_dev = _device_id_for_path(Path(entry.path))
    dest_dev = _device_id_for_path(dest_dir)
    cross_fs_note = (
        " Source and destination are on different filesystems; cp --reflink=auto will perform a full copy."
        if (src_dev is not None and dest_dev is not None and src_dev != dest_dev)
        else ""
    )

    if effective_available is None:
        checks.append(
            RestoreCheckItem(
                key="disk_headroom",
                label="Disk Space & Headroom",
                status="warning",
                detail=(
                    "Available destination disk space could not be determined."
                    + cross_fs_note
                ),
            )
        )
    elif effective_available < (1024 ** 3) or (
        snap_size is not None and effective_available < (snap_size + (1024 ** 3))
    ):
        req_str = format_bytes(estimated_required) if estimated_required is not None else "5.00 GiB"
        checks.append(
            RestoreCheckItem(
                key="disk_headroom",
                label="Disk Space & Headroom",
                status="blocked",
                detail=(
                    f"Insufficient space: {format_bytes(effective_available)} free, "
                    f"estimated {req_str} required (snapshot + safety copy headroom)."
                    + cross_fs_note
                ),
            )
        )
    elif (
        effective_available < LOW_DISK_THRESHOLD_BYTES
        or (estimated_required is not None and effective_available < estimated_required)
    ):
        req_str = format_bytes(estimated_required) if estimated_required is not None else "5.00 GiB"
        checks.append(
            RestoreCheckItem(
                key="disk_headroom",
                label="Disk Space & Headroom",
                status="warning",
                detail=(
                    f"Tight disk headroom: {format_bytes(effective_available)} free "
                    f"(recommended {req_str} including safety margin)."
                    + cross_fs_note
                ),
            )
        )
    else:
        req_str = format_bytes(estimated_required) if estimated_required is not None else "—"
        checks.append(
            RestoreCheckItem(
                key="disk_headroom",
                label="Disk Space & Headroom",
                status="pass",
                detail=(
                    f"{format_bytes(effective_available)} available "
                    f"(estimated required: {req_str})."
                    + cross_fs_note
                ),
            )
        )

    # 5. Destination directory & existing-data collision
    check_dest = (
        dest_dir / "world"
        if (verification and verification.layout_type == "world_only")
        else dest_dir
    )
    if check_dest.is_symlink():
        try:
            sym_target = os.readlink(check_dest)
        except OSError:
            sym_target = "unreadable target"
        target_state = "existing target" if check_dest.exists() else "broken symlink target"
        checks.append(
            RestoreCheckItem(
                key="destination_collision",
                label="Destination Collision Check",
                status="warning",
                detail=(
                    f"Destination path {check_dest} is a symlink ({target_state}: {sym_target}). "
                    "Never overwrite or follow through a symlink — preserve or remove it before copying snapshot."
                ),
            )
        )
    elif check_dest.exists():
        if not check_dest.is_dir():
            checks.append(
                RestoreCheckItem(
                    key="destination_collision",
                    label="Destination Collision Check",
                    status="warning",
                    detail=(
                        f"Existing non-directory file found at {check_dest}. "
                        "Never overwrite in place — rename/preserve existing file before copying snapshot."
                    ),
                )
            )
        else:
            has_contents = False
            unreadable_dir = False
            try:
                has_contents = any(check_dest.iterdir())
            except OSError:
                unreadable_dir = True
                has_contents = True
            if has_contents:
                detail = (
                    f"Destination directory {check_dest} could not be listed (permission/IO error); preserve or inspect before recovery."
                    if unreadable_dir
                    else (
                        f"Existing data found at {check_dest}. "
                        "Never overwrite in place — rename/preserve existing directory before copying snapshot."
                    )
                )
                checks.append(
                    RestoreCheckItem(
                        key="destination_collision",
                        label="Destination Collision Check",
                        status="warning",
                        detail=detail,
                    )
                )
            else:
                checks.append(
                    RestoreCheckItem(
                        key="destination_collision",
                        label="Destination Collision Check",
                        status="pass",
                        detail=f"Destination directory {check_dest} exists and is empty.",
                    )
                )
    else:
        checks.append(
            RestoreCheckItem(
                key="destination_collision",
                label="Destination Collision Check",
                status="pass",
                detail=f"No existing collision at {check_dest}.",
            )
        )

    # 6. Manual steps understood
    if manual_steps_acknowledged:
        checks.append(
            RestoreCheckItem(
                key="manual_understanding",
                label="Manual Recovery Steps Understood",
                status="pass",
                detail="Operator confirmed manual recovery instructions and read-only posture.",
            )
        )
    else:
        checks.append(
            RestoreCheckItem(
                key="manual_understanding",
                label="Manual Recovery Steps Understood",
                status="warning",
                detail="Review and acknowledge the manual recovery instructions before any offline recovery.",
            )
        )

    if any(c.status == "blocked" for c in checks):
        readiness_state = "blocked"
        readiness_label = "Blocked"
    elif any(c.status == "warning" for c in checks):
        readiness_state = "attention"
        readiness_label = "Checks Require Attention"
    else:
        readiness_state = "ready_for_manual"
        readiness_label = "Ready for Manual Recovery"

    return RestorePreflightReport(
        snapshot_name=entry.name,
        snapshot_path=entry.path,
        target_dir=str(check_dest),
        readiness_state=readiness_state,
        readiness_label=readiness_label,
        estimated_required_bytes=estimated_required,
        available_bytes=effective_available,
        checks=tuple(checks),
        manual_instructions=build_manual_recovery_instructions(
            entry, verification, dest_dir
        ),
    )


class _VerificationWorkerSignals(QObject):
    finished = Signal(int, object)


class _BackupVerifyRunnable(QRunnable):
    def __init__(
        self,
        generation: int,
        entries: tuple[BackupEntry, ...],
        cancel_event: threading.Event,
        signals: _VerificationWorkerSignals,
    ):
        super().__init__()
        self._generation = generation
        self._entries = entries
        self._cancel_event = cancel_event
        self._signals = signals
        self.setAutoDelete(True)

    def run(self) -> None:
        results: dict[str, BackupVerificationResult] = {}
        try:
            for entry in self._entries:
                if self._cancel_event.is_set():
                    results = {}
                    break
                res = verify_backup_snapshot(
                    Path(entry.path),
                    backup_name=entry.name,
                    size_bytes=entry.size_bytes,
                )
                if self._cancel_event.is_set():
                    results = {}
                    break
                results[entry.path] = res
        finally:
            try:
                self._signals.finished.emit(self._generation, results)
            except RuntimeError:
                pass


class BackupVerificationService(QObject):
    """Read-only snapshot structural verifier (never modifies or executes backups)."""

    verifications_received = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._generation = 0
        self._shutting_down = False
        self._active_generations: set[int] = set()
        self._cancel_events: dict[int, threading.Event] = {}
        self._signals = _VerificationWorkerSignals(self)
        self._signals.finished.connect(self._on_worker_finished)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

    @property
    def has_running_tasks(self) -> bool:
        return bool(self._active_generations)

    def _cancel_active_tasks(self) -> None:
        for ev in self._cancel_events.values():
            ev.set()

    def verify_entries(
        self, entries: tuple[BackupEntry, ...] | list[BackupEntry]
    ) -> dict[str, BackupVerificationResult]:
        results: dict[str, BackupVerificationResult] = {}
        for entry in entries:
            results[entry.path] = verify_backup_snapshot(
                Path(entry.path),
                backup_name=entry.name,
                size_bytes=entry.size_bytes,
            )
        self.verifications_received.emit(results)
        return results

    def verify_entries_async(
        self, entries: tuple[BackupEntry, ...] | list[BackupEntry]
    ) -> None:
        """Verify backup snapshots on a dedicated background thread without blocking UI."""
        if self._shutting_down:
            return
        entry_tuple = tuple(entries)
        self._cancel_active_tasks()
        self._generation += 1
        gen = self._generation
        if not entry_tuple:
            self._active_generations.discard(gen)
            self.verifications_received.emit({})
            return

        cancel_event = threading.Event()
        self._cancel_events[gen] = cancel_event
        self._active_generations.add(gen)
        self._pool.start(
            _BackupVerifyRunnable(gen, entry_tuple, cancel_event, self._signals)
        )

    def _on_worker_finished(
        self,
        generation: int,
        results: dict[str, BackupVerificationResult],
    ) -> None:
        self._active_generations.discard(generation)
        cancel_event = self._cancel_events.pop(generation, None)
        cancelled = cancel_event.is_set() if cancel_event is not None else False
        if (
            not self._shutting_down
            and not cancelled
            and generation == self._generation
        ):
            self.verifications_received.emit(results)

    def cleanup(self) -> None:
        self._shutting_down = True
        self._generation += 1
        self._cancel_active_tasks()
        self._pool.clear()
        if self._pool.waitForDone(2000):
            self._active_generations.clear()
            self._cancel_events.clear()
