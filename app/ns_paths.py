"""Where Notice Studio keeps its code and its data, plus the app version.

Installed from the setup zip (Install-NoticeStudio.cmd), the layout is:
    %LOCALAPPDATA%\\NoticeStudio\\runtime\\  bundled Python (nothing else needs to be installed)
    %LOCALAPPDATA%\\NoticeStudio\\app\\      code only (replaced by updates)
    %LOCALAPPDATA%\\NoticeStudio\\data\\     drafts, templates, settings, exports (never touched by updates)
The installer drops app\\installed.json, which is how the app knows it is an installed copy.
Run from a plain folder (no installed.json), data goes to a "data" folder next to the code."""
import json, os

VERSION = "1.0.0"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
INSTALL_FILE = os.path.join(APP_DIR, "installed.json")
UI_DIR = os.path.join(APP_DIR, "ui")


def _installed():
    try:
        with open(INSTALL_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return None


INSTALLED = _installed()            # None = not an installed copy (a dev folder)
IS_INSTALLED = INSTALLED is not None
INSTALL_ROOT = os.path.dirname(APP_DIR) if IS_INSTALLED else APP_DIR
if os.environ.get("NOTICESTUDIO_DATA_DIR"):
    DATA_DIR = os.environ["NOTICESTUDIO_DATA_DIR"]
elif IS_INSTALLED:
    DATA_DIR = os.path.normpath(os.path.join(APP_DIR, INSTALLED.get("data_dir") or os.path.join("..", "data")))
else:
    DATA_DIR = os.path.join(APP_DIR, "data")
DRAFTS_DIR = os.path.join(DATA_DIR, "drafts")
EXPORT_DIR = os.path.join(DATA_DIR, "exports")
PROFILE_DIR = os.path.join(DATA_DIR, "window-profile")


def ensure_dirs():
    for d in (DATA_DIR, DRAFTS_DIR, EXPORT_DIR):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
