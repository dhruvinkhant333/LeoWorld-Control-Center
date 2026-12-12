import builtins
import json
import threading
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from leoworld_control_center.core.backup_verify import (
    BackupVerificationService,
    assess_restore_preflight,
    verify_backup_snapshot,
)
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupInventory,
    BackupVerificationState,
)
from leoworld_control_center.models.diagnostics import NetworkStatus, StorageStatus
from leoworld_control_center.models.server_status import ServerStatus
from leoworld_control_center.ui.main_window import MainWindow


def _create_complete_snapshot(base: Path) -> Path:
    srv = base / "server"
    (srv / "world" / "region").mkdir(parents=True)
    (srv / "world" / "level.dat").write_bytes(b"\x1f\x8b\x08\x00fake-nbt")
    (srv / "world" / "region" / "r.0.0.mca").write_bytes(b"\x00" * 4096)
    (srv / "server.properties").write_text(
        "server-ip=127.0.0.1\nserver-port=25565\nonline-mode=false\n",
        encoding="utf-8",
    )
    (srv / "whitelist.json").write_text(
        json.dumps([{"uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017", "name": "PlayerOne"}]),
        encoding="utf-8",
    )
    (srv / "ops.json").write_text("[]", encoding="utf-8")
    (srv / "config").mkdir()
    (srv / "config" / "offline-utils-auth.json").write_text(
        '{"secret_hash": "must-never-be-read"}',
        encoding="utf-8",
    )
    return base


def test_complete_snapshot_and_auth_metadata_only_never_opened(tmp_path, monkeypatch):
    snap = _create_complete_snapshot(tmp_path / "20261211-154523")

    opened_paths: list[str] = []
    orig_open = builtins.open
    orig_read_text = Path.read_text
    orig_read_bytes = Path.read_bytes

    def spy_open(file, *args, **kwargs):
        opened_paths.append(str(file))
        return orig_open(file, *args, **kwargs)

    def spy_read_text(self: Path, *args, **kwargs):
        opened_paths.append(str(self))
        return orig_read_text(self, *args, **kwargs)

    def spy_read_bytes(self: Path, *args, **kwargs):
        opened_paths.append(str(self))
        return orig_read_bytes(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read_text)
    monkeypatch.setattr(Path, "read_bytes", spy_read_bytes)

    res = verify_backup_snapshot(snap, size_bytes=2_000_000)

    assert res.state == BackupVerificationState.VERIFIED_STRUCTURE
    assert res.layout_type == "full_server_nested"
    assert res.region_file_count == 1
    assert "metadata-only stat check" in res.auth_metadata_status
    assert "not a live boot/restorability guarantee" in res.summary
    assert res.issues == ()
    assert all("offline-utils-auth.json" not in p for p in opened_paths)


def test_incomplete_snapshots_missing_level_region_and_malformed_json(tmp_path):
    # 1. Missing level.dat
    missing_lvl = _create_complete_snapshot(tmp_path / "missing-lvl")
    (missing_lvl / "server" / "world" / "level.dat").unlink()
    res_lvl = verify_backup_snapshot(missing_lvl)
    assert res_lvl.state == BackupVerificationState.INCOMPLETE
    assert "level.dat" in res_lvl.summary

    # 2. Empty region directory
    empty_reg = _create_complete_snapshot(tmp_path / "empty-reg")
    (empty_reg / "server" / "world" / "region" / "r.0.0.mca").unlink()
    res_empty_reg = verify_backup_snapshot(empty_reg)
    assert res_empty_reg.state == BackupVerificationState.INCOMPLETE
    assert "empty" in res_empty_reg.region_status

    # 3. Missing region directory
    missing_reg = _create_complete_snapshot(tmp_path / "missing-reg")
    (missing_reg / "server" / "world" / "region" / "r.0.0.mca").unlink()
    (missing_reg / "server" / "world" / "region").rmdir()
    res_no_reg = verify_backup_snapshot(missing_reg)
    assert res_no_reg.state == BackupVerificationState.INCOMPLETE
    assert res_no_reg.region_status == "missing"

    # 4. Malformed whitelist.json & ops.json
    bad_json = _create_complete_snapshot(tmp_path / "bad-json")
    (bad_json / "server" / "whitelist.json").write_text("{bad-json", encoding="utf-8")
    (bad_json / "server" / "ops.json").write_text("{}", encoding="utf-8")
    res_json = verify_backup_snapshot(bad_json)
    assert res_json.state == BackupVerificationState.INCOMPLETE
    assert "malformed" in res_json.whitelist_status
    assert "malformed" in res_json.ops_status

    # 5. Missing snapshot directory -> UNKNOWN
    assert (
        verify_backup_snapshot(tmp_path / "nonexistent").state
        == BackupVerificationState.UNKNOWN
    )


