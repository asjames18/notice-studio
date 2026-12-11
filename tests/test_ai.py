import os, sys, threading, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env  # noqa: F401
import ns_ai, ns_checks, ns_store
from fake_ollama import Fake, ES_BODY, EN_BODY

FORM = {"audience": "all", "type": "outage", "tone": "neutral", "headline": "Maintenance on Canvas and student email", "dates": "Saturday, December 12, 2026",
        "times": "10:00 PM to 2:00 AM ET", "contact_name": "IT Help Desk", "contact_email": "helpdesk@example.edu", "contact_phone": "(555) 010-0199",
        "links": "https://example.edu/it-status", "details": "Canvas unavailable. Assignments due Saturday night are extended until Sunday at 11:59 PM."}
SET = dict(ns_store.DEFAULT_SETTINGS)


class AI(unittest.TestCase):
    def tearDown(self):
        if getattr(self, "fake", None):
            self.fake.stop()

    def up(self, **kw):
        self.fake = Fake(**kw).start(); return self.fake.url

    def test_status_models_and_preference(self):
        url = self.up(); st = ns_ai.status(url)
        self.assertTrue(st["running"]); self.assertEqual([m["name"] for m in st["models"]], ["hermes3:8b", "qwen2.5:3b"])
        self.assertEqual(ns_ai.pick_model("auto", st["models"]), "hermes3:8b"); self.assertEqual(ns_ai.pick_model("qwen2.5", st["models"]), "qwen2.5:3b")
        with self.assertRaises(ns_ai.AIError) as e:
            ns_ai.pick_model("llama9:99b", st["models"])
        self.assertEqual(e.exception.code, "model_missing")
        self.assertEqual(ns_ai.pick_model("auto", [{"name": "nomic-embed-text"}, {"name": "gemma:2b"}]), "gemma:2b")

    def test_not_running_has_a_clear_message(self):
        url = "http://127.0.0.1:9"       # nothing listens on the discard port
        self.assertFalse(ns_ai.status(url)["running"])
        with self.assertRaises(ns_ai.AIError) as e:
            ns_ai.chat_json(url, "hermes3:8b", "s", "u", None, ns_ai.Ctx())
        self.assertEqual(e.exception.code, "not_running"); self.assertIn("Ollama isn't running", e.exception.message)

    def test_draft_both_pipeline(self):
        url = self.up(); ctx = ns_ai.Ctx()
        r = ns_ai.draft_both(url, "hermes3:8b", FORM, SET, ctx)
        self.assertEqual(r["en"]["body"], EN_BODY); self.assertEqual(r["es"]["body"], ES_BODY)
        self.assertTrue(r["en"]["sms"] and r["es"]["social"]); self.assertEqual(len(r["en"]["subjects"]), 4)
        self.assertEqual([c["stage"] for c in ctx.calls], ["Writing the English notice", "Translating to Spanish", "Writing the SMS and social versions"])
        self.assertEqual(ctx.partial_version, 2)
        rep = ns_checks.check_all(FORM, {"subject": r["en"]["subjects"][0], **{k: r["en"][k] for k in ("body", "sms", "social")}},
                                  {"subject": r["es"]["subjects"][0], **{k: r["es"][k] for k in ("body", "sms", "social")}}, glossary=SET["glossary"])
        self.assertEqual(rep["summary"]["errors"], 0, [i["message"] for i in rep["issues"]])
        sysmsg = self.fake.calls[0]["messages"][0]["content"]; self.assertIn("Use ONLY the facts", sysmsg)
        self.assertIn("usted", self.fake.calls[1]["messages"][0]["content"])

    def test_signature_added_once(self):
        url = self.up(); s = dict(SET, signature_en="Office of IT", signature_es="Oficina de TI")
        r = ns_ai.draft_both(url, "hermes3:8b", FORM, s, ns_ai.Ctx())
        self.assertTrue(r["en"]["body"].endswith("Office of IT")); self.assertTrue(r["es"]["body"].endswith("Oficina de TI"))
        self.assertEqual(ns_ai.add_signature("x\n\nOffice of IT", "Office of IT"), "x\n\nOffice of IT")

    def test_dropped_link_triggers_one_repair(self):
        url = self.up(spanish_drops_url=True); ctx = ns_ai.Ctx()
        r = ns_ai.draft_both(url, "hermes3:8b", FORM, SET, ctx)
        self.assertTrue(r["repaired"]); self.assertIn("https://example.edu/it-status", r["es"]["body"])
        self.assertIn("Fixing differences in Spanish", [c["stage"] for c in ctx.calls])

    def test_long_short_versions_get_one_retry(self):
        url = self.up(long_shorts=True); ctx = ns_ai.Ctx()
        r = ns_ai.draft_both(url, "hermes3:8b", FORM, SET, ctx)
        self.assertIn("Shortening the SMS and social versions", [c["stage"] for c in ctx.calls])
        self.assertEqual(self.fake.shorts_calls, 2)

    def test_translate_edit_full_and_paragraph_modes(self):
        url = self.up()
        full = ns_ai.translate_edit(url, "hermes3:8b", FORM, SET, ns_ai.Ctx(), "en", "es", {"body": "One.\n\nTwo.", "subject": "Hello"})
        self.assertEqual(full["mode"], "full"); self.assertEqual(full["fields"]["body"], '[ES] One.\n\nTwo.'); self.assertEqual(full["fields"]["subject"], "[ES] Hello")
        prev = "Para one.\n\nPara two.\n\nPara three."
        new = "Para one.\n\nPara two EDITED.\n\nPara three."
        tgt = "Uno.\n\nDos.\n\nTres."
        n0 = len(self.fake.calls)
        r = ns_ai.translate_edit(url, "hermes3:8b", FORM, SET, ns_ai.Ctx(), "en", "es", {"body": new}, previous=prev, target=tgt)
        self.assertEqual(r["mode"], "paragraphs"); self.assertEqual(r["fields"]["body"], "Uno.\n\n[ES] Para two EDITED.\n\nTres.")
        sent = self.fake.calls[n0]["messages"][-1]["content"]
        self.assertIn("Para two EDITED", sent); self.assertNotIn("Para three", sent)
        # nothing changed: no model call needed
        n1 = len(self.fake.calls)
        same = ns_ai.translate_edit(url, "hermes3:8b", FORM, SET, ns_ai.Ctx(), "en", "es", {"body": prev}, previous=prev, target=tgt)
        self.assertEqual(same["fields"]["body"], tgt); self.assertEqual(len(self.fake.calls), n1)
        # different paragraph counts fall back to a full translation
        back = ns_ai.translate_edit(url, "hermes3:8b", FORM, SET, ns_ai.Ctx(), "es", "en", {"body": "Hola.\n\nAdiós."}, previous="Hola.", target="Hi.")
        self.assertEqual(back["mode"], "full"); self.assertTrue(back["fields"]["body"].startswith("[EN]"))

    def test_extras(self):
        url = self.up(); r = ns_ai.make_extras(url, "hermes3:8b", FORM, SET, ns_ai.Ctx(), "es", ES_BODY)
        self.assertEqual(len(r["subjects"]), 4); self.assertEqual(r["sms"], "short sms")

    def test_cancel(self):
        url = self.up(); self.fake.delay = 0.05; ctx = ns_ai.Ctx()
        threading.Timer(0.3, ctx.cancel.set).start()
        with self.assertRaises(ns_ai.AIError) as e:
            ns_ai.draft_both(url, "hermes3:8b", FORM, SET, ctx)
        self.assertEqual(e.exception.code, "cancelled")

    def test_model_missing_and_server_error(self):
        url = self.up()
        with self.assertRaises(ns_ai.AIError) as e:
            ns_ai.chat_json(url, "nope:1b", "s", "u", ns_ai.SCHEMA_NOTICE, ns_ai.Ctx())
        self.assertEqual(e.exception.code, "model_missing")
        self.fake.fail_with = (500, "out of memory")
        with self.assertRaises(ns_ai.AIError) as e2:
            ns_ai.chat_json(url, "hermes3:8b", "s", "u", ns_ai.SCHEMA_NOTICE, ns_ai.Ctx())
        self.assertEqual(e2.exception.code, "ollama_error"); self.assertIn("out of memory", e2.exception.message)

    def test_json_extraction(self):
        self.assertEqual(ns_ai._extract_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(ns_ai._extract_json('Sure! Here: {"a": {"b": "}"}} thanks'), {"a": {"b": "}"}})
        with self.assertRaises(ValueError):
            ns_ai._extract_json("no json here")

    def test_clean_notice(self):
        n = ns_ai._clean_notice({"subjects": ["Subject: A", "a", "B"], "body": "x\r\n\r\n\r\n\r\ny", "sms": '"hi"'})
        self.assertEqual(n["subjects"], ["A", "B"]); self.assertEqual(n["body"], "x\n\ny"); self.assertEqual(n["sms"], "hi")


if __name__ == "__main__":
    unittest.main()
