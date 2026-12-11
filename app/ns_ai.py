"""Local AI through Ollama (http://127.0.0.1:11434). Nothing here ever leaves this PC: the Ollama address must be a loopback address.

Pipeline for "Draft both languages":
    1. write the English notice (subject lines and body) from the brief
    2. translate it to natural Spanish with a separate, stricter translation prompt (same facts, same paragraphs)
    3. if the checks find a date/time/link/phone that changed, ask once for a corrected Spanish version
    4. write SMS and social versions in both languages from the finished notice (with hard length limits and one retry)
"""
import json, os, re, shutil, socket, subprocess, sys, threading, time, urllib.error, urllib.request
import ns_checks

MODEL_PREFERENCE = ["hermes3:8b", "qwen2.5:3b"]      # best Spanish first; tools/compare_models.py decides this order
NUM_CTX = 4096


class AIError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


class Ctx:
    """Carries cancel + progress for one AI job."""
    def __init__(self):
        self.cancel = threading.Event()
        self.stage = ""
        self.tokens = 0
        self.calls = []        # [{stage, seconds, tokens, model}]
        self.partial = {}      # finished pieces the window can show while the rest is still being written
        self.partial_version = 0

    def set_stage(self, s):
        self.stage, self.tokens = s, 0


NOT_RUNNING = ("Ollama isn't running on this PC, so nothing can be drafted yet. Open the Ollama app (or press \"Start Ollama\" above) and try again. "
               "Your notice stays on this PC either way.")


def _req(url, path, data=None, timeout=5):
    r = urllib.request.Request(url.rstrip("/") + path, data=None if data is None else json.dumps(data).encode("utf-8"),
                               headers={"Content-Type": "application/json"}, method="GET" if data is None else "POST")
    return urllib.request.urlopen(r, timeout=timeout)


def status(url):
    """Is Ollama up, and which models are installed?"""
    try:
        with _req(url, "/api/tags", timeout=2.5) as r:
            tags = json.load(r)
        models = [{"name": m.get("name"), "size": m.get("size"), "family": (m.get("details") or {}).get("family"),
                   "params": (m.get("details") or {}).get("parameter_size")} for m in tags.get("models", []) if m.get("name")]
        ver = ""
        try:
            with _req(url, "/api/version", timeout=2) as r:
                ver = json.load(r).get("version", "")
        except Exception:
            pass
        loaded = []
        try:
            with _req(url, "/api/ps", timeout=2) as r:
                loaded = [m.get("name") for m in json.load(r).get("models", [])]
        except Exception:
            pass
        return {"running": True, "version": ver, "models": models, "loaded": loaded}
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError, ValueError):
        return {"running": False, "version": "", "models": [], "loaded": []}


def find_ollama_exe():
    p = shutil.which("ollama")
    if p:
        return p
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles")):
        if base:
            c = os.path.join(base, "Programs", "Ollama", "ollama.exe") if base == os.environ.get("LOCALAPPDATA") else os.path.join(base, "Ollama", "ollama.exe")
            if os.path.exists(c):
                return c
    return None


def start_ollama(url):
    """Starts `ollama serve` (hidden) when Ollama is installed but not running. Returns the new status."""
    st = status(url)
    if st["running"]:
        return st
    exe = find_ollama_exe()
    if not exe:
        raise AIError("not_installed", "Ollama isn't installed on this PC. Install it from ollama.com, or ask IT to, then try again.")
    flags = 0
    if os.name == "nt":
        flags = 0x08000000 | 0x00000008        # CREATE_NO_WINDOW | DETACHED_PROCESS
    subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    for _ in range(40):
        time.sleep(0.5)
        st = status(url)
        if st["running"]:
            return st
    raise AIError("start_failed", "Ollama was started but isn't answering yet. Wait a few seconds and try again.")


def pick_model(setting, installed):
    names = [m["name"] for m in installed]
    if setting and setting != "auto":
        if setting in names:
            return setting
        base = [n for n in names if n.split(":")[0] == setting.split(":")[0]]
        if base:
            return base[0]
        raise AIError("model_missing", f"The model \"{setting}\" isn't installed in Ollama. Pick another model in Settings.")
    for p in MODEL_PREFERENCE:
        if p in names:
            return p
    usable = [n for n in names if not re.search(r"embed|whisper|rerank", n, re.I)]
    if usable:
        return usable[0]
    raise AIError("model_missing", "Ollama has no chat models installed yet.")


