# macOS installation / Установка на macOS

## Requirements / Требования

Choose the DMG matching your Mac: `arm64` for Apple Silicon, `x86_64` for Intel. Builds are unsigned and not notarized; installation and runtime compatibility are pending verification.

Выберите DMG для своего процессора. Сборки пока не подписаны и не нотарифицированы; совместимость требует проверки.

Install Homebrew from https://brew.sh and run:

```sh
brew install bash gh
gh auth login
gh auth status
```

Python is bundled in the packaged application. GitHub CLI and modern Bash are external dependencies.

## Installation / Установка

Open the DMG and drag GitHub Dev Workspace.app into Applications. Launch from Finder. If macOS blocks the unsigned build, verify its provenance before deciding whether to authorize it in System Settings. Do not disable Gatekeeper globally.

Откройте DMG, перенесите приложение в Applications и запустите из Finder. Если macOS блокирует неподписанное приложение, сначала проверьте его происхождение. Не отключайте Gatekeeper глобально.

## Updates / Обновление

Close all application windows, download the matching newer DMG from the repository Releases page, and replace the application in Applications. Settings and browser profile are stored separately from the bundle. Export settings before updating. Private repository access is required for downloads.

Закройте все окна, скачайте новый DMG соответствующей архитектуры и замените приложение. Настройки и профиль браузера хранятся отдельно. Перед обновлением экспортируйте настройки.

## Source installation / Установка из исходников

```sh
bash install.sh
.venv/bin/python main.py
```

## Validation checklist / Проверка

- Launch from Finder; verify GitHub repositories and Actions.
- Verify ChatGPT and Claude login, quick messages and terminal transfers.
- Verify Bash staging without automatic execution.
- Verify notifications, multiple windows, restart and settings restoration.
- Repeat on Intel and Apple Silicon.
