"""Notice checks: no AI, no network. Everything here is plain Python so it can be tested.

check_all() compares the English and Spanish versions of a notice and reports:
  * consistency: dates, times, links, e-mails, phone numbers, numbers, codes and years that differ between the languages
  * facts: key facts from the brief that are missing from a version, and details the draft invented
  * reading level: Flesch-Kincaid (English) and Szigriszt-Pazos / INFLESZ (Spanish), long sentences
  * missing facts: what this kind of notice usually needs and the brief doesn't have yet
  * length, language mix (English words in the Spanish side and the other way round), SMS and social limits
"""
import datetime as dt
import re
import unicodedata

# ----------------------------------------------------------------------------- vocab
MONTHS_EN = {"january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
             "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9, "october": 10, "oct": 10,
             "november": 11, "nov": 11, "december": 12, "dec": 12}
MONTHS_ES = {"enero": 1, "ene": 1, "febrero": 2, "feb": 2, "marzo": 3, "mar": 3, "abril": 4, "abr": 4, "mayo": 5, "may": 5, "junio": 6, "jun": 6,
             "julio": 7, "jul": 7, "agosto": 8, "ago": 8, "septiembre": 9, "setiembre": 9, "sept": 9, "sep": 9, "octubre": 10, "oct": 10,
             "noviembre": 11, "nov": 11, "diciembre": 12, "dic": 12}
WEEKDAYS_EN = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
               "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
WEEKDAYS_ES = {"lunes": 0, "martes": 1, "miercoles": 2, "miércoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "sábado": 5, "domingo": 6}
WEEKDAY_NAMES_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _alt(d):
    return "|".join(sorted((re.escape(k) for k in d), key=len, reverse=True))


_ME, _MS = _alt(MONTHS_EN), _alt(MONTHS_ES)
_WE, _WS = _alt(WEEKDAYS_EN), _alt(WEEKDAYS_ES)
_ORD = r"(?:st|nd|rd|th)?"
_ORD_ES = r"(?:\.?º|°|ro|ero|\.º)?"

RE_URL = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"'\)\]]+")
RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
RE_PHONE = re.compile(r"(?<![\d.])(?:\+?1[\s.\-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.\-])\d{3}[\s.\-]\d{4}(?!\d)")
RE_DATE_EN = re.compile(
    r"(?i)\b(?:(?P<m>" + _ME + r")\.?\s+(?P<d1>\d{1,2})" + _ORD + r"(?:\s*(?:-|–|—|to|through|thru|and|&)\s*(?:(?P<m2>" + _ME + r")\.?\s+)?(?P<d2>\d{1,2})" + _ORD + r")?"
    r"|(?P<d>\d{1,2})" + _ORD + r"\s+(?:of\s+)?(?P<m3>" + _ME + r")\b\.?)(?:,?\s+(?P<y>(?:19|20)\d{2})\b)?")
RE_DATE_ES = re.compile(
    r"(?i)(?:\b(?P<d1>\d{1,2})" + _ORD_ES + r"(?:\s*(?:-|–|—|al|a|y|e|hasta el)\s*(?P<d2>\d{1,2})" + _ORD_ES + r")?\s+(?:de\s+)?(?P<m>" + _MS + r")\b\.?"
    r"|\b(?P<m3>" + _MS + r")\.?\s+(?P<d3>\d{1,2})\b)(?:,?\s+(?:de|del)?\s*(?P<y>(?:19|20)\d{2})\b)?")
RE_DATE_NUM = re.compile(r"(?<![\d/])(?P<m>\d{1,2})/(?P<d>\d{1,2})(?:/(?P<y>\d{4}|\d{2}))?(?![\d/])")
RE_WEEKDAY = re.compile(r"(?i)\b(" + _WE + "|" + _WS + r")\b\.?")
def _mer(n):
    return r"(?P<ap" + n + r">[ap]\.?\s?m\b\.?)"


def _qual(n):
    return r"(?:\s*de\s+la\s+(?P<q" + n + r">mañana|manana|tarde|noche|madrugada))?"

RE_TIME = re.compile(
    r"(?i)(?<![\d:/.])(?:"
    r"(?P<h1>\d{1,2}):(?P<m1>\d{2})\s*(?:" + _mer("1") + r")?\s*(?P<hh>h\b|hrs?\b|horas\b)?" + _qual("1") +
    r"|(?P<h2>\d{1,2})\s*" + _mer("2") + _qual("2") +
    r"|(?P<h3>\d{1,2})\s*o'?clock"
    r"|(?P<h4>\d{1,2})(?=\s*(?:-|–|—|to|a|al|hasta|until|through)\s*\d{1,2}(?::\d{2})?\s*[ap]\.?\s?m\b))(?![\d:])")
