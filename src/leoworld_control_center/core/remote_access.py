from leoworld_control_center.core.network import (
    MINECRAFT_PORT,
    _extract_host,
    _is_loopback_host,
    port_allowed_by_firewalld,
    target_matches_local_port,
)
from leoworld_control_center.core.server_config import ServerConfigInfo
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessAssessment,
    RemoteAccessState,
    TailscaleServeEndpoint,
)

WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", "*"})


def _resolve_minecraft_port(
    network: NetworkStatus, server_config: ServerConfigInfo | None
) -> int:
    if (
        server_config is not None
        and server_config.exists
        and server_config.server_port.strip().isdigit()
    ):
        port = int(server_config.server_port.strip())
        if 1 <= port <= 65535:
            return port
    return network.server_port or MINECRAFT_PORT


def _format_endpoint_host_port(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def _build_tailnet_endpoints(
    network: NetworkStatus, port: int
) -> tuple[str, tuple[str, ...]]:
    candidates: list[str] = []
    if network.self_dns_name:
        candidates.append(f"{network.self_dns_name}:{port}")
    ipv4s = [ip for ip in network.tailscale_ips if ":" not in ip]
    ipv6s = [ip for ip in network.tailscale_ips if ":" in ip]
    for ip in ipv4s + ipv6s:
        ep = _format_endpoint_host_port(ip, port)
        if ep not in candidates:
            candidates.append(ep)
    primary = candidates[0] if candidates else ""
    return primary, tuple(candidates)


def _format_serve_forwarding_status(
    network: NetworkStatus, mc_port: int
) -> str:
    serve = network.serve_status
    if serve.parse_error:
        return f"Unavailable ({serve.parse_error})"
    if not serve.inspected:
        if network.tailscale_serve_configured is False:
            return "Not configured"
        return network.tailscale_serve_summary or "Not inspected"
    if serve.configured is False:
        return "Not configured"

    parts: list[str] = []
    for ep in serve.tcp_endpoints:
        port_s = str(ep.listen_port) if ep.listen_port is not None else "?"
        if not ep.backend_target:
            parts.append(f"TCP :{port_s} -> missing backend target")
        else:
            suffix = ""
            if ep.targets_localhost_minecraft and ep.listen_port not in (None, mc_port):
                suffix = " (alternate port)"
            parts.append(f"{ep.protocol.upper()} :{port_s} -> {ep.backend_target}{suffix}")
    for ep in serve.web_endpoints:
        target = ep.backend_target or "handler"
        parts.append(f"Web {ep.host_port} -> {target}")
    return "; ".join(parts) if parts else (serve.summary or "Not configured")


def _describe_tailnet_availability(network: NetworkStatus) -> tuple[str, int, int]:
    total_peers = len(network.peers)
    online_peers = sum(1 for peer in network.peers if peer.online)

    if network.tailscale_check_failed:
        return "Tailscale status inspection failed or timed out.", online_peers, total_peers
    if not network.tailscale_installed:
        return "Tailscale is not installed on this host.", online_peers, total_peers
    if not network.tailscale_running:
        state = network.backend_state or "not running"
        return f"Tailscale is {state}; tailnet peers are unreachable.", online_peers, total_peers
    if total_peers == 0:
        return (
            "0 other tailnet devices joined — add an authorized device to connect remotely.",
            0,
            0,
        )
    if online_peers == 0:
        return (
            f"{total_peers} tailnet device(s) joined, 0 currently online.",
            0,
            total_peers,
        )
    return (
        f"{online_peers} of {total_peers} tailnet device(s) online.",
        online_peers,
        total_peers,
    )


def _describe_firewall_posture(
    network: NetworkStatus,
    mc_port: int,
    lan_risk: bool,
    is_localhost_only: bool | None,
) -> str:
    zone = network.firewall_zone_summary or network.firewall_state or "unavailable"
    ports_text = ", ".join(network.firewall_open_ports) if network.firewall_open_ports else ""
    port_open_in_fw = port_allowed_by_firewalld(
        mc_port, network.firewall_open_ports, "tcp"
    )

    if network.firewall_state == "inactive":
        if lan_risk:
            return f"firewalld is inactive and port {mc_port} is non-loopback; LAN exposure is active."
        return "firewalld is inactive; loopback bind (127.0.0.1) keeps Minecraft local-only."

    if network.firewall_state != "running":
        if lan_risk:
            return "firewalld status unavailable while non-loopback bind is present."
        return "firewalld status unavailable; loopback bind isolates Minecraft from LAN."

    if lan_risk:
        if port_open_in_fw:
            return (
                f"{zone} allows {mc_port}/tcp ({ports_text}) — non-loopback bind exposes Minecraft to the LAN."
            )
        return f"{zone} active; verify firewall rules for non-loopback bind."

    if is_localhost_only:
        if port_open_in_fw:
            return (
                f"{zone} allows {ports_text} on LAN interface, but 127.0.0.1 loopback bind keeps port {mc_port} isolated from LAN."
            )
        return f"{zone} active; 127.0.0.1 loopback bind keeps port {mc_port} isolated from LAN."

    return f"{zone} active" + (f" (open ports: {ports_text})" if ports_text else "")


def _describe_backup_guard(
    matching_tcp: list[TailscaleServeEndpoint], mc_port: int
) -> str:
    if any(ep.listen_port == mc_port for ep in matching_tcp):
        return (
            f"leoworld-backup aborts if ss sees port {mc_port} active after stopping Minecraft. "
            "Compatibility with Serve on :25565 is unverified (requires approval-gated test)."
        )
    if matching_tcp:
        ports = ", ".join(
            str(ep.listen_port) for ep in matching_tcp if ep.listen_port is not None
        )
        return (
            f"Serve uses alternate port(s) ({ports}) -> 127.0.0.1:{mc_port}, "
            f"leaving host port {mc_port} dedicated to Minecraft for leoworld-backup."
        )
    return (
        f"Loopback-only 127.0.0.1:{mc_port} releases port {mc_port} cleanly when "
        "leoworld-backup stops leoworld-26.4.service."
    )


def assess_remote_access(
    network: NetworkStatus,
    server_config: ServerConfigInfo | None = None,
) -> RemoteAccessAssessment:
    """Evaluate read-only network, Serve, listener, and server.properties posture."""
    mc_port = _resolve_minecraft_port(network, server_config)
    serve = network.serve_status

    bind_addrs = network.server_bind_addresses
    hosts = [_extract_host(addr) for addr in bind_addrs if addr]
    ts_ips = set(network.tailscale_ips)

    wildcard_live = [
        addr for addr in bind_addrs if _extract_host(addr) in WILDCARD_HOSTS
    ]
    other_non_loopback_live = [
        addr
        for addr in bind_addrs
        if not _is_loopback_host(_extract_host(addr))
        and _extract_host(addr) not in WILDCARD_HOSTS
        and _extract_host(addr) not in ts_ips
    ]
    dangerous_live = tuple(wildcard_live + other_non_loopback_live)

    config_ip = server_config.server_ip.strip() if (server_config and server_config.exists) else None
    config_wildcard = config_ip in {"", "0.0.0.0", "::", "*"} if config_ip is not None else False
    config_loopback = (
        _is_loopback_host(config_ip.lower()) if config_ip else False
    )

    live_loopback_only = bool(
        network.server_listening is True
        and hosts
        and all(_is_loopback_host(h) for h in hosts)
    )
    live_tailnet_only = bool(
        network.server_listening is True
        and hosts
        and bool(ts_ips)
        and all(_extract_host(addr) in ts_ips for addr in bind_addrs)
    )

    if network.server_listening is None:
        local_listener_status = "Unable to inspect local listener (ss failed or timed out)"
        local_bind_posture = "unknown"
        is_localhost_only: bool | None = True if config_loopback else None
    elif network.server_listening is False:
        local_listener_status = f"Not listening on port {mc_port}"
        local_bind_posture = "not_listening"
        is_localhost_only = (
            False if config_wildcard else (True if config_loopback else None)
        )
    elif dangerous_live:
        local_listener_status = f"Listening on non-loopback interface ({', '.join(dangerous_live)})"
        local_bind_posture = "wildcard" if wildcard_live else "custom"
        is_localhost_only = False
    elif live_loopback_only:
        local_listener_status = f"Listening on {', '.join(bind_addrs)} (loopback-only)"
        local_bind_posture = "loopback_only"
        is_localhost_only = True
    elif live_tailnet_only:
        local_listener_status = f"Listening directly on Tailscale IP ({', '.join(bind_addrs)})"
        local_bind_posture = "tailnet_only"
        is_localhost_only = False
    else:
        local_listener_status = f"Listening on {', '.join(bind_addrs)}"
        local_bind_posture = "custom"
        is_localhost_only = False

    dangerous_bind_detected = bool(dangerous_live) or config_wildcard
    dangerous_bind_addresses = (
        dangerous_live
        if dangerous_live
        else (
            (f"{config_ip or '0.0.0.0'}:{mc_port} (server.properties)",)
            if config_wildcard
            else ()
        )
    )

    matching_tcp = [
        ep
        for ep in serve.tcp_endpoints
        if target_matches_local_port(ep.backend_target, mc_port)
    ]
    missing_target_tcp = [
        ep for ep in serve.tcp_endpoints if not ep.backend_target.strip()
    ]

    serve_forwarding_status = _format_serve_forwarding_status(network, mc_port)
    tailnet_avail, online_peers, total_peers = _describe_tailnet_availability(network)
    firewall_posture = _describe_firewall_posture(
        network, mc_port, dangerous_bind_detected, is_localhost_only
    )
    backup_guard_note = _describe_backup_guard(matching_tcp, mc_port)

    public_exposure_detected = bool(serve.funnel_enabled)
    if public_exposure_detected:
        targets_str = ", ".join(serve.funnel_targets) or "active handler"
        public_exposure_status = f"EXPOSED VIA TAILSCALE FUNNEL ({targets_str})"
    else:
        public_exposure_status = "Disabled (no Funnel / no public listen)"

    # Only build a private tailnet endpoint when backed by verified config & running Tailscale.
    tailnet_endpoint = ""
    tailnet_endpoint_ips: tuple[str, ...] = ()
    if network.tailscale_running and not public_exposure_detected:
        if matching_tcp:
            serve_port = matching_tcp[0].listen_port or mc_port
            tailnet_endpoint, tailnet_endpoint_ips = _build_tailnet_endpoints(
                network, serve_port
            )
        elif live_tailnet_only:
            tailnet_endpoint, tailnet_endpoint_ips = _build_tailnet_endpoints(
                network, mc_port
            )

    notes: list[str] = []
    if network.error:
        notes.append(network.error)
    if total_peers == 0 and network.tailscale_running:
        notes.append("No other tailnet devices are joined; remote connections require at least one authorized peer.")
    if matching_tcp:
        notes.append(
            "Configuration and listener evidence only — end-to-end tailnet reachability is not live-tested."
        )
        if any(ep.listen_port not in (None, mc_port) for ep in matching_tcp):
            notes.append(
                f"Tailscale Serve exposes an alternate port forwarding to 127.0.0.1:{mc_port}."
            )

    # Classify state in strict security-first priority order.
    incomplete_serve = (
        network.tailscale_installed
        and network.tailscale_running
        and (
            bool(serve.parse_error)
            or (serve.inspected and serve.configured is None)
            or (not serve.inspected and network.tailscale_serve_configured is None)
        )
    )
    incomplete_ts = network.tailscale_check_failed or (
        network.tailscale_installed
        and not network.tailscale_running
        and network.backend_state.lower() in {"unavailable", "unknown"}
    )

    if public_exposure_detected:
        state = RemoteAccessState.PUBLIC_EXPOSURE_DETECTED
        state_label = "Public Exposure Detected"
        severity = "danger"
        headline = "Public internet exposure detected via Tailscale Funnel"
        explanation = (
            f"AllowFunnel is enabled ({', '.join(serve.funnel_targets) or 'active'}). "
            "LeoWorld policy prohibits Funnel; reset Serve or disable Funnel outside this app."
        )
    elif dangerous_bind_detected:
        state = RemoteAccessState.POTENTIAL_LAN_EXPOSURE
        state_label = "Potential LAN Exposure"
        severity = "danger" if dangerous_live else "warning"
        if dangerous_live:
            headline = f"Dangerous non-loopback bind detected ({', '.join(dangerous_live)})"
            explanation = (
                "Minecraft is bound to a wildcard or LAN-visible interface rather than 127.0.0.1. "
                f"With firewalld allowing {mc_port}/tcp on LAN, local network peers may reach the server."
            )
        else:
            headline = "Wildcard bind configured in server.properties"
            explanation = (
                f"server-ip is set to '{config_ip or ''}', which will bind 0.0.0.0:{mc_port} on startup "
                "and expose Minecraft to LAN devices."
            )
    elif network.server_listening is None or incomplete_ts or incomplete_serve:
        state = RemoteAccessState.UNKNOWN_INCOMPLETE
        state_label = "Unknown / Incomplete Diagnostics"
        severity = "warning"
        headline = "Unable to verify complete remote-access posture"
        reasons: list[str] = []
        if network.server_listening is None:
            reasons.append("local port 25565 listener check failed")
        if incomplete_ts:
            reasons.append("Tailscale status command failed or timed out")
        if incomplete_serve:
            reasons.append(serve.parse_error or "Tailscale Serve status unavailable")
        explanation = "Incomplete diagnostics: " + "; ".join(reasons) + "."
    elif not network.tailscale_installed:
        state = RemoteAccessState.REMOTE_UNAVAILABLE
        state_label = "Remote Access Unavailable"
        severity = "warning"
        headline = "Remote access unavailable (Tailscale not installed)"
        explanation = (
            "Tailscale is not installed on this host. "
            + (
                f"Local connections to 127.0.0.1:{mc_port} remain isolated."
                if live_loopback_only
                else f"Server is not currently listening on port {mc_port}."
            )
        )
    elif not network.tailscale_running:
        state = RemoteAccessState.REMOTE_UNAVAILABLE
        state_label = "Remote Access Unavailable"
        severity = "warning"
        headline = f"Remote access unavailable (Tailscale {network.backend_state or 'stopped'})"
        explanation = (
            f"Tailscale backend state is '{network.backend_state or 'stopped'}'. "
            + (
                f"Local connections to 127.0.0.1:{mc_port} continue working locally."
                if live_loopback_only
                else f"Minecraft is not listening on port {mc_port}."
            )
        )
    elif serve.configured is True:
        if missing_target_tcp and not matching_tcp:
            state = RemoteAccessState.REMOTE_UNAVAILABLE
            state_label = "Remote Access Unavailable"
            severity = "warning"
            headline = "Tailscale Serve TCP rule is missing a backend target"
            explanation = (
                "A Tailscale Serve TCP listener is defined without a valid localhost Minecraft backend target."
            )
        elif not matching_tcp:
            state = RemoteAccessState.REMOTE_UNAVAILABLE
            state_label = "Remote Access Unavailable"
            severity = "warning"
            headline = f"Tailscale Serve does not target localhost:{mc_port}"
            explanation = (
                "Tailscale Serve is active for other services/ports, but no TCP forwarder targets "
                f"127.0.0.1:{mc_port}."
            )
        elif network.server_listening is False:
            state = RemoteAccessState.REMOTE_UNAVAILABLE
            state_label = "Remote Access Unavailable"
            severity = "warning"
            headline = "Serve configured, but Minecraft is not listening"
            explanation = (
                f"Tailscale Serve forwards to 127.0.0.1:{mc_port}, but leoworld-26.4.service is not listening on port {mc_port}."
            )
        else:
            state = RemoteAccessState.PRIVATE_TAILNET_CONFIGURED
            state_label = "Private Tailnet Configured"
            severity = "success"
            serve_port = matching_tcp[0].listen_port or mc_port
            if serve_port != mc_port:
                headline = f"Private tailnet forwarding configured on alternate port :{serve_port}"
            else:
                headline = f"Private tailnet forwarding configured on port :{serve_port}"
            peer_note = (
                " No other tailnet devices are currently joined."
                if total_peers == 0
                else (
                    f" {online_peers} of {total_peers} tailnet peer(s) currently online."
                )
            )
            explanation = (
                f"Tailscale Serve forwards tailnet TCP :{serve_port} to loopback 127.0.0.1:{mc_port} "
                f"with Funnel disabled.{peer_note} Ensure Tailnet Grants restrict access to approved devices."
            )
    elif live_tailnet_only:
        state = RemoteAccessState.PRIVATE_TAILNET_CONFIGURED
        state_label = "Private Tailnet Configured"
        severity = "success"
        headline = f"Minecraft bound directly to Tailscale interface on :{mc_port}"
        explanation = (
            "Minecraft is listening directly on the Tailscale IP without LAN exposure. "
            "Loopback 127.0.0.1 clients are not served in direct-bind mode."
        )
    elif network.server_listening is False:
        state = RemoteAccessState.REMOTE_UNAVAILABLE
        state_label = "Remote Access Unavailable"
        severity = "neutral"
        headline = f"Server offline; local port {mc_port} not listening"
        explanation = (
            f"Minecraft is not listening on port {mc_port}, and Tailscale Serve is not configured."
        )
    else:
        state = RemoteAccessState.LOCAL_ONLY
        state_label = "Local-Only"
        severity = "info"
        headline = f"Local-only access active on 127.0.0.1:{mc_port}"
        explanation = (
            f"Minecraft is bound safely to loopback 127.0.0.1:{mc_port}. "
            "Remote access is unavailable because Tailscale Serve is not configured."
        )

    return RemoteAccessAssessment(
        state=state,
        state_label=state_label,
        severity=severity,
        headline=headline,
        explanation=explanation,
        local_listener_status=local_listener_status,
        local_bind_posture=local_bind_posture,
        is_localhost_only=is_localhost_only,
        dangerous_bind_detected=dangerous_bind_detected,
        dangerous_bind_addresses=dangerous_bind_addresses,
        serve_forwarding_status=serve_forwarding_status,
        tailnet_endpoint=tailnet_endpoint,
        tailnet_endpoint_ips=tailnet_endpoint_ips,
        tailnet_availability=tailnet_avail,
        online_peer_count=online_peers,
        total_peer_count=total_peers,
        public_exposure_detected=public_exposure_detected,
        public_exposure_status=public_exposure_status,
        lan_exposure_risk=dangerous_bind_detected,
        firewall_posture=firewall_posture,
        backup_guard_note=backup_guard_note,
        diagnostic_notes=tuple(notes),
        is_tested_reachable=False,
    )