def test_permission_denied_and_suspicious_symlinks(tmp_path):
    # 1. Permission-denied level.dat -> UNREADABLE
    perm_snap = _create_complete_snapshot(tmp_path / "perm-snap")
    lvl = perm_snap / "server" / "world" / "level.dat"
    lvl.chmod(0)
    try:
        res_perm = verify_backup_snapshot(perm_snap)
        assert res_perm.state == BackupVerificationState.UNREADABLE
        assert "unreadable" in res_perm.level_dat_status
    finally:
        lvl.chmod(0o644)

    # 2. Suspicious symlink escaping snapshot root -> UNREADABLE (never followed)
    outside_secret = tmp_path / "outside-secret.txt"
    outside_secret.write_text("TOP_SECRET_DATA", encoding="utf-8")

    sym_snap = _create_complete_snapshot(tmp_path / "sym-snap")
    auth_file = sym_snap / "server" / "config" / "offline-utils-auth.json"
    auth_file.unlink()
    auth_file.symlink_to(outside_secret)
    res_sym = verify_backup_snapshot(sym_snap)
    assert res_sym.state == BackupVerificationState.UNREADABLE
    assert "suspicious symlink" in res_sym.auth_metadata_status

    # 3. Suspicious symlink at world/level.dat
    sym_world = _create_complete_snapshot(tmp_path / "sym-world")
    w_lvl = sym_world / "server" / "world" / "level.dat"
    w_lvl.unlink()
    w_lvl.symlink_to(outside_secret)
    res_sym_world = verify_backup_snapshot(sym_world)
    assert res_sym_world.state == BackupVerificationState.UNREADABLE
    assert "suspicious symlink" in res_sym_world.level_dat_status


def test_restore_preflight_checks_all_conditions(tmp_path):
    snap = _create_complete_snapshot(tmp_path / "backups" / "20261211-154523")
    entry = BackupEntry(
        name="20261211-154523",
        category="Daily",
        path=str(snap),
        timestamp_display="2026-12-11 15:45:23",
        sort_timestamp=100.0,
        size_bytes=2 * 1024 ** 3,
        has_world_level=True,
    )
    ver = verify_backup_snapshot(snap, size_bytes=entry.size_bytes)
    assert ver.state == BackupVerificationState.VERIFIED_STRUCTURE

    dest = tmp_path / "live-server"

    # 1. Blocked when server running, port 25565 active, and insufficient disk space
    blocked = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=ServerStatus(active_state="active", sub_state="running"),
        network_status=NetworkStatus(
            server_listening=True, server_bind_addresses=("127.0.0.1:25565",)
        ),
        available_bytes=1 * 1024 ** 3,
        target_dir=dest,
        manual_steps_acknowledged=False,
    )
    assert blocked.readiness_state == "blocked"
    statuses = {c.key: c.status for c in blocked.checks}
    assert statuses["snapshot_integrity"] == "pass"
    assert statuses["server_stopped"] == "blocked"
    assert statuses["port_25565_free"] == "blocked"
    assert statuses["disk_headroom"] == "blocked"

    # 2. Destination already exists -> collision warning, server stopped & port free & sufficient space
    dest.mkdir()
    (dest / "world").mkdir()
    collision_report = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=ServerStatus(active_state="inactive", sub_state="dead"),
        network_status=NetworkStatus(server_listening=False),
        available_bytes=50 * 1024 ** 3,
        target_dir=dest,
        manual_steps_acknowledged=True,
    )
    assert collision_report.readiness_state == "attention"
    col_statuses = {c.key: c.status for c in collision_report.checks}
    assert col_statuses["server_stopped"] == "pass"
    assert col_statuses["port_25565_free"] == "pass"
    assert col_statuses["disk_headroom"] == "pass"
    assert col_statuses["destination_collision"] == "warning"
    assert col_statuses["manual_understanding"] == "pass"
    assert "pre-restore" in collision_report.manual_instructions
    assert (dest / "world").is_dir()  # Never overwritten or touched

    # 3. Clean target + acknowledged -> ready_for_manual
    clean_dest = tmp_path / "clean-dest"
    ready = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=ServerStatus(active_state="inactive", sub_state="dead"),
        network_status=NetworkStatus(server_listening=False),
        available_bytes=50 * 1024 ** 3,
        target_dir=clean_dest,
        manual_steps_acknowledged=True,
    )
    assert ready.readiness_state == "ready_for_manual"


