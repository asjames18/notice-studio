import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env  # noqa: F401
import ns_checks as C

EN = ("Dear students,\n\nOn Saturday, December 12, 2026, from 10:00 PM to 2:00 AM ET, Canvas will be unavailable. Save your work first.\n\n"
      "Questions? Email helpdesk@example.edu or call (555) 010-0199. Status: https://example.edu/it-status")
ES = ("Estimados estudiantes:\n\nEl sábado 12 de diciembre de 2026, de 10:00 p. m. a 2:00 a. m. ET, Canvas no estará disponible. Guarde su trabajo antes.\n\n"
      "¿Preguntas? Escriba a helpdesk@example.edu o llame al (555) 010-0199. Estado: https://example.edu/it-status")


def kinds(issues):
    return sorted({(i["level"], i["lang"]) for i in issues})


class Extract(unittest.TestCase):
    def test_english_everything(self):
        x = C.extract(EN, "en")
        self.assertEqual(x["dates"], {(12, 12)}); self.assertEqual(x["times"], {22 * 60, 2 * 60}); self.assertEqual(x["years"], {"2026"})
        self.assertEqual(x["emails"], {"helpdesk@example.edu"}); self.assertEqual(x["phones"], {"5550100199"}); self.assertEqual(x["urls"], {"example.edu/it-status"})
        self.assertEqual(x["weekdays"], {5})

    def test_spanish_everything(self):
        x = C.extract(ES, "es")
        self.assertEqual(x["dates"], {(12, 12)}); self.assertEqual(x["times"], {22 * 60, 2 * 60}); self.assertEqual(x["weekdays"], {5})
        self.assertEqual(x["emails"], {"helpdesk@example.edu"}); self.assertEqual(x["phones"], {"5550100199"})

    def test_date_variants(self):
        for t in ("Dec. 12", "December 12th", "12 December", "Dec 12, 2026"):
            self.assertEqual(C.extract(t, "en")["dates"], {(12, 12)}, t)
        for t in ("12 de diciembre", "el 12 de dic.", "diciembre 12", "12 de diciembre de 2026"):
            self.assertEqual(C.extract(t, "es")["dates"], {(12, 12)}, t)
        self.assertEqual(C.extract("December 15-19", "en")["dates"], {(12, 15), (12, 19)})
        self.assertEqual(C.extract("del 15 al 19 de diciembre", "es")["dates"], {(12, 15), (12, 19)})
        self.assertEqual(C.extract("30 de noviembre al 3 de diciembre", "es")["dates"], {(11, 30), (12, 3)})
        self.assertEqual(C.extract("12/10/2026", "en")["dates"], {(12, 10)})

    def test_time_variants(self):
        self.assertEqual(C.extract("8 p.m.", "en")["times"], {1200}); self.assertEqual(C.extract("8:00 PM ET", "en")["times"], {1200})
        self.assertEqual(C.extract("20:00", "es")["times"], {1200}); self.assertEqual(C.extract("a las 8:00 de la noche", "es")["times"], {1200})
        self.assertEqual(C.extract("8 a 10 p. m.", "es")["times"], {1200, 1320}); self.assertEqual(C.extract("8-10 a.m.", "en")["times"], {480, 600})
        self.assertEqual(C.extract("12:00 a.m. and 12 p.m.", "en")["times"], {0, 720}); self.assertEqual(C.extract("noon", "en")["times"], {720})
        self.assertEqual(C.extract("mediodía", "es")["times"], {720})

    def test_durations_are_numbers_not_times(self):
        x = C.extract("It takes 3 hours and costs $1,200.50 for 25% more", "en")
        self.assertEqual(x["times"], set()); self.assertEqual(x["numbers"], {"3", "1200.5", "25%"})

    def test_number_formats_match_across_languages(self):
        self.assertEqual(C.norm_number("1,200"), C.norm_number("1.200")); self.assertEqual(C.norm_number("2,5"), "2.5")

    def test_codes_and_acronyms(self):
        x = C.extract("Go to Room B204 or ENC1101 on the VPN", "en")
        self.assertEqual(x["codes"], {"b204", "enc1101"}); self.assertIn("VPN", x["acronyms"])


class Compare(unittest.TestCase):
    def test_matching_pair_is_clean(self):
        self.assertEqual(C.compare(EN, ES), [])

    def test_changed_date_time_link_phone_email(self):
        bad = ES.replace("12 de diciembre", "13 de diciembre").replace("2:00 a. m.", "3:00 a. m.").replace("example.edu/it-status", "example.edu/estado") \
                .replace("010-0199", "010-0100").replace("helpdesk@", "ayuda@")
        iss = C.compare(EN, bad)
        text = " ".join(i["message"] for i in iss)
        for want in ("date Dec 12", "date Dec 13", "time 2:00 AM", "time 3:00 AM", "link example.edu/it-status", "phone number (555) 010-0199", "email address helpdesk@example.edu"):
            self.assertIn(want, text)
        self.assertTrue(all(i["level"] == "error" for i in iss if "date" in i["message"] or "time" in i["message"] or "link" in i["message"]))

    def test_number_mismatch_is_a_warning(self):
        iss = C.compare("It takes 3 days.", "Toma 5 días.")
        self.assertEqual({i["level"] for i in iss}, {"warn"})

    def test_years_only_compared_when_both_have_them(self):
        self.assertEqual(C.compare("On Dec 12, 2026", "El 12 de diciembre"), [])


class Weekday(unittest.TestCase):
    def test_wrong_weekday_flagged(self):
        iss = C.weekday_check("Maintenance on Monday, December 12, 2026.", "en")
        self.assertEqual(len(iss), 1); self.assertIn("Saturday", iss[0]["message"])
        self.assertEqual(C.weekday_check("Maintenance on Saturday, December 12, 2026.", "en"), [])
        self.assertEqual(len(C.weekday_check("el lunes 12 de diciembre de 2026", "es")), 1)
        self.assertEqual(C.weekday_check("el sábado 12 de diciembre de 2026", "es"), [])


class Reading(unittest.TestCase):
    def test_simple_vs_hard(self):
        easy = C.reading_level("The library is closed on Friday. Please return your books on Monday.", "en")
        hard = C.reading_level("Notwithstanding the aforementioned administrative circumstances, institutional stakeholders must implement comprehensive reauthorization procedures immediately.", "en")
        self.assertLess(easy["grade"], 6); self.assertGreater(hard["grade"], 14)

    def test_spanish_syllables_and_score(self):
        self.assertEqual([C.syllables_es(w) for w in ("país", "ciudad", "estudiantes", "mantenimiento", "agua", "tía", "maíz")], [2, 2, 4, 5, 2, 2, 2])
        r = C.reading_level("La biblioteca cierra el viernes. Devuelva sus libros el lunes.", "es")
        self.assertGreater(r["score"], 70); self.assertIn(r["label"], ("bastante fácil", "muy fácil"))

    def test_urls_and_abbreviations_dont_split_sentences(self):
        self.assertEqual(len(C.sentences_of("Call at 8 p.m. or visit https://example.edu/a.b.c today.")), 1)


class Sms(unittest.TestCase):
    def test_encodings(self):
        self.assertEqual(C.sms_info("a" * 160), {"chars": 160, "encoding": "GSM-7", "limit": 160, "segments": 1})
        self.assertEqual(C.sms_info("a" * 161)["segments"], 2)
        u = C.sms_info("Guarde su trabajo hoy, sábado.")      # 'á' is not in GSM-7
        self.assertEqual((u["encoding"], u["limit"]), ("Unicode", 70))
        self.assertEqual(C.sms_info("¿Está bien? ñ é")["encoding"], "Unicode")
        self.assertEqual(C.sms_info("¿Qué pasó? ñ é ü")["encoding"], "Unicode")     # 'ó' is not in GSM-7
        self.assertEqual(C.sms_info("¿Que paso? ñ é ü")["encoding"], "GSM-7")


class Missing(unittest.TestCase):
    def test_required_by_type(self):
        m = C.missing_facts({"type": "outage", "headline": "x"})
        self.assertEqual({x["field"] for x in m if x["level"] == "required"}, {"dates", "times", "details"})
        m = C.missing_facts({"type": "event", "headline": "x", "dates": "d", "times": "t", "location": "l"})
        self.assertEqual([x for x in m if x["level"] == "required"], [])
        self.assertIn("contact", {x["field"] for x in m})

    def test_contact_counts_any_channel(self):
        self.assertNotIn("contact", {x["field"] for x in C.missing_facts({"type": "closure", "headline": "h", "dates": "d", "contact_phone": "555"})})


FORM = {"audience": "all", "type": "outage", "headline": "Maintenance", "dates": "Saturday, December 12, 2026", "times": "10:00 PM to 2:00 AM ET",
        "contact_name": "IT Help Desk", "contact_email": "helpdesk@example.edu", "contact_phone": "(555) 010-0199", "links": "https://example.edu/it-status",
        "details": "Canvas unavailable"}


