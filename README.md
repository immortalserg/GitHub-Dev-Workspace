# GitHub Dev Workspace

A Linux desktop workspace combining ChatGPT, GitHub Actions and a Bash terminal in one window.

[Русская документация](README.ru.md)

## Features

- Resizable three-panel layout, horizontal or vertical.
- Embedded ChatGPT with persistent browser sessions.
- GitHub Actions runs, jobs, steps and desktop notifications.
- Multiple projects, windows and terminal tabs.
- Transfer code blocks to the terminal without automatically executing them.
- Transfer new terminal output into the ChatGPT draft.
- Continue button appends “Дальше” and sends the draft.
- Settings backup and restore, system tray and Git-based updates.

## Installation

On Ubuntu/Xubuntu, as a regular desktop user:

```bash
git clone https://github.com/immortalserg/GitHub-Dev-Workspace.git
cd GitHub-Dev-Workspace
bash install.sh
gh auth login
```

The repository currently requires authorized GitHub access. Launch GitHub Dev Workspace from the applications menu. Sign in to ChatGPT in the embedded browser.

Optional: run `bash install.sh --autostart` to enable desktop autostart, or `bash install.sh --no-autostart` to disable it.

Chat page zoom is saved independently for each workspace.

## Usage

Select a workspace, open a ChatGPT conversation and select a GitHub repository. The terminal supports multiple tabs and working directories. Use the code-block Terminal button to stage commands, review them and press Enter when ready. The terminal transfer button appends new output to the chat draft. The Continue button sends the draft with “Дальше” appended.

Ctrl+N opens another workspace window; Ctrl+Q quits all windows. Ctrl+Shift+C/V copies/pastes in the terminal; Ctrl+mouse wheel changes terminal font size.

## Updates

Use the update button and restart all application windows after installation. Alternatively, close the application and run `git pull --ff-only`. Run the installer again if dependencies change.

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

## Limitations and security

Linux only. ChatGPT integration depends on the website interface and may need adjustments when it changes. Review all generated commands before executing them. Terminal staging checks foreground process and bracketed paste mode but is not a security sandbox. Terminal output may contain sensitive information; review it before sending. Settings backups are not encrypted and do not include browser cookies or GitHub credentials. Running terminal processes are not restored after restarting.

Version 1.0.1. See GitHub Actions for test results.
