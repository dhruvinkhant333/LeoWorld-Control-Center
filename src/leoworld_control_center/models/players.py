from dataclasses import dataclass, field
from enum import StrEnum


class PlayerDataState(StrEnum):
    """Explicit freshness/reliability state for player visibility."""

    LIVE_VERIFIED = "live_verified"
    LIVE_PARTIAL = "live_partial"
    CACHED_OFFLINE = "cached_offline"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class OnlinePlayerRecord:
    """Read-only summary of a currently connected player."""

    name: str
    uuid: str = ""
    source: str = ""
    state_label: str = "Live"


@dataclass(frozen=True)
class WhitelistEntry:
    """Read-only entry parsed from whitelist.json without modifying identity casing."""

    name: str
    uuid: str
    expected_offline_uuid: str = ""
    uuid_matches_offline: bool | None = None


@dataclass(frozen=True)
class OpEntry:
    """Read-only operator entry parsed from ops.json."""

    name: str
    uuid: str
    level: int | None = None
    bypasses_player_limit: bool = False
    expected_offline_uuid: str = ""
    uuid_matches_offline: bool | None = None


@dataclass(frozen=True)
class CachedPlayerEntry:
    """Read-only historical player entry parsed from usercache.json (cached)."""

    name: str
    uuid: str
    expires_on: str = ""
    expected_offline_uuid: str = ""
    uuid_matches_offline: bool | None = None


@dataclass(frozen=True)
class BannedPlayerEntry:
    """Read-only entry parsed from banned-players.json."""

    name: str
    uuid: str
    reason: str = ""
    expires: str = ""


@dataclass(frozen=True)
class IdentityWarning:
    """Non-mutating diagnostic warning about offline UUIDs, casing, or access policy."""

    code: str
    severity: str
    title: str
    detail: str
    identities: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class OwnerIdentityStatus:
    """Verification of the owner-confirmed exact-case identity against server files."""

    confirmed_username: str
    expected_offline_uuid: str
    whitelist_name_present: bool = False
    whitelist_uuid_present: bool = False
    ops_name_present: bool = False
    ops_uuid_present: bool = False
    ops_level: int | None = None
    conflicting_whitelist_variants: tuple[str, ...] = field(default_factory=tuple)
    conflicting_ops_variants: tuple[str, ...] = field(default_factory=tuple)
    conflicting_cache_variants: tuple[str, ...] = field(default_factory=tuple)
    summary: str = ""


@dataclass(frozen=True)
class PlayerInventory:
    """Complete read-only player and access inventory for a server directory."""

    server_dir: str
    directory_exists: bool = False
    data_state: PlayerDataState = PlayerDataState.UNAVAILABLE
    state_label: str = "Unavailable"
    data_source_note: str = ""
    online_count: int | None = None
    max_players: int | None = None
    online_players: tuple[OnlinePlayerRecord, ...] = field(default_factory=tuple)
    journal_sessions: tuple[OnlinePlayerRecord, ...] = field(default_factory=tuple)
    whitelist: tuple[WhitelistEntry, ...] = field(default_factory=tuple)
    whitelist_file_state: str = "missing"
    ops: tuple[OpEntry, ...] = field(default_factory=tuple)
    ops_file_state: str = "missing"
    banned_players: tuple[BannedPlayerEntry, ...] = field(default_factory=tuple)
    banned_file_state: str = "missing"
    usercache: tuple[CachedPlayerEntry, ...] = field(default_factory=tuple)
    usercache_file_state: str = "missing"
    owner_identity: OwnerIdentityStatus | None = None
    identity_warnings: tuple[IdentityWarning, ...] = field(default_factory=tuple)
    error: str = ""