RE_NOON = re.compile(r"(?i)\b(noon|midnight|mediod[ií]a|medianoche)\b")
RE_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
RE_CODE = re.compile(r"\b(?=[A-Za-z0-9\-]*[A-Za-z])(?=[A-Za-z0-9\-]*\d)[A-Za-z0-9\-]{3,}\b")
RE_NUM = re.compile(r"(?<![\w.,])\d[\d.,]*\d%?|(?<![\w.,])\d%?")
RE_ACRO = re.compile(r"\b[A-Z]{2,5}\b")
ACRO_SKIP = {"AM", "PM", "EN", "ES", "NOTE", "NOTA", "AVISO", "ALERT", "ALERTA", "URGENT", "NEW", "FREE", "TODAY", "HOY", "NOW", "ASAP", "FAQ", "FAQS", "RSVP", "OK", "USA",
             "URGENTE", "AHORA", "EVENT", "OPEN", "HELP", "STOP", "SOON", "DATE", "TIME", "FYI"}

# ----------------------------------------------------------------------------- helpers


def _strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm_url(u):
    u = u.strip().rstrip(".,;:!?)'\"")
    u = re.sub(r"(?i)^https?://", "", u)
    u = re.sub(r"(?i)^www\.", "", u)
    host, sep, rest = u.partition("/")
    out = host.lower() + (sep + rest if rest.strip("/") else "")
    return out.rstrip("/")


def norm_number(tok):
    t = tok.strip().rstrip(".,")
    pct = t.endswith("%")
    t = t.rstrip("%")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", t):
        t = t.replace(",", ".")
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return t + ("%" if pct else "")


def _mask(text, spans):
    if not spans:
        return text
    chars = list(text)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = " "
    return "".join(chars)


def _meridian(s):
    s = (s or "").lower().replace(".", "").replace(" ", "")
    return s if s in ("am", "pm") else ""


def _to_minutes(h, m, ap, q=None):
    h, m = int(h), int(m or 0)
    if h > 24 or m > 59:
        return None
    ap = _meridian(ap)
    if not ap and q:
        q = _strip_accents(q.lower())
        ap = "am" if q in ("manana", "madrugada") else "pm"
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    return (h * 60 + m) % 1440


# ----------------------------------------------------------------------------- extraction


