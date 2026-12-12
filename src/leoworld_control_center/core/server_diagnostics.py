import json
import struct

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QTcpSocket

from leoworld_control_center.core.process import AsyncCommandRunner, CommandResult
from leoworld_control_center.models.server_status import ServerProcessHealth

SLP_TIMEOUT_MS = 1500
SLP_PROTOCOL_VERSION = 767


def encode_varint(value: int) -> bytes:
    """Encode a non-negative integer in Minecraft VarInt format."""
    out = bytearray()
    n = value & 0xFFFFFFFF
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out)


def decode_varint(data: bytes, offset: int = 0) -> tuple[int, int]:
    """Decode a Minecraft VarInt from bytes starting at offset -> (value, next_offset)."""
    num = 0
    pos = offset
    for shift in (0, 7, 14, 21, 28):
        if pos >= len(data):
            raise EOFError("Incomplete VarInt")
        byte = data[pos]
        pos += 1
        num |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return num, pos
    raise ValueError("VarInt exceeds 5 bytes")


def build_slp_status_request(
    host: str = "127.0.0.1", port: int = 25565
) -> bytes:
    """Build a read-only Minecraft Server List Ping (SLP) status request packet."""
    host_bytes = host.encode("utf-8")
    handshake = (
        b"\x00"
        + encode_varint(SLP_PROTOCOL_VERSION)
        + encode_varint(len(host_bytes))
        + host_bytes
        + struct.pack(">H", port)
        + b"\x01"
    )
    return encode_varint(len(handshake)) + handshake + b"\x01\x00"


def _extract_motd(desc: object) -> str:
    if isinstance(desc, str):
        return desc.strip()
    if isinstance(desc, dict):
        text = str(desc.get("text", "") or "")
        extra = desc.get("extra")
        if isinstance(extra, list):
            text += "".join(
                str(part.get("text", "") if isinstance(part, dict) else part)
                for part in extra
            )
        return text.strip()
    return ""


