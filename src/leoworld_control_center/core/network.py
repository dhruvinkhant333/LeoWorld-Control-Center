import json

from PySide6.QtCore import QObject, Signal

from leoworld_control_center.core.process import AsyncCommandRunner, CommandResult
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    TailscalePeer,
    TailscaleServeEndpoint,
    TailscaleServeStatus,
)

MINECRAFT_PORT = 25565


def parse_tailscale_version(output: str) -> str:
    """Return the primary version token from `tailscale version`."""
    for line in output.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return "unavailable"


def parse_tailscale_status_json(output: str) -> dict[str, object]:
    """Parse `tailscale status --json` while discarding keys, URLs, and endpoints."""
    if not output.strip():
        return {}

    try:
        payload = json.loads(output)
    except ValueError:
        return {}

    if not isinstance(payload, dict):
        return {}

    self_info = payload.get("Self")
    if not isinstance(self_info, dict):
        self_info = {}

    raw_ips = payload.get("TailscaleIPs") or self_info.get("TailscaleIPs") or []
    tailscale_ips = tuple(str(ip) for ip in raw_ips if isinstance(ip, str))

    dns_name = str(self_info.get("DNSName", "") or "").rstrip(".")

    peers: list[TailscalePeer] = []
    raw_peers = payload.get("Peer")
    if isinstance(raw_peers, dict):
        for peer in raw_peers.values():
            if not isinstance(peer, dict):
                continue
            peer_ips = tuple(
                str(ip)
                for ip in (peer.get("TailscaleIPs") or [])
                if isinstance(ip, str)
            )
            peers.append(
                TailscalePeer(
                    hostname=str(peer.get("HostName", "") or "unknown"),
                    dns_name=str(peer.get("DNSName", "") or "").rstrip("."),
                    os_name=str(peer.get("OS", "") or "unknown"),
                    tailscale_ips=peer_ips,
                    online=bool(peer.get("Online", False)),
                )
            )

    peers.sort(key=lambda item: (not item.online, item.hostname.lower()))

    return {
        "backend_state": str(payload.get("BackendState", "unknown") or "unknown"),
        "tun_active": bool(payload.get("TUN", False)),
        "tailscale_ips": tailscale_ips,
        "self_hostname": str(self_info.get("HostName", "") or ""),
        "self_dns_name": dns_name,
        "self_os": str(self_info.get("OS", "") or ""),
        "online": (
            bool(self_info.get("Online"))
            if "Online" in self_info
            else None
        ),
        "relay": str(self_info.get("Relay", "") or ""),
        "peers": tuple(peers),
    }


def _normalize_ss_addr(raw_addr: str) -> str:
    if raw_addr.startswith("[::ffff:") and "]:" in raw_addr:
        host, port = raw_addr[8:].split("]:", 1)
        return f"{host}:{port}"
    return raw_addr


def parse_ss_listening(output: str) -> tuple[bool, tuple[str, ...]]:
    """Parse `ss -H -ltn sport = :25565` output into (listening, bind_addresses)."""
    addresses: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        # ss -H -ltn columns: State Recv-Q Send-Q Local_Address:Port Peer_Address:Port
        if len(parts) >= 4 and parts[0].upper() == "LISTEN":
            addr = _normalize_ss_addr(parts[3])
            if addr not in addresses:
                addresses.append(addr)
    return bool(addresses), tuple(addresses)


def _extract_host(addr: str) -> str:
    if addr.startswith("[") and "]:" in addr:
        return addr[1:].split("]:", 1)[0]
    if ":" in addr:
        return addr.rsplit(":", 1)[0]
    return addr


def _is_loopback_host(host: str) -> bool:
    return host == "::1" or host == "localhost" or host.startswith("127.")