def _extract_json(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        pass
    a = t.find("{")
    if a < 0:
        raise ValueError("no JSON")
    depth, instr, esc = 0, False, False
    for i in range(a, len(t)):
        c = t[i]
        if instr:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                instr = False
        elif c == '"':
            instr = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(t[a:i + 1])
    raise ValueError("unterminated JSON")


def chat_json(url, model, system, user, schema, ctx, temperature=0.3, max_tokens=1600, idle_timeout=150, total_timeout=420):
    """One streamed /api/chat call that must return a JSON object. Retries once with plain JSON mode if the schema isn't accepted."""
    fmt = schema
    for attempt in (1, 2):
        body = {"model": model, "stream": True, "format": fmt, "keep_alive": "10m",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"temperature": temperature, "num_ctx": NUM_CTX, "num_predict": max_tokens, "top_p": 0.9}}
        t0, acc, final = time.time(), [], {}
        try:
            resp = _req(url, "/api/chat", body, timeout=idle_timeout)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = json.load(e).get("error", "")
            except Exception:
                pass
            if e.code == 404:
                raise AIError("model_missing", f"Ollama doesn't have the model \"{model}\". {detail}".strip())
            if attempt == 1 and e.code == 400 and fmt != "json":
                fmt = "json"
                continue
            raise AIError("ollama_error", f"Ollama returned an error ({e.code}). {detail}".strip())
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            if isinstance(getattr(e, "reason", None), socket.timeout) or isinstance(e, socket.timeout):
                raise AIError("timeout", "Ollama took too long to start answering. The model may still be loading; try again in a minute.")
            raise AIError("not_running", NOT_RUNNING)
        try:
            with resp:
                for raw in resp:
                    if ctx.cancel.is_set():
                        raise AIError("cancelled", "Stopped.")
                    if time.time() - t0 > total_timeout:
                        raise AIError("timeout", "This is taking too long, so it was stopped. Try a shorter brief or a smaller model.")
                    if not raw.strip():
                        continue
                    ev = json.loads(raw)
                    if ev.get("error"):
                        raise AIError("ollama_error", "Ollama said: " + str(ev["error"])[:300])
                    acc.append((ev.get("message") or {}).get("content", ""))
                    ctx.tokens += 1
                    if ev.get("done"):
                        final = ev
                        break
        except socket.timeout:
            raise AIError("timeout", "Ollama stopped answering. It may be out of memory; try a smaller model in Settings.")
        except (ConnectionError, OSError) as e:
            raise AIError("not_running", NOT_RUNNING)
        text = "".join(acc)
        secs = time.time() - t0
        ctx.calls.append({"stage": ctx.stage, "seconds": round(secs, 1), "tokens": final.get("eval_count") or ctx.tokens, "model": model,
                          "load_seconds": round((final.get("load_duration") or 0) / 1e9, 1)})
        try:
            obj = _extract_json(text)
            if not isinstance(obj, dict):
                raise ValueError("not an object")
            return obj
        except ValueError:
            if attempt == 1:
                fmt = "json"
                continue
            raise AIError("bad_output", "The model's answer wasn't usable. Try again, or pick a different model in Settings.")
    raise AIError("bad_output", "The model's answer wasn't usable.")


# ---------------------------------------------------------------------------------------------- prompts
SCHEMA_NOTICE = {"type": "object", "required": ["subjects", "body"], "properties": {
    "subjects": {"type": "array", "items": {"type": "string"}}, "body": {"type": "string"}}}
SCHEMA_SHORTS = {"type": "object", "required": ["en_sms", "en_social", "es_sms", "es_social"], "properties": {
    k: {"type": "string"} for k in ("en_sms", "en_social", "es_sms", "es_social")}}
SMS_MAX, SOCIAL_MAX = 160, 280

AUD = {"students": "students", "faculty": "faculty members", "staff": "staff members", "all": "students, faculty and staff"}
AUD_ES = {"students": "estudiantes", "faculty": "profesores y profesoras", "staff": "personal", "all": "estudiantes, profesores y personal"}
TONE = {"neutral": "neutral and informative", "formal": "formal and professional", "friendly": "warm, friendly and encouraging", "urgent": "urgent, direct and calm",
        "empathetic": "empathetic and supportive"}
