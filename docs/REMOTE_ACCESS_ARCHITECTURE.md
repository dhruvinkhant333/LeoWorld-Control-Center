# Private Remote-Access Architecture (`v0.2` Design)

> **Status**: Research & Architecture Design Only — **Not Activated**.
> No `server.properties`, `systemd` unit, `firewalld`, or Tailscale Serve/ACL settings have been modified.

---

## 1. Verified Reference Baseline

Representative read-only baseline for a local-first Fedora Workstation host:

- **Minecraft server (`leoworld-26.4.service`)**:
  - `server-ip=127.0.0.1`, `server-port=25565`
  - `ss -H -ltn 'sport = :25565'` shows listening solely on `[::ffff:127.0.0.1]:25565` (loopback).
  - When `online-mode=false`, Mojang/Microsoft account verification is disabled; access control relies on host firewall isolation, whitelist configuration, and any active authentication mod.
  - Local authentication may rely on a mod such as `offline-utils` (whose auth store is never read by LeoWorld CC).
- **Tailscale (`tailscaled`)**:
  - Running on `tailscale0` with synthetic example addresses `100.64.0.10/32` and `fd00::10/128`.
  - Baseline inactive Serve output: `tailscale serve status` reports `No serve config` (no Serve, no Funnel).
- **Host Firewall (`firewalld`)**:
  - Example default zone (`FedoraWorkstation` on `eth0`) permits `1025-65535/tcp` and `1025-65535/udp`.
- **Backup Script Safety Guard (`~/.local/bin/leoworld-backup`)**:
  - Gracefully stops `leoworld-26.4.service` and **aborts the backup** if `ss -H -ltn 'sport = :25565'` matches any active listener before copying world data.

---

## 2. Critical Security & Operational Constraints

1. **Fedora Workstation LAN Exposure Trap (`0.0.0.0` is unsafe)**:
   Because `FedoraWorkstation` allows `1025-65535/tcp` on `eth0`, binding Minecraft to `0.0.0.0` (wildcard) would immediately expose port `25565` to the local Wi-Fi/LAN.
2. **Network Privacy != Player Authentication (`online-mode=false`)**:
   Tailscale authenticates *devices* on the tailnet and encrypts transport. With `online-mode=false`, Minecraft does *not* verify Mojang/Microsoft account ownership — anyone able to reach the socket can claim any username unless application-level auth (`offline-utils`) and `white-list=true` enforce access.
3. **Backup Script Port-25565 Collision**:
   Any proxy or socket unit that keeps port `25565` in `LISTEN` state while `leoworld-26.4.service` is stopped will cause `leoworld-backup` to abort with `ERROR: Minecraft port still active`.

---

## 3. Architecture Options Compared

| Option | Bind / Transport | LAN (`eth0`) Risk | Backup `ss :25565` Safe? | Startup Resilience | Player Setup Complexity |
|---|---|---|---|---|---|
| **A. Wildcard Bind (`0.0.0.0:25565`)** | Direct host bind | **High** (exposed by `FedoraWorkstation` zone) | Yes | High | Low |
| **B. Direct Tailscale IP Bind (`server-ip=100.64.0.10`)** | Direct on `tailscale0` | None (not on `eth0`) | Yes | **Medium** (fails if `tailscale0` down at boot; drops `127.0.0.1`) | Low |
| **C. Loopback + `tailscale serve --tcp` (no Funnel)** | `tailscaled` tailnet TCP forwarder → `127.0.0.1:25565` | None | **Requires verification** (use alternate tailnet port or verify `ss` output) | **High** (`127.0.0.1` independent of `tailscaled`) | Low |
| **D. Loopback + `systemd-socket-proxyd` on `100.64.0.10`** | User/system systemd proxy bound to `100.64.0.10` → `127.0.0.1:25565` | None | Safe if `BindsTo=leoworld-26.4.service` or alternate tailnet port | **High** | Low |
| **E. Loopback + SSH Tunnel (`ssh -L 25565:127.0.0.1:25565`)** | Client SSH tunnel over Tailscale | None | Yes | **High** | **High** (requires SSH access & command per player) |

---

## 4. Recommendation

### Primary Recommendation (for invited tailnet players): **Keep `server-ip=127.0.0.1:25565` + Tailnet-Only Forwarder (Option C or D)**

1. **Do not bind Minecraft to `0.0.0.0`** and **do not enable Tailscale Funnel**.
2. Keep `server.properties` at `server-ip=127.0.0.1` so `leoworld-26.4.service` always starts reliably even if Tailscale is temporarily offline, and localhost clients continue working unchanged.
3. Expose Minecraft privately to authorized tailnet peers using **one** of:
   - **Option C (`tailscale serve --bg --tcp=25565 tcp://127.0.0.1:25565`)** *if* verified that `ss -H -ltn 'sport = :25565'` returns empty when `leoworld-26.4.service` is stopped (otherwise serve on tailnet port `25566` → `127.0.0.1:25565`), **or**
   - **Option D (`systemd-socket-proxyd`)** listening strictly on `100.64.0.10:25565` with `BindsTo=leoworld-26.4.service` and `PartOf=leoworld-26.4.service` so stopping Minecraft for backup automatically stops the forwarder and frees `:25565`.
4. **Immediate Zero-Config Alternative (Option E)**: For technical operators only, `ssh -N -L 25565:127.0.0.1:25565 <user>@<tailnet-host>` works today with zero host configuration changes.

---

## 5. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Accidental public internet exposure via Funnel | Never configure `tailscale funnel`; verify `tailscale serve status --json` shows tailnet-only `AllowFunnel: false` (or absent). |
| Broad tailnet access if multiple untrusted devices share tailnet | Restrict access via Tailscale ACLs (`dst: ["tag:minecraft:25565"]`) to explicit friends/devices. |
| Username spoofing under `online-mode=false` | Keep `offline-utils` password auth active, enable `white-list=true` & `enforce-whitelist=true`, and limit tailnet peers. |
| Source IP masking (`127.0.0.1`) behind local proxy | Expected trade-off; rely on Tailscale ACLs + `offline-utils` per-account auth rather than IP bans. |
| Backup aborted due to lingering `:25565` listener | Bind forwarder lifecycle with `BindsTo=leoworld-26.4.service` or use a distinct tailnet-facing port (`25566`) forwarded to `127.0.0.1:25565`. |

---

## 6. Future Activation Checklist (Requires Explicit Owner Approval)

1. Confirm backup safety test (`systemctl --user stop leoworld-26.4.service` → verify `ss -H -ltn 'sport = :25565'` is empty when forwarder is configured/stopped).
2. Enable `white-list=true` and `enforce-whitelist=true` in `server.properties` (outside LeoWorld CC).
3. Apply Tailscale ACL policy limiting Minecraft port access to approved tailnet peers.
4. Activate the chosen tailnet-only forwarder (Option C or D) and verify:
   - `eth0` LAN IP refuses connections on `25565`,
   - `100.64.0.10` accepts private tailnet connections,
   - `leoworld-backup.service` completes cleanly end-to-end.
