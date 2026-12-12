import json
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication

from leoworld_control_center.core.players import (
    PlayerInventoryService,
    _safe_read_json_list,
    compute_offline_uuid,
    evaluate_owner_identity,
    parse_sanitized_journal_sessions,
)
from leoworld_control_center.core.process import CommandResult
from leoworld_control_center.core.server_config import (
    ServerConfigInfo,
    read_server_config,
)
from leoworld_control_center.core.server_diagnostics import (
    encode_varint,
    parse_slp_response,
)
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.models.players import (
    PlayerDataState,
    PlayerInventory,
)
from leoworld_control_center.models.server_status import ServerProcessHealth
from leoworld_control_center.models.settings import DEFAULT_OWNER_USERNAME, AppSettings
from leoworld_control_center.ui.main_window import MainWindow


def _cfg(tmp_path: Path, **overrides) -> ServerConfigInfo:
    defaults = {
        "server_dir": str(tmp_path),
        "properties_path": str(tmp_path / "server.properties"),
        "exists": True,
        "server_ip": "127.0.0.1",
        "server_port": "25565",
        "online_mode": False,
        "max_players": "5",
        "whitelist": False,
        "enforce_whitelist": False,
        "enable_status": True,
        "hide_online_players": False,
    }
    defaults.update(overrides)
    return ServerConfigInfo(**defaults)


def test_offline_uuid_case_sensitivity_matches_minecraft():
    assert compute_offline_uuid("PlayerOne") == "9fcfeca6-a915-30ca-b4d5-90473e8e3017"
    assert compute_offline_uuid("playerone") == "f7116aa4-8aed-39e7-bc48-e34a1ea068bf"
    assert compute_offline_uuid("PlayerOne") != compute_offline_uuid("playerone")


def test_forbidden_auth_files_are_never_read(tmp_path, monkeypatch):
    auth_file = tmp_path / "offline-utils-auth.json"
    auth_file.write_text('{"secret_hash": "do-not-read"}', encoding="utf-8")
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    nested_auth = cfg_dir / "offline-utils-auth.json"
    nested_auth.write_text('{"secret_hash": "do-not-read"}', encoding="utf-8")

    read_calls: list[Path] = []
    orig_read_text = Path.read_text

    def spy_read_text(self: Path, *args, **kwargs):
        read_calls.append(self)
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy_read_text)

    state, items = _safe_read_json_list(auth_file)
    assert state == "forbidden"
    assert items == []
    assert auth_file not in read_calls

    service = PlayerInventoryService(server_dir=tmp_path)
    emitted: list[PlayerInventory] = []
    service.inventory_received.connect(emitted.append)
    service.refresh(server_active=False, server_config=_cfg(tmp_path))

    assert len(emitted) == 1
    assert all("offline-utils" not in p.name.lower() for p in read_calls)


def test_case_mismatch_detection_preserves_identities_readonly(tmp_path):
    wl_content = json.dumps(
        [{"uuid": "f7116aa4-8aed-39e7-bc48-e34a1ea068bf", "name": "playerone"}]
    )
    uc_content = json.dumps(
        [
            {
                "uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017",
                "name": "PlayerOne",
                "expiresOn": "2027-01-11 21:36:00 +0000",
            },
            {
                "uuid": "f7116aa4-8aed-39e7-bc48-e34a1ea068bf",
                "name": "playerone",
                "expiresOn": "2027-01-11 14:52:29 +0000",
            },
        ]
    )
    (tmp_path / "whitelist.json").write_text(wl_content, encoding="utf-8")
    (tmp_path / "ops.json").write_text("[]", encoding="utf-8")
    (tmp_path / "banned-players.json").write_text("[]", encoding="utf-8")
    (tmp_path / "usercache.json").write_text(uc_content, encoding="utf-8")

    service = PlayerInventoryService(server_dir=tmp_path)
    emitted: list[PlayerInventory] = []
    service.inventory_received.connect(emitted.append)
    service.refresh(server_active=False, server_config=_cfg(tmp_path))

    inv = emitted[0]
    assert inv.data_state == PlayerDataState.CACHED_OFFLINE
    assert len(inv.whitelist) == 1
    assert inv.whitelist[0].name == "playerone"
    assert len(inv.usercache) == 2
    assert {c.name for c in inv.usercache} == {"PlayerOne", "playerone"}

    case_warnings = [w for w in inv.identity_warnings if w.code == "username_case_mismatch"]
    assert len(case_warnings) == 1
    assert set(case_warnings[0].identities) == {"PlayerOne", "playerone"}
    assert "whitelist.json" in case_warnings[0].detail

    # Disk files must remain byte-for-byte untouched.
    assert (tmp_path / "whitelist.json").read_text(encoding="utf-8") == wl_content
    assert (tmp_path / "usercache.json").read_text(encoding="utf-8") == uc_content


