from PySide6.QtCore import QProcess, QStandardPaths
from PySide6.QtWidgets import QApplication

from leoworld_control_center.core.logs import (
    MAX_LOG_LIMIT,
    JournalLogClient,
    clamp_log_limit,
    split_log_lines,
)
from leoworld_control_center.core.settings import (
    SettingsManager,
    default_settings_path,
)
from leoworld_control_center.models.settings import AppSettings
from leoworld_control_center.ui.main_window import MainWindow
from leoworld_control_center.ui.pages.console_page import ConsolePage


def test_split_log_lines_handles_partial_chunks():
    lines1, rem1 = split_log_lines("", "line one\nline ")
    assert lines1 == ["line one"]
    assert rem1 == "line "

    lines2, rem2 = split_log_lines(rem1, "two\nline three\n")
    assert lines2 == ["line two", "line three"]
    assert rem2 == ""


def test_clamp_log_limit():
    assert clamp_log_limit(0) == 1
    assert clamp_log_limit(500) == 500
    assert clamp_log_limit(999999) == MAX_LOG_LIMIT


def test_console_page_pause_search_and_clear():
    _app = QApplication.instance() or QApplication([])
    page = ConsolePage(max_lines=100)

    page.set_history(["[INFO] Server starting", "[INFO] Done!", "[WARN] Lag spike"])
    assert len(page.buffered_lines) == 3

    page.search_input.setText("warn")
    assert page.log_output.toPlainText() == "[WARN] Lag spike"

    page.search_input.setText("")
    assert "Server starting" in page.log_output.toPlainText()

    page.set_paused(True)
    page.append_lines(["[INFO] Player joined"])
    assert len(page.buffered_lines) == 3

    page.set_paused(False)
    assert len(page.buffered_lines) == 4
    assert "Player joined" in page.log_output.toPlainText()

    page.clear_view()
    assert page.buffered_lines == []
    assert page.log_output.toPlainText() == ""


def test_settings_persistence_roundtrip_and_recovery(tmp_path):
    cfg = tmp_path / "settings.json"
    manager = SettingsManager(config_path=cfg)

    defaults = manager.load()
    assert defaults == AppSettings()

    custom = AppSettings(
        theme="slate",
        refresh_interval_seconds=15,
        log_history_lines=1000,
        log_auto_follow=False,
        log_wrap_lines=True,
    )
    assert manager.save(custom) is True

    reloaded = SettingsManager(config_path=cfg).load()
    assert reloaded == custom

    # Invalid values fall back safely
    cfg.write_text(
        '{"theme": "neon", "refresh_interval_seconds": 999, "log_history_lines": "bad"}',
        encoding="utf-8",
    )
    recovered = SettingsManager(config_path=cfg).load()
    assert recovered == AppSettings()

    # Corrupt JSON falls back safely
    cfg.write_text("{corrupt", encoding="utf-8")
    assert SettingsManager(config_path=cfg).load() == AppSettings()

    # Atomic save leaves no temporary files behind
    assert list(tmp_path.glob(".settings-*.tmp")) == []


def test_default_settings_path_uses_xdg_config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        QStandardPaths,
        "writableLocation",
        lambda _loc: str(tmp_path),
    )
    path = default_settings_path()
    assert path == tmp_path / "leoworld-control-center" / "settings.json"


def test_repeated_navigation_and_follow_do_not_duplicate_processes(
    tmp_path, monkeypatch
):
    client = JournalLogClient()
    fake_proc = type(
        "FakeProc",
        (),
        {"state": lambda self: QProcess.ProcessState.Running},
    )()
    client._follow_process = fake_proc
    assert client.is_following is True
    assert client.start_follow() is True
    assert client._follow_process is fake_proc
    client._follow_process = None

    window = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "settings.json"),
        auto_start=False,
    )
    follow_calls = []
    history_calls = []
    monkeypatch.setattr(
        window.logs,
        "fetch_history",
        lambda limit=500: history_calls.append(limit) or True,
    )
    monkeypatch.setattr(
        window.logs,
        "start_follow",
        lambda initial_lines=0: follow_calls.append(initial_lines) or True,
    )

    window.navigate_to("console")
    window.navigate_to("overview")
    window.navigate_to("console")

    assert len(history_calls) == 1
    assert len(follow_calls) == 1
    window.close()