def parse_slp_response(payload: bytes) -> dict[str, object] | None:
    """Parse a Minecraft SLP status response frame if complete, else return None."""
    if not payload:
        return None

    try:
        pkt_len, offset = decode_varint(payload, 0)
        if len(payload) < offset + pkt_len:
            return None
        pkt_id, offset = decode_varint(payload, offset)
        if pkt_id != 0:
            return None
        json_len, offset = decode_varint(payload, offset)
        if len(payload) < offset + json_len:
            return None
        raw_json = payload[offset : offset + json_len].decode(
            "utf-8", errors="replace"
        )
        data = json.loads(raw_json)
    except (EOFError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    players = data.get("players") if isinstance(data.get("players"), dict) else {}
    version = data.get("version") if isinstance(data.get("version"), dict) else {}

    online = players.get("online")
    max_p = players.get("max")
    result: dict[str, object] = {
        "players_online": int(online) if isinstance(online, int) else None,
        "players_max": int(max_p) if isinstance(max_p, int) else None,
        "slp_version": str(version.get("name", "") or ""),
        "slp_motd": _extract_motd(data.get("description")),
    }
    raw_sample = players.get("sample")
    if isinstance(raw_sample, list):
        sample: list[tuple[str, str]] = []
        for entry in raw_sample[:64]:
            if isinstance(entry, dict):
                name = str(entry.get("name", "") or "").strip()
                uid = str(entry.get("id", "") or "").strip()
                if name:
                    sample.append((name, uid))
        result["players_sample"] = tuple(sample)

    return result


def parse_ps_output(output: str) -> dict[str, object]:
    """Parse `ps -p <pid> -o pid=,comm=,stat=,%cpu=,%mem=,rss=,etimes=,nlwp=`."""
    for raw_line in output.splitlines():
        parts = raw_line.strip().split(None, 7)
        if len(parts) < 8:
            continue
        pid_s, comm, stat, cpu_s, mem_s, rss_s, etimes_s, nlwp_s = parts
        try:
            pid = int(pid_s)
            cpu_pct = float(cpu_s)
            mem_pct = float(mem_s)
            rss_bytes = int(rss_s) * 1024
            uptime_sec = int(etimes_s)
            threads = int(nlwp_s)
        except ValueError:
            continue
        return {
            "pid": pid,
            "process_name": comm,
            "is_java": comm == "java",
            "proc_state": stat,
            "cpu_percent": cpu_pct,
            "mem_percent": mem_pct,
            "rss_bytes": rss_bytes,
            "uptime_seconds": uptime_sec,
            "threads": threads,
        }
    return {}


class ServerDiagnosticsService(QObject):
    """Read-only Java process health and localhost SLP player count inspector."""

    diagnostics_received = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._runner = AsyncCommandRunner(self)
        self._in_flight = False
        self._active_socket: QTcpSocket | None = None

    @property
    def has_running_processes(self) -> bool:
        return self._runner.has_running_processes

    def refresh(
        self,
        main_pid: int | None,
        is_active: bool,
        port: int = 25565,
        enable_status: bool | None = True,
    ) -> bool:
        if self._in_flight:
            return False

        if not is_active or not main_pid or main_pid <= 0:
            self.diagnostics_received.emit(
                ServerProcessHealth(
                    slp_available=False if not is_active else None,
                    slp_note=(
                        "Server is not active."
                        if not is_active
                        else "Process ID unavailable."
                    ),
                )
            )
            return True

        self._in_flight = True
        should_slp = enable_status is not False
        state: dict[str, object] = {
            "ps": {},
            "slp": None,
            "slp_done": not should_slp,
            "ps_done": False,
            "slp_note": (
                "Status query disabled in server.properties (enable-status=false)."
                if not should_slp
                else ""
            ),
        }

        def maybe_finish() -> None:
            if not (state["ps_done"] and state["slp_done"]):
                return
            self._in_flight = False
            ps_data: dict[str, object] = state["ps"]  # type: ignore[assignment]
            slp_data = state["slp"]
            slp_avail = bool(slp_data is not None)
            health = ServerProcessHealth(
                pid=ps_data.get("pid", main_pid),  # type: ignore[arg-type]
                process_name=str(ps_data.get("process_name", "")),
                is_java=bool(ps_data.get("is_java", False)),
                cpu_percent=ps_data.get("cpu_percent"),  # type: ignore[arg-type]
                mem_percent=ps_data.get("mem_percent"),  # type: ignore[arg-type]
                rss_bytes=ps_data.get("rss_bytes"),  # type: ignore[arg-type]
                uptime_seconds=ps_data.get("uptime_seconds"),  # type: ignore[arg-type]
                threads=ps_data.get("threads"),  # type: ignore[arg-type]
                proc_state=str(ps_data.get("proc_state", "")),
                players_online=(
                    slp_data.get("players_online")
                    if isinstance(slp_data, dict)
                    else None
                ),
                players_max=(
                    slp_data.get("players_max")
                    if isinstance(slp_data, dict)
                    else None
                ),
                slp_version=(
                    str(slp_data.get("slp_version", ""))
                    if isinstance(slp_data, dict)
                    else ""
                ),
                slp_motd=(
                    str(slp_data.get("slp_motd", ""))
                    if isinstance(slp_data, dict)
                    else ""
                ),
                slp_available=slp_avail if should_slp else False,
                slp_note=str(state["slp_note"] or ""),
                players_sample=(
                    slp_data.get("players_sample", ())
                    if isinstance(slp_data, dict)
                    else ()
                ),  # type: ignore[arg-type]
            )
            self.diagnostics_received.emit(health)

        def on_ps(res: CommandResult) -> None:
            if res.succeeded:
                state["ps"] = parse_ps_output(res.stdout)
            state["ps_done"] = True
            maybe_finish()

        self._runner.run(
            "ps",
            [
                "-p",
                str(main_pid),
                "-o",
                "pid=,comm=,stat=,%cpu=,%mem=,rss=,etimes=,nlwp=",
            ],
            on_ps,
        )

        if should_slp:
            self._query_localhost_slp(port, state, maybe_finish)

        return True

    def _query_localhost_slp(
        self,
        port: int,
        state: dict[str, object],
        on_done,
    ) -> None:
        socket = QTcpSocket(self)
        self._active_socket = socket
        timeout = QTimer(socket)
        timeout.setSingleShot(True)
        buffer = bytearray()
        finished = False

        def finish_slp(parsed: dict[str, object] | None, note: str = "") -> None:
            nonlocal finished
            if finished:
                return
            finished = True
            timeout.stop()
            if self._active_socket is socket:
                self._active_socket = None
            socket.abort()
            socket.deleteLater()
            state["slp"] = parsed
            state["slp_note"] = note
            state["slp_done"] = True
            on_done()

        def on_connected() -> None:
            socket.write(build_slp_status_request("127.0.0.1", port))

        def on_ready_read() -> None:
            buffer.extend(bytes(socket.readAll()))
            parsed = parse_slp_response(bytes(buffer))
            if parsed is not None:
                finish_slp(parsed, "Verified via localhost status ping")
            elif len(buffer) > 65536:
                finish_slp(None, "Status response exceeded safe limit")

        def on_error(_err: QAbstractSocket.SocketError) -> None:
            finish_slp(None, "Localhost status ping unavailable")

        def on_disconnected() -> None:
            if not finished:
                parsed = parse_slp_response(bytes(buffer))
                finish_slp(
                    parsed,
                    "Verified via localhost status ping"
                    if parsed
                    else "Status connection closed before response",
                )

        def on_timeout() -> None:
            finish_slp(None, "Localhost status ping timed out")

        socket.connected.connect(on_connected)
        socket.readyRead.connect(on_ready_read)
        socket.errorOccurred.connect(on_error)
        socket.disconnected.connect(on_disconnected)
        timeout.timeout.connect(on_timeout)

        timeout.start(SLP_TIMEOUT_MS)
        socket.connectToHost("127.0.0.1", port)

    def cleanup(self) -> None:
        if self._active_socket is not None:
            self._active_socket.abort()
            self._active_socket.deleteLater()
            self._active_socket = None
        self._runner.terminate_all()