TYPE_GUIDE = {
    "closure": "This is a closure notice. Lead with what is closed and on which date(s). Then say when things reopen or resume, and how people can get help.",
    "deadline": "This is a deadline reminder. Lead with what is due and the deadline. Then say exactly what the reader must do and where.",
    "outage": "This is an IT maintenance / outage notice. Lead with the system and the maintenance window (date and times). Then say what will be unavailable, what people should do before (for example save work), and who to contact.",
    "event": "This is an event announcement. Lead with the event name, date, time and place. Then say who can attend, any cost, and how to RSVP or get details.",
    "policy": "This is a policy reminder. Lead with the policy and when it applies. Then summarize what it requires in plain words and where to read the full policy.",
    "emergency": "This is an emergency alert. Be brief and calm. Lead with what is happening, then the exact action to take now, then where to get updates. No long paragraphs.",
}


def brief_text(form):
    rows = [("What is happening", "headline"), ("Date(s)", "dates"), ("Time(s)", "times"), ("Location", "location"), ("Contact name", "contact_name"),
            ("Contact email", "contact_email"), ("Contact phone", "contact_phone"), ("Links", "links"), ("Action needed / deadline", "action"),
            ("Other details", "details")]
    out = []
    for label, k in rows:
        v = (form.get(k) or "").strip()
        if v:
            out.append(f"- {label}: {v}")
    return "\n".join(out) or "- (no facts were given)"


def glossary_text(settings, direction="en>es"):
    g = settings.get("glossary") or []
    if not g:
        return ""
    if direction == "en>es":
        return "Glossary (always translate these terms like this):\n" + "\n".join(f"- {x['en']} = {x['es']}" for x in g)
    return "Glossary (always translate these terms like this):\n" + "\n".join(f"- {x['es']} = {x['en']}" for x in g)


def system_english(form, settings):
    org = settings.get("org_name") or "a college"
    return (f"You write institutional notices for {org}, for {AUD.get(form.get('audience'), 'everyone')}. "
            "Write in clear plain English at about an 8th-grade reading level: short sentences (under 20 words), common words, active voice. "
            "Use ONLY the facts you are given. Never invent a date, time, place, name, link, phone number, email address, amount or policy. "
            "Copy every date, time, link, email address and phone number exactly as given. If a detail is missing, leave it out; do not guess and do not write placeholders. "
            "Start with a short greeting that fits the audience (for example \"Dear students,\"), put the most important information first, "
            "and separate paragraphs with a blank line. Do not add a signature or sign-off name; that is added separately. Do not use markdown, bullet symbols or emoji. "
            "No hashtags and no emoji. Answer ONLY with a JSON object with these keys: "
            "\"subjects\": 4 different subject lines, each under 60 characters; "
            "\"body\": the full notice.")


def user_english(form):
    return (f"Notice type: {form.get('type')}\nAudience: {AUD.get(form.get('audience'), 'everyone')}\nTone: {TONE.get(form.get('tone'), 'neutral')}\n"
            f"{TYPE_GUIDE.get(form.get('type'), '')}\n\nKey facts:\n{brief_text(form)}\n\nWrite the notice now.")


def register_text(settings, form=None):
    if settings.get("spanish_register") == "tu":
        return "Address the reader informally with \"tú\" and \"ustedes\" where natural."
    return ("Use the formal register everywhere, including subject lines: \"usted\" and \"ustedes\" (for example \"Guarde su trabajo\", never \"Guarda tu trabajo\"), "
                "the way a college writes to its community.")


def system_translate(src, dst, settings, form=None):
    if dst == "es":
        return ("You are a professional English-to-Spanish translator for a U.S. college's communications office. "
                "Translate into clear, natural Spanish that Spanish-speaking students and families in Florida read easily (neutral Latin American Spanish, not a word-for-word copy). "
                + register_text(settings, form) +
                " Keep the same meaning, the same paragraphs and the same order. Do not add, remove or soften any information. "
                "Copy exactly as written: URLs, email addresses, phone numbers, numbers, amounts, room and building codes, course codes, names of people, and product names (for example Canvas, Outlook, Zoom). "
                "Write dates the Spanish way, for example \"Saturday, December 12\" becomes \"el sábado 12 de diciembre\"; keep the year if there is one. "
                "Write times like \"8:00 p. m.\" and keep the time zone letters (ET). Use \"a. m.\" and \"p. m.\". "
                "Official office or department names that have an everyday Spanish form should be translated; people's names never are. "
                "\"Faculty\" meaning teaching staff is \"profesores\" or \"profesorado\", never \"facultad\". Do not add hashtags. "
                "Do not leave English sentences in the result. No markdown. " + glossary_text(settings))
    return ("You are a professional Spanish-to-English translator for a U.S. college's communications office. "
            "Translate into clear, natural plain English (about 8th-grade level) in a professional but friendly voice, not word for word. "
            "Keep the same meaning, paragraphs and order. Do not add, remove or soften any information. "
            "Copy exactly as written: URLs, email addresses, phone numbers, numbers, amounts, room and building codes, names of people, and product names. "
            "Write dates in US format, for example \"el sábado 12 de diciembre\" becomes \"Saturday, December 12\". Write times like \"8:00 PM ET\". "
            "No markdown. " + glossary_text(settings, "es>en"))


