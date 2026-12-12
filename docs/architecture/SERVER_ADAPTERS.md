# Server Adapters Architecture *(Planned — Target `v0.5`)*

> **Status:** Architectural specification for `v0.5+`. Current `v0.2.0`/`v0.3` code targets a single local `systemd --user` Fabric Java deployment and does **not** yet load multi-engine adapters.

---

## 1. Design Goal

Replace single-server unit and path assumptions with explicit **Server Profiles** and capability-declaring **Server Adapters** so the UI only enables controls actually supported by the inspected server software and version.

## 2. Proposed `ServerAdapter` Contract

Every adapter implementation will report an immutable `AdapterDescriptor`:

- `edition`: `"java"` | `"bedrock"`
- `implementation`: `"vanilla"` | `"fabric"` | `"paper"` | `"purpur"` | `"forge"` | `"neoforge"` | `"bedrock_dedicated"` | `"legacy"`
- `minecraft_version`: detected version string (e.g., `"26.4"`, `"1.21.11"`)
- `loader_version`: loader string when applicable
- `runtime_requirements`: Java / native runtime requirements
- `management_transport`: primary verified transport (`"msmp_ws"`, `"offline_files"`, `"companion_ipc"`, `"bds_query"`)
- `supported_capabilities`: `frozenset[Capability]`
- `unsupported_capabilities`: `{Capability: "Explicit user-facing reason"}`
- `restart_requirements`: per-setting `"live"` vs `"restart_required"` metadata
- `config_sources`: declared schema/validator bindings (`properties`, `json`, `yaml`, `toml`, `nbt`)

## 3. Compatibility Honesty Rule

1. Never infer MSMP, gamerule, YAML, or Hybrid Builder support solely from folder layout or server brand name.
2. Probe live capabilities at runtime (`rpc.discover` for MSMP `1.21.9+`, companion handshake where present) and report `"Unknown"` or `"Unsupported"` when verification is incomplete.
3. Require validated discovery plus explicit owner confirmation before registering any `ServerProfile` path or systemd unit.
4. Keep existing default server files untouched—discovery adapts to the user's server layout without forced directory migrations.

See [`../compatibility/SERVER_COMPATIBILITY_MATRIX.md`](../compatibility/SERVER_COMPATIBILITY_MATRIX.md) for current vs planned target implementations.
