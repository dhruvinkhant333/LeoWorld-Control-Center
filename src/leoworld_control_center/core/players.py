import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid

from PySide6.QtCore import QObject, Signal

from leoworld_control_center.core.process import AsyncCommandRunner, CommandResult
from leoworld_control_center.core.server_config import (
    DEFAULT_SERVER_DIR,
    ServerConfigInfo,
)
from leoworld_control_center.core.systemd import SERVER_UNIT
from leoworld_control_center.models.players import (
    BannedPlayerEntry,
    CachedPlayerEntry,
    IdentityWarning,
    OnlinePlayerRecord,
    OpEntry,
    OwnerIdentityStatus,
    PlayerDataState,
    PlayerInventory,
    WhitelistEntry,
)
from leoworld_control_center.models.server_status import ServerProcessHealth
from leoworld_control_center.models.settings import DEFAULT_OWNER_USERNAME

# Hard blocklist: authentication secret files must never be opened or inspected.
FORBIDDEN_AUTH_FILENAMES = frozenset({
    "offline-utils-auth.json",
    "offline-utils.json",
})

_LOGIN_RE = re.compile(
    r":\s+([A-Za-z0-9_]{1,32})\[/[^\]]+\]\s+logged in with entity id\b"
)
_JOIN_RE = re.compile(
    r":\s+(?:System chat:\s+)?([A-Za-z0-9_]{1,32})\s+joined the game\b"
)
_LOST_CONN_RE = re.compile(
    r":\s+([A-Za-z0-9_]{1,32})\s+lost connection:"
)
_LEFT_RE = re.compile(
    r":\s+(?:System chat:\s+)?([A-Za-z0-9_]{1,32})\s+left the game\b"
)
_CHAT_PREFIX_RE = re.compile(r"\]:\s*<[^>]+>")


def compute_offline_uuid(username: str) -> str:
    """Compute Minecraft's case-sensitive offline UUIDv3 for `username`."""
    digest = bytearray(
        hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest()
    )
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


MAX_JSON_FILE_BYTES = 5 * 1024 * 1024


def _safe_read_json_list(path: Path) -> tuple[str, list[dict[str, object]]]:
    """Read a non-secret JSON array file safely, never opening auth secret files."""
    if path.name.lower() in FORBIDDEN_AUTH_FILENAMES:
        return "forbidden", []
    try:
        if path.resolve().name.lower() in FORBIDDEN_AUTH_FILENAMES:
            return "forbidden", []
    except OSError:
        pass

    try:
        st = path.stat()
    except FileNotFoundError:
        return "missing", []
    except PermissionError:
        return "unreadable", []
    except OSError:
        return "unreadable", []

    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_JSON_FILE_BYTES:
        return "unreadable", []

    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unreadable", []

    if not raw.strip():
        return "loaded", []

    try:
        parsed = json.loads(raw)
    except ValueError:
        return "malformed", []

    if not isinstance(parsed, list):
        return "malformed", []

    return "loaded", [item for item in parsed if isinstance(item, dict)]


def parse_whitelist_entries(
    items: list[dict[str, object]],
) -> tuple[WhitelistEntry, ...]:
    entries: list[WhitelistEntry] = []
    for item in items:
        name = str(item.get("name", "") or "")
        uid = str(item.get("uuid", "") or "")
        if not name and not uid:
            continue
        expected = compute_offline_uuid(name) if name else ""
        matches = (
            uid.strip().lower() == expected.lower()
            if (uid.strip() and expected)
            else None
        )
        entries.append(
            WhitelistEntry(
                name=name,
                uuid=uid,
                expected_offline_uuid=expected,
                uuid_matches_offline=matches,
            )
        )
    return tuple(entries)


def parse_ops_entries(items: list[dict[str, object]]) -> tuple[OpEntry, ...]:
    entries: list[OpEntry] = []
    for item in items:
        name = str(item.get("name", "") or "")
        uid = str(item.get("uuid", "") or "")
        if not name and not uid:
            continue
        raw_level = item.get("level")
        level = int(raw_level) if isinstance(raw_level, int) else None
        bypass = bool(item.get("bypassesPlayerLimit", False))
        expected = compute_offline_uuid(name) if name else ""
        matches = (
            uid.strip().lower() == expected.lower()
            if (uid.strip() and expected)
            else None
        )
        entries.append(
            OpEntry(
                name=name,
                uuid=uid,
                level=level,
                bypasses_player_limit=bypass,
                expected_offline_uuid=expected,
                uuid_matches_offline=matches,
            )
        )
    return tuple(entries)


