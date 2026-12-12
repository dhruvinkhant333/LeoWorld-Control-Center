from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication

from leoworld_control_center.core.network import (
    NetworkService,
    parse_firewalld_ports,
    parse_tailscale_serve_status,
    port_allowed_by_firewalld,
    target_matches_local_port,
)
from leoworld_control_center.core.process import CommandResult
from leoworld_control_center.core.remote_access import assess_remote_access
from leoworld_control_center.core.server_config import ServerConfigInfo
from leoworld_control_center.core.settings import SettingsManager
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessState,
    TailscalePeer,
    TailscaleServeStatus,
)
from leoworld_control_center.ui.main_window import MainWindow


def _base_network(**overrides) -> NetworkStatus:
    defaults = dict(
        tailscale_installed=True,
        tailscale_running=True,
        tailscale_version="1.106.4",
        backend_state="Running",
        tun_active=True,
        self_hostname="mc-host",
        self_dns_name="mc-host.example.ts.net",
        self_os="linux",
        tailscale_ips=("100.64.0.10", "fd00::10"),
        online=True,
        relay="derp-2",
        peers=(),
        server_listening=True,
        server_bind_addresses=("127.0.0.1:25565",),
        server_port=25565,
        serve_status=TailscaleServeStatus(
            inspected=True,
            configured=False,
            summary="Not configured",
        ),
        tailscale_serve_configured=False,
        tailscale_serve_summary="Not configured",
        firewall_state="running",
        firewall_zone_summary="FedoraWorkstation (eth0)",
        firewall_open_ports=("1025-65535/tcp", "1025-65535/udp"),
    )
    defaults.update(overrides)
    return NetworkStatus(**defaults)


def _base_config(**overrides) -> ServerConfigInfo:
    defaults = dict(
        server_dir="/tmp/server",
        properties_path="/tmp/server/server.properties",
        exists=True,
        server_ip="127.0.0.1",
        server_port="25565",
        online_mode=False,
        max_players="5",
        whitelist=False,
        enforce_whitelist=False,
        enable_status=True,
    )
    defaults.update(overrides)
    return ServerConfigInfo(**defaults)


def test_parse_tailscale_serve_empty_and_unconfigured():
    for raw in ("", "   ", "{}"):
        parsed = parse_tailscale_serve_status(raw)
        assert parsed.inspected is True
        assert parsed.configured is False
        assert parsed.funnel_enabled is False
        assert parsed.tcp_endpoints == ()
        assert parsed.parse_error == ""
        assert parsed.summary == "Not configured"


def test_parse_tailscale_serve_valid_tcp_without_allow_funnel():
    raw = """
    {
      "TCP": {
        "25565": {
          "TCPForward": "tcp://127.0.0.1:25565"
        }
      }
    }
    """
    parsed = parse_tailscale_serve_status(raw)
    assert parsed.configured is True
    assert parsed.funnel_enabled is False
    assert len(parsed.tcp_endpoints) == 1
    ep = parsed.tcp_endpoints[0]
    assert ep.protocol == "tcp"
    assert ep.listen_port == 25565
    assert ep.backend_target == "tcp://127.0.0.1:25565"
    assert ep.targets_localhost_minecraft is True
    assert ep.funnel_enabled is False


def test_parse_tailscale_serve_false_allow_funnel_is_safe():
    raw = """
    {
      "TCP": {
        "25565": {
          "TCPForward": "127.0.0.1:25565"
        }
      },
      "AllowFunnel": {
        "mc-host.example.ts.net:25565": false
      }
    }
    """
    parsed = parse_tailscale_serve_status(raw)
    assert parsed.configured is True
    assert parsed.funnel_enabled is False
    assert parsed.funnel_targets == ()
    assert parsed.tcp_endpoints[0].targets_localhost_minecraft is True
    assert parsed.tcp_endpoints[0].funnel_enabled is False