def test_backups_and_restore_ui_integration(tmp_path):
    _app = QApplication.instance() or QApplication([])
    snap = _create_complete_snapshot(tmp_path / "backups" / "20261211-154523")
    entry = BackupEntry(
        name="20261211-154523",
        category="Daily",
        path=str(snap),
        timestamp_display="2026-12-11 15:45:23",
        sort_timestamp=100.0,
        size_bytes=500 * 1024 ** 2,
        has_world_level=True,
    )
    inv = BackupInventory(
        backup_root=str(tmp_path / "backups"),
        script_path=str(tmp_path / "leoworld-backup"),
        script_exists=True,
        root_exists=True,
        entries=(entry,),
        total_size_bytes=500 * 1024 ** 2,
        available_bytes=40 * 1024 ** 3,
    )

    window = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "settings.json"),
        auto_start=False,
    )
    dest = tmp_path / "dest-server"
    dest.mkdir()
    (dest / "existing.txt").write_text("preserve me", encoding="utf-8")
    window.restore_page.set_target_dir(dest)

    window.update_server({"ActiveState": "inactive", "SubState": "dead"})
    window.update_network(NetworkStatus(server_listening=False))
    window.update_backup_inventory(inv)
    verifier = BackupVerificationService()
    results = verifier.verify_entries(inv.entries)
    window.update_backup_verifications(results)

    assert window.backups_page.table.item(0, 4).text() == "Verified Structure"
    assert window.backups_page.verify_badge.text() == "Verified Structure"
    assert "metadata-only stat check" in window.backups_page.verify_kv._values["auth"].text()

    assert window.restore_page.table.item(0, 4).text() == "Verified Structure"
    assert window.restore_page.preflight_badge.text() == "Checks Require Attention"
    assert window.restore_page.preflight_table.rowCount() == 6

    window.restore_page.ack_checkbox.setChecked(True)
    window.restore_page.copy_button.click()
    assert "systemctl --user stop leoworld-26.4.service" in QApplication.clipboard().text()
    assert (dest / "existing.txt").read_text(encoding="utf-8") == "preserve me"
    window.close()


def test_audit_all_backup_layouts_verified_and_non_mutating(tmp_path):
    # 1. full_server_direct
    direct = tmp_path / "direct-snap"
    (direct / "world" / "region").mkdir(parents=True)
    (direct / "world" / "level.dat").write_bytes(b"nbt-data")
    (direct / "world" / "region" / "r.0.0.mca").write_bytes(b"\x01" * 1024)
    (direct / "server.properties").write_text("server-port=25565\n", encoding="utf-8")
    (direct / "config").mkdir()
    (direct / "config" / "offline-utils-auth.json").write_text('{"x":1}', encoding="utf-8")

    res_direct = verify_backup_snapshot(direct)
    assert res_direct.layout_type == "full_server_direct"
    assert res_direct.state == BackupVerificationState.VERIFIED_STRUCTURE

    # 2. world_only
    world_only = tmp_path / "world-snap"
    (world_only / "region").mkdir(parents=True)
    (world_only / "level.dat").write_bytes(b"nbt-data")
    (world_only / "region" / "r.0.0.mca").write_bytes(b"\x01" * 1024)

    res_world = verify_backup_snapshot(world_only)
    assert res_world.layout_type == "world_only"
    assert res_world.state == BackupVerificationState.VERIFIED_STRUCTURE
    assert "world-only" in res_world.summary.lower()

    # 3. Repeated verification never mutates mtime/content
    lvl = direct / "world" / "level.dat"
    before_bytes = lvl.read_bytes()
    before_mtime = lvl.stat().st_mtime_ns
    for _ in range(3):
        verify_backup_snapshot(direct)
    assert lvl.read_bytes() == before_bytes
    assert lvl.stat().st_mtime_ns == before_mtime