def test_uuid_mismatch_and_malformed_json_handled_safely(tmp_path):
    (tmp_path / "whitelist.json").write_text(
        json.dumps([{"uuid": "11111111-2222-4333-8444-555555555555", "name": "Alice"}]),
        encoding="utf-8",
    )
    (tmp_path / "ops.json").write_text("{malformed", encoding="utf-8")
    (tmp_path / "usercache.json").write_text("{}", encoding="utf-8")

    service = PlayerInventoryService(server_dir=tmp_path)
    emitted: list[PlayerInventory] = []
    service.inventory_received.connect(emitted.append)
    service.refresh(
        server_active=False,
        server_config=_cfg(tmp_path, whitelist=True, enforce_whitelist=False),
    )

    inv = emitted[0]
    assert inv.whitelist_file_state == "loaded"
    assert inv.whitelist[0].uuid_matches_offline is False
    assert inv.ops_file_state == "malformed"
    assert inv.usercache_file_state == "malformed"
    assert "ops.json: malformed" in inv.error
    codes = {w.code for w in inv.identity_warnings}
    assert "offline_uuid_mismatch" in codes
    assert "enforce_whitelist_disabled" in codes


def test_parse_sanitized_journal_sessions_strips_ips_and_ignores_auth_or_chat():
    journal = (
        "2026-12-11T21:33:36+05:30 mc-host java[1]: [21:33:36] [Server thread/INFO]: Starting minecraft server version 26.4\n"
        "2026-12-11T21:34:00+05:30 mc-host java[1]: [21:34:00] [Server thread/INFO]: OldPlayer[/127.0.0.1:1111] logged in with entity id 1 at (0, 64, 0)\n"
        "2026-12-11T21:35:00+05:30 mc-host java[1]: [21:35:00] [Server thread/INFO]: Starting minecraft server version 26.4\n"
        "2026-12-11T21:36:00+05:30 mc-host java[2]: [21:36:00] [Server thread/INFO]: PlayerOne[/127.0.0.1:58774] logged in with entity id 425 at (64.7, 68.0, 23.7)\n"
        "2026-12-11T21:36:01+05:30 mc-host java[2]: [21:36:01] [Server thread/INFO]: PlayerOne issued server command: /login mysecretpassword\n"
        "2026-12-11T21:36:02+05:30 mc-host java[2]: [21:36:02] [Server thread/INFO]: <PlayerOne> FakePlayer joined the game\n"
        "2026-12-11T21:36:05+05:30 mc-host java[2]: [21:36:05] [Server thread/INFO]: System chat: Friend_1 joined the game\n"
        "2026-12-11T21:37:00+05:30 mc-host java[2]: [21:37:00] [Server thread/INFO]: Friend_1 lost connection: Disconnected"
    )
    sessions = parse_sanitized_journal_sessions(journal)
    assert [p.name for p in sessions] == ["PlayerOne"]
    assert sessions[0].uuid == "9fcfeca6-a915-30ca-b4d5-90473e8e3017"
    serialized = repr(sessions)
    assert "58774" not in serialized
    assert "127.0.0.1" not in serialized
    assert "mysecretpassword" not in serialized
    assert "FakePlayer" not in serialized
    assert "OldPlayer" not in serialized


