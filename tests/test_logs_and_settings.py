from PySide6.QtCore import QByteArray, QObject, QProcess, QStandardPaths, Signal
from PySide6.QtWidgets import QApplication

from leoworld_control_center.core.logs import (
    MAX_LOG_LIMIT,
    JournalLogClient,
    clamp_log_limit,
    split_log_lines,
)
from leoworld_control_center.core.process import CommandResult, redact_sensitive_text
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


def test_redact_sensitive_text_handles_mixed_case_whitespace_and_multiline():
    raw = (
        "[12:00:00] [Server thread/INFO]: Starting server\n"
        "[12:00:01] [Server thread/INFO]: PlayerOne issued server command: /LOGIN   MixSecret_1!\n"
        "[12:00:02] [Server thread/INFO]: PlayerTwo issued server command: /ReGiStEr\tRegPass1  RegPass1\n"
        "[12:00:03] [Server thread/INFO]: PlayerOne issued server command: /ChangePassword   OldPass99   NewPass99\n"
        "[12:00:04] [Server thread/INFO]: Embedded notice /login \"quoted pass\" done\n"
        "[12:00:05] [Server thread/INFO]: Saved chunks cleanly\n"
    )
    cleaned = redact_sensitive_text(raw)

    for secret in ("MixSecret_1!", "RegPass1", "OldPass99", "NewPass99", "quoted pass"):
        assert secret not in cleaned

    assert "/LOGIN [redacted]" in cleaned
    assert "/ReGiStEr [redacted]" in cleaned
    assert "/ChangePassword [redacted]" in cleaned
    assert "/login [redacted] done" in cleaned
    assert "[12:00:00] [Server thread/INFO]: Starting server" in cleaned
    assert "[12:00:05] [Server thread/INFO]: Saved chunks cleanly" in cleaned


def test_journal_history_and_live_follow_redact_before_ui(qapp, monkeypatch):
    client = JournalLogClient()
    page = ConsolePage()
    client.history_loaded.connect(page.set_history)
    client.lines_received.connect(page.append_lines)

    secrets = [
        "HistPass_1",
        "RegSecret_2",
        "RegConfirm_2",
        "StreamOld_3",
        "StreamNew_3",
        "TailPass_4",
    ]

    def fake_run(program, args, callback, timeout_ms=15000):
        stdout = "\n".join([
            "2026-12-11T21:00:00+05:30 mc-host java[1]: [INFO]: World loaded",
            "2026-12-11T21:00:01+05:30 mc-host java[1]: [INFO]: PlayerOne issued server command: /login HistPass_1",
            "2026-12-11T21:00:02+05:30 mc-host java[1]: [INFO]: PlayerTwo issued server command: /Register   RegSecret_2   RegConfirm_2",
        ])
        callback(
            CommandResult(
                program=program,
                args=tuple(args),
                exit_code=0,
                exit_status=QProcess.ExitStatus.NormalExit,
                stdout=stdout,
                stderr="",
            )
        )
        return True

    monkeypatch.setattr(client._runner, "run", fake_run)
    history_emitted = []
    live_emitted = []
    client.history_loaded.connect(history_emitted.extend)
    client.lines_received.connect(live_emitted.extend)

    assert client.fetch_history() is True

    created: list = []

    class FakeFollowProcess(QObject):
        ProcessState = QProcess.ProcessState
        ExitStatus = QProcess.ExitStatus
        ProcessError = QProcess.ProcessError

        readyReadStandardOutput = Signal()
        finished = Signal(int, QProcess.ExitStatus)
        errorOccurred = Signal(QProcess.ProcessError)

        def __init__(self, parent=None):
            super().__init__(parent)
            self._state = QProcess.ProcessState.NotRunning
            self._chunks: list[bytes] = []
            created.append(self)

        def state(self):
            return self._state

        def start(self, program, args):
            self._state = QProcess.ProcessState.Running

        def readAllStandardOutput(self):
            data = b"".join(self._chunks)
            self._chunks.clear()
            return QByteArray(data)

        def readAllStandardError(self):
            return QByteArray(b"")

        def errorString(self):
            return ""

        def deleteLater(self):
            pass

    monkeypatch.setattr(
        "leoworld_control_center.core.logs.QProcess",
        FakeFollowProcess,
    )

    assert client.start_follow() is True
    proc = created[0]
    proc._chunks.append(
        b"[21:01:00] [Server thread/INFO]: PlayerOne issued server command: /CHANGEPASSWORD\tStreamOld_3  StreamNew_3\n"
        b"[21:01:01] [Server thread/INFO]: Normal server tick log\n"
        b"[21:01:02] [Server thread/INFO]: PlayerThree: /login TailPass_4"
    )
    proc.readyReadStandardOutput.emit()
    proc._state = QProcess.ProcessState.NotRunning
    proc.finished.emit(0, QProcess.ExitStatus.NormalExit)

    rendered = page.log_output.toPlainText()
    combined = "\n".join(history_emitted + live_emitted)
    for secret in secrets:
        assert secret not in combined
        assert secret not in rendered

    assert "/login [redacted]" in rendered
    assert "/Register [redacted]" in rendered
    assert "/CHANGEPASSWORD [redacted]" in rendered
    assert "World loaded" in rendered
    assert "Normal server tick log" in rendered
    page.close()