def test_audit_oversized_zero_byte_mca_and_symlink_edge_cases(tmp_path, monkeypatch):
    # Zero-byte .mca only -> incomplete
    snap_zero_mca = _create_complete_snapshot(tmp_path / "zero-mca")
    (snap_zero_mca / "server" / "world" / "region" / "r.0.0.mca").write_bytes(b"")
    res_zero = verify_backup_snapshot(snap_zero_mca)
    assert res_zero.state == BackupVerificationState.INCOMPLETE
    assert "zero-byte" in res_zero.region_status

    # Escaping .mca symlink -> unreadable
    outside = tmp_path / "outside.mca"
    outside.write_bytes(b"\x02" * 512)
    snap_sym_mca = _create_complete_snapshot(tmp_path / "sym-mca")
    (snap_sym_mca / "server" / "world" / "region" / "r.1.0.mca").symlink_to(outside)
    res_sym_mca = verify_backup_snapshot(snap_sym_mca)
    assert res_sym_mca.state == BackupVerificationState.UNREADABLE
    assert "suspicious" in res_sym_mca.region_status

    # Unreadable .mca -> unreadable
    snap_chmod_mca = _create_complete_snapshot(tmp_path / "chmod-mca")
    mca = snap_chmod_mca / "server" / "world" / "region" / "r.0.0.mca"
    mca.chmod(0o000)
    try:
        res_chmod = verify_backup_snapshot(snap_chmod_mca)
        assert res_chmod.state == BackupVerificationState.UNREADABLE
    finally:
        mca.chmod(0o644)

    # Broken auth symlink -> unreadable (never silently missing)
    snap_broken_auth = _create_complete_snapshot(tmp_path / "broken-auth")
    auth = snap_broken_auth / "server" / "config" / "offline-utils-auth.json"
    auth.unlink()
    auth.symlink_to("does-not-exist.json")
    res_broken_auth = verify_backup_snapshot(snap_broken_auth)
    assert res_broken_auth.state == BackupVerificationState.UNREADABLE
    assert "broken symlink" in res_broken_auth.auth_metadata_status

    # Oversized server.properties -> unreadable (size-bounded read)
    snap_big = _create_complete_snapshot(tmp_path / "big-snap")
    monkeypatch.setattr(
        "leoworld_control_center.core.backup_verify.MAX_METADATA_JSON_BYTES", 32
    )
    res_big = verify_backup_snapshot(snap_big)
    assert res_big.state == BackupVerificationState.UNREADABLE
    assert "oversized" in res_big.server_properties_status


