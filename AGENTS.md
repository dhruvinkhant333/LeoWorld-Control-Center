# Agent & Maintainer Operating Instructions (`LeoWorld-Control-Center`)

This repository contains **LeoWorld Control Center**, a local-first Python + PySide6 desktop management application for Minecraft servers on Fedora Linux / KDE Plasma.

## Authoritative Guardrails

1. **Preserve Host Infrastructure:** Never start, stop, restart, or modify real Minecraft systemd units, backup timers/services, `server.properties`, `whitelist.json`, `ops.json`, world saves, `firewalld` rules, or Tailscale Serve/Funnel during development or automated tests.
2. **Never Read Authentication Secrets:** Never open, read, parse, log, or display `offline-utils-auth.json` or related mod credential files. Snapshot checks may only inspect file existence and `lstat`/`stat` metadata without following untrusted symlinks.
3. **Architecture Separation:** Keep domain data in `src/leoworld_control_center/models/`, business logic and subprocess/file parsing in `src/leoworld_control_center/core/`, and Qt 6 presentation logic in `src/leoworld_control_center/ui/`.
4. **No Shell Execution or Escalation:** Use `AsyncCommandRunner` with explicit executable and argument allowlists (`shell=False`). Never invoke `sudo`.
5. **Honest Compatibility & Status:** Distinguish completed work, work under review, planned roadmap items, and proposals clearly. Never fabricate test runs, metrics, screenshots, or engine support.
6. **Public Hygiene:** Never commit host-specific absolute paths, real tailnet IPs/DNS names, real usernames/UUIDs, logs, or `settings.json`. Use synthetic fixtures in `tests/` and `docs/`.
7. **Git Governance:** Never run destructive Git commands (`reset --hard`, `clean -fd`, `push --force`), select a license, tag, or publish without explicit owner authorization.

## Required Verification Before Hand-off

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
git diff --check
```

## Key References

- Product & Roadmap: [`docs/PRODUCT_CHARTER.md`](docs/PRODUCT_CHARTER.md), [`docs/PRODUCT_ROADMAP.md`](docs/PRODUCT_ROADMAP.md)
- Safety & Architecture: [`docs/SAFETY.md`](docs/SAFETY.md), [`docs/architecture/SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md), [`docs/architecture/SECURITY_MODEL.md`](docs/architecture/SECURITY_MODEL.md)
- Developer Guides: [`docs/development/ENGINEERING_STANDARDS.md`](docs/development/ENGINEERING_STANDARDS.md), [`docs/development/TESTING_STRATEGY.md`](docs/development/TESTING_STRATEGY.md)
