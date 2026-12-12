from unittest.mock import Mock

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QMessageBox

from leoworld_control_center import __version__
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupHealthSummary,
    BackupInventory,
    BackupRunRecord,
)
from leoworld_control_center.models.diagnostics import NetworkStatus, StorageStatus
from leoworld_control_center.models.server_status import ServerProcessHealth
from leoworld_control_center.ui.main_window import MainWindow
from leoworld_control_center.ui.navigation import NAV_ITEMS


def test_main_window_navigation_all_pages(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)

    # Prevent real journalctl invocation when visiting Live Console
    monkeypatch.setattr(window.logs, "fetch_history", lambda limit=500: True)
    monkeypatch.setattr(window.logs, "start_follow", lambda initial_lines=0: True)

    assert window.stack.count() == len(NAV_ITEMS)

    for key, _label, _desc in NAV_ITEMS:
        btn = window.sidebar.button_for(key)
        assert btn is not None
        btn.click()
        assert btn.isChecked() is True
        assert window.stack.currentWidget() is window._pages[key]

    window.close()


def test_control_requires_confirmation_and_cancel_does_not_run(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)

    control_mock = Mock()
    monkeypatch.setattr(window.systemd, "control_server", control_mock)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Cancel,
    )

    window.control("stop")
    control_mock.assert_not_called()
    window.close()


def test_pages_render_real_model_updates(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)
    monkeypatch.setattr(window.server_diagnostics, "refresh", lambda **kwargs: True)

    window.update_server(
        {
            "ActiveState": "active",
            "SubState": "running",
            "MainPID": "95506",
            "ActiveEnterTimestamp": "Fri 2026-12-11 15:48:38 IST",
            "LoadState": "loaded",
            "UnitFileState": "enabled",
            "MemoryCurrent": "1084891136",
            "NRestarts": "0",
        }
    )
    assert window.overview_page.start_button.isEnabled() is False
    assert window.overview_page.stop_button.isEnabled() is True
    assert window.server_page.start_button.isEnabled() is False
    assert window.server_page.stop_button.isEnabled() is True

    window.update_server_health(
        ServerProcessHealth(
            pid=95506,
            process_name="java",
            is_java=True,
            cpu_percent=1.7,
            mem_percent=6.7,
            rss_bytes=1086928 * 1024,
            uptime_seconds=5093,
            threads=39,
            proc_state="Ssl",
            players_online=0,
            players_max=5,
            slp_version="26.4",
            slp_available=True,
            slp_note="Verified via localhost status ping",
        )
    )
    assert window.overview_page.players_tile.value_label.text() == "0 / 5"
    assert window.server_page.health_badge.text() == "Java Healthy"

    inv = BackupInventory(
        backup_root=str(tmp_path),
        script_path=str(tmp_path / "leoworld-backup"),
        script_exists=True,
        root_exists=True,
        entries=(
            BackupEntry(
                name="20261211-154228",
                category="Daily",
                path=str(tmp_path / "20261211-154228"),
                timestamp_display="2026-12-11 15:42:28",
                sort_timestamp=100.0,
                size_bytes=2363494400,
                has_world_level=True,
            ),
        ),
        total_size_bytes=2363494400,
        available_bytes=65474449408,
        recent_runs=(
            BackupRunRecord(
                timestamp="2026-12-11 15:42:28",
                status="Success",
                summary="Verified backup completed",
                reported_size="2.3G",
            ),
        ),
        health=BackupHealthSummary(
            health_state="Healthy",
            summary_text="1 daily / 0 weekly automated snapshots",
            daily_count=1,
            weekly_count=0,
            manual_count=0,
            newest_timestamp="2026-12-11 15:42:28",
            oldest_timestamp="2026-12-11 15:42:28",
            latest_size_bytes=2363494400,
            average_size_bytes=2363494400,
            size_trend_text="Single snapshot (baseline)",
        ),
    )
    window.update_backup_inventory(inv)
    assert window.backups_page.table.rowCount() == 1
    assert window.backups_page.runs_table.rowCount() == 1
    assert window.backups_page.health_badge.text() == "Healthy"
    assert window.restore_page.table.rowCount() == 1

    window.update_storage(
        StorageStatus(
            mount_point="/home",
            source_device="/dev/mapper/luks-test",
            filesystem_type="btrfs",
            total_bytes=200 * 1024 ** 3,
            used_bytes=120 * 1024 ** 3,
            available_bytes=80 * 1024 ** 3,
            usage_percent=60.0,
            compression="zstd:1",
            btrfs_available=True,
            btrfs_device_size=200 * 1024 ** 3,
            backup_dir_path=str(tmp_path),
            backup_dir_bytes=2 * 1024 ** 3,
        )
    )
    assert window.storage_page.usage_bar.value() == 60

    window.update_network(
        NetworkStatus(
            tailscale_installed=True,
            tailscale_running=True,
            tailscale_version="1.106.4",
            backend_state="Running",
            self_hostname="mc-host",
            tailscale_ips=("100.64.0.10",),
            server_listening=True,
            server_bind_addresses=("127.0.0.1:25565",),
        )
    )
    assert window.network_page.ts_badge.text() == "Running"
    assert window.network_page.mc_badge.text() == "Listening"

    # Regression check: updating MetricTile subtitles must never spawn floating top-level QLabel windows.
    app = QApplication.instance()
    visible_top_windows = [
        w for w in app.topLevelWidgets() if w.isVisible() and w is not window
    ]
    assert visible_top_windows == []
    top_labels = [
        w for w in app.topLevelWidgets() if w.metaObject().className() == "QLabel"
    ]
    assert top_labels == []

    window.close()