def test_audit_preflight_symlinks_files_uncertainty_and_shell_safety(tmp_path):
    snap = _create_complete_snapshot(tmp_path / "backup $USER `id`")
    ver = verify_backup_snapshot(snap)
    entry = BackupEntry(
        name="snap-1",
        category="Daily",
        path=str(snap),
        timestamp_display="2026-12-11 15:45:23",
        sort_timestamp=100.0,
        size_bytes=500 * 1024 ** 2,
        has_world_level=True,
    )

    # 1. Broken symlink at destination must NOT report pass
    broken_dest = tmp_path / "dest-broken-link"
    broken_dest.symlink_to(tmp_path / "nonexistent-target")
    rep_broken = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=ServerStatus(active_state="inactive", sub_state="dead"),
        network_status=NetworkStatus(server_listening=False),
        available_bytes=50 * 1024 ** 3,
        target_dir=broken_dest,
        manual_steps_acknowledged=True,
    )
    assert rep_broken.readiness_state == "attention"
    chk_broken = {c.key: c for c in rep_broken.checks}["destination_collision"]
    assert chk_broken.status == "warning"
    assert "symlink" in chk_broken.detail.lower()

    # 2. Existing regular file at destination must NOT report empty-dir pass
    file_dest = tmp_path / "dest-file"
    file_dest.write_text("existing-data", encoding="utf-8")
    rep_file = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=ServerStatus(active_state="inactive", sub_state="dead"),
        network_status=NetworkStatus(server_listening=False),
        available_bytes=50 * 1024 ** 3,
        target_dir=file_dest,
        manual_steps_acknowledged=True,
    )
    assert rep_file.readiness_state == "attention"
    chk_file = {c.key: c for c in rep_file.checks}["destination_collision"]
    assert chk_file.status == "warning"
    assert "non-directory" in chk_file.detail.lower()

    # 3. Unknown server/port/disk must never silently become pass
    rep_unknown = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=None,
        network_status=None,
        available_bytes=None,
        target_dir=tmp_path / "clean target $HOME",
        manual_steps_acknowledged=True,
    )
    assert rep_unknown.readiness_state == "attention"
    u_checks = {c.key: c.status for c in rep_unknown.checks}
    assert u_checks["server_stopped"] == "warning"
    assert u_checks["port_25565_free"] == "warning"
    assert u_checks["disk_headroom"] == "warning"

    # 3b. dest_available_bytes overrides general available_bytes when target filesystem differs
    rep_dest_space = assess_restore_preflight(
        entry=entry,
        verification=ver,
        server_status=ServerStatus(active_state="inactive", sub_state="dead"),
        network_status=NetworkStatus(server_listening=False),
        available_bytes=50 * 1024 ** 3,
        dest_available_bytes=256 * 1024 ** 2,
        target_dir=tmp_path / "clean-dest-2",
        manual_steps_acknowledged=True,
    )
    assert rep_dest_space.readiness_state == "blocked"
    assert {c.key: c.status for c in rep_dest_space.checks}["disk_headroom"] == "blocked"

    # 4. Shell quoting and non-destructive guarded mv
    assert "if [ -e " in rep_unknown.manual_instructions
    assert "mv -T -- " in rep_unknown.manual_instructions
    assert "cp -a --reflink=auto -T -- " in rep_unknown.manual_instructions
    assert f"'{snap}/server'" in rep_unknown.manual_instructions
    assert f"'{tmp_path / 'clean target $HOME'}'" in rep_unknown.manual_instructions


def test_audit_ui_clears_stale_state_when_backup_or_storage_unavailable(tmp_path):
    _app = QApplication.instance() or QApplication([])
    snap = _create_complete_snapshot(tmp_path / "backups" / "20261211-154523")
    entry = BackupEntry(
        name="20261211-154523",
        category="Daily",
        path=str(snap),
        timestamp_display="2026-12-11 15:45:23",
        sort_timestamp=100.0,
        size_bytes=500 * 1024 ** 2,
        has_world_level=True,
    )
    inv_ok = BackupInventory(
        backup_root=str(tmp_path / "backups"),
        script_path=str(tmp_path / "leoworld-backup"),
        script_exists=True,
        root_exists=True,
        entries=(entry,),
        total_size_bytes=500 * 1024 ** 2,
        available_bytes=40 * 1024 ** 3,
    )
    window = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "settings.json"),
        auto_start=False,
    )
    window.restore_page.set_target_dir(tmp_path / "clean-dest")
    window.update_server({"ActiveState": "inactive", "SubState": "dead"})
    window.update_network(NetworkStatus(server_listening=False))
    window.update_storage(StorageStatus(available_bytes=40 * 1024 ** 3))
    window.update_backup_inventory(inv_ok)
    window.update_backup_verifications(BackupVerificationService().verify_entries(inv_ok.entries))
    assert window.restore_page.preflight_kv._values["space"].text().startswith("40.00 GiB")

    # Storage & backups subsequently become unavailable -> stale disk/health/verifications must clear
    window.update_storage(StorageStatus(available_bytes=None, error="df failed"))
    inv_err = BackupInventory(
        backup_root=str(tmp_path / "backups"),
        script_path=str(tmp_path / "leoworld-backup"),
        script_exists=False,
        root_exists=False,
        entries=(),
        available_bytes=None,
        health=None,
        error="Backup root missing",
    )
    window.update_backup_inventory(inv_err)

    assert window.backups_page.health_badge.text() == "Unavailable"
    assert window.backups_page.verify_badge.text() == "None"
    assert window.restore_page.preflight_kv._values["space"].text().startswith("— free")
    window.close()


