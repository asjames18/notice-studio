"""Notice Studio: write institutional notices in English and Spanish, side by side, with local AI.

Runs a tiny private server on this PC (127.0.0.1 only) and opens the app in its own window.
 * Every POST must carry the header  X-NoticeStudio: 1  and a JSON body, and the Host must be 127.0.0.1 or localhost,
   so other web pages in your browser can't talk to it.
 * AI runs on your own PC through Ollama (127.0.0.1:11434). Notices are never uploaded, sent, emailed or posted: copy and export only.
Run it:  pythonw notice_studio.pyw   (or double-click the Desktop shortcut; Ctrl+Alt+B opens it from anywhere)."""
import json, os, re, subprocess, sys, threading, time, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ns_paths, ns_store, ns_checks, ns_ai, ns_export       # noqa: E402

PORT = int(os.environ.get("NS_PORT", "48261"))
URL = f"http://127.0.0.1:{PORT}/"
IDLE_LIMIT = 240          # seconds without a ping from the window before the server quits
NO_WINDOW = bool(os.environ.get("NS_NO_WINDOW"))
MAX_BODY = 2_000_000
STATIC = {"index.html": "text/html; charset=utf-8", "app.css": "text/css; charset=utf-8", "app.js": "application/javascript; charset=utf-8",
          "notice.png": "image/png", "favicon.png": "image/png"}

_last_ping = [time.time()]
_server = [None]
JOBS, JOBS_LOCK = {}, threading.Lock()
AI_LOCK = threading.Lock()


