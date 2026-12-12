## Summary

<!-- Describe what this PR changes and which milestone/stage it targets. -->

## Type of Change

- [ ] Bug fix (non-breaking)
- [ ] Feature (scoped to approved milestone/stage)
- [ ] Security or privacy hardening
- [ ] Documentation / CI / governance update

## Architecture & Safety Checklist

- [ ] Domain models (`models/`), core services (`core/`), and Qt UI (`ui/`) remain cleanly separated.
- [ ] No `shell=True`, no `sudo` / privilege escalation, and allowlisted executables only.
- [ ] No real server mutations, live service restarts, Tailscale/firewall edits, or `offline-utils-auth.json` reads in code or tests.
- [ ] All tests use synthetic fixtures/mocks — zero private IPs, tailnet names, host paths, credentials, or player records included.
- [ ] Existing behavior and backward compatibility (`AppSettings.from_mapping`, etc.) preserved.

## Verification Run Locally

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
git diff --check
```

- Test count / result:
- Remaining limitations or follow-up items:
