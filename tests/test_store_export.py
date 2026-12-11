import json, os, shutil, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env
TMP = _env.TMP
import ns_paths, ns_store, ns_export


class Store(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP, ignore_errors=True); ns_paths.ensure_dirs()

    def test_save_load_list_delete_with_trash(self):
        d = ns_store.save_draft({"name": "Dec outage", "form": {"type": "outage", "headline": "H", "bogus": "x"}, "en": {"body": "Hi"}, "es": {"body": "Hola"}})
        self.assertEqual(len(d["id"]), 12); self.assertNotIn("bogus", d["form"])
        again = ns_store.save_draft({"name": "Dec outage v2", "en": {"body": "Hi 2"}}, d["id"])
        self.assertEqual(again["id"], d["id"]); self.assertEqual(again["created"], d["created"])
        lst = ns_store.list_drafts(); self.assertEqual([x["name"] for x in lst], ["Dec outage v2"]); self.assertTrue(lst[0]["has_en"]); self.assertFalse(lst[0]["has_es"])
        self.assertEqual(ns_store.get_draft(d["id"])["en"]["body"], "Hi 2")
        self.assertTrue(ns_store.delete_draft(d["id"])); self.assertEqual(ns_store.list_drafts(), [])
        self.assertEqual(len(os.listdir(os.path.join(ns_paths.DRAFTS_DIR, "_trash"))), 1)

    def test_ids_cannot_escape_folder(self):
        for bad in ("../settings", "..\\x", "a/b", ""):
            self.assertIsNone(ns_store.get_draft(bad)); self.assertFalse(ns_store.delete_draft(bad))
        d = ns_store.save_draft({"name": "x"}, "../../evil")
        self.assertRegex(d["id"], r"^[a-f0-9]{12}$")

    def test_unnamed_draft_uses_headline(self):
        self.assertEqual(ns_store.save_draft({"form": {"headline": "Campus closed Friday"}})["name"], "Campus closed Friday")

    def test_templates(self):
        base = ns_store.list_templates(); self.assertEqual([t["id"] for t in base if t["builtin"]].count("t-outage"), 1)
        t = ns_store.save_template("My outage", {"type": "outage", "tone": "formal"}, {"en": {"body": "x"}, "es": {"body": "y"}})
        self.assertTrue(t["id"].startswith("u-")); self.assertEqual(t["es"]["body"], "y")
        self.assertEqual(len(ns_store.list_templates()), len(base) + 1)
        self.assertTrue(ns_store.delete_template(t["id"])); self.assertFalse(ns_store.delete_template("t-outage")); self.assertEqual(len(ns_store.list_templates()), len(base))

    def test_settings_only_loopback_ollama(self):
        s = ns_store.save_settings({"ollama_url": "http://example.com:11434", "org_name": "Example College", "spanish_register": "bogus", "glossary": [{"en": "A", "es": "B"}, {"en": "", "es": "x"}]})
        self.assertEqual(s["ollama_url"], "http://127.0.0.1:11434"); self.assertEqual(s["spanish_register"], "usted"); self.assertEqual(s["glossary"], [{"en": "A", "es": "B"}])
        self.assertEqual(ns_store.save_settings({"ollama_url": "http://localhost:11500/"})["ollama_url"], "http://localhost:11500")
        self.assertEqual(ns_store.get_settings()["org_name"], "Example College")
        self.assertEqual(ns_store.save_settings({"ollama_url": "http://127.0.0.1.evil.com"})["ollama_url"], "http://127.0.0.1:11434")

    def test_current_roundtrip(self):
        self.assertIsNone(ns_store.get_current()); ns_store.save_current({"id": "abc12345", "en": {"body": "wip"}})
        self.assertEqual(ns_store.get_current()["en"]["body"], "wip")

    def test_corrupt_files_are_ignored(self):
        with open(os.path.join(ns_paths.DATA_DIR, "settings.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(ns_store.get_settings()["model"], "auto")


D = {"name": "Dec <outage> & more", "form": {"headline": "H"},
     "en": {"subject": "Canvas down Dec 12", "body": "Dear students,\n\nSee https://example.edu/it-status or mail help@example.edu.\n\nThanks.", "sms": "Short EN", "social": "Social EN"},
     "es": {"subject": "Canvas fuera de servicio 12 dic", "body": "Estimados estudiantes:\n\nVea https://example.edu/it-status o escriba a help@example.edu.\n\nGracias.", "sms": "Corto ES", "social": ""}}


class Export(unittest.TestCase):
    def test_text_markdown(self):
        t = ns_export.to_text(D); self.assertIn("ENGLISH", t); self.assertIn("ESPAÑOL", t); self.assertIn("Asunto: Canvas fuera de servicio 12 dic", t); self.assertIn("Short EN", t)
        self.assertNotIn("Short EN", ns_export.to_text(D, "both", extras=False))
        m = ns_export.to_markdown(D, "es"); self.assertTrue(m.startswith("# Dec <outage> & more")); self.assertIn("## Español", m); self.assertNotIn("## English", m)

    def test_html_escapes_and_links(self):
        h = ns_export.to_html(D)
        self.assertIn("Dec &lt;outage&gt; &amp; more", h); self.assertIn('<a href="https://example.edu/it-status">', h); self.assertIn('<a href="mailto:help@example.edu">', h)
        self.assertIn('lang="es"', h); self.assertIn("grid two", h); self.assertNotIn("<script", h.lower())
        self.assertNotIn("grid two", ns_export.to_html(D, "en"))

    def test_fragment_for_email(self):
        f = ns_export.to_html_fragment(D); self.assertIn("<strong>English</strong>", f); self.assertIn("<hr>", f); self.assertNotIn("Short EN", f)

    def test_export_file_written(self):
        ns_paths.ensure_dirs()
        for fmt in ("html", "md", "txt"):
            p = ns_export.export_file(D, fmt, "both", True)
            self.assertTrue(p.startswith(ns_paths.EXPORT_DIR) and p.endswith("." + fmt) and os.path.getsize(p) > 100)
        with self.assertRaises(ValueError):
            ns_export.export_file(D, "docx")


if __name__ == "__main__":
    unittest.main()