def test_ui_pages_use_canonical_version(tmp_path):
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)

    restore_banner = window.restore_page.warning_banner.label.text()
    restore_action = window.restore_page.detail_kv._values["action"].text()
    console_banner = window.console_page.notice_banner.label.text()

    assert f"v{__version__}" in restore_banner
    assert f"v{__version__}" in restore_action
    assert f"v{__version__}" in console_banner
    assert "0.1.0" not in restore_banner
    assert "0.1.0" not in restore_action
    assert "0.1.0" not in console_banner

    window.close()


def test_accessibility_metadata_and_keyboard_shortcuts(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)
    monkeypatch.setattr(window.logs, "fetch_history", lambda limit=500: True)
    monkeypatch.setattr(window.logs, "start_follow", lambda initial_lines=0: True)

    # 1. Sidebar focus policy & accessibility metadata
    for key, _label, _desc in NAV_ITEMS:
        btn = window.sidebar.button_for(key)
        assert btn is not None
        assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert btn.accessibleName().strip()
        assert btn.accessibleDescription().strip()

    # 2. Alt+1..Alt+0 shortcuts map to all pages and Ctrl+R / F5 map to refresh_all
    shortcut_seqs = {sc.key().toString(QKeySequence.SequenceFormat.PortableText): sc for sc in window._shortcuts}
    for idx, (key, _label, _desc) in enumerate(NAV_ITEMS, start=1):
        seq = f"Alt+{idx}" if idx <= 9 else "Alt+0"
        assert seq in shortcut_seqs
        shortcut_seqs[seq].activated.emit()
        assert window.stack.currentWidget() is window._pages[key]

    refresh_calls = []
    monkeypatch.setattr(window.systemd, "refresh_server", lambda *a, **kw: refresh_calls.append("server"))
    monkeypatch.setattr(window.systemd, "refresh_backup_timer", lambda *a, **kw: refresh_calls.append("timer"))
    monkeypatch.setattr(window.systemd, "refresh_backup_service", lambda *a, **kw: refresh_calls.append("backup_svc"))
    monkeypatch.setattr(window.backup_service, "refresh_inventory", lambda *a, **kw: refresh_calls.append("backup_inv"))
    monkeypatch.setattr(window.storage_service, "refresh", lambda *a, **kw: refresh_calls.append("storage"))
    monkeypatch.setattr(window.network_service, "refresh", lambda *a, **kw: refresh_calls.append("network"))
    monkeypatch.setattr(window.player_service, "refresh", lambda *a, **kw: refresh_calls.append("players"))
    monkeypatch.setattr(
        "leoworld_control_center.ui.main_window.read_server_config",
        lambda: window._server_config,
    )
    assert "Ctrl+R" in shortcut_seqs
    assert "F5" in shortcut_seqs
    shortcut_seqs["Ctrl+R"].activated.emit()
    assert "server" in refresh_calls and "network" in refresh_calls
    refresh_calls.clear()
    shortcut_seqs["F5"].activated.emit()
    assert "server" in refresh_calls and "storage" in refresh_calls

    # 3. Interactive controls across Stage 5 audited pages have accessible names and descriptions
    widgets = [
        window.overview_page.refresh_button,
        window.overview_page.start_button,
        window.overview_page.stop_button,
        window.overview_page.restart_button,
        window.overview_page.alerts_table,
        window.overview_page.clear_alerts_button,
        window.server_page.refresh_button,
        window.server_page.start_button,
        window.server_page.stop_button,
        window.server_page.restart_button,
        window.console_page.follow_button,
        window.console_page.pause_button,
        window.console_page.reload_button,
        window.console_page.scroll_bottom_button,
        window.console_page.clear_button,
        window.console_page.search_input,
        window.console_page.log_output,
        window.storage_page.refresh_button,
        window.storage_page.usage_bar,
        window.backups_page.verify_button,
        window.backups_page.refresh_button,
        window.backups_page.table,
        window.backups_page.runs_table,
        window.restore_page.refresh_button,
        window.restore_page.table,
        window.restore_page.preflight_table,
        window.restore_page.instructions_edit,
        window.restore_page.ack_checkbox,
        window.restore_page.copy_button,
        window.settings_page.theme_combo,
        window.settings_page.refresh_combo,
        window.settings_page.log_limit_combo,
        window.settings_page.auto_follow_check,
        window.settings_page.wrap_lines_check,
        window.settings_page.owner_username_edit,
        window.settings_page.reset_button,
        window.settings_page.perf_limit_combo,
        window.settings_page.cpu_warn_combo,
        window.settings_page.cpu_crit_combo,
        window.settings_page.mem_warn_combo,
        window.settings_page.mem_crit_combo,
        window.settings_page.sustained_combo,
        window.settings_page.notifications_enabled_check,
        window.settings_page.tray_icon_enabled_check,
        window.settings_page.notif_cooldown_combo,
        window.settings_page.notify_server_crash_check,
        window.settings_page.notify_backup_failure_check,
        window.settings_page.notify_low_disk_check,
        window.settings_page.notify_exposure_check,
        window.settings_page.notify_overload_check,
    ]
    for w in widgets:
        assert w.accessibleName().strip(), f"Missing accessibleName on {w!r}"
        assert w.accessibleDescription().strip(), f"Missing accessibleDescription on {w!r}"

    window.close()
