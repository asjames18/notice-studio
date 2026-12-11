# Notice Studio

A Windows app for writing institutional notices in English and Spanish, side by side, with AI that runs on your own PC.

[![Latest release](https://img.shields.io/github/v/release/asjames18/notice-studio)](https://github.com/asjames18/notice-studio/releases/latest)
![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?logo=windows&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Overview

A local Windows app for writing institutional notices in English and Spanish, side by side, with AI that runs on your own PC (Ollama). Draft, edit either side and re-sync the other, check that dates, times, links, numbers and names match in both languages, see reading levels, get subject lines and SMS/social versions, then copy or export. It never sends anything.

![Notice Studio with an English and a Spanish notice side by side and the consistency checks](docs/screenshot-notice-studio.png)

The screenshot uses made-up sample data (example.edu).

## Download

- [Latest GitHub release](https://github.com/asjames18/notice-studio/releases/latest) — `NoticeStudio-Setup-1.0.0.zip` (11 MB, includes its own Python, so it works on a fresh PC)
- [melanatedintech.com/apps](https://melanatedintech.com/apps)

Current release: **1.0.0**. Open the zip and double-click `Install-NoticeStudio.cmd`. If Windows SmartScreen warns that the installer isn't code-signed, click **More info**, then **Run anyway**. No admin rights are needed. Press **Ctrl+Alt+B** to open the app. Drafting needs [Ollama](https://ollama.com) with a chat model such as `hermes3:8b`. The full guide is in [packaging/README.md](packaging/README.md).

SHA-256 of `NoticeStudio-Setup-1.0.0.zip`:

```
c6fc4cb7d083550c37c3d368e32b1efdef6b1b3e5553658c7da403e68158344c
```

On Windows: `certutil -hashfile NoticeStudio-Setup-1.0.0.zip SHA256`. If it doesn't match the `.sha256` file on the release, don't run the installer.

## Privacy

- AI runs through a local Ollama on this PC. The address must be `127.0.0.1`, so notices never leave it.
- Notice Studio never sends anything: no email, no SMS, no posting. It only copies and exports.
- Drafts, templates, settings and exports stay in `%LOCALAPPDATA%\NoticeStudio\data`.

## Build

- Python standard library only (no pip packages), a tiny server on `127.0.0.1:48261`, a browser-style app window (Edge `--app`).
- Installer zip bundles the official Python embeddable package, so it works on a fresh PC: `python tools/fetch_runtime.py && python packaging/build_dist.py app dist`.
- End-user guide: [packaging/README.md](packaging/README.md).

## Layout

| Path | What |
| --- | --- |
| `app/notice_studio.pyw` | server, jobs, window launcher |
| `app/ns_checks.py` | consistency, facts, reading level, SMS checks (no AI, fully tested) |
| `app/ns_ai.py` | Ollama client and the draft / translate / repair / shorts pipeline |
| `app/ns_store.py`, `app/ns_export.py`, `app/ns_paths.py` | drafts, templates, settings, exports, paths |
| `app/ui/` | the interface (HTML, CSS, JS, no libraries) |
| `tests/` | unit and server tests (`python -m unittest discover -s tests`), fake Ollama, headless UI check (`python tests/ui_headless_check.py`) |
| `tools/compare_models.py` | compares installed Ollama models on a sample notice (speed and Spanish quality) |
| `packaging/` | installer scripts and the zip builder |

## Run from source

```
python app/notice_studio.pyw
```

Data goes to `app/data` unless `NOTICESTUDIO_DATA_DIR` is set. Hotkey Ctrl+Alt+B comes from the installer's shortcut (Ctrl+Alt+T, C, L and N are taken by Work To-Do, PC Cleanup, Live Transcriber and Work To-Do quick add).

## License

This project is licensed under the [MIT License](LICENSE). Copyright (c) 2026 Antonio James.

## Made by

[Antonio James](https://antoniojames.dev) / [Melanated in Tech](https://melanatedintech.com)

- [antoniojames.dev](https://antoniojames.dev)
- [melanatedintech.com](https://melanatedintech.com)
- [github.com/asjames18](https://github.com/asjames18)