def extract(text, lang="en", ref_year=None):
    """Pull the checkable facts out of a piece of text. Returns a dict of sets plus the list of date matches."""
    text = text or ""
    ref_year = ref_year or dt.date.today().year
    spans = []
    out = {"urls": set(), "emails": set(), "phones": set(), "dates": set(), "times": set(), "years": set(), "weekdays": set(),
           "numbers": set(), "codes": set(), "acronyms": set(), "date_items": []}
    for m in RE_URL.finditer(text):
        out["urls"].add(norm_url(m.group()))
        spans.append(m.span())
    t2 = _mask(text, spans)
    spans = []
    for m in RE_EMAIL.finditer(t2):
        out["emails"].add(m.group().lower().rstrip("."))
        spans.append(m.span())
    t2 = _mask(t2, spans)
    spans = []
    for m in RE_PHONE.finditer(t2):
        digits = re.sub(r"\D", "", m.group())
        out["phones"].add(digits[-10:])
        spans.append(m.span())
    t2 = _mask(t2, spans)
    # dates
    spans = []
    months = MONTHS_EN if lang == "en" else MONTHS_ES
    rx = RE_DATE_EN if lang == "en" else RE_DATE_ES
    for m in rx.finditer(t2):
        gd = m.groupdict()
        mon_name = (gd.get("m") or gd.get("m3") or "").lower()
        if not mon_name:
            continue
        mon = months.get(mon_name)
        if not mon:
            continue
        days = [gd.get("d1") or gd.get("d") or gd.get("d3")]
        if gd.get("d2"):
            days.append(gd["d2"])
        year = int(gd["y"]) if gd.get("y") else None
        if lang == "en" and gd.get("m2") and gd.get("d2"):
            m2 = months.get(gd["m2"].lower())
            items = [(mon, int(days[0])), (m2 or mon, int(gd["d2"]))]
        else:
            items = [(mon, int(d)) for d in days if d]
        for mm, dd in items:
            if 1 <= dd <= 31:
                out["dates"].add((mm, dd))
                out["date_items"].append({"month": mm, "day": dd, "year": year, "span": m.span()})
        if year:
            out["years"].add(str(year))
        spans.append(m.span())
    t3 = _mask(t2, spans)
    for m in RE_DATE_NUM.finditer(t3):
        mm, dd = int(m.group("m")), int(m.group("d"))
        if 1 <= mm <= 12 and 1 <= dd <= 31 and (m.group("y") or (mm != dd and "/" in m.group())):
            y = m.group("y")
            year = (2000 + int(y) if y and len(y) == 2 else int(y)) if y else None
            out["dates"].add((mm, dd))
            out["date_items"].append({"month": mm, "day": dd, "year": year, "span": m.span(), "numeric": True})
            if year:
                out["years"].add(str(year))
            spans.append(m.span())
    t2 = _mask(t2, spans)
    # weekdays (before times so "mar" etc. are not misread; weekday words aren't numbers anyway)
    wmap = {**WEEKDAYS_EN, **WEEKDAYS_ES} if lang == "es" else WEEKDAYS_EN
    for m in RE_WEEKDAY.finditer(t2):
        w = m.group(1).lower()
        if lang == "en" and w not in WEEKDAYS_EN:
            continue
        if lang == "es" and w not in WEEKDAYS_ES:
            continue
        if lang == "en" and w in ("sun", "sat", "mon", "wed", "fri", "thu", "tue") and not m.group().endswith("."):
            continue   # "sun", "sat", "wed" as ordinary words; only count the short forms with a period
        out["weekdays"].add(wmap.get(w, wmap.get(_strip_accents(w))))
    # times
    tm = []
    for m in RE_TIME.finditer(t2):
        g = m.groupdict()
        if g.get("h1") is not None:
            ap, q, h, mi = g.get("ap1"), g.get("q1"), g["h1"], g["m1"]
        elif g.get("h2") is not None:
            ap, q, h, mi = g.get("ap2"), g.get("q2"), g["h2"], 0
        elif g.get("h3") is not None:
            ap, q, h, mi = "", None, g["h3"], 0
        else:
            ap, q, h, mi = "", None, g["h4"], 0
        tm.append([m.span(), h, mi, ap, q, g.get("h1") is not None and not _meridian(ap) and not q])
    # a range such as "8 - 10 p.m." lends the closing meridian to the opening time
    for i, t in enumerate(tm):
        if not _meridian(t[3]) and not t[4] and i + 1 < len(tm):
            gap = t2[t[0][1]:tm[i + 1][0][0]]
            nxt_ap = _meridian(tm[i + 1][3])
            if nxt_ap and re.fullmatch(r"\s*(?:-|–|—|to|a|al|hasta|until|through)\s*", gap, re.I) and int(t[1]) <= 12:
                t[3] = nxt_ap if int(t[1]) <= int(tm[i + 1][1]) or int(t[1]) == 12 else ("am" if nxt_ap == "pm" else "pm")
    tspans = []
    for span, h, mi, ap, q, _ in tm:
        v = _to_minutes(h, mi, ap, q)
        if v is not None:
            out["times"].add(v)
            tspans.append(span)
    for m in RE_NOON.finditer(t2):
        w = _strip_accents(m.group().lower())
        out["times"].add(720 if w in ("noon", "mediodia") else 0)
        tspans.append(m.span())
    t4 = _mask(t2, tspans)
    for m in RE_YEAR.finditer(t4):
        out["years"].add(m.group())
    t5 = _mask(t4, [m.span() for m in RE_YEAR.finditer(t4)])
    cspans = []
    for m in RE_CODE.finditer(t5):
        out["codes"].add(m.group().lower())
        cspans.append(m.span())
    t6 = _mask(t5, cspans)
    for m in RE_NUM.finditer(t6):
        n = norm_number(m.group())
        if n:
            out["numbers"].add(n)
    for m in RE_ACRO.finditer(text):
        w = m.group()
        if w not in ACRO_SKIP and not (m.start() > 0 and text[m.start() - 1] == "@"):
            out["acronyms"].add(w)
    return out


def fmt_date(md):
    names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{names[md[0]]} {md[1]}"


def fmt_time(v):
    h, m = divmod(v, 60)
    ap = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {ap}"


