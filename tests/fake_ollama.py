"""A tiny stand-in for Ollama so the tests and the headless UI check can run anywhere (no GPU, no model).
Speaks the three endpoints Notice Studio uses: /api/tags, /api/version, /api/ps and a streaming /api/chat.
The replies are canned but deliberately consistent (same dates, times, links) so the checks come out clean."""
import json, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EN_SUBJECTS = ["Scheduled maintenance: Canvas and student email on Dec 12", "Canvas and email unavailable Saturday night", "Save your work before 10:00 PM on Saturday",
               "IT maintenance window: Dec 12, 10 PM to 2 AM ET"]
EN_BODY = ("Dear students, faculty and staff,\n\n"
           "On Saturday, December 12, 2026, from 10:00 PM to 2:00 AM ET, we will do scheduled maintenance on Canvas and student email. "
           "Both will be unavailable during this time.\n\n"
           "Please save your work before 10:00 PM. Assignments due Saturday night are extended until Sunday at 11:59 PM.\n\n"
           "If you have questions, contact the IT Help Desk at helpdesk@example.edu or (555) 010-0199. You can also check https://example.edu/it-status for updates.")
ES_SUBJECTS = ["Mantenimiento programado: Canvas y correo estudiantil el 12 de diciembre", "Canvas y correo no disponibles el sábado por la noche",
               "Guarde su trabajo antes de las 10:00 p. m. del sábado", "Ventana de mantenimiento de TI: 12 de diciembre, de 10 p. m. a 2 a. m. ET"]
ES_BODY = ("Estimados estudiantes, profesores y personal:\n\n"
           "El sábado 12 de diciembre de 2026, de 10:00 p. m. a 2:00 a. m. ET, realizaremos un mantenimiento programado de Canvas y del correo estudiantil. "
           "Ambos no estarán disponibles durante ese tiempo.\n\n"
           "Por favor, guarde su trabajo antes de las 10:00 p. m. Las tareas que vencen el sábado por la noche se extienden hasta el domingo a las 11:59 p. m.\n\n"
           "Si tiene preguntas, comuníquese con la Mesa de Ayuda de TI en helpdesk@example.edu o al (555) 010-0199. También puede consultar https://example.edu/it-status para ver las novedades.")


class Fake:
    def __init__(self, models=("hermes3:8b", "qwen2.5:3b"), spanish_drops_url=False, long_shorts=False):
        self.models = list(models)
        self.calls = []                   # every /api/chat body, for assertions
        self.spanish_drops_url = spanish_drops_url
        self.long_shorts = long_shorts
        self.shorts_calls = 0
        self.fail_with = None             # e.g. (500, "boom")
        self.delay = 0.0
        self.httpd = None

    # ---- canned answers
    def answer(self, body):
        system = body["messages"][0]["content"]
        user = body["messages"][-1]["content"]
        props = ((body.get("format") or {}).get("properties") or {}) if isinstance(body.get("format"), dict) else {}
        if "en_sms" in props or "es_sms" in props:
            self.shorts_calls += 1
            long = "x" * 400
            if self.long_shorts and self.shorts_calls == 1:
                return {k: long for k in props}
            return {"en_sms": "Canvas and email down Sat Dec 12, 10 PM-2 AM ET. Save work first. https://example.edu/it-status",
                    "en_social": "Canvas and student email will be offline Saturday, Dec 12, from 10 PM to 2 AM ET. Save your work first. https://example.edu/it-status",
                    "es_sms": "Canvas y correo fuera de servicio sáb. 12 dic, 10 p. m.-2 a. m. ET. Guarde su trabajo. https://example.edu/it-status",
                    "es_social": "Canvas y el correo estudiantil no estarán disponibles el sábado 12 de diciembre, de 10 p. m. a 2 a. m. ET. Guarde su trabajo. https://example.edu/it-status"}
        if set(props) == {"sms", "social", "subjects"} or ("subjects" in props and "sms" in props):
            return {"subjects": ES_SUBJECTS if "Spanish" in system else EN_SUBJECTS, "sms": "short sms", "social": "short social"}
        if "translator" in system and "subjects" in props:
            to_es = "English-to-Spanish" in system
            es_body = ES_BODY
            if self.spanish_drops_url and "problems" not in user:
                es_body = ES_BODY.replace("https://example.edu/it-status", "el sitio de estado")
            return {"subjects": ES_SUBJECTS if to_es else EN_SUBJECTS, "body": es_body if to_es else EN_BODY}
        if "translator" in system:      # translate-edit: keys are body/subject/p0..pN
            m = re.search(r"\{.*\}", user, re.S)
            src = json.loads(m.group(0)) if m else {}
            pre = "[ES] " if "English-to-Spanish" in system else "[EN] "
            return {k: pre + str(v) for k, v in src.items()}
        if "subjects" in props:
            return {"subjects": EN_SUBJECTS, "body": EN_BODY}
        return {}

    def start(self, port=0):
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _j(self, obj, code=200):
                b = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def do_GET(self):
                if self.path == "/api/tags":
                    return self._j({"models": [{"name": m, "size": 1000, "details": {"family": "llama", "parameter_size": "8B"}} for m in fake.models]})
                if self.path == "/api/version":
                    return self._j({"version": "0.0-fake"})
                if self.path == "/api/ps":
                    return self._j({"models": []})
                self._j({}, 404)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n))
                if self.path != "/api/chat":
                    return self._j({}, 404)
                fake.calls.append(body)
                if body["model"] not in fake.models:
                    return self._j({"error": "model not found"}, 404)
                if fake.fail_with:
                    return self._j({"error": fake.fail_with[1]}, fake.fail_with[0])
                text = json.dumps(fake.answer(body), ensure_ascii=False)
                self.send_response(200); self.send_header("Content-Type", "application/x-ndjson"); self.end_headers()
                import time
                step = max(1, len(text) // 12)
                try:
                    for i in range(0, len(text), step):
                        self.wfile.write((json.dumps({"message": {"role": "assistant", "content": text[i:i + step]}, "done": False}) + "\n").encode()); self.wfile.flush()
                        if fake.delay:
                            time.sleep(fake.delay)
                    self.wfile.write((json.dumps({"done": True, "eval_count": 12, "load_duration": 0}) + "\n").encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass            # the client stopped listening (a cancelled draft)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def stop(self):
        if self.httpd:
            self.httpd.shutdown(); self.httpd.server_close()
