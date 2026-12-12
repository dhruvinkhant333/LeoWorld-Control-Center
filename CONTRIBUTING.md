# Contributing to LeoWorld Control Center

Thank you for your interest in contributing to **LeoWorld Control Center**.

## Development Principles

- **Local-First & Safe by Default:** Never auto-expose services publicly, never add `shell=True`, never invoke `sudo`, and never mutate world saves, backup retention, firewall rules, or Tailscale config without explicit user confirmation and documented approval gates.
- **Modular Architecture:** Follow the `models/` → `core/` → `ui/` separation (`docs/architecture/SYSTEM_ARCHITECTURE.md`). Keep domain logic out of PySide6 widgets.
- **Honest Compatibility:** Never claim support for a server engine, Minecraft version, or management transport without verified runtime/version handling and tests.
- **No Sensitive Data:** Never commit real server paths, private tailnet IPs/DNS names, authentication secrets, player UUIDs/credentials, or world/backup files. Use synthetic fixtures in tests and docs.

## Local Setup

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --no-build-isolation --no-deps -e .
pip install pytest
```

## Verification Checklist

Run before opening a pull request:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
git diff --check
```

## Pull Request & Commit Guidelines

1. Branch from `main` using focused feature or fix branches (`feature/<topic>`, `fix/<topic>`, `docs/<topic>`).
2. Keep pull requests scoped to one milestone stage or defect fix.
3. Add regression tests using mocks and `tmp_path` fixtures for every bug fix and new feature.
4. Keep documentation (`CHANGELOG.md`, `docs/`) updated when behavior, compatibility, or safety boundaries change.
5. Do not add or change license metadata (`LICENSE` / `pyproject.toml`) without project owner approval.