def assess_remote_reachability(
    listening: bool | None,
    bind_addresses: tuple[str, ...],
    tailscale_running: bool,
    tailscale_ips: tuple[str, ...] = (),
) -> tuple[bool | None, str]:
    """Distinguish local loopback listening from remote Tailscale reachability."""
    if listening is None:
        return None, "Unable to inspect local listener."
    if not listening:
        return (
            False,
            "Server is not listening on port 25565; remote clients cannot connect.",
        )

    hosts = [_extract_host(addr) for addr in bind_addresses if addr]
    if hosts and all(_is_loopback_host(host) for host in hosts):
        return (
            False,
            (
                "Bound to loopback only (127.0.0.1); local connections work, "
                "but remote Tailscale peers cannot reach port 25565 directly."
            ),
        )

    if any(
        host in {"0.0.0.0", "::", "*"} or host in tailscale_ips
        for host in hosts
    ):
        if tailscale_running:
            return (
                True,
                (
                    "Listening on non-loopback interface; remote Tailscale reachability "
                    "depends on firewall rules and tailnet ACLs."
                ),
            )
        return (
            False,
            "Listening on non-loopback interface, but Tailscale is not running.",
        )

    return (
        None,
        "Listening on a custom interface; verify tailnet routing and firewall rules.",
    )


def _parse_port(raw_port: object) -> int | None:
    if isinstance(raw_port, int):
        return raw_port if 1 <= raw_port <= 65535 else None
    if isinstance(raw_port, str):
        text = raw_port.strip()
        if text.isdigit():
            val = int(text)
            return val if 1 <= val <= 65535 else None
    return None


def target_matches_local_port(
    backend_target: str, target_port: int = MINECRAFT_PORT
) -> bool:
    """Return True if a Serve backend target points to localhost:<target_port>."""
    cleaned = (backend_target or "").strip()
    if not cleaned:
        return False

    for scheme in ("tcp://", "http://", "https://"):
        if cleaned.lower().startswith(scheme):
            cleaned = cleaned[len(scheme) :]
            break

    cleaned = cleaned.split("/", 1)[0].strip()
    if not cleaned:
        return False

    if cleaned.isdigit():
        return int(cleaned) == target_port

    host = ""
    port_str = ""
    if cleaned.startswith("[") and "]:" in cleaned:
        host, port_str = cleaned[1:].split("]:", 1)
    elif ":" in cleaned:
        host, port_str = cleaned.rsplit(":", 1)
    else:
        return False

    if not port_str.isdigit() or int(port_str) != target_port:
        return False
    return _is_loopback_host(host.strip().lower())


def _extract_funnel_targets(payload: dict[str, object]) -> tuple[bool, tuple[str, ...]]:
    allow_funnel = payload.get("AllowFunnel")
    if isinstance(allow_funnel, bool):
        return (allow_funnel, ("global",) if allow_funnel else ())
    if not isinstance(allow_funnel, dict):
        return False, ()

    targets = tuple(
        str(host_port)
        for host_port, enabled in allow_funnel.items()
        if enabled is True
    )
    return bool(targets), targets


def _port_has_funnel(
    listen_port: int | None,
    funnel_enabled: bool,
    funnel_targets: tuple[str, ...],
) -> bool:
    if not funnel_enabled:
        return False
    if "global" in funnel_targets:
        return True
    if listen_port is None:
        return False
    suffix = f":{listen_port}"
    return any(target.endswith(suffix) for target in funnel_targets)