def test_async_backup_verification_rapid_calls_empty_and_shutdown(
    tmp_path, monkeypatch
):
    _app = QApplication.instance() or QApplication([])
    snap1 = _create_complete_snapshot(tmp_path / "backups" / "snap-1")
    snap2 = _create_complete_snapshot(tmp_path / "backups" / "snap-2")
    entry1 = BackupEntry(
        name="snap-1",
        category="Daily",
        path=str(snap1),
        timestamp_display="2026-12-11 01:00:00",
        sort_timestamp=1.0,
        size_bytes=1024,
        has_world_level=True,
    )
    entry2 = BackupEntry(
        name="snap-2",
        category="Daily",
        path=str(snap2),
        timestamp_display="2026-12-12 01:00:00",
        sort_timestamp=2.0,
        size_bytes=1024,
        has_world_level=True,
    )

    from leoworld_control_center.core import backup_verify as bv_mod

    orig_verify = bv_mod.verify_backup_snapshot
    started_first = threading.Event()
    release_first = threading.Event()
    visited = []

    def slow_verify(path: Path, backup_name=None, size_bytes=None):
        visited.append(path.name)
        if path.name == "snap-1" and not started_first.is_set():
            started_first.set()
            release_first.wait(timeout=2.0)
        return orig_verify(path, backup_name=backup_name, size_bytes=size_bytes)

    monkeypatch.setattr(bv_mod, "verify_backup_snapshot", slow_verify)

    # 1. Rapid repeated calls drop stale first generation and deliver only latest
    svc = BackupVerificationService()
    received = []
    svc.verifications_received.connect(received.append)

    svc.verify_entries_async((entry1, entry2))
    assert started_first.wait(timeout=2.0)
    assert svc.has_running_tasks is True
    svc.verify_entries_async((entry2,))
    release_first.set()

    deadline = time.monotonic() + 3.0
    while len(received) < 1 and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)

    # Allow any remaining queued signals to flush
    for _ in range(5):
        QCoreApplication.processEvents()
        time.sleep(0.01)

    assert len(received) == 1
    assert list(received[0].keys()) == [entry2.path]
    assert svc.has_running_tasks is False

    # 2. Empty input emits {} immediately and ignores prior cancelled work
    started_first.clear()
    release_first.clear()
    received.clear()
    svc.verify_entries_async((entry1, entry2))
    assert started_first.wait(timeout=2.0)
    svc.verify_entries_async(())
    assert received == [{}]
    release_first.set()
    svc._pool.waitForDone(2000)
    QCoreApplication.processEvents()
    assert received == [{}]
    svc.cleanup()

    # 3. Cleanup while a multi-entry task is running cancels cooperatively without late emit
    started_first.clear()
    release_first.clear()
    visited.clear()
    svc2 = BackupVerificationService()
    received2 = []
    svc2.verifications_received.connect(received2.append)
    svc2.verify_entries_async((entry1, entry2))
    assert started_first.wait(timeout=2.0)
    release_first.set()
    svc2.cleanup()
    QCoreApplication.processEvents()
    assert received2 == []
    assert svc2.has_running_tasks is False

    # 4. MainWindow.closeEvent blocks while backup_verifier.has_running_tasks is True, then closes when idle
    from unittest.mock import Mock

    win = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "s.json"),
        auto_start=False,
    )
    monkeypatch.setattr(
        type(win.backup_verifier), "has_running_tasks", property(lambda _s: True)
    )
    assert win.close() is False

    monkeypatch.setattr(
        type(win.backup_verifier), "has_running_tasks", property(lambda _s: False)
    )
    cleanup_spy = Mock(wraps=win.backup_verifier.cleanup)
    monkeypatch.setattr(win.backup_verifier, "cleanup", cleanup_spy)
    assert win.close() is True
    cleanup_spy.assert_called_once()