def _fmt(kind, v):
    if kind == "dates":
        return fmt_date(v)
    if kind == "times":
        return fmt_time(v)
    if kind == "weekdays":
        return WEEKDAY_NAMES_EN[v]
    if kind == "phones":
        return f"({v[:3]}) {v[3:6]}-{v[6:]}"
    return str(v)


KIND_INFO = {   # kind: (label, level)
    "dates": ("date", "error"), "times": ("time", "error"), "urls": ("link", "error"), "emails": ("email address", "error"),
    "phones": ("phone number", "error"), "numbers": ("number", "warn"), "codes": ("code/room/ID", "warn"), "years": ("year", "warn"),
    "weekdays": ("weekday", "warn"), "acronyms": ("acronym or abbreviation", "info"),
}
LANG_NAME = {"en": "English", "es": "Spanish"}

# ----------------------------------------------------------------------------- reading level
_ES_STRONG = set("aeoáéó")
_ES_VOWELS = set("aeiouáéíóúü")
_ABBR = re.compile(r"(?i)\b(?:a\.?\s?m|p\.?\s?m|dr|dra|sr|sra|srta|mr|mrs|ms|st|no|etc|e\.g|i\.e|vs|ext|núm|num|av|ee\.?\s?uu)\.")
_SPLIT = re.compile(r"(?<=[.!?¿¡])\s+|\n+")


def _clean_for_reading(text):
    t = RE_URL.sub(" ", text or "")
    t = RE_EMAIL.sub(" ", t)
    t = _ABBR.sub(lambda m: m.group().replace(".", "").replace(" ", ""), t)
    t = re.sub(r"(?<=\d)[.,](?=\d)", "", t)
    return t