def test_parse_slp_response_extracts_players_sample_and_hide_property(tmp_path):
    payload_obj = {
        "version": {"name": "26.4"},
        "description": {"text": "LeoWorld 26.4"},
        "players": {
            "online": 1,
            "max": 5,
            "sample": [
                {"name": "PlayerOne", "id": "9fcfeca6-a915-30ca-b4d5-90473e8e3017"}
            ],
        },
    }
    json_bytes = json.dumps(payload_obj).encode("utf-8")
    body = b"\x00" + encode_varint(len(json_bytes)) + json_bytes
    frame = encode_varint(len(body)) + body
    parsed = parse_slp_response(frame)
    assert parsed is not None
    assert parsed["players_online"] == 1
    assert parsed["players_sample"] == (
        ("PlayerOne", "9fcfeca6-a915-30ca-b4d5-90473e8e3017"),
    )

    (tmp_path / "server.properties").write_text(
        "online-mode=false\nhide-online-players=true\n",
        encoding="utf-8",
    )
    cfg = read_server_config(tmp_path)
    assert cfg.hide_online_players is True


def test_player_service_live_partial_and_unavailable_states(tmp_path, monkeypatch):
    (tmp_path / "whitelist.json").write_text("[]", encoding="utf-8")
    (tmp_path / "ops.json").write_text("[]", encoding="utf-8")

    service = PlayerInventoryService(server_dir=tmp_path)
    emitted: list[PlayerInventory] = []
    service.inventory_received.connect(emitted.append)

    def fake_run_ok(program, args, callback, timeout_ms=15000):
        assert program == "journalctl"
        assert "--user" in args
        callback(
            CommandResult(
                program,
                tuple(args),
                0,
                QProcess.ExitStatus.NormalExit,
                "2026-12-11T21:36:00+05:30 mc-host java[2]: [21:36:00] [Server thread/INFO]: PlayerOne[/127.0.0.1:5000] logged in with entity id 1 at (0, 64, 0)\n",
                "",
            )
        )
        return True

    monkeypatch.setattr(service._runner, "run", fake_run_ok)

    # 1. Live SLP 0 players -> LIVE_VERIFIED
    service.refresh(
        server_active=True,
        process_health=ServerProcessHealth(slp_available=True, players_online=0, players_max=5),
        server_config=_cfg(tmp_path),
    )
    assert emitted[-1].data_state == PlayerDataState.LIVE_VERIFIED
    assert emitted[-1].online_count == 0

    # 2. Live SLP sample -> LIVE_VERIFIED with player list
    service.refresh(
        server_active=True,
        process_health=ServerProcessHealth(
            slp_available=True,
            players_online=1,
            players_max=5,
            players_sample=(("PlayerOne", "9fcfeca6-a915-30ca-b4d5-90473e8e3017"),),
        ),
        server_config=_cfg(tmp_path),
    )
    assert emitted[-1].data_state == PlayerDataState.LIVE_VERIFIED
    assert [p.name for p in emitted[-1].online_players] == ["PlayerOne"]

    # 3. hide-online-players=true -> LIVE_PARTIAL, suppresses both online_players and journal_sessions
    service.refresh(
        server_active=True,
        process_health=ServerProcessHealth(
            slp_available=True, players_online=1, players_max=5, players_sample=()
        ),
        server_config=_cfg(tmp_path, hide_online_players=True),
    )
    assert emitted[-1].data_state == PlayerDataState.LIVE_PARTIAL
    assert "hide-online-players" in emitted[-1].data_source_note
    assert emitted[-1].online_players == ()
    assert emitted[-1].journal_sessions == ()

    # 4. SLP unavailable while journal succeeds -> UNAVAILABLE (journal never promoted to live online_players)
    service.refresh(
        server_active=True,
        process_health=ServerProcessHealth(
            slp_available=False, slp_note="Localhost status ping timed out"
        ),
        server_config=_cfg(tmp_path),
    )
    assert emitted[-1].data_state == PlayerDataState.UNAVAILABLE
    assert emitted[-1].online_count is None
    assert emitted[-1].online_players == ()
    assert [p.name for p in emitted[-1].journal_sessions] == ["PlayerOne"]

    # 5. Both SLP and journal failed -> UNAVAILABLE
    def fake_run_fail(program, args, callback, timeout_ms=15000):
        callback(
            CommandResult(
                program,
                tuple(args),
                1,
                QProcess.ExitStatus.NormalExit,
                "",
                "journal unavailable",
            )
        )
        return True

    monkeypatch.setattr(service._runner, "run", fake_run_fail)
    service.refresh(
        server_active=True,
        process_health=ServerProcessHealth(
            slp_available=False, slp_note="Localhost status ping timed out"
        ),
        server_config=_cfg(tmp_path),
    )
    assert emitted[-1].data_state == PlayerDataState.UNAVAILABLE
    assert emitted[-1].online_players == ()
    assert emitted[-1].journal_sessions == ()

    # 6. Missing server directory -> UNAVAILABLE
    missing_service = PlayerInventoryService(server_dir=tmp_path / "missing-dir")
    missing_out: list[PlayerInventory] = []
    missing_service.inventory_received.connect(missing_out.append)
    missing_service.refresh(server_active=False)
    assert missing_out[0].directory_exists is False
    assert missing_out[0].data_state == PlayerDataState.UNAVAILABLE


