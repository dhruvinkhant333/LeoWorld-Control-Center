import time

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from leoworld_control_center.core.backup_verify import BackupVerificationService
from leoworld_control_center.core.notifications import (
    MAX_ALERT_HISTORY,
    NotificationService,
    sanitize_alert_text,
)
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupRunRecord,
    BackupServiceStatus,
    BackupInventory,
)
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessAssessment,
    RemoteAccessState,
    StorageStatus,
)
from leoworld_control_center.models.notifications import NotificationPreferences
from leoworld_control_center.models.performance import OverloadIncident, OverloadSeverity
from leoworld_control_center.models.server_status import ServerStatus
from leoworld_control_center.models.settings import AppSettings
from leoworld_control_center.ui.main_window import MainWindow


def test_sanitize_alert_text_redacts_secrets():
    raw = (
        "Failed auth /login SuperSecret123 "
        "tskey-auth-k9xYz123 "
        "config/offline-utils-auth.json "
        "password=topsecret token:abc123"
    )
    cleaned = sanitize_alert_text(raw)
    assert "SuperSecret123" not in cleaned
    assert "tskey-" not in cleaned
    assert "offline-utils-auth.json" not in cleaned
    assert "topsecret" not in cleaned
    assert "abc123" not in cleaned
    assert "[redacted]" in cleaned


def test_notification_dedup_cooldown_and_recovery(monkeypatch):
    _app = QApplication.instance() or QApplication([])
    clock = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])

    svc = NotificationService(
        preferences=NotificationPreferences(
            desktop_notifications_enabled=True,
            tray_icon_enabled=False,
            cooldown_seconds=300,
        )
    )
    svc.set_tray_available_for_test(False)

    # 1. Server active -> unexpected inactive triggers alert once (deduplicated)
    assert svc.evaluate_server_status(ServerStatus(active_state="active", sub_state="running")) is None
    alert1 = svc.evaluate_server_status(ServerStatus(active_state="inactive", sub_state="dead"))
    assert alert1 is not None
    assert alert1.event_key == "server:crash"
    assert svc.evaluate_server_status(ServerStatus(active_state="inactive", sub_state="dead")) is None
    assert len(svc.history) == 1

    # Recovery clears latch; intentional stop suppresses crash alert
    assert svc.evaluate_server_status(ServerStatus(active_state="active", sub_state="running")) is None
    svc.mark_intentional_server_action("stop", duration_seconds=30.0)
    assert svc.evaluate_server_status(ServerStatus(active_state="inactive", sub_state="dead")) is None

    # 2. Failed backup run alerts cleanly; different failure timestamp alerts again
    fail_svc = BackupServiceStatus(
        active_state="inactive",
        sub_state="failed",
        exec_main_status="1",
        result="exit-code",
        inactive_enter_timestamp="2026-12-12 04:00:00",
    )
    b_alert = svc.evaluate_backup_service(fail_svc)
    assert b_alert is not None
    assert b_alert.severity == "critical"
    assert svc.evaluate_backup_service(fail_svc) is None  # same failure deduplicated

    # 3. Low disk respects cooldown then repeats only after cooldown expires
    low_storage = StorageStatus(available_bytes=2 * 1024 ** 3)
    d1 = svc.evaluate_disk_space(storage=low_storage)
    assert d1 is not None
    assert svc.evaluate_disk_space(storage=low_storage) is None
    clock[0] += 301.0
    d2 = svc.evaluate_disk_space(storage=low_storage)
    assert d2 is not None

    # 4. Exposure alert on Funnel & LAN
    pub = RemoteAccessAssessment(
        state=RemoteAccessState.PUBLIC_EXPOSURE_DETECTED,
        state_label="Funnel Active",
        headline="Public Funnel detected",
    )
    e1 = svc.evaluate_remote_access(pub)
    assert e1 is not None and e1.severity == "critical"
    assert svc.evaluate_remote_access(pub) is None

    # 5. History stays bounded
    svc.clear_history()
    for i in range(MAX_ALERT_HISTORY + 15):
        clock[0] += 500.0
        svc.evaluate_overload_incident(
            OverloadIncident(
                incident_id=f"cpu-{i}",
                metric="cpu",
                severity=OverloadSeverity.ELEVATED,
                status="active",
                started_at=f"2026-12-12 00:00:{i % 60:02d}",
                updated_at=f"2026-12-12 00:00:{i % 60:02d}",
                consecutive_samples=3,
                peak_value_text="91.0%",
                summary=f"CPU sustained high #{i}",
            )
        )
    assert len(svc.history) == MAX_ALERT_HISTORY


def test_tray_unavailable_graceful_fallback():
    _app = QApplication.instance() or QApplication([])
    svc = NotificationService()
    svc.set_tray_available_for_test(False)
    svc.configure(
        NotificationPreferences(
            desktop_notifications_enabled=True,
            tray_icon_enabled=True,
        )
    )
    assert svc.tray_active is False
    ev = svc.evaluate_disk_space(storage=StorageStatus(available_bytes=1 * 1024 ** 3))
    assert ev is not None
    assert len(svc.history) == 1
    svc.cleanup()


