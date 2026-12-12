# Security & Authorization Model

This specification expands [`../SAFETY.md`](../SAFETY.md) into concrete threat controls enforced across code, tests, and planned write gates.

---

## 1. Core Security Invariants (`Enforced`)

1. **No Shell Execution or Escalation:**
   - All subprocesses invoke `QProcess.start(program, arguments)` with explicit binary/argument allowlists (`shell=False`).
   - No `sudo`, setuid helpers, or background root daemons.
2. **Strict Authentication & Secret Isolation:**
   - Authentication mod files (`offline-utils-auth.json`, `offline-utils.json`) are strictly excluded from player parsers; backup structural verification inspects only existence and size via `lstat`/`stat` without `open()`/`read()`.
   - Tailscale `PublicKey`, `NodeKey`, `AuthURL`, and peer WAN `Addrs` are stripped during parsing.
   - Alert payloads run through `sanitize_alert_text()` before recording or notification delivery.
3. **Filesystem & Symlink Traversal Defenses:**
   - Subpath validation resolves directory components and rejects symlinks escaping snapshot/server roots (`_check_safe_subpath`).
   - Metadata reads (`server.properties`, `whitelist.json`, `ops.json`) use `lstat` + `O_NOFOLLOW` + `fstat` with bounded read sizes (`MAX_METADATA_JSON_BYTES = 5 MiB`).
   - Automated world overwrite/restore is disabled; Restore generates `shlex.quote`-escaped non-destructive CLI steps.
4. **Network Safety Defaults:**
   - `127.0.0.1` is enforced as the safe loopback bind posture.
   - Wildcard (`0.0.0.0`, `::`) or LAN interface binds raise `POTENTIAL_LAN_EXPOSURE` alerts.
   - Truthy `AllowFunnel` triggers `PUBLIC_EXPOSURE_DETECTED` critical alerts. Funnel is never enabled automatically.

---

## 2. Offline-Mode Identity & Threat Boundaries

- When `online-mode=false`, usernames are **not** authenticated by Mojang/Microsoft at the TCP layer.
- Java offline UUIDs derive from `UUID.nameUUIDFromBytes("OfflinePlayer:" + exactCaseUsername)`. Different casings (`PlayerOne` vs `playerone`) produce completely distinct UUIDs and inventories.
- Whitelist checks must never treat an offline-mode whitelist or IP `127.0.0.1` behind a proxy as cryptographic identity proof.

---

## 3. Required Contract for Future Mutating Operations (`v0.4`–`v1.0`)

Every future state-changing action (privacy profiles, whitelist edits, gameplay configs, restores) must explicitly define:

| Gate Element | Requirement |
|---|---|
| **Capability Check** | Confirm active `ServerAdapter` / supervisor actually supports the operation. |
| **Authorization** | Verify user intent; enforce explicit UI confirmation (`QMessageBox` / diff review). |
| **Validation** | Reject invalid ports, non-loopback unintended binds, path traversal, or malformed values. |
| **Impact Preview** | Show current vs proposed values, restart impact, and affected files/players. |
| **Execution Strategy** | Atomic temp-file + `os.replace()` for configs, backup copy before overwrite, or allowlisted `systemd --user`. |
| **Verification** | Probe actual post-action state (never trust command exit status blindly). |
| **Audit Event** | Emit redacted operational record (action, target, outcome, timestamp — no secrets). |
| **Failure & Rollback** | Preserve `.pre-change` snapshots and document deterministic rollback path. |
