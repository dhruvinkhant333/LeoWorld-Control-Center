# Architecture Decision Records (ADRs)

Lightweight record of settled architectural decisions and their rationales.

---

## ADR-001: Keep Minecraft Bound to `127.0.0.1` + Private Tailnet Forwarding Design
- **Context:** Fedora Workstation's default `firewalld` zone permits high TCP ports on the wireless LAN interface, so `0.0.0.0` exposes Minecraft to untrusted LAN peers, while binding directly to a Tailscale IP couples server startup to `tailscaled`.
- **Decision:** Keep `server-ip=127.0.0.1` invariant; monitor bind posture via `ss` and `Tailscale Serve` via `tailscale serve status --json`; keep Serve activation manual and owner-gated (`AllowFunnel` strictly flagged if enabled).
- **Consequence:** Server starts reliably offline and stays invisible on LAN; remote access requires explicit owner gate completion (including live verification against `leoworld-backup`'s port-`25565` guard).

## ADR-002: Strict `models/` → `core/` → `ui/` Separation & Allowlisted `QProcess`
- **Context:** Embedding CLI execution inside Qt widgets makes unit testing brittle and mixes privilege/shell logic with UI state.
- **Decision:** All domain objects live as frozen dataclasses/`StrEnum` in `models/`; external tools execute exclusively through `AsyncCommandRunner` (`shell=False`, frozen binary allowlist); PySide6 pages only render snapshots and emit signals.
- **Consequence:** Core logic tests run deterministically in `< 2s` with mocks and `tmp_path` fixtures without touching host infrastructure.

## ADR-003: Metadata-Only Authentication Config Policy
- **Context:** Mod-based offline authentication files (`offline-utils-auth.json`) hold sensitive password hashes/salts.
- **Decision:** Exclude auth files completely from player inventory readers (`core/players.py`); inspect backup snapshot auth files solely via `lstat`/`stat` existence & non-zero size checks with intra-snapshot symlink containment (`core/backup_verify.py`).
- **Consequence:** Zero risk of credential leakage into logs, diagnostics UI, notifications, or bug reports.

## ADR-004: Localhost-Only MSMP Over Mandatory RCON *(Planned `v0.7`)*
- **Context:** Older server tools require RCON, which sends plaintext passwords and allows arbitrary console commands over TCP.
- **Decision:** Support safe restart-gated file edits (`v0.5`–`v0.6`) and target Minecraft `1.21.9+` native MSMP (`wss://127.0.0.1`) with dynamic `rpc.discover` capability probing (`v0.7`), keeping RCON strictly optional/non-mandatory.
- **Consequence:** Cleaner structured management on modern servers without forcing plaintext RCON exposure.

## ADR-005: Capability-Driven `ServerAdapter` Architecture *(Planned `v0.5`)*
- **Context:** Vanilla, Fabric, Paper, Purpur, Forge, NeoForge, and Bedrock Dedicated Server expose incompatible configs, plugin/mod models, and live protocols.
- **Decision:** Decouple UI controls behind `ServerProfile` + `ServerAdapter` capability declarations (`AdapterDescriptor`), hiding or disabling unsupported controls honestly rather than assuming universal behavior.
- **Consequence:** Safe extensible path from the initial `systemd --user` Fabric instance toward a universal server-management platform.
