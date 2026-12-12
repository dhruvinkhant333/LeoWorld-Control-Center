from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QStatusBar,
    QWidget,
)

from leoworld_control_center.core.backup import BackupService
from leoworld_control_center.core.backup_verify import (
    BackupVerificationService,
    read_path_available_bytes,
)
from leoworld_control_center.core.logs import JournalLogClient
from leoworld_control_center.core.network import NetworkService
from leoworld_control_center.core.notifications import NotificationService
from leoworld_control_center.core.performance_history import PerformanceHistoryService
from leoworld_control_center.core.players import PlayerInventoryService
from leoworld_control_center.core.remote_access import assess_remote_access
from leoworld_control_center.core.server_config import (
    DEFAULT_SERVER_DIR,
    ServerConfigInfo,
    read_server_config,
)
from leoworld_control_center.core.server_diagnostics import ServerDiagnosticsService
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.core.storage import StorageService
from leoworld_control_center.core.systemd import SystemdClient
from leoworld_control_center.models.backup_status import (
    BackupInventory,
    BackupServiceStatus,
    BackupTimerStatus,
    BackupVerificationResult,
)
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessAssessment,
    StorageStatus,
)
from leoworld_control_center.models.notifications import NotificationPreferences
from leoworld_control_center.models.performance import (
    OverloadIncident,
    OverloadSeverity,
    PerformanceSnapshot,
    PerformanceThresholds,
)
from leoworld_control_center.models.players import PlayerInventory
from leoworld_control_center.models.server_status import (
    OperationOutcome,
    OperationResult,
    ServerProcessHealth,
    ServerStatus,
)
from leoworld_control_center.models.settings import AppSettings
from leoworld_control_center.ui.navigation import NAV_ITEMS, SidebarNav
from leoworld_control_center.ui.pages import (
    BackupsPage,
    ConsolePage,
    NetworkPage,
    OverviewPage,
    PerformancePage,
    PlayersPage,
    RestorePage,
    ServerPage,
    SettingsPage,
    StoragePage,
)
from leoworld_control_center.ui.styles import build_stylesheet
from leoworld_control_center.ui.styles.theme import get_palette


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings_manager: SettingsManager | None = None,
        auto_start: bool = True,
    ):
        super().__init__()

        self.setWindowTitle("LeoWorld Control Center")
        self.resize(1140, 760)
        self.setMinimumSize(780, 560)

        self.settings_manager = settings_manager or SettingsManager(parent=self)
        self._settings: AppSettings = self.settings_manager.load()

        self.systemd = SystemdClient(self)
        self.logs = JournalLogClient(self)
        self.backup_service = BackupService(parent=self)
        self.backup_verifier = BackupVerificationService(parent=self)
        self.storage_service = StorageService(parent=self)
        self.network_service = NetworkService(parent=self)
        self.server_diagnostics = ServerDiagnosticsService(self)
        self.player_service = PlayerInventoryService(
            owner_username=self._settings.owner_minecraft_username,
            parent=self,
        )
        self.performance_service = PerformanceHistoryService(
            thresholds=self._build_perf_thresholds(self._settings),
            max_samples=self._settings.perf_history_max_samples,
            parent=self,
        )
        self._app_icon = QIcon()
        self.notification_service = NotificationService(
            preferences=self._build_notification_prefs(self._settings),
            icon=self._app_icon,
            parent=self,
        )

        self._auto_start = auto_start
        self._operation_busy = False
        self._server_active: bool | None = None
        self._console_initialized = False
        self._server_config = ServerConfigInfo(
            server_dir="", properties_path=""
        )
        self._network_status: NetworkStatus | None = None
        self._remote_access: RemoteAccessAssessment | None = None
        self._last_health: ServerProcessHealth | None = None
        self._last_server_status: ServerStatus | None = None
        self._last_backup_service: BackupServiceStatus | None = None
        self._last_backup_inventory: BackupInventory | None = None
        self._backup_available_bytes: int | None = None
        self._storage_available_bytes: int | None = None
        self._last_storage_available: int | None = None

        self._connect_signals()
        self._build_ui()
        self._apply_settings(self._settings)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.setInterval(
            self._settings.refresh_interval_seconds * 1000
        )

        if auto_start:
            self.update_performance(self.performance_service.load())
            self.refresh_timer.start()
            self.refresh_all()
        else:
            self.refresh_server_config()

    @staticmethod
    def _build_perf_thresholds(settings: AppSettings) -> PerformanceThresholds:
        return PerformanceThresholds(
            cpu_warn_percent=float(settings.perf_cpu_warn_percent),
            cpu_crit_percent=float(settings.perf_cpu_crit_percent),
            mem_warn_mib=float(settings.perf_mem_warn_mib),
            mem_crit_mib=float(settings.perf_mem_crit_mib),
            sustained_samples=settings.perf_sustained_samples,
        )

    @staticmethod
    def _build_notification_prefs(settings: AppSettings) -> NotificationPreferences:
        return NotificationPreferences(
            desktop_notifications_enabled=settings.notifications_enabled,
            tray_icon_enabled=settings.tray_icon_enabled,
            cooldown_seconds=settings.notification_cooldown_seconds,
            notify_server_crash=settings.notify_server_crash,
            notify_backup_failure=settings.notify_backup_failure,
            notify_low_disk=settings.notify_low_disk,
            notify_exposure=settings.notify_exposure,
            notify_overload=settings.notify_overload,
        )

    def set_app_icon(self, icon: QIcon) -> None:
        self._app_icon = icon
        if not icon.isNull():
            self.setWindowIcon(icon)
        if hasattr(self, "notification_service"):
            self.notification_service.configure(
                self._build_notification_prefs(self._settings),
                icon=self._app_icon,
                tray_parent=self,
            )

    def _connect_signals(self) -> None:
        self.systemd.status_received.connect(self.update_server)
        self.systemd.backup_timer_received.connect(self.update_backup)
        self.systemd.backup_service_received.connect(self.update_backup_service)
        self.systemd.operation_finished.connect(self.operation_finished)
        self.systemd.operation_result.connect(self._on_operation_result)
        self.systemd.operation_state_changed.connect(self.update_operation_state)
        self.systemd.error_occurred.connect(self.show_error)

        self.backup_service.inventory_received.connect(self.update_backup_inventory)
        self.backup_service.error_occurred.connect(self._on_background_notice)
        self.backup_verifier.verifications_received.connect(
            self.update_backup_verifications
        )

        self.storage_service.storage_received.connect(self.update_storage)
        self.network_service.network_received.connect(self.update_network)
        self.server_diagnostics.diagnostics_received.connect(
            self.update_server_health
        )
        self.player_service.inventory_received.connect(self.update_players)
        self.performance_service.snapshot_received.connect(self.update_performance)
        self.performance_service.incident_alert.connect(self._on_overload_alert)
        self.notification_service.history_changed.connect(
            self._on_alerts_changed
        )
        self.notification_service.activate_window_requested.connect(
            self.activate_from_external
        )
        self.notification_service.refresh_requested.connect(self.refresh_all)
        self.notification_service.quit_requested.connect(self._quit_from_tray)

        self.logs.history_loaded.connect(self._on_log_history_loaded)
        self.logs.lines_received.connect(self._on_log_lines_received)
        self.logs.follow_state_changed.connect(self._on_follow_state_changed)
        self.logs.error_occurred.connect(self._on_background_notice)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("centralWidget")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = SidebarNav()
        self.sidebar.page_selected.connect(self.navigate_to)

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageHost")

        self.overview_page = OverviewPage()
        self.server_page = ServerPage()
        self.performance_page = PerformancePage()
        self.console_page = ConsolePage(
            max_lines=self._settings.log_history_lines
        )
        self.players_page = PlayersPage()
        self.backups_page = BackupsPage()
        self.restore_page = RestorePage()
        self.storage_page = StoragePage()
        self.network_page = NetworkPage()
        self.settings_page = SettingsPage(
            config_path=str(self.settings_manager.config_path)
        )

        self._pages: dict[str, QWidget] = {
            "overview": self.overview_page,
            "server": self.server_page,
            "performance": self.performance_page,
            "console": self.console_page,
            "players": self.players_page,
            "backups": self.backups_page,
            "restore": self.restore_page,
            "storage": self.storage_page,
            "network": self.network_page,
            "settings": self.settings_page,
        }
        for page in self._pages.values():
            self.stack.addWidget(page)

        self.overview_page.refresh_requested.connect(self.refresh_all)
        self.overview_page.control_requested.connect(self.control)
        self.overview_page.clear_alerts_requested.connect(
            self.notification_service.clear_history
        )

        self.server_page.refresh_requested.connect(self._refresh_server_and_config)
        self.server_page.control_requested.connect(self.control)

        self.performance_page.refresh_requested.connect(self._refresh_server_and_config)
        self.performance_page.clear_history_requested.connect(
            self._clear_performance_history
        )

        self.console_page.reload_requested.connect(self._reload_console)
        self.console_page.follow_toggled.connect(self._toggle_console_follow)

        self.players_page.refresh_requested.connect(self._refresh_players)
        self.backups_page.refresh_requested.connect(self._refresh_backups)
        self.backups_page.verify_requested.connect(self._verify_backups)
        self.restore_page.refresh_requested.connect(self._refresh_backups)
        self.storage_page.refresh_requested.connect(self.storage_service.refresh)
        self.network_page.refresh_requested.connect(self.network_service.refresh)

        self.settings_page.load_settings(self._settings)
        self.settings_page.settings_submitted.connect(self._save_settings)
        self.settings_page.reset_requested.connect(self._reset_settings)

        root.addWidget(self.sidebar)
        root.addWidget(self.stack, 1)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")

        self._setup_shortcuts()
        self.navigate_to("overview")

    def _setup_shortcuts(self) -> None:
        self._shortcuts: list[QShortcut] = []
        for seq in ("Ctrl+R", "F5"):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(self.refresh_all)
            self._shortcuts.append(sc)
        for idx, (key, _label, _desc) in enumerate(NAV_ITEMS, start=1):
            if idx <= 9:
                seq = f"Alt+{idx}"
            elif idx == 10:
                seq = "Alt+0"
            else:
                continue
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(lambda k=key: self.navigate_to(k))
            self._shortcuts.append(sc)

    def navigate_to(self, key: str) -> None:
        page = self._pages.get(key)
        if page is None:
            return

        self.stack.setCurrentWidget(page)
        self.sidebar.set_current_page(key)

        if key == "console" and not self._console_initialized:
            self._console_initialized = True
            self._reload_console()
            if self._settings.log_auto_follow:
                self.logs.start_follow(initial_lines=0)

    def activate_from_external(self) -> None:
        """Raise and focus the existing window when launched again."""
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def refresh(self) -> None:
        self.systemd.refresh_server()
        self.systemd.refresh_backup_timer()
        if hasattr(self.systemd, "refresh_backup_service"):
            self.systemd.refresh_backup_service()

        if not self._operation_busy:
            self.statusBar().showMessage("Refreshing system information...")

    def refresh_server_config(self) -> None:
        self.update_server_config(read_server_config())

    def _refresh_server_and_config(self) -> None:
        self.refresh()
        self.refresh_server_config()

    def refresh_all(self) -> None:
        self.refresh()
        self.refresh_server_config()
        self._refresh_players()
        self.backup_service.refresh_inventory()
        self.storage_service.refresh()
        self.network_service.refresh()

    def _refresh_players(self) -> None:
        if hasattr(self, "player_service"):
            self.player_service.refresh(
                server_active=self._server_active,
                process_health=self._last_health,
                server_config=self._server_config,
            )

    def _refresh_backups(self) -> None:
        self.systemd.refresh_backup_timer()
        self.systemd.refresh_backup_service()
        self.backup_service.refresh_inventory()
        if not self._operation_busy:
            self.statusBar().showMessage("Refreshing backup status...")

    def _verify_backups(self) -> None:
        if self._last_backup_inventory is not None:
            if hasattr(self.backup_verifier, "verify_entries_async"):
                self.backup_verifier.verify_entries_async(
                    self._last_backup_inventory.entries
                )
                self.statusBar().showMessage("Verifying backup snapshot structures...")
            else:
                self.backup_verifier.verify_entries(
                    self._last_backup_inventory.entries
                )
                self.statusBar().showMessage("Backup snapshot structures verified.")
        else:
            self._refresh_backups()

    def _reload_console(self) -> None:
        self.logs.fetch_history(self._settings.log_history_lines)

    def _toggle_console_follow(self, enabled: bool) -> None:
        if enabled:
            self.logs.start_follow(initial_lines=0)
        else:
            self.logs.stop_follow()

    def _on_log_history_loaded(self, lines: list[str]) -> None:
        self.console_page.set_history(lines)
        if hasattr(self, "performance_service"):
            self.performance_service.ingest_journal_lines(lines, replace=True)
            self.update_performance(
                self.performance_service.current_snapshot(
                    backup_service=self._last_backup_service,
                    backup_inventory=self._last_backup_inventory,
                )
            )

    def _on_log_lines_received(self, lines: list[str]) -> None:
        self.console_page.append_lines(lines)
        if hasattr(self, "performance_service"):
            self.performance_service.ingest_journal_lines(lines, replace=False)

    def _on_follow_state_changed(self, active: bool) -> None:
        self.console_page.set_follow_active(active)

    def update_server(self, data: dict[str, str]) -> None:
        status = ServerStatus.from_properties(data)
        self._last_server_status = status
        self.overview_page.update_server(status)
        self.server_page.update_server(status)

        self._server_active = status.is_active
        self._update_control_buttons()

        try:
            port = int(self._server_config.server_port or 25565)
        except ValueError:
            port = 25565
        if hasattr(self, "server_diagnostics"):
            self.server_diagnostics.refresh(
                main_pid=status.numeric_pid,
                is_active=status.is_active,
                port=port,
                enable_status=self._server_config.enable_status,
            )

        if not self._operation_busy:
            self.statusBar().showMessage("System information updated.")

        self.restore_page.update_preflight_context(server_status=status)
        if hasattr(self, "notification_service"):
            self.notification_service.evaluate_server_status(status)

    def update_server_health(self, health: ServerProcessHealth) -> None:
        self._last_health = health
        self.overview_page.update_server_health(health)
        self.server_page.update_server_health(health)
        if (
            hasattr(self, "performance_service")
            and self._last_server_status is not None
        ):
            self.performance_service.record_observation(
                self._last_server_status,
                health,
                backup_service=self._last_backup_service,
                backup_inventory=self._last_backup_inventory,
                persist=self._auto_start,
            )
        if self._auto_start:
            self._refresh_players()

    def update_performance(self, snapshot: PerformanceSnapshot) -> None:
        self.overview_page.update_performance(snapshot)
        self.performance_page.update_performance(snapshot)
        if (
            hasattr(self, "notification_service")
            and snapshot.overall_severity
            in {OverloadSeverity.NORMAL, OverloadSeverity.RECOVERED}
        ):
            self.notification_service.clear_overload_conditions()

    def _clear_performance_history(self) -> None:
        self.performance_service.clear_history(persist=self._auto_start)
        self.statusBar().showMessage("Performance history cleared.")

    def _on_overload_alert(self, incident: OverloadIncident) -> None:
        self.statusBar().showMessage(incident.summary)
        if hasattr(self, "notification_service"):
            self.notification_service.evaluate_overload_incident(incident)

    def _on_alerts_changed(self, alerts) -> None:
        if hasattr(self, "overview_page"):
            self.overview_page.update_alerts(alerts)

    def _quit_from_tray(self) -> None:
        if not self.close():
            return
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def update_players(self, inventory: PlayerInventory) -> None:
        self.overview_page.update_players(inventory)
        self.server_page.update_players(inventory)
        self.players_page.update_players(inventory)

    def update_backup(self, data: dict[str, str]) -> None:
        timer = BackupTimerStatus.from_properties(data)
        self.overview_page.update_backup_timer(timer)
        self.backups_page.update_timer(timer)

    def update_backup_service(self, data: dict[str, str]) -> None:
        service = BackupServiceStatus.from_properties(data)
        self._last_backup_service = service
        self.overview_page.update_backup_service(service)
        self.backups_page.update_service(service)
        if hasattr(self, "notification_service"):
            self.notification_service.evaluate_backup_service(service)

    def update_backup_inventory(self, inventory: BackupInventory) -> None:
        self._last_backup_inventory = inventory
        self._backup_available_bytes = inventory.available_bytes
        self._last_storage_available = (
            self._storage_available_bytes
            if self._storage_available_bytes is not None
            else self._backup_available_bytes
        )
        self.overview_page.update_backup_inventory(inventory)
        self.backups_page.update_inventory(inventory)
        self.restore_page.update_inventory(inventory)
        dest_available = (
            read_path_available_bytes(DEFAULT_SERVER_DIR)
            if self._auto_start
            else None
        )
        self.restore_page.update_preflight_context(
            server_status=self._last_server_status,
            network_status=self._network_status,
            available_bytes=self._last_storage_available,
            dest_available_bytes=dest_available,
        )
        if hasattr(self, "notification_service"):
            self.notification_service.evaluate_backup_inventory(inventory)
            self.notification_service.evaluate_disk_space(
                backup_available_bytes=self._backup_available_bytes
            )
        if not inventory.entries:
            self.update_backup_verifications({})
        elif self._auto_start and hasattr(self, "backup_verifier"):
            if hasattr(self.backup_verifier, "verify_entries_async"):
                self.backup_verifier.verify_entries_async(inventory.entries)
            else:
                self.backup_verifier.verify_entries(inventory.entries)

    def update_backup_verifications(
        self, verifications: dict[str, BackupVerificationResult]
    ) -> None:
        self.backups_page.update_verifications(verifications)
        self.restore_page.update_verifications(verifications)

    def update_storage(self, storage: StorageStatus) -> None:
        self._storage_available_bytes = storage.available_bytes
        self._last_storage_available = (
            self._storage_available_bytes
            if self._storage_available_bytes is not None
            else self._backup_available_bytes
        )
        self.overview_page.update_storage(storage)
        self.storage_page.update_storage(storage)
        dest_available = (
            read_path_available_bytes(DEFAULT_SERVER_DIR)
            if self._auto_start
            else None
        )
        self.restore_page.update_preflight_context(
            available_bytes=self._last_storage_available,
            dest_available_bytes=dest_available,
        )
        if hasattr(self, "notification_service"):
            self.notification_service.evaluate_disk_space(
                storage=storage,
                backup_available_bytes=self._backup_available_bytes,
            )

    def update_network(self, network: NetworkStatus) -> None:
        self._network_status = network
        assessment = assess_remote_access(network, self._server_config)
        self._remote_access = assessment
        self.overview_page.update_network(network, assessment)
        self.network_page.update_network(network, assessment)
        self.restore_page.update_preflight_context(network_status=network)
        if hasattr(self, "notification_service"):
            self.notification_service.evaluate_remote_access(assessment)

    def update_server_config(self, config: ServerConfigInfo) -> None:
        self._server_config = config
        self.overview_page.update_server_config(config)
        self.server_page.update_server_config(config)
        self.players_page.update_server_config(config)
        self.network_page.update_server_config(config)
        if self._network_status is not None:
            assessment = assess_remote_access(self._network_status, config)
            self._remote_access = assessment
            self.overview_page.update_network(self._network_status, assessment)
            if hasattr(self, "notification_service"):
                self.notification_service.evaluate_remote_access(assessment)

    def control(self, action: str) -> None:
        messages = {
            "start": "Start the existing LeoWorld systemd service?",
            "stop": (
                "Stop LeoWorld gracefully?\n\n"
                "This disconnects any connected players."
            ),
            "restart": (
                "Restart LeoWorld?\n\n"
                "Connected players will be disconnected."
            ),
        }

        if action not in messages:
            return

        answer = QMessageBox.question(
            self,
            f"Confirm {action}",
            messages[action],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        if hasattr(self, "notification_service"):
            self.notification_service.mark_intentional_server_action(action)
            if action in {"stop", "restart"}:
                self.notification_service.set_intentional_operation_pending(True)
        if not self.systemd.control_server(action) and hasattr(
            self, "notification_service"
        ):
            self.notification_service.set_intentional_operation_pending(False)

    def _update_control_buttons(self) -> None:
        enabled = not self._operation_busy
        active = self._server_active is True

        can_start = enabled and not active
        can_stop = enabled and active
        self.overview_page.set_controls_enabled(can_start, can_stop)
        self.server_page.set_controls_enabled(can_start, can_stop)

    def update_operation_state(self, state: str, message: str) -> None:
        if state in {"requesting", "verifying"}:
            self._operation_busy = True
            self._update_control_buttons()
            self.overview_page.set_operation_feedback(message, "info")
            self.server_page.set_operation_feedback(message, "info")
            self.statusBar().showMessage(message)
        elif state in {"completed", "failed"}:
            self._operation_busy = False
            if hasattr(self, "notification_service"):
                self.notification_service.set_intentional_operation_pending(False)
            self._update_control_buttons()
            self.statusBar().showMessage(message)
        elif state == "rejected":
            self.statusBar().showMessage(message)

    def _on_operation_result(self, result: OperationResult) -> None:
        tone_map = {
            OperationOutcome.VERIFIED: "success",
            OperationOutcome.UNCERTAIN_TIMEOUT: "warning",
            OperationOutcome.FAILED_STATE: "danger",
            OperationOutcome.COMMAND_FAILED: "danger",
        }
        tone = tone_map.get(result.outcome, "info")
        self.overview_page.set_operation_feedback(result.message, tone)
        self.server_page.set_operation_feedback(result.message, tone)

    def operation_finished(self, action: str, success: bool, message: str) -> None:
        if success:
            self.statusBar().showMessage(message)
        else:
            self.show_error(message or f"Server {action} failed.")

    def _save_settings(self, settings: AppSettings) -> None:
        if self.settings_manager.save(settings):
            self._apply_settings(self.settings_manager.current)
            self.settings_page.show_saved_feedback(
                "Preferences saved locally.", "success"
            )
            self.statusBar().showMessage("Preferences saved.")
        else:
            self.settings_page.show_saved_feedback(
                "Unable to write preferences file.", "danger"
            )

    def _reset_settings(self) -> None:
        defaults = self.settings_manager.reset()
        self.settings_page.load_settings(defaults)
        self._apply_settings(defaults)
        self.settings_page.show_saved_feedback(
            "Preferences reset to defaults.", "info"
        )
        self.statusBar().showMessage("Preferences reset to defaults.")

    def _apply_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self.setStyleSheet(build_stylesheet(settings.theme))
        if hasattr(self, "refresh_timer"):
            self.refresh_timer.setInterval(
                settings.refresh_interval_seconds * 1000
            )
        if hasattr(self, "console_page"):
            self.console_page.apply_preferences(
                settings.log_history_lines,
                settings.log_wrap_lines,
            )
        if hasattr(self, "player_service"):
            self.player_service.set_owner_username(settings.owner_minecraft_username)
            if self._auto_start:
                self._refresh_players()
        if hasattr(self, "performance_service"):
            self.performance_service.configure(
                self._build_perf_thresholds(settings),
                settings.perf_history_max_samples,
            )
            self.update_performance(
                self.performance_service.current_snapshot(
                    backup_service=self._last_backup_service,
                    backup_inventory=self._last_backup_inventory,
                )
            )
        if hasattr(self, "performance_page"):
            pal = get_palette(settings.theme)
            self.performance_page.cpu_chart.set_palette_colors(
                pal.accent, pal.warning, pal.danger
            )
            self.performance_page.mem_chart.set_palette_colors(
                pal.success, pal.warning, pal.danger
            )
        if hasattr(self, "notification_service"):
            self.notification_service.configure(
                self._build_notification_prefs(settings),
                icon=getattr(self, "_app_icon", QIcon()),
                tray_parent=self,
            )

    def _on_background_notice(self, message: str) -> None:
        if message:
            self.statusBar().showMessage(message)

    def closeEvent(self, event) -> None:
        backup_busy = getattr(
            getattr(self, "backup_service", None),
            "has_running_processes",
            False,
        )
        storage_busy = getattr(
            getattr(self, "storage_service", None),
            "has_running_processes",
            False,
        )
        network_busy = getattr(
            getattr(self, "network_service", None),
            "has_running_processes",
            False,
        )
        player_busy = getattr(
            getattr(self, "player_service", None),
            "has_running_processes",
            False,
        )
        verifier_busy = getattr(
            getattr(self, "backup_verifier", None),
            "has_running_tasks",
            False,
        )

        if (
            self.systemd.operation_pending
            or self.systemd.has_running_processes
            or backup_busy
            or storage_busy
            or network_busy
            or player_busy
            or verifier_busy
        ):
            self.statusBar().showMessage(
                "Please wait for background tasks to finish before closing."
            )
            event.ignore()
            return

        self.refresh_timer.stop()
        if getattr(self, "_auto_start", False) and hasattr(self, "performance_service"):
            self.performance_service.save()
        if hasattr(self, "logs"):
            self.logs.cleanup()
        if hasattr(self, "server_diagnostics"):
            self.server_diagnostics.cleanup()
        if hasattr(self, "player_service"):
            self.player_service.cleanup()
        if hasattr(self, "backup_service"):
            self.backup_service.cleanup()
        if hasattr(self, "backup_verifier"):
            self.backup_verifier.cleanup()
        if hasattr(self, "storage_service"):
            self.storage_service.cleanup()
        if hasattr(self, "network_service"):
            self.network_service.cleanup()
        if hasattr(self, "notification_service"):
            self.notification_service.cleanup()
        event.accept()

    def show_error(self, message: str) -> None:
        self.statusBar().showMessage("An operation needs attention.")
        QMessageBox.warning(self, "LeoWorld Control Center", message)
