from dataclasses import dataclass
from pathlib import Path

DEFAULT_SERVER_DIR = Path.home() / "Minecraft-Servers" / "LeoWorld-26.4"

OFFLINE_MODE_WARNING = (
    "Offline mode active (online-mode=false): Minecraft usernames are NOT "
    "verified by Mojang/Microsoft authentication. Tailscale provides network "
    "privacy between authorized devices, which is separate from Minecraft "
    "player authentication."
)

# Explicitly allowlist only non-sensitive server.properties keys.
ALLOWED_PROPERTY_KEYS = frozenset({
    "server-ip",
    "server-port",
    "online-mode",
    "max-players",
    "view-distance",
    "simulation-distance",
    "white-list",
    "enforce-whitelist",
    "enable-status",
    "enable-query",
    "hide-online-players",
})


def _parse_bool(raw: str | None) -> bool | None:
    if raw is None:
        return None
    val = raw.strip().lower()
    if val == "true":
        return True
    if val == "false":
        return False
    return None


@dataclass(frozen=True)
class ServerConfigInfo:
    """Read-only non-sensitive subset of Minecraft server.properties."""

    server_dir: str
    properties_path: str
    exists: bool = False
    server_ip: str = ""
    server_port: str = "25565"
    online_mode: bool | None = None
    max_players: str = ""
    view_distance: str = ""
    simulation_distance: str = ""
    whitelist: bool | None = None
    enforce_whitelist: bool | None = None
    enable_status: bool | None = None
    enable_query: bool | None = None
    hide_online_players: bool | None = None


def parse_server_properties(text: str) -> dict[str, str]:
    """Parse allowlisted non-secret keys from server.properties text."""
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in ALLOWED_PROPERTY_KEYS:
            result[key] = value.strip()
    return result


def read_server_config(server_dir: Path | None = None) -> ServerConfigInfo:
    """Safely inspect non-sensitive server.properties without reading auth files."""
    base_dir = Path(server_dir) if server_dir else DEFAULT_SERVER_DIR
    props_path = base_dir / "server.properties"
    if not props_path.is_file():
        return ServerConfigInfo(
            server_dir=str(base_dir),
            properties_path=str(props_path),
            exists=False,
        )

    try:
        text = props_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ServerConfigInfo(
            server_dir=str(base_dir),
            properties_path=str(props_path),
            exists=False,
        )

    parsed = parse_server_properties(text)
    return ServerConfigInfo(
        server_dir=str(base_dir),
        properties_path=str(props_path),
        exists=True,
        server_ip=parsed.get("server-ip", ""),
        server_port=parsed.get("server-port", "25565") or "25565",
        online_mode=_parse_bool(parsed.get("online-mode")),
        max_players=parsed.get("max-players", ""),
        view_distance=parsed.get("view-distance", ""),
        simulation_distance=parsed.get("simulation-distance", ""),
        whitelist=_parse_bool(parsed.get("white-list")),
        enforce_whitelist=_parse_bool(parsed.get("enforce-whitelist")),
        enable_status=_parse_bool(parsed.get("enable-status")),
        enable_query=_parse_bool(parsed.get("enable-query")),
        hide_online_players=_parse_bool(parsed.get("hide-online-players")),
    )
