from leoworld_control_center.core.server_config import (
    OFFLINE_MODE_WARNING,
    ServerConfigInfo,
    parse_server_properties,
    read_server_config,
)
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.ui.main_window import MainWindow


def test_parse_server_properties_allowlists_keys_only():
    raw = (
        "#Minecraft server properties\n"
        "server-ip=127.0.0.1\n"
        "server-port=25565\n"
        "online-mode=false\n"
        "max-players=5\n"
        "rcon.password=should-never-be-parsed\n"
    )
    parsed = parse_server_properties(raw)
    assert parsed == {
        "server-ip": "127.0.0.1",
        "server-port": "25565",
        "online-mode": "false",
        "max-players": "5",
    }
    assert "rcon.password" not in parsed


def test_read_server_config_reads_offline_mode_safely(tmp_path):
    (tmp_path / "server.properties").write_text(
        "server-ip=127.0.0.1\nserver-port=25565\nonline-mode=false\nwhite-list=false\n",
        encoding="utf-8",
    )
    cfg = read_server_config(tmp_path)
    assert cfg.exists is True
    assert cfg.server_ip == "127.0.0.1"
    assert cfg.online_mode is False
    assert cfg.whitelist is False


def test_offline_mode_warning_shown_and_distinguishes_tailscale(tmp_path):
    window = MainWindow(
        settings_manager=SettingsManager(config_path=tmp_path / "settings.json"),
        auto_start=False,
    )

    offline_cfg = ServerConfigInfo(
        server_dir=str(tmp_path),
        properties_path=str(tmp_path / "server.properties"),
        exists=True,
        server_ip="127.0.0.1",
        server_port="25565",
        online_mode=False,
        max_players="5",
        whitelist=False,
    )
    window.update_server_config(offline_cfg)

    assert window.overview_page.auth_banner.isHidden() is False
    assert window.server_page.auth_banner.isHidden() is False
    assert window.network_page.auth_banner.isHidden() is False
    assert "Mojang/Microsoft" in window.server_page.auth_banner.label.text()
    assert "Tailscale" in OFFLINE_MODE_WARNING

    online_cfg = ServerConfigInfo(
        server_dir=str(tmp_path),
        properties_path=str(tmp_path / "server.properties"),
        exists=True,
        server_ip="127.0.0.1",
        server_port="25565",
        online_mode=True,
        max_players="5",
        whitelist=True,
    )
    window.update_server_config(online_cfg)

    assert window.overview_page.auth_banner.isHidden() is True
    assert window.server_page.auth_banner.isHidden() is True
    assert window.network_page.auth_banner.isHidden() is True
    window.close()
