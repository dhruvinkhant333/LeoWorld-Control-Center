from dataclasses import dataclass, field
from enum import StrEnum


class RemoteAccessState(StrEnum):
    """Classified remote-access and exposure posture for LeoWorld."""

    LOCAL_ONLY = "local_only"
    PRIVATE_TAILNET_CONFIGURED = "private_tailnet_configured"
    REMOTE_UNAVAILABLE = "remote_unavailable"
    PUBLIC_EXPOSURE_DETECTED = "public_exposure_detected"
    POTENTIAL_LAN_EXPOSURE = "potential_lan_exposure"
    UNKNOWN_INCOMPLETE = "unknown_incomplete"


@dataclass(frozen=True)
class TailscaleServeEndpoint:
    """Read-only summary of a single parsed Tailscale Serve handler."""

    protocol: str
    listen_port: int | None = None
    backend_target: str = ""
    targets_localhost_minecraft: bool = False
    funnel_enabled: bool = False
    host_port: str = ""


@dataclass(frozen=True)
class TailscaleServeStatus:
    """Structured read-only output from `tailscale serve status --json`."""

    inspected: bool = False
    configured: bool | None = None
    parse_error: str = ""
    tcp_endpoints: tuple[TailscaleServeEndpoint, ...] = field(default_factory=tuple)
    web_endpoints: tuple[TailscaleServeEndpoint, ...] = field(default_factory=tuple)
    funnel_enabled: bool = False
    funnel_targets: tuple[str, ...] = field(default_factory=tuple)
    summary: str = "Not configured"


@dataclass(frozen=True)
class RemoteAccessAssessment:
    """Typed security & connectivity posture derived from network and server config."""

    state: RemoteAccessState = RemoteAccessState.UNKNOWN_INCOMPLETE
    state_label: str = "Unknown / Incomplete"
    severity: str = "neutral"
    headline: str = ""
    explanation: str = ""
    local_listener_status: str = ""
    local_bind_posture: str = "unknown"
    is_localhost_only: bool | None = None
    dangerous_bind_detected: bool = False
    dangerous_bind_addresses: tuple[str, ...] = field(default_factory=tuple)
    serve_forwarding_status: str = "Not configured"
    tailnet_endpoint: str = ""
    tailnet_endpoint_ips: tuple[str, ...] = field(default_factory=tuple)
    tailnet_availability: str = ""
    online_peer_count: int = 0
    total_peer_count: int = 0
    public_exposure_detected: bool = False
    public_exposure_status: str = "Disabled (no Funnel / no public listen)"
    lan_exposure_risk: bool = False
    firewall_posture: str = ""
    backup_guard_note: str = ""
    diagnostic_notes: tuple[str, ...] = field(default_factory=tuple)
    is_tested_reachable: bool = False


@dataclass(frozen=True)
class StorageStatus:
    """Read-only filesystem, Btrfs, and backup storage diagnostics."""

    mount_point: str = ""
    source_device: str = ""
    filesystem_type: str = "unavailable"
    total_bytes: int | None = None
    used_bytes: int | None = None
    available_bytes: int | None = None
    usage_percent: float | None = None
    compression: str = "unavailable"
    subvolume: str = ""
    mount_options: str = ""
    btrfs_available: bool = False
    btrfs_device_size: int | None = None
    btrfs_allocated: int | None = None
    btrfs_unallocated: int | None = None
    btrfs_used: int | None = None
    btrfs_free_estimated: int | None = None
    btrfs_data_profile: str = ""
    btrfs_metadata_profile: str = ""
    backup_dir_path: str = ""
    backup_dir_bytes: int | None = None
    error: str = ""


@dataclass(frozen=True)
class TailscalePeer:
    """Safe, non-sensitive summary of a tailnet peer."""

    hostname: str
    dns_name: str
    os_name: str
    tailscale_ips: tuple[str, ...] = field(default_factory=tuple)
    online: bool = False


@dataclass(frozen=True)
class NetworkStatus:
    """Read-only Tailscale and local Minecraft listener diagnostics."""

    tailscale_installed: bool = False
    tailscale_running: bool = False
    tailscale_version: str = "unavailable"
    backend_state: str = "unknown"
    tun_active: bool = False
    self_hostname: str = ""
    self_dns_name: str = ""
    self_os: str = ""
    tailscale_ips: tuple[str, ...] = field(default_factory=tuple)
    online: bool | None = None
    relay: str = ""
    peers: tuple[TailscalePeer, ...] = field(default_factory=tuple)
    server_listening: bool | None = None
    server_bind_addresses: tuple[str, ...] = field(default_factory=tuple)
    server_port: int = 25565
    remote_tailscale_reachable: bool | None = None
    reachability_summary: str = ""
    tailscale_serve_configured: bool | None = None
    tailscale_serve_summary: str = "Not configured"
    serve_status: TailscaleServeStatus = field(default_factory=TailscaleServeStatus)
    tailscale_check_failed: bool = False
    firewall_state: str = "unavailable"
    firewall_zone_summary: str = ""
    firewall_open_ports: tuple[str, ...] = field(default_factory=tuple)
    error: str = ""