def sentences_of(text):
    t = _clean_for_reading(text)
    parts = [p.strip() for p in _SPLIT.split(t)]
    return [p for p in parts if re.search(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]", p)]


def words_of(sentence):
    return re.findall(r"[A-Za-zÁÉÍÓÚÜáéíóúüñÑ][A-Za-zÁÉÍÓÚÜáéíóúüñÑ'’\-]*", sentence)


def syllables_en(word):
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def syllables_es(word):
    w = word.lower()
    w = re.sub(r"[^a-záéíóúüñ]", "", w)
    if not w:
        return 0
    w = w.replace("qu", "q").replace("gu", "g") if re.search(r"g[ue][ei]|qu[ei]", w) else w
    n, prev_vowel, prev = 0, False, ""
    for ch in w:
        v = ch in _ES_VOWELS
        if v:
            if not prev_vowel:
                n += 1
            else:
                strong_prev = prev in _ES_STRONG
                strong_now = ch in _ES_STRONG
                if (strong_prev and strong_now) or ch in "íú" or prev in "íú":
                    n += 1      # hiatus: two syllables
        prev_vowel, prev = v, ch
    return max(1, n)


def reading_level(text, lang="en"):
    sents = sentences_of(text)
    words = [w for s in sents for w in words_of(s)]
    if not words or not sents:
        return {"words": 0, "sentences": 0}
    syl = sum((syllables_en if lang == "en" else syllables_es)(w) for w in words)
    nw, ns = len(words), len(sents)
    wps, spw = nw / ns, syl / nw
    res = {"words": nw, "sentences": ns, "avg_sentence": round(wps, 1), "syllables_per_word": round(spw, 2)}
    long_s = [s for s in sents if len(words_of(s)) > 28]
    res["long_sentences"] = [(s[:90] + "…") if len(s) > 90 else s for s in long_s[:4]]
    if lang == "en":
        grade = 0.39 * wps + 11.8 * spw - 15.59
        ease = 206.835 - 1.015 * wps - 84.6 * spw
        res.update(grade=round(max(grade, 0), 1), score=round(ease, 1), metric="Flesch-Kincaid grade",
                   label=("very easy" if ease >= 80 else "easy" if ease >= 70 else "fairly easy" if ease >= 60 else "standard" if ease >= 50
                          else "fairly hard" if ease >= 30 else "hard"))
    else:
        s = 206.835 - 62.3 * spw - wps          # Szigriszt-Pazos (the INFLESZ scale)
        res.update(score=round(s, 1), metric="INFLESZ (Szigriszt-Pazos)",
                   label=("muy fácil" if s > 80 else "bastante fácil" if s > 65 else "normal" if s > 55 else "algo difícil" if s > 40 else "muy difícil"))
        res["grade"] = None
    return res


TARGETS = {"students": {"en": 9.0, "es": 55}, "all": {"en": 9.0, "es": 55}, "staff": {"en": 11.0, "es": 50}, "faculty": {"en": 12.0, "es": 48}}

# ----------------------------------------------------------------------------- SMS
_GSM7 = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
_GSM7_EXT = set("^{}\\[~]|€\f")


def sms_info(text):
    t = text or ""
    gsm = all((c in _GSM7 or c in _GSM7_EXT) for c in t)
    n = len(t) + sum(1 for c in t if c in _GSM7_EXT) if gsm else len(t)
    single, multi = (160, 153) if gsm else (70, 67)
    segs = 0 if n == 0 else (1 if n <= single else -(-n // multi))
    return {"chars": n, "encoding": "GSM-7" if gsm else "Unicode", "limit": single, "segments": segs}


# ----------------------------------------------------------------------------- language mix
_STOP_EN = set("the and to of is are will be for on in with your you our this that from at by or if as have has please".split())
_STOP_ES = set("el la los las y de del en es son será serán para con su sus tu tus este esta que por se al un una lo si como le les más no".split())


def lang_mix(text):
    ws = [w.lower() for w in re.findall(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]+", RE_URL.sub(" ", text or ""))]
    if len(ws) < 8:
        return 0.0, 0.0
    n = len(ws)
    return sum(w in _STOP_EN for w in ws) / n, sum(w in _STOP_ES for w in ws) / n

# ----------------------------------------------------------------------------- brief (key facts)


FIELDS = ["headline", "dates", "times", "location", "contact_name", "contact_email", "contact_phone", "links", "action", "details"]
FIELD_LABELS = {"headline": "What is happening", "dates": "Date(s)", "times": "Time(s)", "location": "Location", "contact_name": "Contact name",
                "contact_email": "Contact email", "contact_phone": "Contact phone", "links": "Links", "action": "Action needed / deadline", "details": "Other details"}
NOTICE_TYPES = ["closure", "deadline", "outage", "event", "policy", "emergency"]
AUDIENCES = ["students", "faculty", "staff", "all"]
REQUIRED = {
    "closure": (["headline", "dates"], ["times", "contact", "details"]),
    "deadline": (["headline", "dates", "action"], ["times", "links", "contact", "details"]),
    "outage": (["headline", "dates", "times", "details"], ["contact", "action", "links"]),
    "event": (["headline", "dates", "times", "location"], ["links", "contact", "details"]),
    "policy": (["headline", "dates", "details"], ["links", "contact", "action"]),
    "emergency": (["headline", "action"], ["dates", "times", "contact", "links", "location"]),
}
WHY = {
    ("closure", "dates"): "People need to know which day(s) are affected.", ("closure", "details"): "Say who/what is closed and when you reopen.",
    ("deadline", "dates"): "A deadline notice needs the exact deadline.", ("deadline", "action"): "Say what people must do before the deadline.",
    ("outage", "times"): "Give the start and end time of the maintenance window.", ("outage", "details"): "List the systems affected and what people can't do.",
    ("event", "location"): "Say where it is (building and room, or an online link).", ("event", "times"): "Give the start time (and end time).",
    ("policy", "details"): "Summarize what changes and who it applies to.", ("policy", "dates"): "Give the date the policy takes effect.",
    ("emergency", "action"): "Say what people should do right now.",
}


def _has(form, f):
    if f == "contact":
        return any((form.get(k) or "").strip() for k in ("contact_name", "contact_email", "contact_phone", "links"))
    return bool((form.get(f) or "").strip())


def missing_facts(form):
    ntype = form.get("type") or "closure"
    req, rec = REQUIRED.get(ntype, REQUIRED["closure"])
    out = []
    for lvl, lst in (("required", req), ("recommended", rec)):
        for f in lst:
            if not _has(form, f):
                label = "Contact or link" if f == "contact" else FIELD_LABELS[f]
                out.append({"field": f, "label": label, "level": lvl, "why": WHY.get((ntype, f), "Notices like this usually include it.")})
    return out


def facts_text(form):
    return "\n".join(str(form.get(k) or "") for k in FIELDS)

# ----------------------------------------------------------------------------- comparison


def _issue(level, area, lang, message, detail=""):
    return {"level": level, "area": area, "lang": lang, "message": message, "detail": detail}


def compare(en_text, es_text, label="", ref_year=None, kinds=None):
    """Compare what is mentioned in English and in Spanish. label is e.g. 'SMS'."""
    a = extract(en_text, "en", ref_year)
    b = extract(es_text, "es", ref_year)
    issues = []
    pre = (label + ": ") if label else ""
    for kind in kinds or KIND_INFO:
        name, level = KIND_INFO[kind]
        only_en = sorted(a[kind] - b[kind], key=str)
        only_es = sorted(b[kind] - a[kind], key=str)
        if kind == "acronyms":
            only_en = [x for x in only_en if len(x) >= 3]      # "IT" becomes "TI" in Spanish; longer names (VPN, FAFSA) should carry over
            only_es = []
        if kind == "years" and not (a["years"] and b["years"]):
            only_en = only_es = []      # only compare years when both versions use them
        for v in only_en:
            issues.append(_issue(level, "consistency", "es", f"{pre}The {name} {_fmt(kind, v)} is in the English version but not in the Spanish version.",
                                 str(v)))
        for v in only_es:
            issues.append(_issue(level, "consistency", "en", f"{pre}The {name} {_fmt(kind, v)} is in the Spanish version but not in the English version.",
                                 str(v)))
    return issues


def weekday_check(text, lang, ref_year=None):
    out = []
    ref_year = ref_year or dt.date.today().year
    ext = extract(text, lang, ref_year)
    wmap = {**WEEKDAYS_EN, **WEEKDAYS_ES} if lang == "es" else WEEKDAYS_EN
    for it in ext["date_items"]:
        a = it["span"][0]
        head = text[max(0, a - 22):a]
        m = re.search(r"(?i)\b(" + (_WE if lang == "en" else _WS) + r")\b\.?,?\s*(?:el\s+|the\s+)?(?:de\s+)?$", head)
        if not m:
            continue
        wd = wmap.get(m.group(1).lower())
        if wd is None:
            continue
        years = [it["year"]] if it["year"] else [ref_year, ref_year + 1]
        ok = False
        shown = None
        for y in years:
            try:
                d = dt.date(y, it["month"], it["day"])
            except ValueError:
                continue
            shown = shown or d
            if d.weekday() == wd:
                ok = True
        if not ok and shown:
            out.append(_issue("warn", "facts", lang, f"{LANG_NAME[lang]}: {m.group(1).title()} doesn't match {fmt_date((it['month'], it['day']))} "
                              f"({WEEKDAY_NAMES_EN[shown.weekday()]} in {shown.year}). Check the day of the week.", m.group(0)))
    return out


OFFICE_WORDS = re.compile(r"(?i)\b(office|desk|center|centre|services?|department|dept|help|support|team|lab|library|advising|registrar|aid|admissions|bookstore|security|police|oficina|centro|servicio|departamento|ayuda|soporte|equipo|biblioteca)\b")


def facts_coverage(form, en_text, es_text, ref_year=None, glossary=None):
    """Key facts from the brief that are missing from a version, and details a version mentions that the brief never gave."""
    issues = []
    ft = facts_text(form)
    if not ft.strip():
        return issues
    fe = extract(ft, "en", ref_year)
    fe_es = extract(ft, "es", ref_year)
    fdates = fe["dates"] | fe_es["dates"]
    for lang, text in (("en", en_text), ("es", es_text)):
        if not (text or "").strip():
            continue
        x = extract(text, lang, ref_year)
        nm = LANG_NAME[lang]
        # required facts present
        want = {"dates": extract(form.get("dates") or "", "en", ref_year)["dates"] | extract(form.get("dates") or "", "es", ref_year)["dates"],
                "times": extract(form.get("times") or "", "en", ref_year)["times"] | extract(form.get("times") or "", "es", ref_year)["times"],
                "urls": extract(form.get("links") or "", "en")["urls"], "emails": extract(form.get("contact_email") or "", "en")["emails"],
                "phones": extract(form.get("contact_phone") or "", "en")["phones"]}
        for kind, vals in want.items():
            name = KIND_INFO[kind][0]
            for v in sorted(vals - x[kind], key=str):
                issues.append(_issue("error", "facts", lang, f"The {name} {_fmt(kind, v)} from your key facts is missing from the {nm} version.", str(v)))
        cn = (form.get("contact_name") or "").strip()
        if cn and _strip_accents(cn.lower()) not in _strip_accents(text.lower()):
            names = [cn]
            for g in glossary or []:
                if g.get("en") and g.get("es") and g["en"].lower() in cn.lower():
                    names.append(g["es"] if lang == "es" else g["en"])
                if g.get("en") and g.get("es") and g["es"].lower() in cn.lower():
                    names.append(g["en"] if lang == "es" else g["es"])
            if not any(_strip_accents(n.lower()) in _strip_accents(text.lower()) for n in names):
                office = bool(OFFICE_WORDS.search(cn))
                issues.append(_issue("info" if office else "warn", "facts", lang,
                                     f"The contact name \"{cn}\" isn't in the {nm} version." + (" If it's an office name that is translated, that's fine." if office else " People's names should be copied exactly."), cn))
        # invented specifics
        extra = {"dates": x["dates"] - fdates, "times": x["times"] - (fe["times"] | fe_es["times"]), "urls": x["urls"] - fe["urls"],
                 "emails": x["emails"] - fe["emails"], "phones": x["phones"] - fe["phones"]}
        for kind, vals in extra.items():
            name = KIND_INFO[kind][0]
            for v in sorted(vals, key=str):
                issues.append(_issue("warn", "facts", lang, f"The {nm} version mentions the {name} {_fmt(kind, v)}, which isn't in your key facts. Make sure it is right.", str(v)))
        issues += weekday_check(text, lang, ref_year)
    return issues

# ----------------------------------------------------------------------------- main


def check_all(form, en, es, ref_year=None, glossary=None):
    """form: the brief; en/es: {"subject","body","sms","social"} dicts (any may be missing/empty). Returns a report dict."""
    form = form or {}
    en, es = en or {}, es or {}
    issues = []
    ntype = form.get("type") or "closure"
    aud = form.get("audience") or "all"
    en_all = (en.get("subject") or "") + "\n" + (en.get("body") or "")
    es_all = (es.get("subject") or "") + "\n" + (es.get("body") or "")
    have_en, have_es = bool((en.get("body") or "").strip()), bool((es.get("body") or "").strip())
    if have_en and not have_es:
        issues.append(_issue("info", "consistency", "es", "The Spanish version is empty. Press Ctrl+Enter to draft both, or Ctrl+] to translate your English."))
    elif have_es and not have_en:
        issues.append(_issue("info", "consistency", "en", "The English version is empty. Press Ctrl+[ to translate the Spanish."))
    if have_en and have_es:
        issues += compare(en_all, es_all, "", ref_year)
        # paragraph shape and length
        pe = len([p for p in re.split(r"\n\s*\n", en["body"].strip()) if p.strip()])
        ps = len([p for p in re.split(r"\n\s*\n", es["body"].strip()) if p.strip()])
        if pe != ps:
            issues.append(_issue("info", "length", "both", f"The English has {pe} paragraph(s) and the Spanish has {ps}. They're easier to compare side by side when they match."))
        we, ws = len(words_of(en["body"])), len(words_of(es["body"]))
        if we >= 25:
            ratio = ws / max(we, 1)
            if ratio < 0.75:
                issues.append(_issue("warn", "length", "es", f"The Spanish is much shorter than the English ({ws} vs {we} words). Something may be missing."))
            elif ratio > 1.55:
                issues.append(_issue("warn", "length", "es", f"The Spanish is much longer than the English ({ws} vs {we} words). It may have added content."))
    for sub, nm in (("sms", "SMS"), ("social", "Social post")):
        if (en.get(sub) or "").strip() and (es.get(sub) or "").strip():
            issues += compare(en[sub], es[sub], nm, ref_year, kinds=["dates", "times", "urls", "emails", "phones"])
    # language mix
    for lang, key in (("en", "body"), ("es", "body")):
        t = (en if lang == "en" else es).get(key) or ""
        sen, ses = lang_mix(t)
        if lang == "es" and sen > 0.16 and sen > ses:
            issues.append(_issue("warn", "language", "es", "The Spanish version still looks like English. Try Ctrl+] to translate your English again."))
        if lang == "en" and ses > 0.16 and ses > sen:
            issues.append(_issue("warn", "language", "en", "The English version still looks like Spanish. Try Ctrl+[ to translate the Spanish again."))
    # key facts from the brief
    issues += facts_coverage(form, en_all if have_en else "", es_all if have_es else "", ref_year, glossary)
    # what this kind of notice needs, as seen in the finished text
    for lang, text, has in (("en", en_all, have_en), ("es", es_all, have_es)):
        if not has:
            continue
        x = extract(text, lang, ref_year)
        req = REQUIRED.get(ntype, REQUIRED["closure"])[0]
        if "dates" in req and not x["dates"]:
            issues.append(_issue("warn", "missing", lang, f"The {LANG_NAME[lang]} text doesn't mention a date, and a {ntype} notice needs one."))
        if "times" in req and not x["times"]:
            issues.append(_issue("warn", "missing", lang, f"The {LANG_NAME[lang]} text doesn't mention a time, and a {ntype} notice needs one."))
    # leftover placeholders such as [date] or TBD
    for lang, d in (("en", en), ("es", es)):
        t = (d.get("subject") or "") + "\n" + (d.get("body") or "") + "\n" + (d.get("sms") or "") + "\n" + (d.get("social") or "")
        ph = re.findall(r"\[[^\]\n]{1,40}\]|\b(?:TBD|TBA|XX+|por confirmar|por determinar)\b", t)
        if ph:
            issues.append(_issue("warn", "missing", lang, f"The {LANG_NAME[lang]} text still has placeholder(s) to fill in: {', '.join(sorted(set(ph))[:4])}.", ph[0]))
    # subject
    for lang, d in (("en", en), ("es", es)):
        s = (d.get("subject") or "").strip()
        if s and len(s) > 70:
            issues.append(_issue("info", "length", lang, f"The {LANG_NAME[lang]} subject line is {len(s)} characters; under 60 shows fully on a phone."))
        if s and len(s) > 3 and s.isupper() and len(s) > 12:
            issues.append(_issue("info", "length", lang, f"The {LANG_NAME[lang]} subject line is all capitals, which can look like spam."))
    # SMS and social
    sms_rep = {}
    for lang, d in (("en", en), ("es", es)):
        t = d.get("sms") or ""
        if t.strip():
            info = sms_info(t)
            sms_rep[lang] = info
            if info["segments"] > 1:
                lvl = "warn" if (info["encoding"] == "GSM-7" or info["segments"] >= 3) else "info"
                extra = " Spanish accents (á í ó ú) switch an SMS to Unicode, which allows only 70 characters." if info["encoding"] == "Unicode" and lang == "es" else ""
                issues.append(_issue(lvl, "length", lang, f"The {LANG_NAME[lang]} SMS is {info['chars']} characters ({info['encoding']}), over the {info['limit']}-character limit, so it will be sent as {info['segments']} messages.{extra}"))
        soc = d.get("social") or ""
        if len(soc) > 280:
            issues.append(_issue("warn", "length", lang, f"The {LANG_NAME[lang]} social post is {len(soc)} characters; X allows 280."))
    # reading level
    reading = {}
    tgt = TARGETS.get(aud, TARGETS["all"])
    if have_en:
        r = reading_level(en["body"], "en")
        r["target"] = tgt["en"]
        r["ok"] = r.get("grade", 0) <= tgt["en"] + 0.4
        reading["en"] = r
        if not r["ok"]:
            issues.append(_issue("warn", "reading", "en", f"English reads at about grade {r['grade']} ({r['label']}). For {aud} aim for grade {tgt['en']:g} or lower: use shorter sentences and simpler words."))
    if have_es:
        r = reading_level(es["body"], "es")
        r["target"] = tgt["es"]
        r["ok"] = r.get("score", 100) >= tgt["es"] - 0.5
        reading["es"] = r
        if not r["ok"]:
            issues.append(_issue("warn", "reading", "es", f"El texto en español es {r['label']} de leer (INFLESZ {r['score']}). Para {aud} busque {tgt['es']} o más: use oraciones más cortas y palabras más sencillas."))
    for lang in ("en", "es"):
        r = reading.get(lang)
        if r and r.get("long_sentences"):
            issues.append(_issue("info", "reading", lang, f"{LANG_NAME[lang]}: {len(r['long_sentences'])} very long sentence(s) (over 28 words). Example: \"{r['long_sentences'][0]}\""))
    # order: errors first
    rank = {"error": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: rank[i["level"]])
    for n, i in enumerate(issues):
        i["id"] = n
    miss = missing_facts(form)
    summary = {"errors": sum(i["level"] == "error" for i in issues), "warnings": sum(i["level"] == "warn" for i in issues),
               "info": sum(i["level"] == "info" for i in issues), "missing_required": sum(m["level"] == "required" for m in miss)}
    summary["status"] = ("empty" if not (have_en or have_es) else "problems" if summary["errors"] else "review" if summary["warnings"] else "ok")
    return {"issues": issues, "reading": reading, "missing": miss, "sms": sms_rep, "summary": summary,
            "stats": {"en_words": len(words_of(en.get("body") or "")), "es_words": len(words_of(es.get("body") or ""))}}