def parse_banned_entries(
    items: list[dict[str, object]],
) -> tuple[BannedPlayerEntry, ...]:
    entries: list[BannedPlayerEntry] = []
    for item in items:
        name = str(item.get("name", "") or "")
        uid = str(item.get("uuid", "") or "")
        if not name and not uid:
            continue
        entries.append(
            BannedPlayerEntry(
                name=name,
                uuid=uid,
                reason=str(item.get("reason", "") or ""),
                expires=str(item.get("expires", "") or ""),
            )
        )
    return tuple(entries)


def parse_usercache_entries(
    items: list[dict[str, object]],
) -> tuple[CachedPlayerEntry, ...]:
    entries: list[CachedPlayerEntry] = []
    for item in items:
        name = str(item.get("name", "") or "")
        uid = str(item.get("uuid", "") or "")
        if not name and not uid:
            continue
        expected = compute_offline_uuid(name) if name else ""
        matches = (
            uid.strip().lower() == expected.lower()
            if (uid.strip() and expected)
            else None
        )
        entries.append(
            CachedPlayerEntry(
                name=name,
                uuid=uid,
                expires_on=str(item.get("expiresOn", "") or ""),
                expected_offline_uuid=expected,
                uuid_matches_offline=matches,
            )
        )
    return tuple(entries)


def parse_sanitized_journal_sessions(
    output: str,
) -> tuple[OnlinePlayerRecord, ...]:
    """Derive currently connected player names from journal lines without retaining IPs or secrets."""
    active_names: dict[str, OnlinePlayerRecord] = {}

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # Never parse chat messages or authentication command lines.
        lower_line = line.lower()
        if (
            _CHAT_PREFIX_RE.search(line)
            or "/login" in lower_line
            or "/register" in lower_line
            or "password" in lower_line
        ):
            continue

        if (
            "Starting minecraft server version" in line
            or "Stopping the server" in line
            or "Stopping server" in line
            or "Stopped LeoWorld" in line
        ):
            active_names.clear()
            continue

        login_m = _LOGIN_RE.search(line)
        if login_m:
            name = login_m.group(1)
            active_names[name] = OnlinePlayerRecord(
                name=name,
                uuid=compute_offline_uuid(name),
                source="Journal evidence",
                state_label="Unverified (Journal)",
            )
            continue

        join_m = _JOIN_RE.search(line)
        if join_m:
            name = join_m.group(1)
            if name not in active_names:
                active_names[name] = OnlinePlayerRecord(
                    name=name,
                    uuid=compute_offline_uuid(name),
                    source="Journal evidence",
                    state_label="Unverified (Journal)",
                )
            continue

        lost_m = _LOST_CONN_RE.search(line)
        if lost_m:
            active_names.pop(lost_m.group(1), None)
            continue

        left_m = _LEFT_RE.search(line)
        if left_m:
            active_names.pop(left_m.group(1), None)

    return tuple(active_names.values())