def test_permission_denied_symlink_and_online_mode_ui_checks(tmp_path):
    # Symlink pointing to offline-utils-auth.json must be blocked as forbidden
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    secret = cfg_dir / "offline-utils-auth.json"
    secret.write_text('{"secret":"nope"}', encoding="utf-8")
    wl_link = tmp_path / "whitelist.json"
    wl_link.symlink_to(secret)
    state, items = _safe_read_json_list(wl_link)
    assert state == "forbidden"
    assert items == []

    # Permission-denied file returns unreadable cleanly (unless running as root)
    ops_file = tmp_path / "ops.json"
    ops_file.write_text("[]", encoding="utf-8")
    ops_file.chmod(0)
    try:
        ops_state, _ = _safe_read_json_list(ops_file)
        assert ops_state == "unreadable"
    finally:
        ops_file.chmod(0o644)

    # online-mode=true must not label Mojang UUIDs as offline mismatches in UI
    _app = QApplication.instance() or QApplication([])
    window = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "settings.json"),
        auto_start=False,
    )
    wl_link.unlink()
    wl_link.write_text(
        json.dumps([{"uuid": "11111111-2222-4333-8444-555555555555", "name": "Alice"}]),
        encoding="utf-8",
    )
    (tmp_path / "usercache.json").write_text(
        json.dumps([{"uuid": "11111111-2222-4333-8444-555555555555", "name": "Alice"}]),
        encoding="utf-8",
    )
    online_cfg = _cfg(tmp_path, online_mode=True, whitelist=True, enforce_whitelist=True)
    svc = PlayerInventoryService(server_dir=tmp_path)
    out: list[PlayerInventory] = []
    svc.inventory_received.connect(out.append)
    svc.refresh(server_active=False, server_config=online_cfg)

    window.update_server_config(online_cfg)
    window.update_players(out[0])
    assert window.players_page.whitelist_table.item(0, 2).text() == "N/A (online-mode=true)"
    assert window.players_page.cache_table.item(0, 3).text() == "N/A (online-mode=true)"
    assert window.overview_page.players_tile.value_label.text() == "0 (Offline)"

    # UNAVAILABLE state keeps Overview, Server, and Players aligned
    unavail = PlayerInventory(
        server_dir=str(tmp_path),
        directory_exists=True,
        data_state=PlayerDataState.UNAVAILABLE,
        state_label="Live Status Unavailable",
        data_source_note="Localhost status ping timed out",
    )
    window.update_players(unavail)
    assert window.overview_page.players_tile.value_label.text() == "Unavailable"
    assert window.players_page.online_badge.text() == "Live Status Unavailable"
    assert "timed out" in window.server_page.health_kv._values["players_note"].text()
    window.close()