def test_parse_tailscale_serve_funnel_enabled_detected():
    raw = """
    {
      "TCP": {
        "443": {
          "TCPForward": "tcp://127.0.0.1:25565"
        }
      },
      "AllowFunnel": {
        "mc-host.example.ts.net:443": true
      }
    }
    """
    parsed = parse_tailscale_serve_status(raw)
    assert parsed.configured is True
    assert parsed.funnel_enabled is True
    assert parsed.funnel_targets == ("mc-host.example.ts.net:443",)
    assert parsed.tcp_endpoints[0].funnel_enabled is True


def test_parse_tailscale_serve_malformed_and_unexpected_json():
    malformed = parse_tailscale_serve_status("{not-json")
    assert malformed.inspected is True
    assert malformed.configured is None
    assert malformed.parse_error

    non_dict = parse_tailscale_serve_status('["unexpected"]')
    assert non_dict.inspected is True
    assert non_dict.configured is None
    assert non_dict.parse_error


def test_parse_tailscale_serve_missing_backend_target():
    raw = '{"TCP": {"25565": {}}}'
    parsed = parse_tailscale_serve_status(raw)
    assert parsed.configured is True
    assert len(parsed.tcp_endpoints) == 1
    ep = parsed.tcp_endpoints[0]
    assert ep.listen_port == 25565
    assert ep.backend_target == ""
    assert ep.targets_localhost_minecraft is False
    assert "missing target" in parsed.summary.lower()


def test_parse_tailscale_serve_alternate_port():
    raw = '{"TCP": {"25566": {"TCPForward": "tcp://127.0.0.1:25565"}}}'
    parsed = parse_tailscale_serve_status(raw)
    assert parsed.configured is True
    ep = parsed.tcp_endpoints[0]
    assert ep.listen_port == 25566
    assert ep.targets_localhost_minecraft is True


def test_target_matches_local_port_variants():
    assert target_matches_local_port("tcp://127.0.0.1:25565", 25565) is True
    assert target_matches_local_port("localhost:25565", 25565) is True
    assert target_matches_local_port("tcp://[::1]:25565", 25565) is True
    assert target_matches_local_port("tcp://192.168.1.5:25565", 25565) is False
    assert target_matches_local_port("tcp://127.0.0.1:8080", 25565) is False
    assert target_matches_local_port("", 25565) is False


def test_firewalld_port_parsing_and_range_matching():
    ports = parse_firewalld_ports("1025-65535/tcp 1025-65535/udp")
    assert ports == ("1025-65535/tcp", "1025-65535/udp")
    assert port_allowed_by_firewalld(25565, ports, "tcp") is True
    assert port_allowed_by_firewalld(22, ports, "tcp") is False


def test_assess_local_only_baseline_with_zero_peers():
    net = _base_network(peers=())
    assessment = assess_remote_access(net, _base_config())

    assert assessment.state == RemoteAccessState.LOCAL_ONLY
    assert assessment.severity == "info"
    assert assessment.is_localhost_only is True
    assert assessment.dangerous_bind_detected is False
    assert assessment.public_exposure_detected is False
    assert assessment.lan_exposure_risk is False
    assert assessment.tailnet_endpoint == ""
    assert assessment.total_peer_count == 0
    assert "0 other tailnet devices" in assessment.tailnet_availability
    assert "serve is not configured" in assessment.explanation.lower()
    assert "isolated from lan" in assessment.firewall_posture.lower()


