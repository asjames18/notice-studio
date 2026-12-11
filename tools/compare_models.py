"""Compare the installed Ollama models on the same notice: speed and Spanish quality.
Usage: python tools/compare_models.py [--url http://127.0.0.1:11434] [--models hermes3:8b,qwen2.5:3b] [--brief tools/sample_brief.json] [--out results.json]
Prints, per model: seconds, tokens, automatic consistency findings, and the Spanish text so you can judge it."""
import argparse, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
import ns_ai, ns_checks, ns_store     # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:11434")
ap.add_argument("--models", default="")
ap.add_argument("--brief", default=os.path.join(HERE, "sample_brief.json"))
ap.add_argument("--out", default="")
a = ap.parse_args()
form = ns_store._clean_form(json.load(open(a.brief, encoding="utf-8")))
settings = ns_store.get_settings() if False else dict(ns_store.DEFAULT_SETTINGS)
settings["org_name"] = "Example College"
st = ns_ai.status(a.url)
if not st["running"]:
    sys.exit("Ollama isn't running at " + a.url)
models = [m for m in a.models.split(",") if m] or [m["name"] for m in st["models"]]
results = {}
for m in models:
    ctx = ns_ai.Ctx()
    t0 = time.time()
    try:
        r = ns_ai.draft_both(a.url, m, form, settings, ctx)
    except ns_ai.AIError as e:
        print(f"== {m}: FAILED {e.code}: {e.message}")
        results[m] = {"error": e.message}
        continue
    secs = time.time() - t0
    en = {"subject": (r["en"]["subjects"] or [""])[0], **{k: r["en"][k] for k in ("body", "sms", "social")}}
    es = {"subject": (r["es"]["subjects"] or [""])[0], **{k: r["es"][k] for k in ("body", "sms", "social")}}
    rep = ns_checks.check_all(form, en, es, glossary=settings.get('glossary'))
    print(f"\n==== {m}: {secs:.1f}s total, repaired={r['repaired']}, calls={[(c['stage'], c['seconds'], c['tokens'], c['load_seconds']) for c in ctx.calls]}")
    print("checks:", rep["summary"])
    for i in rep["issues"]:
        if i["level"] != "info":
            print("  -", i["level"], i["lang"], i["message"])
    print("EN subjects:", r["en"]["subjects"]); print(r["en"]["body"]); print("SMS:", r["en"]["sms"]); print("SOCIAL:", r["en"]["social"])
    print("ES subjects:", r["es"]["subjects"]); print(r["es"]["body"]); print("SMS:", r["es"]["sms"]); print("SOCIAL:", r["es"]["social"])
    results[m] = {"seconds": round(secs, 1), "repaired": r["repaired"], "calls": ctx.calls, "summary": rep["summary"], "en": r["en"], "es": r["es"]}
if a.out:
    json.dump(results, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
