import time

from PySide6.QtCore import QCoreApplication, QEvent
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
    BackupInventory,
    BackupRunRecord,
    BackupServiceStatus,
)
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessAssessment,
    RemoteAccessState,
    StorageStatus,
)
from leoworld_control_center.models.notifications import NotificationPreferences
from leoworld_control_center.models.performance import (
    OverloadIncident,
    OverloadSeverity,
)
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


def test_sanitize_alert_text_multiarg_quoted_passphrases_and_filenames():
    cases = [
        ("User /register passOne1 passTwo2", ["passOne1", "passTwo2"]),
        ("User /changepassword oldPass1 newPass2 confirmPass2", ["oldPass1", "newPass2", "confirmPass2"]),
        ("User /LOGIN alice bobSecret99; retry", ["alice", "bobSecret99"]),
        ("User /ChangePass old1 new2 | notice", ["old1", "new2"]),
        ("Path config/OFFLINE-UTILS.JSON and Offline-Utils-Auth.Json", ["OFFLINE-UTILS.JSON", "Offline-Utils-Auth.Json"]),
        ('Config password="my multi word pass" api_key=key987', ["my multi word pass", "key987"]),
        ("Auth passphrase=correct horse battery staple, done", ["correct horse battery staple"]),
        ("Header Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig", ["eyJhbGciOiJIUzI1NiJ9.payload.sig"]),
        ("Key TSKEY-auth-Upper99", ["TSKEY-auth-Upper99"]),
    ]
    for raw, secrets in cases:
        cleaned = sanitize_alert_text(raw)
        for secret in secrets:
            assert secret not in cleaned, f"{secret!r} leaked in {cleaned!r}"
        assert "[redacted]" in cleaned

    # Trailing delimiters and subsequent lines preserve harmless context
    multiline = "Player ran /login userA secretPassB\nServer stopped cleanly"
    cleaned_multi = sanitize_alert_text(multiline)
    assert "secretPassB" not in cleaned_multi
    assert "Server stopped cleanly" in cleaned_multi

    # Harmless notifications remain intact
    harmless = (
        "Less than 5.00 GiB free (2.00 GiB available) — "
        "online-mode=false at 127.0.0.1:25565"
    )
    assert sanitize_alert_text(harmless) == harmless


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

    assert window.overview_page.clear_alerts_button.isEnabled() is True
    # Clear alerts hides card
    window.overview_page.clear_alerts_button.click()
    assert window.overview_page.alerts_card.isHidden() is True

    assert window.close() is True