def test_owner_identity_exact_casing_and_whitelist_warning(tmp_path):
    # Public default is unconfigured ("") with no hardcoded personal username; exact casing is preserved when configured
    default_cfg = AppSettings.from_mapping({})
    assert default_cfg.owner_minecraft_username == DEFAULT_OWNER_USERNAME == ""
    exact_cfg = AppSettings.from_mapping({"owner_minecraft_username": "PlayerOne"})
    assert exact_cfg.owner_minecraft_username == "PlayerOne"
    invalid_cfg = AppSettings.from_mapping({"owner_minecraft_username": "bad name!"})
    assert invalid_cfg.owner_minecraft_username == ""

    # Existing user configuration on disk must load intact without overwriting
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps({"owner_minecraft_username": "PlayerOne"}),
        encoding="utf-8",
    )
    loaded_mgr = SettingsManager(config_path=settings_path)
    assert loaded_mgr.load().owner_minecraft_username == "PlayerOne"
    assert json.loads(settings_path.read_text(encoding="utf-8"))["owner_minecraft_username"] == "PlayerOne"

    # Unconfigured default renders cleanly as unconfigured on PlayersPage
    _app = QApplication.instance() or QApplication([])
    unconfigured_win = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "empty-settings.json"),
        auto_start=False,
    )
    assert unconfigured_win.settings_page.owner_username_edit.text() == ""
    assert (
        evaluate_owner_identity("", (), (), (), _cfg(tmp_path)) is None
    )
    unconfigured_win.close()

    # Only lowercase playerone is in whitelist.json -> owner PlayerOne is NOT whitelisted
    wl_content = json.dumps([
        {"uuid": "f7116aa4-8aed-39e7-bc48-e34a1ea068bf", "name": "playerone"}
    ])
    (tmp_path / "whitelist.json").write_text(wl_content, encoding="utf-8")
    (tmp_path / "ops.json").write_text("[]", encoding="utf-8")
    (tmp_path / "usercache.json").write_text(
        json.dumps([
            {"uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017", "name": "PlayerOne"},
            {"uuid": "f7116aa4-8aed-39e7-bc48-e34a1ea068bf", "name": "playerone"},
        ]),
        encoding="utf-8",
    )

    svc = PlayerInventoryService(server_dir=tmp_path, owner_username="PlayerOne")
    out: list[PlayerInventory] = []
    svc.inventory_received.connect(out.append)
    svc.refresh(server_active=False, server_config=_cfg(tmp_path))

    inv = out[0]
    owner = inv.owner_identity
    assert owner is not None
    assert owner.confirmed_username == "PlayerOne"
    assert owner.expected_offline_uuid == "9fcfeca6-a915-30ca-b4d5-90473e8e3017"
    assert owner.whitelist_name_present is False
    assert owner.whitelist_uuid_present is False
    assert owner.ops_uuid_present is False
    assert owner.conflicting_whitelist_variants == ("playerone",)

    codes = {w.code: w for w in inv.identity_warnings}
    assert "owner_whitelist_case_conflict" in codes
    assert "prevent the owner from joining" in codes["owner_whitelist_case_conflict"].detail
    assert (tmp_path / "whitelist.json").read_text(encoding="utf-8") == wl_content

    # UI distinguishes owner-confirmed identity from disk identities
    window = MainWindow(
        settings_manager=loaded_mgr,
        auto_start=False,
    )
    window.update_server_config(_cfg(tmp_path))
    window.update_players(inv)
    assert "PlayerOne" in window.players_page.policy_kv._values["owner"].text()
    assert "9fcfeca6-a915-30ca-b4d5-90473e8e3017" in window.players_page.policy_kv._values["owner"].text()
    assert "NOT present" in window.players_page.policy_kv._values["owner_wl"].text()
    assert "playerone" in window.players_page.policy_kv._values["owner_wl"].text()
    assert "Not present" in window.players_page.policy_kv._values["owner_ops"].text()
    assert window.settings_page.owner_username_edit.text() == "PlayerOne"

    # Adding PlayerOne (in a temp fixture) matches exact UUID while keeping playerone separate
    (tmp_path / "whitelist.json").write_text(
        json.dumps([
            {"uuid": "f7116aa4-8aed-39e7-bc48-e34a1ea068bf", "name": "playerone"},
            {"uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017", "name": "PlayerOne"},
        ]),
        encoding="utf-8",
    )
    (tmp_path / "ops.json").write_text(
        json.dumps([
            {"uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017", "name": "PlayerOne", "level": 4, "bypassesPlayerLimit": False}
        ]),
        encoding="utf-8",
    )
    svc.refresh(server_active=False, server_config=_cfg(tmp_path, whitelist=True, enforce_whitelist=True))
    inv_ok = out[-1]
    assert inv_ok.owner_identity.whitelist_uuid_present is True
    assert inv_ok.owner_identity.ops_uuid_present is True
    assert inv_ok.owner_identity.conflicting_whitelist_variants == ("playerone",)
    assert "owner_whitelist_case_conflict" not in {w.code for w in inv_ok.identity_warnings}

    # Lowercase-only evaluation proves evaluate_owner_identity is strictly case-sensitive
    wrong_case_status = evaluate_owner_identity(
        "PlayerOne",
        inv.whitelist,
        (),
        (),
        _cfg(tmp_path),
    )
    assert wrong_case_status is not None
    assert wrong_case_status.whitelist_uuid_present is False
    window.close()