def evaluate_owner_identity(
    owner_username: str,
    whitelist: tuple[WhitelistEntry, ...],
    ops: tuple[OpEntry, ...],
    usercache: tuple[CachedPlayerEntry, ...],
    server_config: ServerConfigInfo | None,
) -> OwnerIdentityStatus | None:
    """Compare the owner-confirmed exact-case identity against server JSON files."""
    confirmed = (owner_username or "").strip()
    if not confirmed:
        return None

    expected_uuid = compute_offline_uuid(confirmed)
    online_mode = (
        server_config.online_mode
        if (server_config and server_config.exists)
        else None
    )

    wl_name = False
    wl_uuid = False
    wl_conflicts: list[str] = []
    for entry in whitelist:
        if entry.name == confirmed:
            wl_name = True
            if online_mode is True:
                wl_uuid = bool(entry.uuid.strip())
            elif entry.uuid.strip().lower() == expected_uuid.lower():
                wl_uuid = True
        elif entry.name.lower() == confirmed.lower() and entry.name not in wl_conflicts:
            wl_conflicts.append(entry.name)

    ops_name = False
    ops_uuid = False
    ops_level: int | None = None
    ops_conflicts: list[str] = []
    for op in ops:
        if op.name == confirmed:
            ops_name = True
            ops_level = op.level
            if online_mode is True:
                ops_uuid = bool(op.uuid.strip())
            elif op.uuid.strip().lower() == expected_uuid.lower():
                ops_uuid = True
        elif op.name.lower() == confirmed.lower() and op.name not in ops_conflicts:
            ops_conflicts.append(op.name)

    cache_conflicts = tuple(
        sorted({
            c.name
            for c in usercache
            if c.name.lower() == confirmed.lower() and c.name != confirmed
        })
    )

    if wl_uuid:
        wl_desc = "whitelisted (exact UUID match)"
    elif wl_conflicts:
        wl_desc = (
            f"NOT in whitelist (separate identity {', '.join(wl_conflicts)} listed instead)"
        )
    elif wl_name:
        wl_desc = "name in whitelist with non-matching UUID"
    else:
        wl_desc = "not in whitelist"

    ops_desc = f"operator (level {ops_level})" if ops_uuid else "not an operator"
    return OwnerIdentityStatus(
        confirmed_username=confirmed,
        expected_offline_uuid=expected_uuid,
        whitelist_name_present=wl_name,
        whitelist_uuid_present=wl_uuid,
        ops_name_present=ops_name,
        ops_uuid_present=ops_uuid,
        ops_level=ops_level,
        conflicting_whitelist_variants=tuple(sorted(wl_conflicts)),
        conflicting_ops_variants=tuple(sorted(ops_conflicts)),
        conflicting_cache_variants=cache_conflicts,
        summary=f"{confirmed} ({expected_uuid}) — {wl_desc}; {ops_desc}.",
    )