def test_notification_lifecycle_long_stop_unit_name_recovery_and_backup_runs(
    tmp_path, monkeypatch
):
    _app = QApplication.instance() or QApplication([])
    clock = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])

    svc = NotificationService(
        preferences=NotificationPreferences(
            desktop_notifications_enabled=False,
            cooldown_seconds=300,
        )
    )
    svc.set_tray_available_for_test(False)

    # 1. Slow intentional stop (>30s, <240s / pending operation) must not false-alert
    assert svc.evaluate_server_status(
        ServerStatus(unit_name="custom-mc.service", active_state="active", sub_state="running")
    ) is None
    svc.mark_intentional_server_action("stop")
    svc.set_intentional_operation_pending(True)
    clock[0] += 120.0
    assert svc.evaluate_server_status(
        ServerStatus(unit_name="custom-mc.service", active_state="inactive", sub_state="dead")
    ) is None
    svc.set_intentional_operation_pending(False)

    # Restart -> unexpected stop uses actual configured unit name
    assert svc.evaluate_server_status(
        ServerStatus(unit_name="custom-mc.service", active_state="active", sub_state="running")
    ) is None
    crash_alert = svc.evaluate_server_status(
        ServerStatus(unit_name="custom-mc.service", active_state="inactive", sub_state="dead")
    )
    assert crash_alert is not None
    assert "custom-mc.service" in crash_alert.message
    assert "leoworld-26.4.service" not in crash_alert.message

    # 2. Backup service: distinct failures, recovery, and re-failure
    fail_a = BackupServiceStatus(
        unit_name="custom-backup.service",
        active_state="inactive",
        sub_state="failed",
        exec_main_status="1",
        result="exit-code",
        inactive_enter_timestamp="2026-12-12 04:00:00",
    )
    fail_b = BackupServiceStatus(
        unit_name="custom-backup.service",
        active_state="inactive",
        sub_state="failed",
        exec_main_status="1",
        result="exit-code",
        inactive_enter_timestamp="2026-12-12 05:00:00",
    )
    ok_svc = BackupServiceStatus(
        unit_name="custom-backup.service",
        active_state="inactive",
        sub_state="dead",
        exec_main_status="0",
        result="success",
        inactive_enter_timestamp="2026-12-12 06:00:00",
    )
    assert svc.evaluate_backup_service(fail_a) is not None
    assert svc.evaluate_backup_service(fail_a) is None
    b2 = svc.evaluate_backup_service(fail_b)
    assert b2 is not None and "custom-backup.service" in b2.message
    assert svc.evaluate_backup_service(ok_svc) is None
    assert svc.evaluate_backup_service(fail_b) is not None

    # 3. Backup inventory runs: consecutive distinct failures, recovery, and re-failure
    inv_fail_1 = BackupInventory(
        backup_root=str(tmp_path),
        script_path=str(tmp_path / "backup"),
        script_exists=True,
        root_exists=True,
        recent_runs=(
            BackupRunRecord(timestamp="2026-12-12 04:00:00", status="Failed", summary="Disk full"),
        ),
    )
    inv_fail_2 = BackupInventory(
        backup_root=str(tmp_path),
        script_path=str(tmp_path / "backup"),
        script_exists=True,
        root_exists=True,
        recent_runs=(
            BackupRunRecord(timestamp="2026-12-12 05:00:00", status="Failed", summary="IO error"),
        ),
    )
    inv_ok = BackupInventory(
        backup_root=str(tmp_path),
        script_path=str(tmp_path / "backup"),
        script_exists=True,
        root_exists=True,
        recent_runs=(
            BackupRunRecord(timestamp="2026-12-12 06:00:00", status="Success", summary="OK"),
        ),
    )
    assert svc.evaluate_backup_inventory(inv_fail_1) is not None
    assert svc.evaluate_backup_inventory(inv_fail_1) is None
    assert svc.evaluate_backup_inventory(inv_fail_2) is not None
    assert svc.evaluate_backup_inventory(inv_ok) is None
    assert svc.evaluate_backup_inventory(inv_fail_2) is not None

    # 4. Overload repeat alert uses incident.updated_at and clears on RECOVERED
    inc_start = OverloadIncident(
        incident_id="cpu-1",
        metric="cpu",
        severity=OverloadSeverity.ELEVATED,
        status="active",
        started_at="2026-12-12 01:00:00",
        updated_at="2026-12-12 01:00:00",
        consecutive_samples=3,
        peak_value_text="90.0%",
        summary="CPU high",
    )
    inc_repeat = OverloadIncident(
        incident_id="cpu-1",
        metric="cpu",
        severity=OverloadSeverity.CRITICAL,
        status="active",
        started_at="2026-12-12 01:00:00",
        updated_at="2026-12-12 01:06:00",
        consecutive_samples=6,
        peak_value_text="98.0%",
        summary="CPU still critical",
    )
    first_ov = svc.evaluate_overload_incident(inc_start)
    assert first_ov is not None and first_ov.timestamp == "2026-12-12 01:00:00"
    clock[0] += 305.0
    rep_ov = svc.evaluate_overload_incident(inc_repeat)
    assert rep_ov is not None and rep_ov.timestamp == "2026-12-12 01:06:00"

    # MainWindow clears overload latch on RECOVERED as well as NORMAL
    from leoworld_control_center.models.performance import PerformanceSnapshot

    win = MainWindow(settings_manager=SettingsManager(config_path=tmp_path / "s.json"), auto_start=False)
    win.notification_service.set_tray_available_for_test(False)
    win._on_overload_alert(inc_start)
    assert "perf:overload:cpu" in win.notification_service._active_conditions
    win.update_performance(PerformanceSnapshot(overall_severity=OverloadSeverity.RECOVERED))
    assert "perf:overload:cpu" not in win.notification_service._active_conditions
    win.close()


