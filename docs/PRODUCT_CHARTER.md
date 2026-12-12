# Product Charter & Universal Architecture

- **Product Name:** LeoWorld Control Center
- **Short Name:** LeoWorld CC
- **Repository:** `LeoWorld-Control-Center`
- **Primary Language:** Python (`>= 3.12`)
- **Desktop Framework:** PySide6 / Qt 6
- **Initial Verified Platform:** Fedora Linux / KDE Plasma
- **Architecture:** Local-first, modular, capability-driven
- **Audience:** Personal Minecraft server owners and the wider server-management community
- **Management Model:** Full management through controlled, explicitly authorized interfaces
- **License Status:** MIT ([`LICENSE`](../LICENSE), Copyright (c) 2026 LeoWorld); earlier public snapshots (`0d5db21`–`822f485`) remain under their original `Apache-2.0` terms

---

## 1. Vision

Build a universal Minecraft Server Management Platform that enables users to discover, monitor, configure, secure, operate, and maintain Minecraft servers through one coherent native desktop application.

The application supports diverse Minecraft editions, versions, server implementations, and management interfaces without assuming that every server exposes identical capabilities.

## 2. Core Product Principles

1. **Universal through adapters, not hardcoded assumptions.**
2. **Local-first operation and user-controlled data.**
3. **Full management with explicit authorization boundaries.**
4. **Honest capability and compatibility reporting.**
5. **Safe operations with preview, validation, and post-action verification.**
6. **No automatic public exposure.**
7. **Accessible, refined, and responsive desktop experience.**
8. **Testable services separated from the user interface.**
9. **Backward compatibility and migration safety.**
10. **Transparent development and professional engineering standards.**

## 3. Product Domains

- Server lifecycle and process management
- Multi-server profiles and validated discovery
- Server implementation and runtime/version detection
- Player, operator, and permission management
- Gameplay configuration and Hybrid Builder Mode
- Performance and resource monitoring
- Backup structural verification and recovery readiness
- Network connectivity diagnostics and privacy profiles
- Notifications and desktop automation
- Security, operation audit history, and diagnostics
- Application preferences and desktop integrations

## 4. Universal Compatibility Principles

Target implementations:

- Vanilla Java Edition
- Fabric
- Paper
- Purpur
- Forge
- NeoForge
- Bedrock Dedicated Server

Compatibility is determined per feature, loader, and Minecraft version—never inferred from a server family name alone. Every adapter declares supported capabilities, required transport, version constraints, permission requirements, and known limitations.

## 5. Security, Privacy & Governance Commitments

- Server lifecycle, Tailscale connectivity, remote accessibility, and privacy preferences remain independent concerns.
- Public internet exposure (such as Tailscale Funnel or wildcard LAN binds) is never enabled automatically.
- Every mutating action must define capability requirements, authorization, validation, impact preview, confirmation, verification, audit logging, and recovery behavior.
- Releases follow milestone governance (`main` stable branch, focused feature/fix branches, pull requests, automated CI, and explicit owner release authorization).
- Engineering records and portfolio evidence reflect strictly verified work and tests without fabricated metrics or unearned capability claims.

See [`PRODUCT_ROADMAP.md`](PRODUCT_ROADMAP.md), [`PRODUCT_REQUIREMENTS.md`](PRODUCT_REQUIREMENTS.md), [`SAFETY.md`](SAFETY.md), and [`architecture/SYSTEM_ARCHITECTURE.md`](architecture/SYSTEM_ARCHITECTURE.md).