def analyze_identity_warnings(
    whitelist: tuple[WhitelistEntry, ...],
    ops: tuple[OpEntry, ...],
    usercache: tuple[CachedPlayerEntry, ...],
    online_players: tuple[OnlinePlayerRecord, ...],
    server_config: ServerConfigInfo | None,
    owner_status: OwnerIdentityStatus | None = None,
) -> tuple[IdentityWarning, ...]:
    """Detect offline-UUID, username-case, and access-policy risks without mutating data."""
    warnings: list[IdentityWarning] = []

    # Group distinct exact-case identities by lowercase name while keeping originals intact.
    by_lower: dict[str, dict[str, set[str]]] = {}

    def record(name: str, uid: str, origin: str) -> None:
        if not name:
            return
        bucket = by_lower.setdefault(name.lower(), {})
        label = f"{name} [{uid or 'no-uuid'} in {origin}]"
        bucket.setdefault(name, set()).add(label)

    for w in whitelist:
        record(w.name, w.uuid, "whitelist.json")
    for op in ops:
        record(op.name, op.uuid, "ops.json")
    for c in usercache:
        record(c.name, c.uuid, "usercache.json")
    for p in online_players:
        record(p.name, p.uuid, "online")

    whitelist_names = {w.name for w in whitelist if w.name}

    if owner_status is not None:
        if (
            not owner_status.whitelist_uuid_present
            and owner_status.conflicting_whitelist_variants
        ):
            variants_str = ", ".join(owner_status.conflicting_whitelist_variants)
            warnings.append(
                IdentityWarning(
                    code="owner_whitelist_case_conflict",
                    severity="warning",
                    title=(
                        f"Owner '{owner_status.confirmed_username}' missing from whitelist "
                        f"(only '{variants_str}' listed)"
                    ),
                    detail=(
                        f"Authoritative owner identity '{owner_status.confirmed_username}' "
                        f"(offline UUIDv3 {owner_status.expected_offline_uuid}) is NOT present in whitelist.json; "
                        f"only separate offline identity '{variants_str}' is listed. "
                        "Enabling white-list=true or enforce-whitelist=true while only the lowercase identity "
                        "is listed may prevent the owner from joining. No server files were modified."
                    ),
                    identities=(
                        owner_status.confirmed_username,
                        *owner_status.conflicting_whitelist_variants,
                    ),
                )
            )
        elif (
            server_config
            and server_config.whitelist is True
            and not owner_status.whitelist_uuid_present
        ):
            warnings.append(
                IdentityWarning(
                    code="owner_not_whitelisted",
                    severity="warning",
                    title=f"Owner '{owner_status.confirmed_username}' is not in whitelist.json",
                    detail=(
                        f"Whitelist is enabled, and owner-confirmed identity '{owner_status.confirmed_username}' "
                        f"(UUID {owner_status.expected_offline_uuid}) is not listed in whitelist.json."
                    ),
                    identities=(owner_status.confirmed_username,),
                )
            )

    for _lower_key, variants in sorted(by_lower.items()):
        if len(variants) < 2:
            continue
        exact_names = tuple(sorted(variants.keys()))
        uuid_pairs = ", ".join(
            f"{name} -> {compute_offline_uuid(name)}" for name in exact_names
        )
        wl_note = ""
        if any(name in whitelist_names for name in exact_names) and any(
            name not in whitelist_names for name in exact_names
        ):
            wl_note = (
                " One variant appears in whitelist.json while another does not; "
                "enabling white-list=true may block the non-listed casing."
            )
        warnings.append(
            IdentityWarning(
                code="username_case_mismatch",
                severity="warning",
                title=f"Offline-mode case mismatch: {' vs '.join(exact_names)}",
                detail=(
                    f"Minecraft offline-mode UUIDv3 values are case-sensitive ({uuid_pairs}). "
                    "These are treated as distinct identities by the server."
                    f"{wl_note} No identities have been merged or modified."
                ),
                identities=exact_names,
            )
        )

    online_mode = server_config.online_mode if (server_config and server_config.exists) else None
    if online_mode is False:
        for w in whitelist:
            if w.uuid_matches_offline is False:
                warnings.append(
                    IdentityWarning(
                        code="offline_uuid_mismatch",
                        severity="warning",
                        title=f"Whitelist UUID differs from offline UUIDv3 ({w.name})",
                        detail=(
                            f"whitelist.json stores {w.uuid} for '{w.name}', whereas offline-mode "
                            f"UUIDv3 is {w.expected_offline_uuid}."
                        ),
                        identities=(w.name,),
                    )
                )
        for op in ops:
            if op.uuid_matches_offline is False:
                warnings.append(
                    IdentityWarning(
                        code="offline_uuid_mismatch",
                        severity="warning",
                        title=f"Operator UUID differs from offline UUIDv3 ({op.name})",
                        detail=(
                            f"ops.json stores {op.uuid} for '{op.name}', whereas offline-mode "
                            f"UUIDv3 is {op.expected_offline_uuid}."
                        ),
                        identities=(op.name,),
                    )
                )
        for c in usercache:
            if c.uuid_matches_offline is False:
                warnings.append(
                    IdentityWarning(
                        code="cached_uuid_mismatch",
                        severity="info",
                        title=f"Cached UUID differs from offline UUIDv3 ({c.name})",
                        detail=(
                            f"usercache.json stores {c.uuid} for '{c.name}', whereas offline-mode "
                            f"UUIDv3 is {c.expected_offline_uuid} (may reflect an earlier online-mode cache entry)."
                        ),
                        identities=(c.name,),
                    )
                )

        if server_config and server_config.whitelist is False:
            warnings.append(
                IdentityWarning(
                    code="whitelist_disabled_offline_mode",
                    severity="warning",
                    title="Whitelist disabled while online-mode=false",
                    detail=(
                        "Any client able to reach the server socket can attempt to connect with any username. "
                        "Minecraft usernames are not Mojang-authenticated in offline mode."
                    ),
                )
            )
        elif (
            server_config
            and server_config.whitelist is True
            and server_config.enforce_whitelist is False
        ):
            warnings.append(
                IdentityWarning(
                    code="enforce_whitelist_disabled",
                    severity="info",
                    title="Whitelist enabled with enforce-whitelist=false",
                    detail=(
                        "Connected players removed from whitelist.json are not kicked automatically on whitelist reload."
                    ),
                )
            )

    return tuple(warnings)


def _merge_online_players(
    server_active: bool | None,
    process_health: ServerProcessHealth | None,
    server_config: ServerConfigInfo | None,
    journal_players: tuple[OnlinePlayerRecord, ...],
    journal_succeeded: bool | None,
) -> tuple[
    PlayerDataState,
    str,
    str,
    int | None,
    int | None,
    tuple[OnlinePlayerRecord, ...],
    tuple[OnlinePlayerRecord, ...],
]:
    max_players: int | None = None
    if process_health and process_health.players_max is not None:
        max_players = process_health.players_max
    elif (
        server_config
        and server_config.exists
        and server_config.max_players.strip().isdigit()
    ):
        max_players = int(server_config.max_players.strip())

    if server_active is False:
        return (
            PlayerDataState.CACHED_OFFLINE,
            "Offline (Cached Files)",
            "Server is stopped. Online player list is inactive; whitelist, ops, and usercache show last saved disk state.",
            0,
            max_players,
            (),
            (),
        )

    if server_active is None:
        return (
            PlayerDataState.UNAVAILABLE,
            "Unavailable (Status Pending)",
            "Systemd server state is not yet known; disk files are cached snapshots.",
            None,
            max_players,
            (),
            (),
        )

    # Server is active: SLP is the sole source for live player counts/samples.
    # Journal sessions are strictly unverified historical/session evidence.
    slp_ok = bool(process_health and process_health.slp_available is True)
    slp_count = process_health.players_online if (process_health and slp_ok) else None
    slp_sample = process_health.players_sample if (process_health and slp_ok) else ()
    hide_players = bool(server_config and server_config.hide_online_players is True)
    visible_journal = () if hide_players else journal_players

    if slp_ok and slp_count == 0:
        return (
            PlayerDataState.LIVE_VERIFIED,
            "Live (SLP Verified)",
            "0 players online — verified via localhost Server List Ping.",
            0,
            max_players,
            (),
            (),
        )

    if slp_ok and slp_count is not None and slp_count > 0:
        if slp_sample:
            records = tuple(
                OnlinePlayerRecord(
                    name=name,
                    uuid=uid or compute_offline_uuid(name),
                    source="Localhost SLP",
                    state_label="Live (SLP)",
                )
                for name, uid in slp_sample
            )
            if len(records) >= slp_count:
                return (
                    PlayerDataState.LIVE_VERIFIED,
                    "Live (SLP Verified)",
                    f"{slp_count} player(s) online — verified via localhost SLP.",
                    slp_count,
                    max_players,
                    records,
                    (),
                )
            return (
                PlayerDataState.LIVE_PARTIAL,
                "Live (Partial Sample)",
                f"{slp_count} player(s) online via SLP, but sample returned {len(records)} name(s).",
                slp_count,
                max_players,
                records,
                visible_journal,
            )

        if hide_players:
            return (
                PlayerDataState.LIVE_PARTIAL,
                "Live (Names Hidden)",
                f"{slp_count} player(s) online via SLP; hide-online-players=true hides player names.",
                slp_count,
                max_players,
                (),
                (),
            )

        return (
            PlayerDataState.LIVE_PARTIAL,
            "Live (Count Only)",
            f"{slp_count} player(s) online via SLP; player names unavailable in SLP sample.",
            slp_count,
            max_players,
            (),
            visible_journal,
        )

    # SLP unavailable, timed out, or disabled (enable-status=false) while server active.
    note = (
        process_health.slp_note
        if process_health and process_health.slp_note
        else "Localhost SLP unavailable."
    )
    if journal_succeeded is True and visible_journal:
        note = (
            f"{note} Live online count unavailable; unverified recent journal session evidence is shown separately."
        )
    return (
        PlayerDataState.UNAVAILABLE,
        "Live Status Unavailable",
        note,
        None,
        max_players,
        (),
        visible_journal if journal_succeeded is True else (),
    )


