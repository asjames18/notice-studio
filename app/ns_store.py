"""Drafts, templates and settings, stored as small JSON files in the data folder. Standard library only."""
import copy, json, os, re, shutil, threading, time, uuid
import ns_paths

_lock = threading.RLock()

DEFAULT_SETTINGS = {
    "org_name": "", "signature_en": "", "signature_es": "",
    "contact_name": "", "contact_email": "", "contact_phone": "",
    "model": "auto",                       # "auto" = best installed model from MODEL_PREFERENCE
    "ollama_url": "http://127.0.0.1:11434",
    "spanish_register": "usted",           # "usted" (formal) or "tu"
    "theme": "auto",                       # auto, dark, light
    "glossary": [{"en": "Financial Aid", "es": "Ayuda Financiera"}, {"en": "Registrar's Office", "es": "Oficina de Registro"},
                 {"en": "Help Desk", "es": "Mesa de Ayuda"}],
    "skip_spanish_review_hint": False,
}
FORM_DEFAULT = {"audience": "all", "type": "closure", "tone": "neutral", "headline": "", "dates": "", "times": "", "location": "", "contact_name": "",
                "contact_email": "", "contact_phone": "", "links": "", "action": "", "details": ""}

BUILTIN_TEMPLATES = [
    {"id": "t-outage", "name": "IT maintenance window", "builtin": True,
     "form": {"audience": "all", "type": "outage", "tone": "neutral", "headline": "Scheduled maintenance on [system name]", "dates": "", "times": "",
              "details": "The system will be unavailable during the window. Save your work before it starts. Everything returns to normal when the work is done."}},
    {"id": "t-closure", "name": "Campus closure", "builtin": True,
     "form": {"audience": "all", "type": "closure", "tone": "neutral", "headline": "[Campus or office] will be closed", "dates": "", "times": "",
              "details": "Say which locations are closed and when operations resume. Online services stay available unless noted."}},
    {"id": "t-deadline", "name": "Deadline reminder", "builtin": True,
     "form": {"audience": "students", "type": "deadline", "tone": "friendly", "headline": "Reminder: [what is due]", "dates": "", "times": "",
              "action": "[What the reader must do before the deadline]", "details": "Late requests may not be accepted."}},
    {"id": "t-event", "name": "Event invitation", "builtin": True,
     "form": {"audience": "all", "type": "event", "tone": "friendly", "headline": "You're invited: [event name]", "dates": "", "times": "", "location": "",
              "action": "RSVP using the link below.", "details": "Free and open to everyone."}},
    {"id": "t-policy", "name": "Policy reminder", "builtin": True,
     "form": {"audience": "staff", "type": "policy", "tone": "formal", "headline": "Reminder: [policy name]", "dates": "",
              "details": "Summarize what the policy requires and who it applies to. Point to the full policy for details."}},
    {"id": "t-emergency", "name": "Emergency alert", "builtin": True,
     "form": {"audience": "all", "type": "emergency", "tone": "urgent", "headline": "[What is happening]", "action": "[What to do right now]",
              "details": "Keep it short and calm. Say where to get updates."}},
]