def test_assess_private_tailnet_configured_and_alternate_port():
    serve_25565 = parse_tailscale_serve_status(
        '{"TCP": {"25565": {"TCPForward": "tcp://127.0.0.1:25565"}}}'
    )
    net = _base_network(
        serve_status=serve_25565,
        tailscale_serve_configured=True,
        peers=(
            TailscalePeer(
                hostname="laptop",
                dns_name="laptop.example.ts.net",
                os_name="linux",
                tailscale_ips=("100.64.0.11",),
                online=True,
            ),
        ),
    )
    assessment = assess_remote_access(net, _base_config())
    assert assessment.state == RemoteAccessState.PRIVATE_TAILNET_CONFIGURED
    assert assessment.severity == "success"
    assert assessment.tailnet_endpoint == "mc-host.example.ts.net:25565"
    assert "100.64.0.10:25565" in assessment.tailnet_endpoint_ips
    assert assessment.is_tested_reachable is False
    assert assessment.online_peer_count == 1
    assert "unverified" in assessment.backup_guard_note.lower()

    # Alternate port 25566 -> 127.0.0.1:25565 with zero peers
    serve_25566 = parse_tailscale_serve_status(
        '{"TCP": {"25566": {"TCPForward": "tcp://127.0.0.1:25565"}}}'
    )
    alt_assessment = assess_remote_access(
        _base_network(serve_status=serve_25566, tailscale_serve_configured=True),
        _base_config(),
    )
    assert alt_assessment.state == RemoteAccessState.PRIVATE_TAILNET_CONFIGURED
    assert alt_assessment.tailnet_endpoint == "mc-host.example.ts.net:25566"
    assert "25566" in alt_assessment.headline
    assert "0" in alt_assessment.explanation
    assert "alternate port" in alt_assessment.backup_guard_note.lower()


def test_assess_funnel_public_exposure_overrides_normal_state():
    serve_funnel = parse_tailscale_serve_status(
        '{"TCP": {"443": {"TCPForward": "tcp://127.0.0.1:25565"}}, '
        '"AllowFunnel": {"mc-host.example.ts.net:443": true}}'
    )
    assessment = assess_remote_access(
        _base_network(serve_status=serve_funnel, tailscale_serve_configured=True),
        _base_config(),
    )
    assert assessment.state == RemoteAccessState.PUBLIC_EXPOSURE_DETECTED
    assert assessment.severity == "danger"
    assert assessment.public_exposure_detected is True
    assert assessment.tailnet_endpoint == ""
    assert "funnel" in assessment.public_exposure_status.lower()


def test_assess_wildcard_and_lan_bind_detection():
    for wildcard in ("0.0.0.0:25565", "[::]:25565", "*:25565"):
        net = _base_network(server_bind_addresses=(wildcard,))
        assessment = assess_remote_access(net, _base_config())
        assert assessment.state == RemoteAccessState.POTENTIAL_LAN_EXPOSURE
        assert assessment.severity == "danger"
        assert assessment.dangerous_bind_detected is True
        assert assessment.lan_exposure_risk is True
        assert assessment.is_localhost_only is False
        assert wildcard in assessment.dangerous_bind_addresses

    # Config-only wildcard when stopped
    stopped_net = _base_network(server_listening=False, server_bind_addresses=())
    cfg_wildcard = _base_config(server_ip="")
    assessment_cfg = assess_remote_access(stopped_net, cfg_wildcard)
    assert assessment_cfg.state == RemoteAccessState.POTENTIAL_LAN_EXPOSURE
    assert assessment_cfg.severity == "warning"
    assert assessment_cfg.dangerous_bind_detected is True


def test_assess_missing_tailscale_and_missing_serve_target():
    missing_ts = _base_network(
        tailscale_installed=False,
        tailscale_running=False,
        tailscale_version="unavailable",
        backend_state="not installed",
        tailscale_ips=(),
        self_dns_name="",
        serve_status=TailscaleServeStatus(inspected=False, configured=None),
        tailscale_serve_configured=None,
    )
    res_missing = assess_remote_access(missing_ts, _base_config())
    assert res_missing.state == RemoteAccessState.REMOTE_UNAVAILABLE
    assert res_missing.tailnet_endpoint == ""
    assert res_missing.is_localhost_only is True

    serve_no_target = parse_tailscale_serve_status('{"TCP": {"25565": {}}}')
    res_no_target = assess_remote_access(
        _base_network(serve_status=serve_no_target, tailscale_serve_configured=True),
        _base_config(),
    )
    assert res_no_target.state == RemoteAccessState.REMOTE_UNAVAILABLE
    assert res_no_target.tailnet_endpoint == ""
    assert "missing" in res_no_target.headline.lower()