class PlayerInventoryService(QObject):
    """Read-only inspector for online players, whitelist, ops, and offline-UUID safety."""

    inventory_received = Signal(object)

    def __init__(
        self,
        server_dir: Path | None = None,
        unit_name: str = SERVER_UNIT,
        owner_username: str = DEFAULT_OWNER_USERNAME,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._server_dir = Path(server_dir) if server_dir else DEFAULT_SERVER_DIR
        self._unit_name = unit_name
        self._owner_username = owner_username
        self._runner = AsyncCommandRunner(self)
        self._in_flight = False

    @property
    def owner_username(self) -> str:
        return self._owner_username

    def set_owner_username(self, owner_username: str) -> None:
        self._owner_username = (owner_username or "").strip()

    @property
    def server_dir(self) -> Path:
        return self._server_dir

    @property
    def has_running_processes(self) -> bool:
        return self._runner.has_running_processes

    def _read_disk_files(
        self,
    ) -> tuple[
        bool,
        str,
        tuple[WhitelistEntry, ...],
        str,
        tuple[OpEntry, ...],
        str,
        tuple[BannedPlayerEntry, ...],
        str,
        tuple[CachedPlayerEntry, ...],
    ]:
        if not self._server_dir.is_dir():
            return (False, "missing", (), "missing", (), "missing", (), "missing", ())
        if not os.access(self._server_dir, os.R_OK | os.X_OK):
            return (
                True,
                "unreadable",
                (),
                "unreadable",
                (),
                "unreadable",
                (),
                "unreadable",
                (),
            )

        wl_state, wl_raw = _safe_read_json_list(self._server_dir / "whitelist.json")
        ops_state, ops_raw = _safe_read_json_list(self._server_dir / "ops.json")
        ban_state, ban_raw = _safe_read_json_list(
            self._server_dir / "banned-players.json"
        )
        uc_state, uc_raw = _safe_read_json_list(self._server_dir / "usercache.json")

        return (
            True,
            wl_state,
            parse_whitelist_entries(wl_raw),
            ops_state,
            parse_ops_entries(ops_raw),
            ban_state,
            parse_banned_entries(ban_raw),
            uc_state,
            parse_usercache_entries(uc_raw),
        )

    def refresh(
        self,
        server_active: bool | None,
        process_health: ServerProcessHealth | None = None,
        server_config: ServerConfigInfo | None = None,
    ) -> bool:
        if self._in_flight:
            return False

        def emit_result(
            journal_players: tuple[OnlinePlayerRecord, ...],
            journal_succeeded: bool | None,
            journal_error: str = "",
        ) -> None:
            (
                dir_exists,
                wl_state,
                whitelist,
                ops_state,
                ops,
                ban_state,
                banned,
                uc_state,
                usercache,
            ) = self._read_disk_files()

            if not dir_exists:
                inventory = PlayerInventory(
                    server_dir=str(self._server_dir),
                    directory_exists=False,
                    data_state=PlayerDataState.UNAVAILABLE,
                    state_label="Server Directory Unavailable",
                    data_source_note="Configured server directory was not found.",
                    error=f"Directory not found: {self._server_dir}",
                )
                self.inventory_received.emit(inventory)
                return

            (
                data_state,
                state_label,
                source_note,
                online_count,
                max_players,
                online_players,
                journal_sessions,
            ) = _merge_online_players(
                server_active=server_active,
                process_health=process_health,
                server_config=server_config,
                journal_players=journal_players,
                journal_succeeded=journal_succeeded,
            )

            owner_status = evaluate_owner_identity(
                owner_username=self._owner_username,
                whitelist=whitelist,
                ops=ops,
                usercache=usercache,
                server_config=server_config,
            )

            warnings = analyze_identity_warnings(
                whitelist=whitelist,
                ops=ops,
                usercache=usercache,
                online_players=online_players,
                server_config=server_config,
                owner_status=owner_status,
            )

            file_errors = []
            for fname, fstate in (
                ("whitelist.json", wl_state),
                ("ops.json", ops_state),
                ("banned-players.json", ban_state),
                ("usercache.json", uc_state),
            ):
                if fstate in {"malformed", "unreadable"}:
                    file_errors.append(f"{fname}: {fstate}")
            if journal_error:
                file_errors.append(journal_error)

            inventory = PlayerInventory(
                server_dir=str(self._server_dir),
                directory_exists=True,
                data_state=data_state,
                state_label=state_label,
                data_source_note=source_note,
                online_count=online_count,
                max_players=max_players,
                online_players=online_players,
                journal_sessions=journal_sessions,
                whitelist=whitelist,
                whitelist_file_state=wl_state,
                ops=ops,
                ops_file_state=ops_state,
                banned_players=banned,
                banned_file_state=ban_state,
                usercache=usercache,
                usercache_file_state=uc_state,
                owner_identity=owner_status,
                identity_warnings=warnings,
                error=" · ".join(file_errors),
            )
            self.inventory_received.emit(inventory)

        if server_active is not True:
            emit_result((), None)
            return True

        self._in_flight = True
        args = [
            "--user",
            "-u",
            self._unit_name,
            "-n",
            "200",
            "--no-pager",
            "-o",
            "short-iso",
        ]

        def on_journal(res: CommandResult) -> None:
            self._in_flight = False
            if res.succeeded:
                sessions = parse_sanitized_journal_sessions(res.stdout)
                emit_result(sessions, True)
            else:
                emit_result(
                    (),
                    False,
                    res.stderr.strip() or "Unable to read server journal.",
                )

        self._runner.run("journalctl", args, on_journal)
        return True

    def cleanup(self) -> None:
        self._runner.terminate_all()