def log(msg):
    try:
        ns_paths.ensure_dirs()
        p = os.path.join(ns_paths.DATA_DIR, "notice-studio.log")
        if os.path.exists(p) and os.path.getsize(p) > 200_000:
            os.replace(p, p + ".1")
        with open(p, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------------------------------ AI jobs
def start_job(kind, fn):
    if not AI_LOCK.acquire(blocking=False):
        raise ns_ai.AIError("busy", "The AI is already working on something. Wait for it to finish, or press Esc to stop it.")
    job = {"id": uuid.uuid4().hex[:10], "kind": kind, "state": "running", "started": time.time(), "ctx": ns_ai.Ctx(), "result": None, "error": None}
    with JOBS_LOCK:
        for k in [k for k, j in JOBS.items() if time.time() - j["started"] > 1800]:
            JOBS.pop(k, None)
        JOBS[job["id"]] = job

    def work():
        try:
            job["result"] = fn(job["ctx"])
            job["state"] = "done"
        except ns_ai.AIError as e:
            job["state"] = "cancelled" if e.code == "cancelled" else "error"
            job["error"] = {"code": e.code, "message": e.message}
        except Exception as e:                      # never let a worker die silently
            log(f"job {kind} crashed: {type(e).__name__}: {e}")
            job["state"], job["error"] = "error", {"code": "internal", "message": "Something went wrong while drafting (" + type(e).__name__ + "). Try again."}
        finally:
            job["ended"] = time.time()
            AI_LOCK.release()

    threading.Thread(target=work, daemon=True).start()
    return job


def job_view(job):
    ctx = job["ctx"]
    v = {"id": job["id"], "kind": job["kind"], "state": job["state"], "stage": ctx.stage, "tokens": ctx.tokens,
         "seconds": round((job.get("ended") or time.time()) - job["started"], 1)}
    v["partial_version"] = ctx.partial_version
    if job["state"] == "running" and ctx.partial_version:
        v["partial"] = {l: {"subject": (p.get("subjects") or [""])[0], "body": p.get("body", ""), "sms": p.get("sms", ""), "social": p.get("social", ""),
                            "subjects": p.get("subjects") or []} for l, p in ctx.partial.items()}
    if job["state"] == "done":
        v["result"] = job["result"]
    if job["state"] in ("error", "cancelled"):
        v["error"] = job["error"]
    return v


def ollama_ready(settings):
    url = settings["ollama_url"]
    st = ns_ai.status(url)
    if not st["running"]:
        raise ns_ai.AIError("not_running", ns_ai.NOT_RUNNING)
    return url, ns_ai.pick_model(settings.get("model"), st["models"]), st


def draft_job(body):
    settings = ns_store.get_settings()
    form = ns_store._clean_form(body.get("form"))
    if body.get("model"):
        settings["model"] = str(body["model"])
    if not (form["headline"].strip() or form["details"].strip()):
        raise ns_ai.AIError("no_facts", "Add at least what is happening (or some details) before drafting.")
    url, model, _ = ollama_ready(settings)

    def fn(ctx):
        t0 = time.time()
        r = ns_ai.draft_both(url, model, form, settings, ctx)
        res = {"model": model, "seconds": round(time.time() - t0, 1), "calls": ctx.calls, "repaired": r["repaired"]}
        for lang in ("en", "es"):
            n = r[lang]
            res[lang] = {"subject": n["subjects"][0] if n["subjects"] else "", "body": n["body"], "sms": n["sms"], "social": n["social"]}
            res.setdefault("subjects", {})[lang] = n["subjects"]
        return res
    return start_job("draft", fn)


def translate_job(body):
    settings = ns_store.get_settings()
    form = ns_store._clean_form(body.get("form"))
    src, dst = (body.get("src"), body.get("dst"))
    if (src, dst) not in (("en", "es"), ("es", "en")):
        raise ValueError("src/dst must be en/es")
    fields = {k: str(v or "")[:20000] for k, v in (body.get("fields") or {}).items() if k in ("subject", "body", "sms", "social")}
    if not any(v.strip() for v in fields.values()):
        raise ns_ai.AIError("no_text", "There's nothing to translate yet. Write something on that side first.")
    url, model, _ = ollama_ready(settings)

    def fn(ctx):
        t0 = time.time()
        r = ns_ai.translate_edit(url, model, form, settings, ctx, src, dst, fields, body.get("previous"), body.get("target"))
        r.update(model=model, seconds=round(time.time() - t0, 1), dst=dst, calls=ctx.calls)
        return r
    return start_job("translate", fn)


def extras_job(body):
    settings = ns_store.get_settings()
    form = ns_store._clean_form(body.get("form"))
    langs = [l for l in (body.get("langs") or ["en", "es"]) if l in ("en", "es")]
    texts = {l: str((body.get("bodies") or {}).get(l) or "") for l in langs}
    if not any(t.strip() for t in texts.values()):
        raise ns_ai.AIError("no_text", "Write or draft the notice first.")
    url, model, _ = ollama_ready(settings)

    def fn(ctx):
        t0 = time.time()
        out = {"model": model}
        for l in langs:
            if texts[l].strip():
                out[l] = ns_ai.make_extras(url, model, form, settings, ctx, l, texts[l])
        out["seconds"] = round(time.time() - t0, 1)
        return out
    return start_job("extras", fn)


# ------------------------------------------------------------------------------------------ HTTP
def reveal(path):
    path = os.path.abspath(path)
    base = os.path.abspath(ns_paths.EXPORT_DIR)
    if not path.startswith(base + os.sep) or not os.path.exists(path):
        raise ValueError("That file isn't in the exports folder.")
    if os.name == "nt":
        subprocess.Popen(["explorer.exe", "/select,", path])
    return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _host_ok(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _err(self, code, msg, extra=None):
        self._json({"error": msg, **(extra or {})}, code)

    # -- GET
    def do_GET(self):
        if not self._host_ok():
            return self._send(403)
        path = self.path.split("?", 1)[0]
        _last_ping[0] = time.time()
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path.startswith("/ui/"):
                return self._static(path[4:])
            if path == "/favicon.ico":
                return self._static("favicon.png")
            if path == "/api/bootstrap":
                s = ns_store.get_settings()
                return self._json({"version": ns_paths.VERSION, "settings": s, "ollama": self._ollama_view(s), "templates": ns_store.list_templates(),
                                   "drafts": ns_store.list_drafts(), "current": ns_store.get_current(), "data_dir": ns_paths.DATA_DIR,
                                   "meta": {"types": ns_checks.NOTICE_TYPES, "audiences": ns_checks.AUDIENCES, "fields": ns_checks.FIELDS, "labels": ns_checks.FIELD_LABELS,
                                            "required": {k: v for k, v in ns_checks.REQUIRED.items()}}})
            if path == "/api/status":
                return self._json({"ollama": self._ollama_view(ns_store.get_settings())})
            if path == "/api/drafts":
                return self._json({"drafts": ns_store.list_drafts()})
            m = re.fullmatch(r"/api/drafts/([a-z0-9\-]+)", path)
            if m:
                d = ns_store.get_draft(m.group(1))
                return self._json(d) if d else self._err(404, "Draft not found")
            if path == "/api/templates":
                return self._json({"templates": ns_store.list_templates()})
            m = re.fullmatch(r"/api/job/([a-f0-9]+)", path)
            if m:
                j = JOBS.get(m.group(1))
                return self._json(job_view(j)) if j else self._err(404, "Unknown job")
            return self._send(404)
        except Exception as e:
            log(f"GET {path} failed: {type(e).__name__}: {e}")
            return self._err(500, "Something went wrong: " + type(e).__name__)

    def _ollama_view(self, s):
        st = ns_ai.status(s["ollama_url"])
        st["selected"], st["selected_error"] = "", ""
        if st["running"]:
            try:
                st["selected"] = ns_ai.pick_model(s.get("model"), st["models"])
            except ns_ai.AIError as e:
                st["selected_error"] = e.message
        st["installed"] = bool(ns_ai.find_ollama_exe())
        return st

    def _static(self, name):
        if name not in STATIC:
            return self._send(404)
        p = os.path.join(ns_paths.UI_DIR, name)
        try:
            with open(p, "rb") as f:
                return self._send(200, f.read(), STATIC[name])
        except OSError:
            return self._send(404)

    # -- POST
    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-NoticeStudio") != "1":
            return self._send(403)
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._send(415)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > MAX_BODY:
            return self._send(413)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._err(400, "Bad JSON")
        _last_ping[0] = time.time()
        path = self.path.split("?", 1)[0]
        try:
            return self._post(path, body)
        except ns_ai.AIError as e:
            return self._err(409 if e.code == "busy" else 503 if e.code in ("not_running", "not_installed", "start_failed") else 422, e.message, {"code": e.code})
        except ValueError as e:
            return self._err(400, str(e) or "Bad request")
        except Exception as e:
            log(f"POST {path} failed: {type(e).__name__}: {e}")
            return self._err(500, "Something went wrong: " + type(e).__name__)

    def _post(self, path, b):
        if path == "/api/ping":
            return self._json({"ok": True})
        if path == "/api/check":
            return self._json(ns_checks.check_all(ns_store._clean_form(b.get("form")), ns_store._clean_side(b.get("en")), ns_store._clean_side(b.get("es")),
                                                  glossary=ns_store.get_settings().get("glossary")))
        if path == "/api/ai/draft":
            return self._json({"job": job_view(draft_job(b))})
        if path == "/api/ai/translate":
            return self._json({"job": job_view(translate_job(b))})
        if path == "/api/ai/extras":
            return self._json({"job": job_view(extras_job(b))})
        m = re.fullmatch(r"/api/job/([a-f0-9]+)/cancel", path)
        if m:
            j = JOBS.get(m.group(1))
            if j:
                j["ctx"].cancel.set()
            return self._json({"ok": True})
        if path == "/api/ollama/start":
            s = ns_store.get_settings()
            return self._json({"ollama": self._ollama_view(s) if ns_ai.start_ollama(s["ollama_url"]) else {}})
        if path == "/api/drafts/save":
            d = ns_store.save_draft(b.get("draft") or {}, b.get("id"))
            return self._json({"draft": d, "drafts": ns_store.list_drafts()})
        if path == "/api/drafts/delete":
            ok = ns_store.delete_draft(b.get("id"))
            return self._json({"ok": ok, "drafts": ns_store.list_drafts()})
        if path == "/api/current":
            ns_store.save_current(b.get("draft") or {})
            return self._json({"ok": True})
        if path == "/api/templates/save":
            t = ns_store.save_template(b.get("name"), b.get("form"), b.get("draft") if b.get("include_text") else None)
            return self._json({"template": t, "templates": ns_store.list_templates()})
        if path == "/api/templates/delete":
            ok = ns_store.delete_template(str(b.get("id") or ""))
            return self._json({"ok": ok, "templates": ns_store.list_templates()})
        if path == "/api/settings":
            return self._json({"settings": ns_store.save_settings(b.get("settings") or {})})
        if path == "/api/export":
            p = ns_export.export_file(self._draft_for_export(b), str(b.get("fmt") or "html"), str(b.get("scope") or "both"), bool(b.get("extras", True)))
            return self._json({"path": p, "name": os.path.basename(p)})
        if path == "/api/render":
            d = self._draft_for_export(b)
            scope, ex = str(b.get("scope") or "both"), bool(b.get("extras", False))
            return self._json({"text": ns_export.to_text(d, scope, ex), "html": ns_export.to_html_fragment(d, scope, ex)})
        if path == "/api/reveal":
            reveal(str(b.get("path") or ""))
            return self._json({"ok": True})
        if path == "/api/quit":
            threading.Thread(target=lambda: (time.sleep(0.3), _server[0].shutdown()), daemon=True).start()
            return self._json({"ok": True})
        return self._send(404)

    def _draft_for_export(self, b):
        d = ns_store.clean_draft(b.get("draft") or {})
        if not (d["en"]["body"].strip() or d["es"]["body"].strip()):
            raise ValueError("There's nothing to export yet. Draft or write the notice first.")
        return d


# ------------------------------------------------------------------------------------------ window
def find_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.exists(p):
                return p
    return None


def open_window():
    if NO_WINDOW:
        return
    edge = find_edge()
    if edge:
        ns_paths.ensure_dirs()
        subprocess.Popen([edge, f"--app={URL}", f"--user-data-dir={ns_paths.PROFILE_DIR}", "--window-size=1500,940",
                          "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"])
    else:
        webbrowser.open(URL)


def watchdog(server):
    while True:
        time.sleep(10)
        if time.time() - _last_ping[0] > IDLE_LIMIT:
            server.shutdown()
            return


def make_server():
    return ThreadingHTTPServer(("127.0.0.1", PORT), Handler)


def main():
    ns_paths.ensure_dirs()
    try:
        server = make_server()
    except OSError:
        open_window()      # already running: just bring up a window
        return
    server.daemon_threads = True
    _server[0] = server
    log(f"started v{ns_paths.VERSION} on {URL} data={ns_paths.DATA_DIR}")
    threading.Thread(target=watchdog, args=(server,), daemon=True).start()
    open_window()
    server.serve_forever()


if __name__ == "__main__":
    main()
