import json

from leoworld_control_center.core.server_diagnostics import (
    ServerDiagnosticsService,
    build_slp_status_request,
    decode_varint,
    encode_varint,
    parse_ps_output,
    parse_slp_response,
)
from leoworld_control_center.models.server_status import (
    ServerProcessHealth,
    ServerStatus,
    format_duration_seconds,
    parse_systemd_uint,
)


def test_parse_systemd_uint_handles_sentinels():
    assert parse_systemd_uint("1084891136") == 1084891136
    assert parse_systemd_uint("0") == 0
    assert parse_systemd_uint("[not set]") is None
    assert parse_systemd_uint("18446744073709551615") is None
    assert parse_systemd_uint("") is None
    assert parse_systemd_uint("invalid") is None


def test_format_duration_seconds():
    assert format_duration_seconds(None) == "—"
    assert format_duration_seconds(45) == "45s"
    assert format_duration_seconds(3665) == "1h 1m 5s"
    assert format_duration_seconds(90061) == "1d 1h 1m 1s"


def test_server_status_parses_cgroup_metrics():
    status = ServerStatus.from_properties(
        {
            "ActiveState": "active",
            "SubState": "running",
            "MainPID": "95506",
            "MemoryCurrent": "1084891136",
            "MemoryPeak": "1090916352",
            "CPUUsageNSec": "88198112000",
            "TasksCurrent": "39",
            "NRestarts": "0",
        }
    )
    assert status.numeric_pid == 95506
    assert status.memory_current_bytes == 1084891136
    assert status.memory_peak_bytes == 1090916352
    assert status.tasks_current == 39
    assert status.n_restarts == 0
    assert abs(status.cpu_time_seconds - 88.198112) < 1e-5


def test_parse_ps_output():
    raw = "  95506 java     Ssl   1.7  6.7 1086928  5093   39\n"
    parsed = parse_ps_output(raw)
    assert parsed["pid"] == 95506
    assert parsed["process_name"] == "java"
    assert parsed["is_java"] is True
    assert parsed["proc_state"] == "Ssl"
    assert parsed["cpu_percent"] == 1.7
    assert parsed["mem_percent"] == 6.7
    assert parsed["rss_bytes"] == 1086928 * 1024
    assert parsed["uptime_seconds"] == 5093
    assert parsed["threads"] == 39

    assert parse_ps_output("") == {}


def test_slp_request_and_response_parsing():
    req = build_slp_status_request("127.0.0.1", 25565)
    assert req.endswith(b"\x01\x00")
    pkt_len, offset = decode_varint(req, 0)
    assert pkt_len > 0 and offset > 0

    payload_obj = {
        "version": {"name": "26.4", "protocol": 778},
        "players": {"max": 5, "online": 2},
        "description": {"text": "LeoWorld 26.4"},
    }
    json_bytes = json.dumps(payload_obj).encode("utf-8")
    inner = b"\x00" + encode_varint(len(json_bytes)) + json_bytes
    frame = encode_varint(len(inner)) + inner

    # Incomplete packet returns None
    assert parse_slp_response(frame[:-3]) is None

    parsed = parse_slp_response(frame)
    assert parsed == {
        "players_online": 2,
        "players_max": 5,
        "slp_version": "26.4",
        "slp_motd": "LeoWorld 26.4",
    }

    assert parse_slp_response(b"") is None


def test_server_diagnostics_inactive_emits_without_spawning(qapp):
    svc = ServerDiagnosticsService()
    results: list[ServerProcessHealth] = []
    svc.diagnostics_received.connect(results.append)

    assert svc.refresh(main_pid=None, is_active=False) is True
    assert len(results) == 1
    assert results[0].slp_available is False
    assert "not active" in results[0].slp_note.lower()
    assert svc.has_running_processes is False
    svc.cleanup()