def schema_fields(keys):
    return {"type": "object", "required": list(keys), "properties": {k: ({"type": "array", "items": {"type": "string"}} if k == "subjects" else {"type": "string"}) for k in keys}}


def _facts_hint(form):
    keep = []
    for k in ("dates", "times", "location", "contact_name", "contact_email", "contact_phone", "links"):
        v = (form.get(k) or "").strip()
        if v:
            keep.append(f"- {v.replace(chr(10), ' ; ')}")
    return ("Facts that must stay exact in the translation:\n" + "\n".join(keep) + "\n\n") if keep else ""


def _clean_notice(obj, settings=None):
    subs = obj.get("subjects") or obj.get("subject") or []
    if isinstance(subs, str):
        subs = [subs]
    seen, out = set(), []
    for s in subs:
        s = re.sub(r"^\s*(?:subject|asunto)\s*:\s*", "", str(s), flags=re.I).strip().strip('"').strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s[:140])
    body = str(obj.get("body") or "").replace("\r\n", "\n").strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    return {"subjects": out[:5], "body": body, "sms": str(obj.get("sms") or "").strip().strip('"'), "social": str(obj.get("social") or "").strip().strip('"')}


def add_signature(body, sig):
    sig = (sig or "").strip()
    if sig and sig.lower() not in body.lower():
        return body.rstrip() + "\n\n" + sig
    return body


# ---------------------------------------------------------------------------------------------- operations
def draft_english(url, model, form, settings, ctx):
    ctx.set_stage("Writing the English notice")
    obj = chat_json(url, model, system_english(form, settings), user_english(form), SCHEMA_NOTICE, ctx, temperature=0.4, max_tokens=1200)
    n = _clean_notice(obj)
    if not n["body"]:
        raise AIError("bad_output", "The model returned an empty notice. Try again.")
    return n


def translate_notice(url, model, src_n, form, settings, ctx, src="en", dst="es"):
    ctx.set_stage("Translating to Spanish" if dst == "es" else "Translating to English")
    payload = {"subjects": src_n["subjects"], "body": src_n["body"]}
    user = (_facts_hint(form) + "Translate this notice. Return a JSON object with the same keys (subjects, body). Translate each subject line.\n\n"
            + json.dumps(payload, ensure_ascii=False, indent=1))
    obj = chat_json(url, model, system_translate(src, dst, settings, form), user, SCHEMA_NOTICE, ctx, temperature=0.15, max_tokens=1500)
    return _clean_notice(obj)


def repair_translation(url, model, src_n, dst_n, problems, form, settings, ctx, dst="es"):
    ctx.set_stage("Fixing differences in Spanish" if dst == "es" else "Fixing differences in English")
    name = "Spanish" if dst == "es" else "English"
    user = (_facts_hint(form) + f"A {name} translation was checked and has problems:\n" + "\n".join("- " + p for p in problems) +
            f"\n\nHere is the original:\n{json.dumps(src_n, ensure_ascii=False, indent=1)}\n\nHere is the faulty translation:\n{json.dumps(dst_n, ensure_ascii=False, indent=1)}\n\n"
            f"Return the corrected {name} translation as a JSON object with the keys subjects, body. Fix every problem listed; keep everything else.")
    obj = chat_json(url, model, system_translate("en" if dst == "es" else "es", dst, settings, form), user, SCHEMA_NOTICE, ctx, temperature=0.1, max_tokens=1500)
    return _clean_notice(obj)


