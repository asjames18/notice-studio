"""Headless UI check: runs the real app server (against a fake Ollama), drives the page in headless Chrome through the DevTools protocol,
presses the real keyboard shortcuts, asserts what's on screen and saves screenshots.
Usage: python tests/ui_headless_check.py [outdir]       (default /workspace/notice-studio-shots)
Exit code 0 = every check passed."""
import base64, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fake_ollama import Fake

OUT = sys.argv[1] if len(sys.argv) > 1 else "/workspace/notice-studio-shots"
APP = os.path.join(os.path.dirname(HERE), "app", "notice_studio.pyw")
CHROME = next((c for c in (shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"), shutil.which("chrome")) if c), None)
FAILS, PASSES = [], []


def check(name, cond, extra=""):
    (PASSES if cond else FAILS).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


# ---- minimal websocket + CDP client (standard library only)
def _recvn(sock, n):
    b = b""
    while len(b) < n:
        c = sock.recv(n - len(b))
        if not c:
            raise ConnectionError("closed")
        b += c
    return b


class CDP:
    def __init__(self, url):
        u = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.n, self.events, self.session = 0, [], None

    def _send(self, text):
        p = text.encode(); mask = os.urandom(4); masked = bytes(b ^ mask[i % 4] for i, b in enumerate(p)); n = len(p)
        hdr = bytes([0x81, 0x80 | n]) + mask if n < 126 else bytes([0x81, 0x80 | 126]) + struct.pack("!H", n) + mask if n < 65536 else bytes([0x81, 0x80 | 127]) + struct.pack("!Q", n) + mask
        self.sock.sendall(hdr + masked)

    def _recv(self):
        h = _recvn(self.sock, 2); ln = h[1] & 0x7F
        if ln == 126:
            ln = struct.unpack("!H", _recvn(self.sock, 2))[0]
        elif ln == 127:
            ln = struct.unpack("!Q", _recvn(self.sock, 8))[0]
        data = _recvn(self.sock, ln)
        return h[0] & 0x0F, data

    def call(self, method, **params):
        self.n += 1; mid = self.n
        msg = {"id": mid, "method": method, "params": params}
        if self.session:
            msg["sessionId"] = self.session
        self._send(json.dumps(msg))
        while True:
            op, data = self._recv()
            if op != 1:
                continue
            m = json.loads(data)
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result") or {}
            if "method" in m:
                self.events.append(m)

    def ev(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            raise RuntimeError("JS: " + json.dumps(r["exceptionDetails"])[:400])
        return (r.get("result") or {}).get("value")

    def wait(self, expr, timeout=20, step=0.15):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.ev(expr):
                    return True
            except RuntimeError:
                pass
            time.sleep(step)
        return False

    def key(self, key, code=None, vk=0, mods=0, text=None):
        base = dict(key=key, code=code or key, windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk, modifiers=mods)
        self.call("Input.dispatchKeyEvent", type="keyDown" if not text else "keyDown", text=text or "", **base)
        self.call("Input.dispatchKeyEvent", type="keyUp", **base)

    def type(self, text):
        self.call("Input.insertText", text=text)

    def shot(self, name):
        png = self.call("Page.captureScreenshot", format="png", fromSurface=True)
        p = os.path.join(OUT, name); open(p, "wb").write(base64.b64decode(png["data"])); return p


CTRL, ALT, SHIFT = 2, 1, 8
KEYS = {"Enter": ("Enter", "Enter", 13), "]": ("]", "BracketRight", 221), "[": ("[", "BracketLeft", 219), "k": ("k", "KeyK", 75), "s": ("s", "KeyS", 83), "o": ("o", "KeyO", 79),
        "?": ("?", "Slash", 191), "Escape": ("Escape", "Escape", 27), "x": ("x", "KeyX", 88), "t": ("t", "KeyT", 84), ",": (",", "Comma", 188), "r": ("r", "KeyR", 82),
        "1": ("1", "Digit1", 49), "2": ("2", "Digit2", 50), "0": ("0", "Digit0", 48), "z": ("z", "KeyZ", 90), "e": ("e", "KeyE", 69)}


def press(page, k, mods=0):
    key, code, vk = KEYS[k]
    page.key(key, code, vk, mods)


def fill(page, sel, value):
    page.ev(f"(()=>{{const e=document.querySelector({json.dumps(sel)}); e.focus(); e.value={json.dumps(value)}; e.dispatchEvent(new Event('input',{{bubbles:true}})); }})()")


def main():
    if not CHROME:
        print("No Chrome/Chromium found; can't run the headless UI check"); return 2
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="ns-ui-")
    data = os.path.join(tmp, "data"); os.makedirs(data)
    fake = Fake().start()
    json.dump({"ollama_url": fake.url, "org_name": "Example College", "theme": "dark"}, open(os.path.join(data, "settings.json"), "w"))
    port = free_port(); dbg = free_port()
    env = dict(os.environ, NS_PORT=str(port), NS_NO_WINDOW="1", NOTICESTUDIO_DATA_DIR=data)
    server = subprocess.Popen([sys.executable, APP], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--remote-debugging-port={dbg}", "--remote-debugging-address=127.0.0.1",
                               f"--user-data-dir={os.path.join(tmp, 'chrome')}", "--window-size=1500,940", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws = None
        for _ in range(100):
            try:
                ws = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dbg}/json/version", timeout=1).read())["webSocketDebuggerUrl"]; break
            except Exception:
                time.sleep(0.15)
        assert ws, "Chrome DevTools didn't start"
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1); break
            except Exception:
                time.sleep(0.1)
        br = CDP(ws)
        tid = br.call("Target.createTarget", url="about:blank")["targetId"]
        br.session = br.call("Target.attachToTarget", targetId=tid, flatten=True)["sessionId"]
        br.call("Page.enable"); br.call("Runtime.enable"); br.call("Log.enable")
        br.call("Emulation.setDeviceMetricsOverride", width=1500, height=940, deviceScaleFactor=1, mobile=False)
        br.call("Browser.grantPermissions", permissions=["clipboardReadWrite", "clipboardSanitizedWrite"]) if False else None
        br.call("Page.navigate", url=f"http://127.0.0.1:{port}/")
        check("app loads and boots", br.wait("window.__nsReady===true"))
        check("Ollama chip shows the model", br.wait("document.querySelector('#aiText').textContent.includes('hermes3:8b')"), br.ev("document.querySelector('#aiText').textContent"))
        check("no Ollama banner when it's running", br.ev("!document.querySelector('#banner').classList.contains('show')"))
        check("six notice types + four audiences", br.ev("document.querySelectorAll('input[name=ntype]').length==6 && document.querySelectorAll('input[name=aud]').length==4"))
        br.shot("01-empty.png")

        # ---- fill the brief with a template then facts
        press(br, "t", ALT)
        check("Alt+T opens templates", br.wait("document.querySelector('#ovTpl').classList.contains('show')"))
        br.shot("02-templates.png")
        # move to 'IT maintenance window' (first item) and use it with Enter
        press(br, "Enter")
        check("template fills the brief", br.wait("document.querySelector('input[name=ntype]:checked').value==='outage'"))
        fill(br, "#f_headline", "Scheduled maintenance on Canvas and student email")
        fill(br, "#f_dates", "Saturday, December 12, 2026"); fill(br, "#f_times", "10:00 PM to 2:00 AM ET")
        fill(br, "#f_contact_name", "IT Help Desk"); fill(br, "#f_contact_email", "helpdesk@example.edu"); fill(br, "#f_contact_phone", "(555) 010-0199")
        fill(br, "#f_links", "https://example.edu/it-status"); fill(br, "#f_details", "Canvas unavailable. Assignments due Saturday night are extended until Sunday at 11:59 PM.")
        check("missing-fact pills update as the brief fills in", br.wait("!document.querySelector('.f[data-f=dates] .need').textContent"))
        br.shot("03-brief-filled.png")

        # ---- Ctrl+Enter drafts both languages
        press(br, "Enter", CTRL)
        check("Ctrl+Enter starts drafting", br.wait("document.body.classList.contains('busy') || document.querySelector('#en_body').value.length>0", 10))
        check("English then Spanish arrive", br.wait("document.querySelector('#es_body').value.includes('Estimados')", 40), br.ev("document.querySelector('#progText').textContent"))
        check("English body, subject options and SMS filled", br.wait("document.querySelector('#en_body').value.includes('Dear students') && document.querySelectorAll('#opts_en button').length==4 && document.querySelector('#en_sms').value.length>0 && document.querySelector('#es_sms').value.length>0", 20))
        check("busy state ends", br.wait("!document.body.classList.contains('busy') && !document.querySelector('#bDraft').disabled", 10))
        time.sleep(1.2)
        check("checks say both versions agree (no red issues)", br.wait("document.querySelector('#ring').classList.contains('ok') || document.querySelector('#ring').classList.contains('review')", 10), br.ev("document.querySelector('#sumTitle').textContent"))
        check("no red issues on a clean draft", br.ev("document.querySelectorAll('.iss.error').length")==0, br.ev("[...document.querySelectorAll('.iss')].map(e=>e.textContent).join(' | ')"))
        check("reading-level chips shown on both sides", br.ev("!!document.querySelector('#meta_en .rl') && !!document.querySelector('#meta_es .rl')"))
        br.shot("04-drafted-dark.png")

        # ---- break the Spanish: the checks must go red
        fill(br, "#es_body", br.ev("document.querySelector('#es_body').value").replace("12 de diciembre", "13 de diciembre").replace("https://example.edu/it-status", "el sitio web"))
        check("changed date + dropped link are caught", br.wait("document.querySelectorAll('.iss.error').length>=2", 10), br.ev("[...document.querySelectorAll('.iss')].map(e=>e.textContent).join(' | ')"))
        check("stale pill on the English card after editing Spanish", br.ev("document.querySelector('#staleEs').classList.contains('show')"))
        br.shot("05-problems.png")
        # restore the right Spanish via undo-free path: redraw with Ctrl+Enter then confirm dialog with Enter
        press(br, "Enter", CTRL)
        time.sleep(0.5)
        check("drafting again asks before replacing text", br.wait("!!document.querySelector('.ov[data-dyn], .ov.show .modal h2') && [...document.querySelectorAll('.modal h2')].some(h=>h.textContent==='Are you sure?')", 5), br.ev("JSON.stringify([[...document.querySelectorAll('.ov')].map(o=>o.className+o.id), document.querySelector('#toasts').textContent, document.body.className])"))
        press(br, "Enter")
        check("redraft repairs everything", br.wait("document.querySelector('#es_body').value.includes('12 de diciembre') && !document.body.classList.contains('busy')", 40))

        # ---- translate my edit
        fill(br, "#en_body", br.ev("document.querySelector('#en_body').value") + "\n\nThank you for your patience.")
        check("English edit marks Spanish out of date", br.wait("document.querySelector('#staleEn').classList.contains('show')", 5))
        press(br, "]", CTRL)
        check("Ctrl+] translates my edit into Spanish", br.wait("document.querySelector('#es_body').value.includes('[ES]') && !document.body.classList.contains('busy')", 30), br.ev("document.querySelector('#es_body').value.slice(-120)"))
        check("stale pill clears after translating", br.wait("!document.querySelector('#staleEn').classList.contains('show')", 5))
        press(br, "z", ALT)
        check("Alt+Z undoes the AI change", br.wait("!document.querySelector('#es_body').value.includes('[ES]')", 5))

        # ---- palette, shortcuts, settings, drafts, export
        press(br, "k", CTRL)
        check("Ctrl+K opens the command palette", br.wait("document.querySelector('#ovPal').classList.contains('show')"))
        time.sleep(0.3); br.type("export"); time.sleep(0.3)
        check("palette filters commands", br.ev("document.querySelectorAll('#palList .item').length")>=1 and "Export" in br.ev("document.querySelector('#palList .item').textContent"))
        br.shot("06-palette.png")
        press(br, "Escape"); check("Esc closes it", br.wait("!document.querySelector('#ovPal').classList.contains('show')"))
        br.ev("document.activeElement.blur()")
        br.call("Input.dispatchKeyEvent", type="keyDown", key="?", code="Slash", windowsVirtualKeyCode=191, modifiers=SHIFT, text="?")
        br.call("Input.dispatchKeyEvent", type="keyUp", key="?", code="Slash", windowsVirtualKeyCode=191, modifiers=SHIFT)
        check("? opens the shortcut cheat sheet", br.wait("document.querySelector('#ovKeys').classList.contains('show')"))
        check("cheat sheet lists Ctrl+Enter, Ctrl+], Ctrl+Alt+B", br.ev("const t=document.querySelector('#keysGrid').textContent; t.includes('Ctrl+Enter')&&t.includes('Ctrl+]')&&t.includes('Ctrl+Alt+B')"))
        br.shot("07-shortcuts.png"); press(br, "Escape")
        press(br, "s", CTRL)
        check("Ctrl+S saves a draft", br.wait("document.querySelector('#toasts').textContent.includes('Saved')", 5))
        press(br, "o", CTRL)
        check("Ctrl+O lists the saved draft", br.wait("document.querySelector('#ovOpen').classList.contains('show') && document.querySelectorAll('#openList .item').length==1", 5))
        br.shot("08-open.png"); press(br, "Escape")
        press(br, ",", CTRL)
        check("Ctrl+, opens settings", br.wait("document.querySelector('#ovSet').classList.contains('show')"))
        br.shot("09-settings.png"); press(br, "Escape")
        press(br, "x", ALT)
        check("Alt+X opens export", br.wait("document.querySelector('#ovExp').classList.contains('show')"))
        time.sleep(0.3); press(br, "Enter")
        check("Enter exports a file", br.wait("document.querySelector('#expOut').textContent.includes('exports')", 5), br.ev("document.querySelector('#expOut').textContent+' | '+document.querySelector('#toasts').textContent"))
        exp = [f for f in os.listdir(os.path.join(data, "exports"))] if os.path.isdir(os.path.join(data, "exports")) else []
        check("export file exists and has both languages", bool(exp) and "Estimados" in open(os.path.join(data, "exports", exp[0]), encoding="utf-8").read())
        br.shot("10-export.png"); press(br, "Escape")
        press(br, "e", ALT)
        check("Alt+E cycles the English subject", br.wait("document.querySelector('#en_subject').value.includes('Canvas and email unavailable')", 5), br.ev("document.querySelector('#en_subject').value"))
        press(br, "1", ALT); check("Alt+1 focuses English", br.ev("document.activeElement.id")=="en_body")
        press(br, "2", ALT); check("Alt+2 focuses Spanish", br.ev("document.activeElement.id")=="es_body")
        press(br, "0", ALT); check("Alt+0 focuses the brief", br.ev("document.activeElement.id")=="f_headline")

        # ---- light theme + narrow window
        br.ev("document.documentElement.setAttribute('data-theme','light')"); time.sleep(0.4); br.shot("11-drafted-light.png")
        br.call("Emulation.setDeviceMetricsOverride", width=1100, height=760, deviceScaleFactor=1, mobile=False); time.sleep(0.5)
        check("narrow window keeps both languages visible", br.ev("document.querySelector('#cardEn').getBoundingClientRect().width>250 && document.querySelector('#cardEs').getBoundingClientRect().width>250"))
        br.shot("12-narrow.png")
        br.call("Emulation.setDeviceMetricsOverride", width=1500, height=940, deviceScaleFactor=1, mobile=False)
        br.ev("document.documentElement.setAttribute('data-theme','dark')")

        # ---- autosave survives a reload
        time.sleep(1.5)
        br.call("Page.navigate", url=f"http://127.0.0.1:{port}/")
        check("reload restores where I left off", br.wait("window.__nsReady===true && document.querySelector('#en_body').value.includes('Dear students')", 15))

        # ---- Ollama off: friendly banner, writing and checking still work
        json.dump({"ollama_url": "http://127.0.0.1:9", "org_name": "Example College", "theme": "dark"}, open(os.path.join(data, "settings.json"), "w"))
        br.call("Page.navigate", url=f"http://127.0.0.1:{port}/")
        check("banner explains Ollama is off", br.wait("window.__nsReady===true && document.querySelector('#banner').classList.contains('show') && document.querySelector('#bannerMsg').textContent.includes(\"isn't\")", 15), br.ev("document.querySelector('#bannerMsg').textContent"))
        press(br, "Enter", CTRL)
        time.sleep(0.4)
        press(br, "Enter")        # confirm 'draft again'
        check("drafting while Ollama is off shows the clear message", br.wait("document.querySelector('#toasts').textContent.includes(\"Ollama isn't running\")", 10), br.ev("document.querySelector('#toasts').textContent"))
        br.shot("13-ollama-off.png")

        errs = [e for e in br.events if (e["method"] == "Runtime.exceptionThrown") or (e["method"] == "Log.entryAdded" and e["params"]["entry"]["level"] == "error" and "favicon" not in json.dumps(e) and "net::ERR" not in json.dumps(e) and "status of 4" not in json.dumps(e) and "status of 5" not in json.dumps(e))]
        check("no JavaScript errors in the console", not errs, json.dumps(errs)[:400])
    finally:
        chrome.kill(); server.terminate()
        try:
            err = server.stderr.read().decode()[-600:]
            if err.strip():
                print("server stderr:", err)
        except Exception:
            pass
        fake.stop(); shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(PASSES)} passed, {len(FAILS)} failed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
