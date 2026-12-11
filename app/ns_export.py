"""Turn a finished notice into plain text, Markdown or a self-contained HTML page (no Word files, nothing to install). Copy/export only: nothing is ever sent."""
import html, os, re, time
import ns_paths

LABELS = {"en": {"name": "English", "subject": "Subject", "sms": "Text message (SMS)", "social": "Social post"},
          "es": {"name": "Español", "subject": "Asunto", "sms": "Mensaje de texto (SMS)", "social": "Publicación en redes"}}
_URL = re.compile(r"(https?://[^\s<>\"']+[^\s<>\"'.,;:!?)\]])")
_MAIL = re.compile(r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})")


def _langs(scope):
    return ["en", "es"] if scope == "both" else [scope if scope in ("en", "es") else "en"]


def _paras(body):
    return [p.strip("\n") for p in re.split(r"\n\s*\n", (body or "").strip()) if p.strip()]


def to_text(draft, scope="both", extras=True):
    out = []
    for lang in _langs(scope):
        d, L = draft.get(lang) or {}, LABELS[lang]
        block = [L["name"].upper(), "=" * len(L["name"])]
        if (d.get("subject") or "").strip():
            block.append(f"{L['subject']}: {d['subject'].strip()}")
            block.append("")
        block.append((d.get("body") or "").strip())
        if extras:
            for k in ("sms", "social"):
                if (d.get(k) or "").strip():
                    block += ["", f"{L[k]}:", d[k].strip()]
        out.append("\n".join(block))
    return ("\n\n" + "-" * 60 + "\n\n").join(out) + "\n"


def to_markdown(draft, scope="both", extras=True):
    title = (draft.get("name") or "Notice").strip()
    out = [f"# {title}", ""]
    for lang in _langs(scope):
        d, L = draft.get(lang) or {}, LABELS[lang]
        out.append(f"## {L['name']}")
        out.append("")
        if (d.get("subject") or "").strip():
            out += [f"**{L['subject']}:** {d['subject'].strip()}", ""]
        out += [(d.get("body") or "").strip(), ""]
        if extras:
            for k in ("sms", "social"):
                if (d.get(k) or "").strip():
                    out += [f"**{L[k]}:**", "", "> " + d[k].strip().replace("\n", "\n> "), ""]
    return "\n".join(out).rstrip() + "\n"


def _linkify(escaped):
    escaped = _URL.sub(lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>', escaped)
    return _MAIL.sub(lambda m: f'<a href="mailto:{m.group(1)}">{m.group(1)}</a>', escaped)


def _html_block(d, lang, extras):
    L = LABELS[lang]
    h = [f'<section lang="{lang}"><h2>{L["name"]}</h2>']
    if (d.get("subject") or "").strip():
        h.append(f'<p class="subject"><strong>{L["subject"]}:</strong> {html.escape(d["subject"].strip())}</p>')
    for p in _paras(d.get("body")):
        h.append("<p>" + _linkify(html.escape(p)).replace("\n", "<br>\n") + "</p>")
    if extras:
        for k in ("sms", "social"):
            if (d.get(k) or "").strip():
                h.append(f'<div class="short"><span>{L[k]}</span><p>{_linkify(html.escape(d[k].strip()))}</p></div>')
    h.append("</section>")
    return "\n".join(h)


def to_html_fragment(draft, scope="both", extras=False):
    """Just the paragraphs, for pasting into an email (used by 'copy formatted')."""
    parts = []
    for lang in _langs(scope):
        d = draft.get(lang) or {}
        if len(_langs(scope)) > 1:
            parts.append(f"<p><strong>{LABELS[lang]['name']}</strong></p>")
        if (d.get("subject") or "").strip() and extras:
            parts.append(f"<p><strong>{LABELS[lang]['subject']}:</strong> {html.escape(d['subject'].strip())}</p>")
        for p in _paras(d.get("body")):
            parts.append("<p>" + _linkify(html.escape(p)).replace("\n", "<br>") + "</p>")
        if len(_langs(scope)) > 1 and lang == "en":
            parts.append("<hr>")
    return "\n".join(parts)


def to_html(draft, scope="both", extras=True):
    title = html.escape((draft.get("name") or "Notice").strip())
    cols = " two" if scope == "both" else ""
    blocks = "\n".join(_html_block(draft.get(l) or {}, l, extras) for l in _langs(scope))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
 body{{font:16px/1.55 "Segoe UI",system-ui,sans-serif;color:#1c2430;background:#f4f6fa;margin:0;padding:32px}}
 main{{max-width:1040px;margin:0 auto}} h1{{font-size:22px;margin:0 0 18px}}
 .grid{{display:grid;gap:20px}} .grid.two{{grid-template-columns:1fr 1fr}}
 section{{background:#fff;border:1px solid #dfe5ee;border-radius:14px;padding:22px 26px}}
 h2{{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#5b6b82;margin:0 0 14px}}
 p{{margin:0 0 12px}} a{{color:#2563eb}} .subject{{padding-bottom:10px;border-bottom:1px solid #e6ebf2}}
 .short{{margin-top:16px;padding:10px 14px;background:#f1f5fb;border-radius:10px}} .short span{{font-size:12px;color:#5b6b82;font-weight:600}} .short p{{margin:4px 0 0}}
 @media (max-width:800px){{.grid.two{{grid-template-columns:1fr}} body{{padding:14px}}}}
 @media print{{body{{background:#fff;padding:0}} .grid.two{{grid-template-columns:1fr}} section{{border:0;break-inside:avoid}}}}
</style></head><body><main>
<h1>{title}</h1>
<div class="grid{cols}">
{blocks}
</div></main></body></html>
"""


FORMATS = {"txt": (to_text, "text/plain"), "md": (to_markdown, "text/markdown"), "html": (to_html, "text/html")}


def slug(s):
    s = re.sub(r"[^A-Za-z0-9]+", "-", (s or "notice").strip().lower()).strip("-")
    return (s or "notice")[:50]


def export_file(draft, fmt="html", scope="both", extras=True):
    if fmt not in FORMATS:
        raise ValueError("format must be txt, md or html")
    ns_paths.ensure_dirs()
    text = FORMATS[fmt][0](draft, scope, extras)
    name = f"{slug(draft.get('name') or (draft.get('form') or {}).get('headline'))}-{scope}-{time.strftime('%Y%m%d-%H%M%S')}.{fmt}"
    path = os.path.join(ns_paths.EXPORT_DIR, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path
