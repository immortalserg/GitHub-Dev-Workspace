# Changelog

## 1.0.2

- Add per-terminal clear button; discard previous transfer buffer and scrollback without restarting Bash.

## 1.0.1 — final hardening

- Reap terminal children on EOF and tab closure.
- Bound terminal transfer history and coalesce rendering.
- Harden code transfer and restrict updates to the official main branch.
- Validate backup workspace references and binary fields.
- Add uninstall script and dependency upgrade options.
- Validate installer scripts in CI.

## 1.0.0

- Embedded ChatGPT with persistent browser profile and per-workspace zoom.
- GitHub Actions monitoring, job details and desktop notifications.
- Linux PTY terminals with tabs, ANSI colors and incremental output transfer.
- Reviewed code insertion and Continue chat shortcut.
- Multiple workspaces, windows, layouts and session restoration.
- Settings backup, localization, tray integration and desktop installer.

### Known limitations

Live browser behavior, multi-monitor restoration and desktop installation require manual testing. Updates are not cryptographically signature-verified. Terminal history is bounded and may truncate old output.
