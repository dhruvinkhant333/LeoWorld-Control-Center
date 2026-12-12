

from leoworld_control_center.core.backup import (
    BackupService,
    compute_backup_health,
    discover_backup_entries,
    parse_backup_journal,
    parse_backup_timestamp,
    parse_du_output,
)
from leoworld_control_center.core.process import AsyncCommandRunner, format_bytes
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupInventory,
    BackupServiceStatus,
    BackupTimerStatus,
)


def test_parse_backup_timestamp_standard():
    display, sort_ts = parse_backup_timestamp("20261211-154228", 0.0)
    assert display == "2026-12-11 15:42:28"
    assert sort_ts > 0


def test_parse_backup_timestamp_prefixed():
    display, sort_ts = parse_backup_timestamp(
        "LeoWorld-26.4-20261211-151655", 0.0
    )
    assert display == "2026-12-11 15:16:55"
    assert sort_ts > 0


def test_parse_backup_timestamp_falls_back_to_mtime():
    display, sort_ts = parse_backup_timestamp("world-original-safe", 1700000000.0)
    assert sort_ts == 1700000000.0
    assert display != "—"


def test_parse_du_output():
    raw = (
        "2363494400\t/backups/automated/daily/20261211-154228\n"
        "badline\n"
        "notanumber\t/backups/foo\n"
        "13735526400\t/backups/\n"
    )
    parsed = parse_du_output(raw)
    assert parsed == {
        "/backups/automated/daily/20261211-154228": 2363494400,
        "/backups": 13735526400,
    }


def test_discover_backup_entries_ignores_hidden_and_reads_structure(tmp_path):
    daily = tmp_path / "automated" / "daily" / "20261211-154228"
    (daily / "server" / "world").mkdir(parents=True)
    (daily / "server" / "world" / "level.dat").write_bytes(b"fake")

    partial = tmp_path / "automated" / "daily" / ".20261211-160000.partial"
    partial.mkdir(parents=True)

    weekly = tmp_path / "automated" / "weekly" / "20261207-040000"
    (weekly / "server" / "world").mkdir(parents=True)
    (weekly / "server" / "world" / "level.dat").write_bytes(b"fake")

    manual = tmp_path / "world-original-safe"
    manual.mkdir()
    (manual / "level.dat").write_bytes(b"fake")

    sizes = {
        str(daily): 1024,
        str(weekly): 2048,
        str(manual): 512,
    }
    entries = discover_backup_entries(tmp_path, sizes)

    names = [e.name for e in entries]
    assert ".20261211-160000.partial" not in names
    assert len(entries) == 3

    by_name = {e.name: e for e in entries}
    assert by_name["20261211-154228"].category == "Daily"
    assert by_name["20261211-154228"].size_bytes == 1024
    assert by_name["20261211-154228"].has_world_level is True

    assert by_name["20261207-040000"].category == "Weekly"
    assert by_name["20261207-040000"].size_bytes == 2048

    assert by_name["world-original-safe"].category == "Manual"
    assert by_name["world-original-safe"].has_world_level is True


def test_backup_service_missing_root_reports_cleanly(tmp_path, qapp):
    missing = tmp_path / "does-not-exist"
    script = tmp_path / "leoworld-backup"
    service = BackupService(backup_root=missing, script_path=script)

    received: list[BackupInventory] = []
    service.inventory_received.connect(received.append)

    assert service.refresh_inventory() is True
    qapp.processEvents()

    assert len(received) == 1
    inv = received[0]
    assert inv.root_exists is False
    assert inv.script_exists is False
    assert inv.entries == ()
    assert "does not exist" in inv.error


def test_backup_models_from_properties():
    timer = BackupTimerStatus.from_properties(
        {
            "ActiveState": "active",
            "SubState": "waiting",
            "NextElapseUSecRealtime": "Sat 2026-12-12 04:07:23 IST",
        }
    )
    assert timer.active_state == "active"
    assert timer.sub_state == "waiting"
    assert "04:07:23" in timer.next_elapse

    svc = BackupServiceStatus.from_properties(
        {
            "ActiveState": "inactive",
            "SubState": "dead",
            "InactiveEnterTimestamp": "Fri 2026-12-11 15:45:23 IST",
            "Result": "success",
            "ExecMainStatus": "0",
        }
    )
    assert svc.last_execution == "Fri 2026-12-11 15:45:23 IST"
    assert svc.result == "success"


def test_async_command_runner_rejects_disallowed_program():
    runner = AsyncCommandRunner()
    captured = []

    started = runner.run("rm", ["-rf", "/"], captured.append)
    assert started is False
    assert len(captured) == 1
    assert captured[0].succeeded is False
    assert "not in the allowlist" in captured[0].stderr


def test_async_command_runner_cleans_up_on_failed_start(tmp_path, monkeypatch, qapp):
    from PySide6.QtCore import QEventLoop, QTimer

    monkeypatch.setenv("PATH", str(tmp_path))
    runner = AsyncCommandRunner()
    captured = []
    loop = QEventLoop()

    def done(res):
        captured.append(res)
        loop.quit()

    assert runner.run("df", ["-h"], done) is True
    QTimer.singleShot(3000, loop.quit)
    loop.exec()

    assert len(captured) == 1
    assert captured[0].succeeded is False
    assert runner._processes == []
    assert runner.has_running_processes is False

    runner.deleteLater()
    qapp.processEvents()


def test_format_bytes():
    assert format_bytes(None) == "—"
    assert format_bytes(-1) == "—"
    assert format_bytes(512) == "512 B"
    assert format_bytes(1024) == "1.00 KiB"
    assert format_bytes(1024 ** 3) == "1.00 GiB"


def test_parse_backup_journal_and_compute_health():
    journal = (
        "2026-12-11T15:45:22+05:30 mc-host systemd[2150]: Starting leoworld-backup.service - Create verified LeoWorld backup...\n"
        "2026-12-11T15:45:23+05:30 mc-host leoworld-backup[93917]: ===== BACKUP SUCCESS =====\n"
        "2026-12-11T15:45:23+05:30 mc-host leoworld-backup[93956]: 2.3G        /srv/minecraft/backups/automated/daily/20261211-154523/server\n"
        "2026-12-11T15:45:23+05:30 mc-host systemd[2150]: Finished leoworld-backup.service - Create verified LeoWorld backup.\n"
    )
    runs = parse_backup_journal(journal)
    assert len(runs) == 1
    assert runs[0].status == "Success"
    assert runs[0].reported_size == "2.3G"

    entries = [
        BackupEntry(
            name="20261211-154523",
            category="Daily",
            path="/tmp/d2",
            timestamp_display="2026-12-11 15:45:23",
            sort_timestamp=200.0,
            size_bytes=2200,
            has_world_level=True,
        ),
        BackupEntry(
            name="20261211-154228",
            category="Daily",
            path="/tmp/d1",
            timestamp_display="2026-12-11 15:42:28",
            sort_timestamp=100.0,
            size_bytes=2000,
            has_world_level=True,
        ),
    ]
    healthy = compute_backup_health(entries, True, 50 * 1024 ** 3, runs)
    assert healthy.health_state == "Healthy"
    assert healthy.daily_count == 2
    assert healthy.average_size_bytes == 2100
    assert "+10.0%" in healthy.size_trend_text

    low_disk = compute_backup_health(entries, False, 1 * 1024 ** 3, runs)
    assert low_disk.health_state == "Attention Needed"
    assert "script missing" in low_disk.summary_text.lower()
    assert "low free disk space" in low_disk.summary_text.lower()