def test_assess_incomplete_and_timeout_states():
    # ss failed -> server_listening=None
    ss_failed = _base_network(server_listening=None, server_bind_addresses=())
    assert (
        assess_remote_access(ss_failed, _base_config()).state
        == RemoteAccessState.UNKNOWN_INCOMPLETE
    )

    # Malformed serve JSON
    bad_serve = parse_tailscale_serve_status("{bad")
    assert (
        assess_remote_access(
            _base_network(serve_status=bad_serve, tailscale_serve_configured=None),
            _base_config(),
        ).state
        == RemoteAccessState.UNKNOWN_INCOMPLETE
    )

    # Tailscale command timeout
    ts_timeout = _base_network(
        tailscale_installed=False,
        tailscale_running=False,
        tailscale_check_failed=True,
        backend_state="unavailable",
        serve_status=TailscaleServeStatus(inspected=False, configured=None),
    )
    assert (
        assess_remote_access(ts_timeout, _base_config()).state
        == RemoteAccessState.UNKNOWN_INCOMPLETE
    )


def test_network_service_runs_readonly_commands_only_and_handles_failures(monkeypatch):
    service = NetworkService()
    recorded_calls: list[tuple[str, list[str]]] = []
    emitted: list[NetworkStatus] = []
    service.network_received.connect(emitted.append)

    def fake_run(program, args, callback, timeout_ms=15000):
        recorded_calls.append((program, list(args)))
        if program == "tailscale" and args == ["version"]:
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    0,
                    QProcess.ExitStatus.NormalExit,
                    "1.106.4\n",
                    "",
                )
            )
        elif program == "tailscale" and args == ["status", "--json"]:
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    0,
                    QProcess.ExitStatus.NormalExit,
                    '{"BackendState":"Running","TUN":true,"TailscaleIPs":["100.64.0.10"],"Self":{"HostName":"mc-host","DNSName":"mc-host.example.ts.net.","OS":"linux","Online":true}}',
                    "",
                )
            )
        elif program == "tailscale" and args == ["serve", "status", "--json"]:
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    -1,
                    QProcess.ExitStatus.CrashExit,
                    "",
                    "Command timed out after 15 seconds.",
                    timed_out=True,
                )
            )
        elif program == "ss":
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    0,
                    QProcess.ExitStatus.NormalExit,
                    "LISTEN 0 4096 [::ffff:127.0.0.1]:25565 *:*\n",
                    "",
                )
            )
        elif program == "firewall-cmd":
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    0,
                    QProcess.ExitStatus.NormalExit,
                    "FedoraWorkstation\n  interfaces: eth0\n"
                    if args == ["--get-active-zones"]
                    else "1025-65535/tcp 1025-65535/udp\n",
                    "",
                )
            )
        return True

    monkeypatch.setattr(service._runner, "run", fake_run)
    assert service.refresh() is True
    assert len(emitted) == 1

    # Strictly verify no mutating tailscale/firewall/systemctl commands are ever requested.
    for prog, args in recorded_calls:
        assert prog in {"tailscale", "ss", "firewall-cmd"}
        if prog == "tailscale":
            assert args in (
                ["version"],
                ["status", "--json"],
                ["serve", "status", "--json"],
            )
        if prog == "firewall-cmd":
            assert args in (["--get-active-zones"], ["--list-ports"])

    net = emitted[0]
    assert net.firewall_open_ports == ("1025-65535/tcp", "1025-65535/udp")
    assert net.serve_status.inspected is False
    assert net.serve_status.configured is None
    assert "timed out" in net.error.lower()

    assessment = assess_remote_access(net, _base_config())
    assert assessment.state == RemoteAccessState.UNKNOWN_INCOMPLETE