def test_tray_lifecycle_ephemeral_timing_menu_cleanup_and_quit_guard(
    tmp_path, monkeypatch
):
    app = QApplication.instance() or QApplication([])
    from PySide6.QtWidgets import QMenu, QSystemTrayIcon

    created_trays = []

    class FakeTray:
        MessageIcon = QSystemTrayIcon.MessageIcon
        ActivationReason = QSystemTrayIcon.ActivationReason

        def __init__(self, parent=None):
            self.parent_obj = parent
            self.visible = False
            self.menu = None
            self.messages = []
            self.supports = True
            self.activated = _FakeSignal()
            created_trays.append(self)

        @staticmethod
        def isSystemTrayAvailable():
            return True

        def setIcon(self, _icon):
            pass

        def setToolTip(self, _tip):
            pass

        def setContextMenu(self, menu):
            self.menu = menu

        def show(self):
            self.visible = True

        def hide(self):
            self.visible = False

        def isVisible(self):
            return self.visible

        def supportsMessages(self):
            return self.supports

        def showMessage(self, title, msg, icon, msecs):
            self.messages.append((title, msg, icon, msecs))

        def deleteLater(self):
            pass

    class _FakeSignal:
        def __init__(self):
            self._cbs = []

        def connect(self, cb):
            self._cbs.append(cb)

    monkeypatch.setattr("leoworld_control_center.core.notifications.QSystemTrayIcon", FakeTray)

    svc = NotificationService()
    svc.set_tray_available_for_test(True)

    # 1. Ephemeral fallback shows message WITHOUT synchronously hiding tray immediately
    svc.configure(
        NotificationPreferences(desktop_notifications_enabled=True, tray_icon_enabled=False)
    )
    ev = svc.evaluate_disk_space(storage=StorageStatus(available_bytes=1 * 1024 ** 3))
    assert ev is not None
    assert svc._notify_tray is not None
    assert svc._notify_tray.isVisible() is True
    assert svc._notify_hide_timer.isActive() is True
    assert len(svc._notify_tray.messages) == 1
    svc._hide_notify_tray()
    assert svc._notify_tray.isVisible() is False

    # 1b. Enabling persistent tray while ephemeral _notify_tray is active cleans up _notify_tray immediately (no duplicate icon)
    ev2 = svc.evaluate_remote_access(
        RemoteAccessAssessment(
            state=RemoteAccessState.PUBLIC_EXPOSURE_DETECTED,
            state_label="Funnel Active",
            headline="Public Funnel detected",
        )
    )
    assert ev2 is not None
    assert svc._notify_tray is not None and svc._notify_tray.isVisible() is True
    svc.configure(
        NotificationPreferences(desktop_notifications_enabled=True, tray_icon_enabled=True)
    )
    assert svc._notify_tray is None
    assert svc._notify_hide_timer.isActive() is False
    assert svc.tray_active is True

    # 2. Persistent tray creates menu and cleans it up cleanly without leaked top-level QMenus
    svc.configure(
        NotificationPreferences(desktop_notifications_enabled=True, tray_icon_enabled=True)
    )
    assert svc.tray_active is True
    assert svc._tray_menu is not None
    svc.teardown_tray()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()
    assert svc.tray_active is False
    assert svc._tray_menu is None
    leaked_menus = [w for w in app.topLevelWidgets() if isinstance(w, QMenu)]
    assert leaked_menus == []

    # 3. _quit_from_tray respects closeEvent guard when busy
    win = MainWindow(settings_manager=SettingsManager(config_path=tmp_path / "s2.json"), auto_start=False)
    quit_calls = []
    monkeypatch.setattr(app, "quit", lambda: quit_calls.append(True))
    monkeypatch.setattr(type(win.systemd), "operation_pending", property(lambda _s: True))
    win._quit_from_tray()
    assert quit_calls == []

    monkeypatch.setattr(type(win.systemd), "operation_pending", property(lambda _s: False))
    win._quit_from_tray()
    assert quit_calls == [True]