def parse_tailscale_serve_status(
    output: str,
    minecraft_port: int = MINECRAFT_PORT,
) -> TailscaleServeStatus:
    """Parse `tailscale serve status --json` safely without mutating Serve."""
    stripped = output.strip()
    if not stripped:
        return TailscaleServeStatus(
            inspected=True,
            configured=False,
            summary="Not configured",
        )

    try:
        payload = json.loads(stripped)
    except ValueError:
        return TailscaleServeStatus(
            inspected=True,
            configured=None,
            parse_error="Malformed Tailscale Serve JSON output.",
            summary="Unavailable (malformed JSON)",
        )

    if not isinstance(payload, dict):
        return TailscaleServeStatus(
            inspected=True,
            configured=None,
            parse_error="Unexpected Tailscale Serve JSON structure.",
            summary="Unavailable (unexpected JSON)",
        )

    if not payload:
        return TailscaleServeStatus(
            inspected=True,
            configured=False,
            summary="Not configured",
        )

    funnel_enabled, funnel_targets = _extract_funnel_targets(payload)

    tcp_endpoints: list[TailscaleServeEndpoint] = []
    raw_tcp = payload.get("TCP")
    if isinstance(raw_tcp, dict):
        for port_key, handler in raw_tcp.items():
            listen_port = _parse_port(port_key)
            handler_dict = handler if isinstance(handler, dict) else {}
            raw_target = (
                handler_dict.get("TCPForward")
                or handler_dict.get("Target")
                or handler_dict.get("Proxy")
                or ""
            )
            backend_target = str(raw_target).strip() if raw_target else ""
            is_tls = bool(
                handler_dict.get("TerminateTLS") or handler_dict.get("HTTPS")
            )
            protocol = "tls-terminated-tcp" if is_tls else "tcp"
            ep_funnel = _port_has_funnel(
                listen_port, funnel_enabled, funnel_targets
            )
            tcp_endpoints.append(
                TailscaleServeEndpoint(
                    protocol=protocol,
                    listen_port=listen_port,
                    backend_target=backend_target,
                    targets_localhost_minecraft=target_matches_local_port(
                        backend_target, minecraft_port
                    ),
                    funnel_enabled=ep_funnel,
                )
            )

    web_endpoints: list[TailscaleServeEndpoint] = []
    raw_web = payload.get("Web")
    if isinstance(raw_web, dict):
        for host_port_key, cfg in raw_web.items():
            host_port = str(host_port_key)
            listen_port = None
            if ":" in host_port:
                listen_port = _parse_port(host_port.rsplit(":", 1)[1])
            cfg_dict = cfg if isinstance(cfg, dict) else {}
            handlers = cfg_dict.get("Handlers")
            targets: list[str] = []
            if isinstance(handlers, dict):
                for h_val in handlers.values():
                    if isinstance(h_val, dict):
                        proxy = h_val.get("Proxy") or h_val.get("Text") or ""
                        if proxy:
                            targets.append(str(proxy).strip())
            backend_target = ", ".join(targets)
            ep_funnel = host_port in funnel_targets or (
                "global" in funnel_targets
            )
            web_endpoints.append(
                TailscaleServeEndpoint(
                    protocol="web",
                    listen_port=listen_port,
                    backend_target=backend_target,
                    targets_localhost_minecraft=False,
                    funnel_enabled=ep_funnel,
                    host_port=host_port,
                )
            )

    configured = bool(tcp_endpoints or web_endpoints)
    if not configured:
        return TailscaleServeStatus(
            inspected=True,
            configured=False,
            funnel_enabled=funnel_enabled,
            funnel_targets=funnel_targets,
            summary=(
                "Funnel flag present without active handlers"
                if funnel_enabled
                else "Not configured"
            ),
        )

    parts: list[str] = []
    if tcp_endpoints:
        tcp_desc: list[str] = []
        for ep in tcp_endpoints:
            port_label = str(ep.listen_port) if ep.listen_port is not None else "?"
            if ep.backend_target:
                tcp_desc.append(f"{port_label} -> {ep.backend_target}")
            else:
                tcp_desc.append(f"{port_label} (missing target)")
        parts.append(f"TCP ({', '.join(tcp_desc)})")
    if web_endpoints:
        parts.append(f"Web ({len(web_endpoints)})")
    if funnel_enabled:
        parts.append("FUNNEL ENABLED")

    return TailscaleServeStatus(
        inspected=True,
        configured=True,
        tcp_endpoints=tuple(tcp_endpoints),
        web_endpoints=tuple(web_endpoints),
        funnel_enabled=funnel_enabled,
        funnel_targets=funnel_targets,
        summary=f"Active: {', '.join(parts)}",
    )


def parse_tailscale_serve_json(output: str) -> tuple[bool | None, str]:
    """Parse `tailscale serve status --json` without modifying Serve config."""
    status = parse_tailscale_serve_status(output)
    if status.configured is None:
        return None, "Unavailable"
    return status.configured, status.summary


def parse_firewalld_ports(output: str) -> tuple[str, ...]:
    """Parse `firewall-cmd --list-ports` whitespace-separated port specs."""
    tokens = [tok.strip() for tok in output.split() if tok.strip()]
    return tuple(tokens)