def _hard_problems(form, en, es, ref_year=None):
    """Differences worth an automatic second pass: dates, times, links, emails, phones."""
    en_all = (en["subjects"][0] if en["subjects"] else "") + "\n" + en["body"]
    es_all = (es["subjects"][0] if es["subjects"] else "") + "\n" + es["body"]
    iss = ns_checks.compare(en_all, es_all, "", ref_year, kinds=["dates", "times", "urls", "emails", "phones"])
    iss += [i for i in ns_checks.facts_coverage(form, en_all, es_all, ref_year) if i["level"] == "error" and i["lang"] == "es"]
    return [i["message"] for i in iss if i["level"] == "error"][:8]


def _limits_ok(t, mx):
    return len((t or "").strip()) <= mx


def make_shorts(url, model, en_body, es_body, form, settings, ctx, langs=("en", "es")):
    """SMS (<=160 characters) and social post (<=280) in each language, written from the finished notice. Retries once for anything too long."""
    ctx.set_stage("Writing the SMS and social versions")
    keys = [f"{l}_{k}" for l in langs for k in ("sms", "social")]
    schema = {"type": "object", "required": keys, "properties": {k: {"type": "string"} for k in keys}}
    sysmsg = ("You write very short versions of a college notice. Use ONLY facts from the notice; copy dates, times, links, emails and phone numbers exactly. "
              "Write each in its own language (en_* in English, es_* in Spanish, formal \"usted\"). No hashtags, no emoji. "
              "HARD LIMITS: each *_sms is at most 140 characters (count them) and holds the most important fact (what and when) plus one link or phone number if the notice has one. "
              "Each *_social is at most 240 characters. Answer ONLY with a JSON object with the keys: " + ", ".join(keys) + ".")
    parts = []
    if "en" in langs:
        parts.append("ENGLISH NOTICE:\n" + en_body)
    if "es" in langs:
        parts.append("SPANISH NOTICE:\n" + es_body)
    obj = chat_json(url, model, sysmsg, "\n\n".join(parts), schema, ctx, temperature=0.3, max_tokens=420)
    out = {k: str(obj.get(k) or "").strip().strip('"') for k in keys}
    bad = [k for k in keys if not _limits_ok(out[k], SMS_MAX if k.endswith("sms") else SOCIAL_MAX)]
    if bad and not ctx.cancel.is_set():
        ctx.set_stage("Shortening the SMS and social versions")
        fix = "These are too long. Rewrite ONLY them, keeping the key facts: " + json.dumps({k: out[k] for k in bad}, ensure_ascii=False) + \
              ". Limits: *_sms at most 140 characters, *_social at most 240 characters. Answer ONLY with JSON with the same keys."
        o2 = chat_json(url, model, sysmsg, fix, {"type": "object", "required": bad, "properties": {k: {"type": "string"} for k in bad}}, ctx, temperature=0.2, max_tokens=300)
        for k in bad:
            v = str(o2.get(k) or "").strip().strip('"')
            if v and len(v) < len(out[k]):
                out[k] = v
    return out


def draft_both(url, model, form, settings, ctx, ref_year=None):
    en = draft_english(url, model, form, settings, ctx)
    en["body"] = add_signature(en["body"], settings.get("signature_en"))
    ctx.partial = {"en": dict(en)}
    ctx.partial_version += 1
    es = translate_notice(url, model, en, form, settings, ctx)
    probs = _hard_problems(form, en, es, ref_year)
    repaired = False
    if probs and not ctx.cancel.is_set():
        try:
            es2 = repair_translation(url, model, en, es, probs, form, settings, ctx)
            if es2["body"] and len(_hard_problems(form, en, es2, ref_year)) <= len(probs):
                es, repaired = es2, True
        except AIError as e:
            if e.code == "cancelled":
                raise
    es["body"] = add_signature(es["body"], settings.get("signature_es"))
    ctx.partial = {"en": dict(en), "es": dict(es)}
    ctx.partial_version += 1
    try:
        sh = make_shorts(url, model, en["body"], es["body"], form, settings, ctx)
        en.update(sms=sh["en_sms"], social=sh["en_social"])
        es.update(sms=sh["es_sms"], social=sh["es_social"])
    except AIError as e:
        if e.code == "cancelled":
            raise            # the notice itself is complete; short versions can be refreshed later with Alt+R
    return {"en": en, "es": es, "repaired": repaired}


def _paras(t):
    return [p.strip() for p in re.split(r"\n\s*\n", (t or "").strip()) if p.strip()]


