import http.client, importlib.machinery, importlib.util, json, os, socket, sys, threading, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env
from fake_ollama import Fake

s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
os.environ["NS_PORT"] = str(PORT); os.environ["NS_NO_WINDOW"] = "1"
loader = importlib.machinery.SourceFileLoader("notice_studio_app", os.path.join(_env.HERE, "..", "app", "notice_studio.pyw"))
spec = importlib.util.spec_from_loader("notice_studio_app", loader)
app = importlib.util.module_from_spec(spec); loader.exec_module(app)

FORM = {"audience": "all", "type": "outage", "tone": "neutral", "headline": "Maintenance on Canvas and student email", "dates": "Saturday, December 12, 2026",
        "times": "10:00 PM to 2:00 AM ET", "contact_name": "IT Help Desk", "contact_email": "helpdesk@example.edu", "contact_phone": "(555) 010-0199",
        "links": "https://example.edu/it-status", "details": "Canvas unavailable. Assignments due Saturday night are extended until Sunday at 11:59 PM."}


def call(method, path, body=None, headers=None, host=None, raw=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    h = {"Host": host or f"127.0.0.1:{PORT}"}
    h.update(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse(); b = r.read(); c.close()
    try:
        j = json.loads(b)
    except ValueError:
        j = None
    return r.status, j, b, r


def post(path, body=None, **kw):
    return call("POST", path, body if body is not None else {}, {"X-NoticeStudio": "1", "Content-Type": "application/json"}, **kw)


def wait_job(jid, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, j, _, _ = call("GET", "/api/job/" + jid)
        if j["state"] != "running":
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = Fake().start()
        cls.srv = app.make_server(); cls.srv.daemon_threads = True
        app._server[0] = cls.srv
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        import ns_store
        ns_store.save_settings({"ollama_url": cls.fake.url})

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.fake.stop()

    # ---- the local-only guards
    def test_header_host_and_content_type_guards(self):
        self.assertEqual(call("POST", "/api/check", {}, {"Content-Type": "application/json"})[0], 403)                       # no X-NoticeStudio
        self.assertEqual(call("POST", "/api/check", {}, {"X-NoticeStudio": "0", "Content-Type": "application/json"})[0], 403)
        self.assertEqual(call("POST", "/api/check", {}, {"X-NoticeStudio": "1", "Content-Type": "text/plain"})[0], 415)       # a plain <form> post
        self.assertEqual(post("/api/check", host="evil.example.com")[0], 403)                                               # DNS rebinding
        self.assertEqual(call("GET", "/api/bootstrap", host="evil.example.com")[0], 403)
        self.assertEqual(post("/api/check", raw=b"{nope")[0], 400)
        self.assertEqual(post("/api/check", {})[0], 200)
        self.assertEqual(call("POST", "/api/check", {}, {"X-NoticeStudio": "1", "Content-Type": "application/json", "Content-Length": "99999999"}, raw=b"{}")[0] in (400, 413), True)

    def test_binds_to_loopback_only(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_static_files_and_allowlist(self):
        st, _, b, r = call("GET", "/")
        self.assertEqual(st, 200); self.assertIn(b"Notice Studio", b); self.assertIn("text/html", r.getheader("Content-Type"))
        self.assertEqual(call("GET", "/ui/app.js")[0], 200); self.assertEqual(call("GET", "/ui/app.css")[0], 200)
        for bad in ("/ui/../ns_store.py", "/ui/..%2fns_paths.py", "/ui/notice_studio.pyw", "/ns_store.py", "/ui/"):
            self.assertEqual(call("GET", bad)[0], 404, bad)

    def test_bootstrap(self):
        st, j, _, _ = call("GET", "/api/bootstrap")
        self.assertEqual(st, 200); self.assertTrue(j["ollama"]["running"]); self.assertEqual(j["ollama"]["selected"], "hermes3:8b")
        self.assertGreaterEqual(len(j["templates"]), 6); self.assertEqual(j["meta"]["types"][0], "closure")

    # ---- drafts / templates / settings / export
    def test_draft_roundtrip_over_http(self):
        st, j, _, _ = post("/api/drafts/save", {"draft": {"name": "A", "form": FORM, "en": {"body": "Hi"}, "es": {"body": "Hola"}}})
        self.assertEqual(st, 200); did = j["draft"]["id"]
        self.assertIn(did, [d["id"] for d in j["drafts"]])
        self.assertEqual(call("GET", "/api/drafts/" + did)[1]["es"]["body"], "Hola")
        self.assertEqual(call("GET", "/api/drafts/..%2f..%2fsettings")[0], 404)
        self.assertEqual(post("/api/drafts/delete", {"id": did})[1]["ok"], True)
        self.assertEqual(call("GET", "/api/drafts/" + did)[0], 404)

    def test_templates_and_settings(self):
        st, j, _, _ = post("/api/templates/save", {"name": "Mine", "form": FORM})
        self.assertEqual(j["template"]["name"], "Mine"); self.assertEqual(post("/api/templates/delete", {"id": j["template"]["id"]})[1]["ok"], True)
        st, j, _, _ = post("/api/settings", {"settings": {"org_name": "Example College", "ollama_url": "http://evil.example.com"}})
        self.assertEqual(j["settings"]["org_name"], "Example College"); self.assertTrue(j["settings"]["ollama_url"].startswith("http://127.0.0.1"))
        import ns_store
        ns_store.save_settings({"ollama_url": self.fake.url})       # put the fake back

    def test_export_and_reveal_guard(self):
        d = {"name": "Exp", "en": {"subject": "S", "body": "Hello https://example.edu"}, "es": {"subject": "A", "body": "Hola"}}
        st, j, _, _ = post("/api/export", {"draft": d, "fmt": "html", "scope": "both"})
        self.assertEqual(st, 200); self.assertTrue(os.path.exists(j["path"])); self.assertIn("lang=\"es\"", open(j["path"], encoding="utf-8").read())
        self.assertEqual(post("/api/export", {"draft": {"name": "empty"}, "fmt": "html"})[0], 400)
        self.assertEqual(post("/api/export", {"draft": d, "fmt": "docx"})[0], 400)
        self.assertEqual(post("/api/reveal", {"path": os.path.join(_env.HERE, "test_server.py")})[0], 400)
        self.assertEqual(post("/api/reveal", {"path": "C:\\Windows\\notepad.exe"})[0], 400)
        r = post("/api/render", {"draft": d, "scope": "es"})[1]; self.assertIn("Hola", r["html"]); self.assertNotIn("Hello", r["text"])

    def test_check_endpoint(self):
        st, j, _, _ = post("/api/check", {"form": FORM, "en": {"body": "On Dec 12 at 10:00 PM"}, "es": {"body": "El 13 de diciembre a las 10:00 p. m."}})
        self.assertEqual(st, 200); self.assertEqual(j["summary"]["status"], "problems"); self.assertTrue(any("Dec 13" in i["message"] for i in j["issues"]))

    # ---- AI jobs over HTTP
    def test_draft_job_end_to_end(self):
        st, j, _, _ = post("/api/ai/draft", {"form": FORM}); self.assertEqual(st, 200)
        jid = j["job"]["id"]; done = wait_job(jid)
        self.assertEqual(done["state"], "done", done)
        r = done["result"]
        self.assertEqual(r["model"], "hermes3:8b"); self.assertIn("Estimados", r["es"]["body"]); self.assertEqual(len(r["subjects"]["es"]), 4); self.assertTrue(r["en"]["sms"])
        self.assertEqual(len(r["calls"]), 3)

    def test_translate_job_and_busy_lock(self):
        self.fake.delay = 0.05
        try:
            st, j, _, _ = post("/api/ai/draft", {"form": FORM}); self.assertEqual(st, 200)
            st2, j2, _, _ = post("/api/ai/translate", {"src": "en", "dst": "es", "fields": {"body": "Hi"}})
            self.assertEqual((st2, j2["code"]), (409, "busy"))
            post("/api/job/" + j["job"]["id"] + "/cancel", {})
            self.assertIn(wait_job(j["job"]["id"])["state"], ("cancelled", "done"))
        finally:
            self.fake.delay = 0
        time.sleep(0.2)
        st, j, _, _ = post("/api/ai/translate", {"src": "en", "dst": "es", "fields": {"body": "Para one.", "subject": "Hello"}, "form": FORM})
        done = wait_job(j["job"]["id"]); self.assertEqual(done["result"]["fields"]["body"], "[ES] Para one.")

    def test_draft_needs_facts_and_ollama(self):
        self.assertEqual(post("/api/ai/draft", {"form": {}})[1]["code"], "no_facts")
        import ns_store
        ns_store.save_settings({"ollama_url": "http://127.0.0.1:9"})
        try:
            st, j, _, _ = post("/api/ai/draft", {"form": FORM})
            self.assertEqual(st, 503); self.assertEqual(j["code"], "not_running"); self.assertIn("Ollama isn't running", j["error"])
            self.assertFalse(call("GET", "/api/status")[1]["ollama"]["running"])
        finally:
            ns_store.save_settings({"ollama_url": self.fake.url})


if __name__ == "__main__":
    unittest.main()
