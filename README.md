# GlassGuard (MVP)

Cross-platform Python background app (Windows + macOS) that:
- every N minutes checks if the webcam is available
- if webcam is not available, shows a notification
- if webcam is available, runs a glasses check (placeholder for now)
- provides break reminders (micro + long)
- stores settings + logs locally in JSON / JSONL (no database)

## Run in PyCharm/PyStorm
1) Create a venv
2) Install requirements
3) Run: src/glassguard/main.py

## Storage locations
- Windows: %APPDATA%\GlassGuard\
- macOS: ~/Library/Application Support/GlassGuard/
- Linux: ~/.glassguard/

Files:
- settings.json
- events.jsonl

## Notes
- Glasses detection is "unknown" in this MVP. We'll plug a real model in the next step.