def test_network_service_missing_tailscale_binary(monkeypatch):
    service = NetworkService()
    emitted: list[NetworkStatus] = []
    service.network_received.connect(emitted.append)

    def fake_run(program, args, callback, timeout_ms=15000):
        if program == "tailscale" and args == ["version"]:
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    -1,
                    QProcess.ExitStatus.CrashExit,
                    "",
                    "No such file or directory",
                    startup_error="No such file or directory",
                )
            )
        elif program == "tailscale":
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    -1,
                    QProcess.ExitStatus.CrashExit,
                    "",
                    "No such file or directory",
                    startup_error="No such file or directory",
                )
            )
        elif program == "ss":
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    0,
                    QProcess.ExitStatus.NormalExit,
                    "LISTEN 0 4096 127.0.0.1:25565 *:*\n",
                    "",
                )
            )
        else:
            callback(
                CommandResult(
                    program,
                    tuple(args),
                    0,
                    QProcess.ExitStatus.NormalExit,
                    "",
                    "",
                )
            )
        return True

    monkeypatch.setattr(service._runner, "run", fake_run)
    service.refresh()

    net = emitted[0]
    assert net.tailscale_installed is False
    assert net.tailscale_check_failed is False
    assessment = assess_remote_access(net, _base_config())
    assert assessment.state == RemoteAccessState.REMOTE_UNAVAILABLE


def test_ui_network_and_overview_pages_render_remote_access_states(tmp_path):
    _app = QApplication.instance() or QApplication([])
    settings_mgr = SettingsManager(config_path=tmp_path / "settings.json")
    window = MainWindow(settings_manager=settings_mgr, auto_start=False)

    cfg = _base_config()
    window.update_server_config(cfg)

    # 1. Local-only state: no alarming exposure banner, copy button hidden
    local_net = _base_network()
    window.update_network(local_net)
    assert window.network_page.remote_badge.text() == "Local-Only"
    assert window.network_page.exposure_banner.isHidden() is True
    assert window.network_page.copy_endpoint_button.isEnabled() is False
    assert window.network_page.serve_table.isHidden() is True
    assert window.overview_page.network_badge.text() == "Local-Only"

    # 2. Private tailnet configured: endpoint shown and copyable
    serve_ok = parse_tailscale_serve_status(
        '{"TCP": {"25565": {"TCPForward": "tcp://127.0.0.1:25565"}}}'
    )
    window.update_network(
        _base_network(serve_status=serve_ok, tailscale_serve_configured=True)
    )
    assert window.network_page.remote_badge.text() == "Private Tailnet Configured"
    assert window.network_page.exposure_banner.isHidden() is True
    assert window.network_page.copy_endpoint_button.isEnabled() is True
    assert window.network_page.serve_table.isHidden() is False
    assert window.network_page.serve_table.rowCount() == 1
    assert window.overview_page.network_badge.text() == "Tailnet Ready"

    window.network_page.copy_endpoint_button.click()
    assert QApplication.clipboard().text() == "mc-host.example.ts.net:25565"

    # 3. Funnel public exposure: prominent danger banner, copy disabled
    serve_funnel = parse_tailscale_serve_status(
        '{"TCP": {"443": {"TCPForward": "tcp://127.0.0.1:25565"}}, '
        '"AllowFunnel": {"mc-host.example.ts.net:443": true}}'
    )
    window.update_network(
        _base_network(serve_status=serve_funnel, tailscale_serve_configured=True)
    )
    assert window.network_page.remote_badge.text() == "Public Exposure Detected"
    assert window.network_page.exposure_banner.isHidden() is False
    assert window.network_page.copy_endpoint_button.isEnabled() is False
    assert window.overview_page.network_badge.text() == "Public Risk"

    # 4. Wildcard bind -> Potential LAN Exposure
    window.update_network(
        _base_network(server_bind_addresses=("0.0.0.0:25565",))
    )
    assert window.network_page.remote_badge.text() == "Potential LAN Exposure"
    assert window.network_page.exposure_banner.isHidden() is False
    assert window.overview_page.network_badge.text() == "LAN Risk"

    window.close()