class CheckAll(unittest.TestCase):
    def sides(self, en=EN, es=ES):
        return {"subject": "Maintenance Dec 12", "body": en, "sms": "", "social": ""}, {"subject": "Mantenimiento 12 dic", "body": es, "sms": "", "social": ""}

    def test_clean_pair(self):
        en, es = self.sides()
        r = C.check_all(FORM, en, es)
        self.assertEqual(r["summary"]["errors"], 0, [i["message"] for i in r["issues"]])
        self.assertIn(r["summary"]["status"], ("ok", "review"))

    def test_catches_dropped_link_and_changed_time(self):
        en, es = self.sides(es=ES.replace("https://example.edu/it-status", "el sitio").replace("10:00 p. m.", "9:00 p. m."))
        r = C.check_all(FORM, en, es)
        msgs = [i["message"] for i in r["issues"] if i["level"] == "error"]
        self.assertTrue(any("example.edu/it-status" in m for m in msgs)); self.assertTrue(any("10:00 PM" in m for m in msgs))
        self.assertEqual(r["summary"]["status"], "problems")

    def test_facts_missing_from_one_version(self):
        en, es = self.sides(es=ES.replace("(555) 010-0199", "el número de la oficina"))
        msgs = " ".join(i["message"] for i in C.check_all(FORM, en, es)["issues"])
        self.assertIn("(555) 010-0199 from your key facts is missing from the Spanish", msgs)

    def test_invented_date_flagged(self):
        en, es = self.sides(en=EN + " Classes resume January 4.", es=ES + " Las clases se reanudan el 4 de enero.")
        msgs = " ".join(i["message"] for i in C.check_all(FORM, en, es)["issues"])
        self.assertIn("isn't in your key facts", msgs)

    def test_contact_office_name_translated_is_only_info(self):
        en, es = self.sides(en=EN + " Thanks, the IT Help Desk", es=ES + " Gracias, Mesa de Ayuda")
        r = C.check_all(FORM, en, es, glossary=[{"en": "Help Desk", "es": "Mesa de Ayuda"}])
        self.assertFalse([i for i in r["issues"] if "contact name" in i["message"]])
        r2 = C.check_all(FORM, en, es)
        self.assertEqual([i["level"] for i in r2["issues"] if "contact name" in i["message"]], ["info"])

    def test_person_name_must_match(self):
        f = dict(FORM, contact_name="Maria Lopez")
        en, es = self.sides(en=EN + " Contact Maria Lopez.", es=ES + " Contacte a María.")
        issues = [i for i in C.check_all(f, en, es)["issues"] if "contact name" in i["message"]]
        self.assertEqual([i["level"] for i in issues], ["warn"])

    def test_english_left_in_spanish(self):
        en, es = self.sides(es=EN)
        self.assertTrue(any(i["area"] == "language" for i in C.check_all(FORM, en, es)["issues"]))

    def test_truncated_spanish(self):
        long_en = EN + " " + "This is an extra sentence with many words to make it longer. " * 4
        en, es = self.sides(en=long_en)
        self.assertTrue(any("much shorter" in i["message"] for i in C.check_all(FORM, en, es)["issues"]))

    def test_placeholders(self):
        en, es = self.sides(en=EN + " Details at [link].")
        self.assertTrue(any("placeholder" in i["message"] for i in C.check_all(FORM, en, es)["issues"]))

    def test_sms_social_limits_and_consistency(self):
        en, es = self.sides()
        en["sms"] = "x" * 200; en["social"] = "y" * 300; es["sms"] = "Corte el 13 de dic, 10 p. m."; en["sms"] = "Outage Dec 12 10 PM"
        r = C.check_all(FORM, en, es)
        msgs = " ".join(i["message"] for i in r["issues"])
        self.assertIn("social post is 300 characters", msgs); self.assertIn("SMS: The date Dec 13", msgs)

    def test_reading_targets_follow_audience(self):
        hard = "Notwithstanding the aforementioned administrative circumstances, institutional stakeholders must implement comprehensive reauthorization procedures immediately."
        r = C.check_all(dict(FORM, audience="students"), {"body": hard}, {"body": ""})
        self.assertFalse(r["reading"]["en"]["ok"]); self.assertTrue(any(i["area"] == "reading" for i in r["issues"]))

    def test_empty_and_one_sided(self):
        self.assertEqual(C.check_all({}, {}, {})["summary"]["status"], "empty")
        r = C.check_all(FORM, {"body": EN}, {})
        self.assertTrue(any("Spanish version is empty" in i["message"] for i in r["issues"]))


if __name__ == "__main__":
    unittest.main()