def test_v020_settings_migration_and_notification_validation():
    # Legacy v0.2.0 JSON missing v0.3 performance, owner, and notification keys
    legacy = {
        "theme": "slate",
        "refresh_interval_seconds": 10,
        "log_history_lines": 1000,
        "log_auto_follow": False,
        "log_wrap_lines": True,
    }
    migrated = AppSettings.from_mapping(legacy)
    assert migrated.theme == "slate"
    assert migrated.refresh_interval_seconds == 10
    assert migrated.notifications_enabled is True
    assert migrated.tray_icon_enabled is False
    assert migrated.notification_cooldown_seconds == 300
    assert migrated.owner_minecraft_username == ""

    # User-configured owner username is preserved without overwriting local preferences
    preserved = AppSettings.from_mapping(
        {**legacy, "owner_minecraft_username": "PlayerOne"}
    )
    assert preserved.owner_minecraft_username == "PlayerOne"

    # Invalid notification types recover safely
    corrupt_notif = AppSettings.from_mapping(
        {
            "notifications_enabled": "yes",
            "tray_icon_enabled": 1,
            "notification_cooldown_seconds": 99999,
            "notify_exposure": "bad",
        }
    )
    assert corrupt_notif.notifications_enabled is True
    assert corrupt_notif.tray_icon_enabled is False
    assert corrupt_notif.notification_cooldown_seconds == 300
    assert corrupt_notif.notify_exposure is True


def test_async_backup_verification_and_mainwindow_notifications_integration(
    tmp_path, monkeypatch
):
    _app = QApplication.instance() or QApplication([])
    snap = tmp_path / "backups" / "20261212-010000"
    srv = snap / "server"
    (srv / "world" / "region").mkdir(parents=True)
    (srv / "world" / "level.dat").write_bytes(b"nbt")
    (srv / "world" / "region" / "r.0.0.mca").write_bytes(b"\x01" * 1024)
    (srv / "server.properties").write_text("server-ip=127.0.0.1\n", encoding="utf-8")

    entry = BackupEntry(
        name="20261212-010000",
        category="Daily",
        path=str(snap),
        timestamp_display="2026-12-12 01:00:00",
        sort_timestamp=10.0,
        size_bytes=4096,
        has_world_level=True,
    )

    # Async verifier delivers results via signal without blocking
    verifier = BackupVerificationService()
    received = []
    verifier.verifications_received.connect(received.append)
    verifier.verify_entries_async((entry,))
    deadline = time.monotonic() + 3.0
    while not received and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert len(received) == 1
    assert entry.path in received[0]
    verifier.cleanup()

    # MainWindow notification integration + overview alert card + close cleanup
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)
    window.notification_service.set_tray_available_for_test(False)

    assert window.overview_page.alerts_card.isVisible() is False

    window.update_storage(StorageStatus(available_bytes=2 * 1024 ** 3))
    window.update_backup_inventory(
        BackupInventory(
            backup_root=str(tmp_path / "backups"),
            script_path=str(tmp_path / "leoworld-backup"),
            script_exists=True,
            root_exists=True,
            entries=(entry,),
            recent_runs=(
                BackupRunRecord(
                    timestamp="2026-12-12 01:00:00",
                    status="Failed",
                    summary="Verification mismatch",
                ),
            ),
        )
    )
    window.update_network(
        NetworkStatus(
            tailscale_installed=True,
            tailscale_running=True,
            backend_state="Running",
            server_listening=True,
            server_bind_addresses=("0.0.0.0:25565",),
        )
    )
    assert window.overview_page.alerts_card.isHidden() is False
    assert window.overview_page.alerts_table.rowCount() >= 3

    # Settings UI roundtrip preserves notification preferences
    window.settings_page.notifications_enabled_check.setChecked(False)
    window.settings_page.notif_cooldown_combo.setCurrentIndex(2)
    saved = SettingsManager(config_path=tmp_path / "settings.json").load()
    assert saved.notifications_enabled is False
    assert saved.notification_cooldown_seconds == 900

    # Intentional server stop suppresses unexpected stop alert
    monkeypatch.setattr(window.systemd, "control_server", lambda _a: True)
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes
    )
    window.update_server({"ActiveState": "active", "SubState": "running"})
    window.control("stop")
    before_count = window.overview_page.alerts_table.rowCount()
    window.update_server({"ActiveState": "inactive", "SubState": "dead"})
    assert window.overview_page.alerts_table.rowCount() == before_count

    # Clear alerts hides card
    window.overview_page.clear_alerts_button.click()
    assert window.overview_page.alerts_card.isHidden() is True

    assert window.close() is True
