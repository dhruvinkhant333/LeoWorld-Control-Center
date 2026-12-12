# Safety model

The application runs as the normal desktop user.

It does not require root privileges, invoke sudo, edit server configuration,
change network exposure, or directly modify Minecraft world data.

Server operations use the existing allowlisted systemd user unit.

Backup operations must use the existing backup systemd service.
Authentication contents must never be displayed or logged.
