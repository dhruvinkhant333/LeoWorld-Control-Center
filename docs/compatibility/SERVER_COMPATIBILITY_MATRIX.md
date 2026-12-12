# Server Compatibility Matrix

> **Honest Compatibility Policy:** Capabilities listed as **Implemented** or **In Review** are backed by running code and automated tests. All multi-engine targets marked **Planned** require dedicated adapters (`v0.5+`) and are **not** supported today.

---

## 1. Current Support Status

| Implementation / Edition | Version Scope | Status | Verified Capabilities | Known Limitations & Constraints |
|---|---|---|---|---|
| **Fabric (Java Edition)** via `systemd --user` | `26.4` (single local instance) | **Implemented (`v0.2.0`) / Enhanced (`v0.3` in review)** | Service status & Start/Stop/Restart; journal console; localhost SLP; process/cgroup metrics; Tailscale/port diagnostics; read-only `server.properties`/whitelist/ops inspection; snapshot verification; desktop alerts | Single hardcoded unit/directory assumption until `v0.5`; read-only config/restore; no live gamerule/player mutation yet |
| **Vanilla Java Edition** | `1.21.9+` / `26.x` | **Planned (`v0.5`–`v0.7`)** | *Not implemented* | Target for generic `ServerProfile` + localhost MSMP (`rpc.discover`) adapter |
| **Paper / Purpur** | Modern Java releases | **Planned (`v0.5`–`v0.7`)** | *Not implemented* | Split world folders (`world`, `world_nether`, `world_the_end`), YAML configs, optional companion plugin for Hybrid Builder |
| **Spigot** | Java Edition | **Planned (`v0.5`+)** | *Not implemented* | MSMP availability varies by base Minecraft version; older versions require offline/restart-gated config |
| **Forge / NeoForge** | Modded Java Edition | **Planned (`v0.5`+)** | *Not implemented* | World-scoped `serverconfig/*.toml` and loader behavior require version-specific verification |
| **Bedrock Dedicated Server (BDS)** | Linux native Bedrock | **Planned (`v0.5`+)** | *Not implemented* | Uses RakNet UDP query, `allowlist.json`, `permissions.json`, and XUIDs (no MSMP, no Java SLP) |

---

## 2. Transport & Feature Matrix

| Feature | Current (`v0.2.0` + `v0.3` review) | Planned Adapter Support (`v0.5`–`v0.7`) |
|---|---|---|
| Systemd user lifecycle | Supported (allowlisted host unit) | Profile-registered unit (`v0.5` / `v0.8`) |
| Journal log streaming | Supported (read-only) | Profile-aware supervisor stream |
| Player list accuracy | Localhost SLP + bounded journal history | Live MSMP `minecraft:players/` (`1.21.9+`, `v0.7`) |
| Whitelist / Ops editing | Read-only inspection only | Diff-previewed atomic JSON / MSMP (`v0.6`–`v0.7`) |
| Gameplay settings & Builder Mode | Not implemented | Capability-gated Gameplay Studio (`v0.6`) |
| World backup & restore | Inventory + read-only verification + preflight CLI guide | Guided non-destructive backup/restore workflows |