def port_allowed_by_firewalld(
    port: int,
    open_ports: tuple[str, ...],
    protocol: str = "tcp",
) -> bool:
    """Return True if `port/protocol` falls within any parsed firewalld port rule."""
    proto_norm = protocol.strip().lower()
    for spec in open_ports:
        if "/" not in spec:
            continue
        port_part, spec_proto = spec.split("/", 1)
        if spec_proto.strip().lower() != proto_norm:
            continue
        if "-" in port_part:
            start_s, end_s = port_part.split("-", 1)
            if start_s.isdigit() and end_s.isdigit() and int(start_s) <= port <= int(end_s):
                return True
        elif port_part.isdigit() and int(port_part) == port:
            return True
    return False


def parse_firewalld_zones(output: str) -> tuple[str, str]:
    """Parse `firewall-cmd --get-active-zones` into (state, zone_summary)."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return "inactive", "No active zones"
    zones: list[str] = []
    current_zone = ""
    for line in lines:
        if line.startswith(("interfaces:", "sources:")):
            if current_zone:
                detail = line.split(":", 1)[1].strip()
                zones.append(f"{current_zone} ({detail})" if detail else current_zone)
                current_zone = ""
        else:
            if current_zone:
                zones.append(current_zone)
            current_zone = line
    if current_zone:
        zones.append(current_zone)
    return "running", ", ".join(zones) if zones else "Active"


class NetworkService(QObject):
    """Read-only Tailscale and local Minecraft listener diagnostics."""

    network_received = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._runner = AsyncCommandRunner(self)
        self._in_flight = False

    @property
    def has_running_processes(self) -> bool:
        return self._runner.has_running_processes

    def refresh(self) -> bool:
        if self._in_flight:
            return False

        self._in_flight = True
        pending: dict[str, CommandResult | None] = {
            "version": None,
            "status": None,
            "ss": None,
            "serve": None,
            "fw": None,
            "fw_ports": None,
        }
        remaining = 6

        def maybe_finish() -> None:
            nonlocal remaining
            remaining -= 1
            if remaining > 0:
                return

            self._in_flight = False
            ver_res = pending["version"]
            status_res = pending["status"]
            ss_res = pending["ss"]
            serve_res = pending["serve"]
            fw_res = pending["fw"]
            fw_ports_res = pending["fw_ports"]

            ver_missing_binary = bool(ver_res and ver_res.startup_error)
            installed = bool(ver_res and ver_res.succeeded)
            tailscale_check_failed = bool(
                ver_res
                and not ver_res.succeeded
                and not ver_missing_binary
            )
            version_str = (
                parse_tailscale_version(ver_res.stdout)
                if ver_res and ver_res.succeeded
                else "unavailable"
            )

            ts_data = (
                parse_tailscale_status_json(status_res.stdout)
                if status_res and status_res.succeeded
                else {}
            )
            if installed and (not status_res or not status_res.succeeded or not ts_data):
                tailscale_check_failed = True

            backend_state = str(ts_data.get("backend_state", "unknown"))
            running = bool(
                installed
                and status_res is not None
                and status_res.succeeded
                and backend_state.lower() == "running"
            )

            listening: bool | None = None
            bind_addrs: tuple[str, ...] = ()
            if ss_res and ss_res.succeeded:
                listening, bind_addrs = parse_ss_listening(ss_res.stdout)

            serve_configured: bool | None = None
            serve_summary = "Unavailable"
            serve_status = TailscaleServeStatus(
                inspected=False,
                configured=None,
                summary="Unavailable",
            )
            if installed and running:
                if serve_res and serve_res.succeeded:
                    serve_status = parse_tailscale_serve_status(
                        serve_res.stdout, MINECRAFT_PORT
                    )
                    serve_configured = serve_status.configured
                    serve_summary = serve_status.summary
                else:
                    serve_err = (
                        serve_res.stderr.strip()
                        if serve_res and serve_res.stderr.strip()
                        else "Unable to inspect Tailscale Serve status."
                    )
                    serve_status = TailscaleServeStatus(
                        inspected=False,
                        configured=None,
                        parse_error=serve_err,
                        summary="Unavailable",
                    )
            elif not installed:
                serve_summary = (
                    "Unavailable" if tailscale_check_failed else "Tailscale not installed"
                )
                serve_status = TailscaleServeStatus(
                    inspected=False,
                    configured=None,
                    summary=serve_summary,
                )
            elif not running:
                serve_summary = "Tailscale not running"
                serve_status = TailscaleServeStatus(
                    inspected=False,
                    configured=None,
                    summary=serve_summary,
                )

            fw_state = "unavailable"
            fw_summary = "Unavailable"
            if fw_res and fw_res.succeeded:
                fw_state, fw_summary = parse_firewalld_zones(fw_res.stdout)
            elif fw_res and "not running" in fw_res.stderr.lower():
                fw_state = "inactive"
                fw_summary = "firewalld not running"

            fw_open_ports: tuple[str, ...] = ()
            if fw_ports_res and fw_ports_res.succeeded:
                fw_open_ports = parse_firewalld_ports(fw_ports_res.stdout)

            errors = []
            if ver_res and not ver_res.succeeded:
                errors.append(ver_res.stderr.strip())
            elif status_res and not status_res.succeeded:
                errors.append(status_res.stderr.strip())
            if ss_res and not ss_res.succeeded:
                errors.append(ss_res.stderr.strip())
            if installed and running and serve_res and not serve_res.succeeded:
                errors.append(serve_res.stderr.strip())
            elif serve_status.parse_error:
                errors.append(serve_status.parse_error)

            ts_ips = ts_data.get("tailscale_ips", ())
            remote_reachable, reachability_summary = assess_remote_reachability(
                listening=listening,
                bind_addresses=bind_addrs,
                tailscale_running=running,
                tailscale_ips=ts_ips,  # type: ignore[arg-type]
            )

            network_status = NetworkStatus(
                tailscale_installed=installed,
                tailscale_running=running,
                tailscale_version=version_str,
                backend_state=(
                    backend_state
                    if ts_data
                    else (
                        "unavailable"
                        if tailscale_check_failed
                        else ("not installed" if not installed else "unavailable")
                    )
                ),
                tun_active=bool(ts_data.get("tun_active", False)),
                self_hostname=str(ts_data.get("self_hostname", "")),
                self_dns_name=str(ts_data.get("self_dns_name", "")),
                self_os=str(ts_data.get("self_os", "")),
                tailscale_ips=ts_ips,  # type: ignore[arg-type]
                online=ts_data.get("online"),  # type: ignore[arg-type]
                relay=str(ts_data.get("relay", "")),
                peers=ts_data.get("peers", ()),  # type: ignore[arg-type]
                server_listening=listening,
                server_bind_addresses=bind_addrs,
                server_port=MINECRAFT_PORT,
                remote_tailscale_reachable=remote_reachable,
                reachability_summary=reachability_summary,
                tailscale_serve_configured=serve_configured,
                tailscale_serve_summary=serve_summary,
                serve_status=serve_status,
                tailscale_check_failed=tailscale_check_failed,
                firewall_state=fw_state,
                firewall_zone_summary=fw_summary,
                firewall_open_ports=fw_open_ports,
                error=" · ".join(e for e in errors if e),
            )
            self.network_received.emit(network_status)

        def on_result(key: str):
            def handler(res: CommandResult) -> None:
                pending[key] = res
                maybe_finish()
            return handler

        self._runner.run("tailscale", ["version"], on_result("version"))
        self._runner.run("tailscale", ["status", "--json"], on_result("status"))
        self._runner.run(
            "ss", ["-H", "-ltn", f"sport = :{MINECRAFT_PORT}"], on_result("ss")
        )
        self._runner.run("tailscale", ["serve", "status", "--json"], on_result("serve"))
        self._runner.run("firewall-cmd", ["--get-active-zones"], on_result("fw"))
        self._runner.run("firewall-cmd", ["--list-ports"], on_result("fw_ports"))
        return True

    def cleanup(self) -> None:
        self._runner.terminate_all()