def _read(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _path(*p):
    return os.path.join(ns_paths.DATA_DIR, *p)


# ---- settings
def _loopback(url):
    return bool(re.match(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?/?$", (url or "").strip(), re.I))


def get_settings():
    with _lock:
        s = copy.deepcopy(DEFAULT_SETTINGS)
        saved = _read(_path("settings.json"), {})
        if isinstance(saved, dict):
            for k in s:
                if k in saved:
                    s[k] = saved[k]
        return s


def save_settings(new):
    with _lock:
        s = get_settings()
        for k, default in DEFAULT_SETTINGS.items():
            if k not in new:
                continue
            v = new[k]
            if isinstance(default, str):
                v = str(v or "").strip()[:2000]
            elif isinstance(default, bool):
                v = bool(v)
            elif k == "glossary":
                v = [{"en": str(g.get("en", "")).strip()[:80], "es": str(g.get("es", "")).strip()[:80]} for g in (v or []) if isinstance(g, dict)
                     and str(g.get("en", "")).strip() and str(g.get("es", "")).strip()][:60]
            s[k] = v
        if not _loopback(s["ollama_url"]):
            s["ollama_url"] = DEFAULT_SETTINGS["ollama_url"]     # notices never leave this PC
        if s["spanish_register"] not in ("usted", "tu"):
            s["spanish_register"] = "usted"
        if s["theme"] not in ("auto", "dark", "light"):
            s["theme"] = "auto"
        s["ollama_url"] = s["ollama_url"].rstrip("/")
        _write(_path("settings.json"), s)
        return s


# ---- drafts
def _clean_form(f):
    out = dict(FORM_DEFAULT)
    if isinstance(f, dict):
        for k in FORM_DEFAULT:
            if k in f:
                out[k] = str(f[k] or "")[:4000]
    return out


def _clean_side(d):
    out = {"subject": "", "body": "", "sms": "", "social": ""}
    if isinstance(d, dict):
        for k in out:
            out[k] = str(d.get(k) or "")[:20000]
    return out


def _clean_list(v, n=8):
    return [str(x)[:300] for x in (v or [])][:n] if isinstance(v, list) else []


def clean_draft(d):
    d = d if isinstance(d, dict) else {}
    sy = d.get("synced") if isinstance(d.get("synced"), dict) else {}
    sj = d.get("subjects") if isinstance(d.get("subjects"), dict) else {}
    return {"name": str(d.get("name") or "").strip()[:120], "form": _clean_form(d.get("form")), "en": _clean_side(d.get("en")), "es": _clean_side(d.get("es")),
            "subjects": {"en": _clean_list(sj.get("en")), "es": _clean_list(sj.get("es"))},
            "synced": {k: str(sy.get(k) or "")[:20000] for k in ("en", "es", "en_subject", "es_subject")},
            "model": str(d.get("model") or "")[:80]}


def _valid_id(i):
    return bool(re.fullmatch(r"[a-z0-9\-]{4,40}", str(i or "")))


def list_drafts():
    with _lock:
        out = []
        try:
            names = os.listdir(ns_paths.DRAFTS_DIR)
        except OSError:
            return out
        for fn in names:
            if not fn.endswith(".json") or fn.startswith("_"):
                continue
            d = _read(os.path.join(ns_paths.DRAFTS_DIR, fn), None)
            if not isinstance(d, dict):
                continue
            f = d.get("form") or {}
            out.append({"id": d.get("id"), "name": d.get("name") or f.get("headline") or "Untitled notice", "type": f.get("type"), "audience": f.get("audience"),
                        "updated": d.get("updated"), "has_en": bool((d.get("en") or {}).get("body")), "has_es": bool((d.get("es") or {}).get("body"))})
        out.sort(key=lambda x: x.get("updated") or "", reverse=True)
        return out


def get_draft(i):
    if not _valid_id(i):
        return None
    with _lock:
        return _read(os.path.join(ns_paths.DRAFTS_DIR, i + ".json"), None)


def save_draft(d, draft_id=None):
    with _lock:
        c = clean_draft(d)
        old = get_draft(draft_id) if draft_id else None
        c["id"] = draft_id if (draft_id and _valid_id(draft_id)) else uuid.uuid4().hex[:12]
        c["created"] = (old or {}).get("created") or _now()
        c["updated"] = _now()
        if not c["name"]:
            c["name"] = c["form"]["headline"][:60] or "Untitled notice"
        _write(os.path.join(ns_paths.DRAFTS_DIR, c["id"] + ".json"), c)
        return c


def delete_draft(i):
    """Moves the draft to drafts\\_trash so it can be recovered by hand."""
    if not _valid_id(i):
        return False
    with _lock:
        p = os.path.join(ns_paths.DRAFTS_DIR, i + ".json")
        if not os.path.exists(p):
            return False
        tdir = os.path.join(ns_paths.DRAFTS_DIR, "_trash")
        os.makedirs(tdir, exist_ok=True)
        shutil.move(p, os.path.join(tdir, f"{i}-{int(time.time())}.json"))
        return True


# ---- current work-in-progress (restored when the app opens again)
def get_current():
    return _read(_path("current.json"), None)


def save_current(d):
    with _lock:
        c = clean_draft(d)
        c["id"] = d.get("id") if _valid_id(d.get("id")) else ""
        c["saved_at"] = _now()
        _write(_path("current.json"), c)


# ---- templates
def list_templates():
    with _lock:
        user = _read(_path("templates.json"), [])
        user = [t for t in user if isinstance(t, dict) and _valid_id(t.get("id"))]
        return copy.deepcopy(BUILTIN_TEMPLATES) + user


def save_template(name, form, base=None):
    with _lock:
        user = _read(_path("templates.json"), [])
        t = {"id": "u-" + uuid.uuid4().hex[:10], "name": str(name or "My template").strip()[:80] or "My template", "builtin": False, "form": _clean_form(form)}
        if isinstance(base, dict):
            t["en"], t["es"] = _clean_side(base.get("en")), _clean_side(base.get("es"))
        user.append(t)
        _write(_path("templates.json"), user)
        return t


def delete_template(i):
    with _lock:
        user = _read(_path("templates.json"), [])
        keep = [t for t in user if t.get("id") != i]
        if len(keep) == len(user):
            return False
        _write(_path("templates.json"), keep)
        return True
