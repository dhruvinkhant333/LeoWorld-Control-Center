# Management Transports & Networking Boundaries

LeoWorld Control Center separates **lifecycle supervision**, **game connectivity**, and **server management transports** into independent layers.

---

## 1. Current Transports (`v0.2.0` Committed + `v0.3` In Review)

| Interface / Channel | Mode | Target Scope | Notes |
|---|---|---|---|
| **Systemd User D-Bus (`systemctl --user`)** | Read-only status + confirmed Start/Stop/Restart | Local host only | Guarded via allowlisted units (`SystemdClient`) |
| **Systemd Journal (`journalctl --user`)** | Read-only bounded history & live follow | Local host only | Redacts `/login`/`/register`/`/changepassword` credentials in parsers |
| **Minecraft Server List Ping (SLP)** | Read-only TCP ping (`QTcpSocket`) | `127.0.0.1:<port>` | Non-blocking local sample only; distinguishes SLP vs historical journal sessions |
| **Process & Storage CLI Probes** | Read-only (`ps`, `ss`, `df`, `findmnt`, `btrfs`, `du`, `firewall-cmd`) | Local host only | Executed via `AsyncCommandRunner` (`shell=False`, allowlisted) |
| **Tailscale Inspection** | Read-only (`tailscale --version`, `status --json`, `serve status --json`) | Local host / Tailnet metadata | Strips secrets/WAN `Addrs`; detects Funnel exposure (`AllowFunnel`) |

### Game Connectivity vs Host Management Separation
- Keeping Minecraft bound to `127.0.0.1` preserves reliable startup independence from `tailscaled` and prevents LAN exposure when host firewall zones allow high user ports.
- Private tailnet forwarding (`tailscale serve --bg --tcp=25565 tcp://127.0.0.1:25565`) is documented as an owner-gated **game transport** design in [`../REMOTE_ACCESS_ARCHITECTURE.md`](../REMOTE_ACCESS_ARCHITECTURE.md) (not auto-enabled by the app).
- Backup port-collision guard compatibility (`ss -H -ltn 'sport = :25565'` when stopped) requires an explicit live verification gate before Serve activation.

---

## 2. Planned Management Transports (`v0.4`–`v0.9`)

1. **Localhost MSMP Adapter (`wss://127.0.0.1:<port>`) *(Planned `v0.7`)*:**
   - Uses Minecraft Java `1.21.9+` JSON-RPC 2.0 over WebSocket strictly on loopback (`127.0.0.1` / `localhost`).
   - Queries `rpc.discover` on connect rather than assuming method names.
   - Reads bearer token strictly in-memory when explicitly enabled; never exposed via Tailscale Serve, Funnel, or UI logs.
2. **Validated File-Based Config Writer *(Planned `v0.5`–`v0.6`)*:**
   - Diff preview + pre-change timestamped backup + atomic `os.replace` for `server.properties`, `whitelist.json`, `ops.json`, YAML/TOML plugin/mod configs, flagging restart requirements honestly.
3. **Optional Companion IPC *(Future Evaluation)*:**
   - Local Unix domain socket (`0600`) for features unsupported by vanilla MSMP (such as `mayfly` Survival Hybrid Builder mode).
4. **Localhost Opt-In RCON *(Fallback Only)*:**
   - Never mandatory due to plaintext credentials and arbitrary console execution surface.