def test_players_page_and_window_integration(tmp_path):
    _app = QApplication.instance() or QApplication([])
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)

    (tmp_path / "whitelist.json").write_text(
        json.dumps([{"uuid": "f7116aa4-8aed-39e7-bc48-e34a1ea068bf", "name": "playerone"}]),
        encoding="utf-8",
    )
    (tmp_path / "ops.json").write_text(
        json.dumps([{"uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017", "name": "PlayerOne", "level": 4, "bypassesPlayerLimit": False}]),
        encoding="utf-8",
    )
    (tmp_path / "usercache.json").write_text(
        json.dumps([{"uuid": "9fcfeca6-a915-30ca-b4d5-90473e8e3017", "name": "PlayerOne", "expiresOn": "2027-01-11 21:36:00 +0000"}]),
        encoding="utf-8",
    )

    service = PlayerInventoryService(server_dir=tmp_path)
    collected: list[PlayerInventory] = []
    service.inventory_received.connect(collected.append)
    cfg = _cfg(tmp_path)
    service.refresh(server_active=False, server_config=cfg)

    window.update_server_config(cfg)
    window.update_players(collected[0])

    assert window.players_page.online_badge.text() == "Offline (Cached Files)"
    assert window.players_page.whitelist_table.rowCount() == 1
    assert window.players_page.ops_table.rowCount() == 1
    assert window.players_page.cache_table.rowCount() == 1
    assert window.players_page.warnings_table.rowCount() >= 1
    assert window.players_page.identity_banner.isHidden() is False
    assert window.players_page.auth_banner.isHidden() is False
    assert "whitelisted" in window.server_page.safety_kv._values["access_summary"].text()
    assert window.overview_page.players_tile.value_label.text() == "0 (Offline)"

    # Navigate via sidebar button to Players page
    btn = window.sidebar.button_for("players")
    assert btn is not None
    btn.click()
    assert window.stack.currentWidget() is window.players_page

    window.close()
