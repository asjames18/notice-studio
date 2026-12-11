# Notice Studio for Windows

Write institutional notices (closures, deadlines, IT maintenance, events, policy reminders, emergencies) in **English and Spanish, side by side**, with an AI that runs on your own PC. Nothing is uploaded, and nothing is ever sent: Notice Studio only lets you **copy** and **export**.

## Install (about a minute, no internet needed)

1. Open the downloaded `NoticeStudio-Setup-<version>.zip` and double-click **`Install-NoticeStudio.cmd`**. (Extracting first with right-click, **Extract All...** also works.)
   - Windows may say *"Windows protected your PC"* (SmartScreen) or *"unknown publisher"*, because the installer isn't code-signed. Click **More info**, then **Run anyway**.
2. That's it. The download carries its own private copy of Python (the official python.org one, checked against a pinned checksum), so nothing else has to be installed, and it works on a fresh PC.

What the installer does:
- Copies the app to `%LOCALAPPDATA%\NoticeStudio\app` and the bundled Python to `%LOCALAPPDATA%\NoticeStudio\runtime`. No admin rights needed.
- Keeps your data separate in `%LOCALAPPDATA%\NoticeStudio\data` (drafts, templates, settings, exports). Updates and reinstalls never touch it.
- Adds **Desktop** and **Start menu** shortcuts. Press **Ctrl+Alt+B** anywhere in Windows to open Notice Studio (skipped if another shortcut already uses that key).
- Running it again is safe: it upgrades or repairs the app and keeps your data.

Requirements: Windows 10 or 11 (64-bit), about 60 MB of disk, Microsoft Edge (built into Windows). For drafting and translating you also need [Ollama](https://ollama.com) with a chat model installed (for example `hermes3:8b`, the best Spanish of the models we tried, or the faster `qwen2.5:3b`). Without Ollama you can still write, edit, check and export.

## What it does

| Feature | Shortcut |
| --- | --- |
| Pick audience (students, faculty, staff, everyone), notice type, tone, and fill in the key facts | Alt+0 jumps to the brief |
| **Draft both languages** (English first, then a separate careful Spanish translation, then SMS and social versions) | Ctrl+Enter |
| Edit either side, then **translate my edit** (only the paragraphs you changed are re-translated) | Ctrl+] (English to Spanish), Ctrl+[ (Spanish to English) |
| Checks while you type: same dates, times, links, emails, phone numbers, numbers and codes in both languages; key facts missing or invented; wrong weekday for a date; leftover placeholders; English left in the Spanish | always on (Alt+K runs them now) |
| Reading level: Flesch-Kincaid grade (English) and INFLESZ (Spanish) against a target for your audience; very long sentences | in the checks panel |
| Missing facts for this kind of notice (for example an outage needs date, start/end time and what is affected) | in the checks panel |
| Subject-line suggestions, SMS (with the 160 / 70 character rule) and social post in both languages | Alt+E / Alt+S next subject, Alt+R refresh |
| Save and open drafts, reusable templates (six built in), autosave, restore after a crash | Ctrl+S, Ctrl+O, Alt+T, Alt+Shift+T |
| Copy English, Spanish, both, or both formatted for pasting into an email | Alt+C, Alt+Shift+C, Alt+A, Alt+H |
| Export a web page, Markdown or plain text (no Word needed) | Alt+X |
| Undo the last AI change | Alt+Z |
| Command palette with every action, and the shortcut cheat sheet | Ctrl+K, ? |
| Settings: organization name, default contact, signatures, model, formal or friendly Spanish, glossary, theme | Ctrl+, |

## AI

Drafts are written by a model running on **your PC through Ollama** (`http://127.0.0.1:11434`). The address must be this PC, so notices never leave it. If Ollama isn't running, Notice Studio says so in plain words and offers a **Start Ollama** button; everything except drafting and translating keeps working.

## Your data and privacy

- Drafts, templates, settings and exports are in `%LOCALAPPDATA%\NoticeStudio\data`, on your PC only. Deleted drafts move to `data\drafts\_trash`.
- The app's small server listens on `127.0.0.1` only, and every change request must carry a custom `X-NoticeStudio` header, so other web pages can't drive it.
- Notice Studio never sends email, posts to social media or sends texts.

To uninstall, use **Uninstall Notice Studio** in the Start menu (your data is kept unless you say otherwise).