def translate_edit(url, model, form, settings, ctx, src, dst, fields, previous=None, target=None):
    """'Translate my edit': translate what the user wrote on one side into the other language.
    fields: {"body":..., "subject":..., "sms":..., "social":...} on the source side (only the ones to translate).
    previous: the source body as it was at the last sync; target: the other side's current body. When both have the same number of
    paragraphs as the new source, only the paragraphs that changed are translated and the rest of the other side is kept."""
    out, mode = {}, "full"
    src_body = (fields.get("body") or "").strip()
    jobs = {k: v for k, v in fields.items() if k != "body" and (v or "").strip()}
    changed_idx = None
    if src_body:
        sp, pp, tp = _paras(src_body), _paras(previous), _paras(target)
        if previous and target and len(sp) == len(pp) == len(tp):
            changed_idx = [i for i in range(len(sp)) if sp[i] != pp[i]]
            if len(changed_idx) == len(sp):
                changed_idx = None       # everything changed: plain full translation reads better
        if changed_idx is not None:
            mode = "paragraphs"
            if not changed_idx:
                out["body"] = "\n\n".join(tp)
            else:
                for i in changed_idx:
                    jobs[f"p{i}"] = sp[i]
        else:
            jobs["body"] = src_body
    res = {}
    if jobs:
        ctx.set_stage("Translating your edit to Spanish" if dst == "es" else "Translating your edit to English")
        keys = list(jobs)
        user = (_facts_hint(form) + "Translate each value in this JSON object. Return a JSON object with exactly the same keys. "
                "Keep paragraph breaks inside values. Keep each translation about the same length and keep every fact.\n\n" + json.dumps(jobs, ensure_ascii=False, indent=1))
        res = chat_json(url, model, system_translate(src, dst, settings, form), user, schema_fields(keys), ctx, temperature=0.15, max_tokens=1700)
    for k in jobs:
        if k.startswith("p"):
            continue
        out[k] = str(res.get(k) or "").strip()
    if mode == "paragraphs" and changed_idx:
        tp = _paras(target)
        for i in changed_idx:
            tp[i] = str(res.get(f"p{i}") or tp[i]).strip()
        out["body"] = "\n\n".join(tp)
    return {"fields": out, "mode": mode}


def make_extras(url, model, form, settings, ctx, lang, body):
    """New subject lines + SMS + social post written from a finished body, in that body's own language."""
    nm = "English" if lang == "en" else "Spanish"
    ctx.set_stage(f"Writing {nm} subject lines and short versions")
    sysmsg = (f"You write {nm} subject lines and short messages for a college notice. Use only facts in the notice; copy dates, times, links and phone numbers exactly. "
              f"Write in {nm}{' (formal usted)' if lang == 'es' else ''}. No hashtags, no emoji. HARD LIMITS: 4 different subject lines under 60 characters; one SMS at most 140 characters; "
              "one social post at most 240 characters. Answer ONLY with JSON: {\"subjects\": [...], \"sms\": \"...\", \"social\": \"...\"}.")
    schema = {"type": "object", "required": ["subjects", "sms", "social"], "properties": {
        "subjects": {"type": "array", "items": {"type": "string"}}, "sms": {"type": "string"}, "social": {"type": "string"}}}
    obj = chat_json(url, model, sysmsg, f"Notice:\n{body}", schema, ctx, temperature=0.4, max_tokens=500)
    n = _clean_notice({"subjects": obj.get("subjects"), "body": "x", "sms": obj.get("sms"), "social": obj.get("social")})
    out = {"subjects": n["subjects"], "sms": n["sms"], "social": n["social"]}
    if not (_limits_ok(out["sms"], SMS_MAX) and _limits_ok(out["social"], SOCIAL_MAX)):
        ctx.set_stage("Shortening the short versions")
        fix = (f"These are too long: {json.dumps({'sms': out['sms'], 'social': out['social']}, ensure_ascii=False)}. Rewrite them keeping the key facts: sms at most 140 characters, "
               "social at most 240 characters. Answer ONLY with JSON with keys sms and social.")
        o2 = chat_json(url, model, sysmsg, fix, {"type": "object", "required": ["sms", "social"], "properties": {"sms": {"type": "string"}, "social": {"type": "string"}}},
                       ctx, temperature=0.2, max_tokens=300)
        for k in ("sms", "social"):
            v = str(o2.get(k) or "").strip().strip('"')
            if v and len(v) < len(out[k]):
                out[k] = v
    return out
