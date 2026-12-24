"""Transcript handling that must be exact, so it is code: redaction before anything
leaves for the model, finding the line a quote came from, money said on the call,
and talk metrics."""
import re

PHONE = re.compile(r"\+\d{1,3}(?:[ .()-]{0,2}\d{1,4}){2,5}(?!\d)"                                      # +387 61 123 456, +44 (0)20 7946 0958
                   r"|(?<![\d$,.])(?:1[ .-])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)"      # (415) 555-0142, 415.555.0142
                   r"|(?<![\d$,.])\d{3}[-.]\d{4}(?!\d)")                                              # 555-0142
CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")
SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(k|thousand|m|mm|million|bn|billion)\b)?", re.I)
TIMES = {"k": 1e3, "t": 1e3, "m": 1e6, "b": 1e9}
WORD = re.compile(r"[a-z0-9$%]+")


def redact(text):
    """Returns (text, kinds removed). Personal numbers never reach the model."""
    kinds = []
    for kind, rx, tag in (("bank account", IBAN, "[iban]"), ("card number", CARD, "[card]"), ("ID number", SSN, "[id]"), ("phone number", PHONE, "[phone]"), ("email address", EMAIL, "[email]")):
        text, n = rx.subn(tag, text)
        kinds += [kind] * n
    return text, kinds


def redact_call(call):
    lines, removed = [], []
    for i, ln in enumerate(call["lines"]):
        text, kinds = redact(ln["text"])
        lines.append(dict(ln, text=text))
        removed += [{"line": i, "kind": k} for k in kinds]
    return lines, removed


def norm(s):
    return " ".join(WORD.findall(s.lower().replace("’", "'").replace("'", "")))


def find_quote(lines, quote):
    """Index of the line (or first of two adjacent lines) that contains the quote, else None.
    Quotes must be at least four words, so a stray 'yes' can't count as evidence."""
    q = norm(quote)
    if len(q.split()) < 4:
        return None
    for i, ln in enumerate(lines):
        if q in norm(ln["text"]):
            return i
    for i in range(len(lines) - 1):   # a quote that runs over two lines by the same speaker
        if lines[i]["who"] == lines[i + 1]["who"] and q in norm(lines[i]["text"] + " " + lines[i + 1]["text"]):
            return i
    return None


def money(text):
    out = []
    for m in MONEY.finditer(text):
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v = round(v * TIMES[m.group(2)[0].lower()], 2)
        out.append(int(v) if v == int(v) else v)
    return out


def money_said(lines):
    return {v for ln in lines for v in money(ln["text"])}


def stats(call, internal):
    """Talk share per speaker, questions we asked, and the longest monologue."""
    lines = call["lines"]
    talk = {}
    longest = (0, None)
    for i, ln in enumerate(lines):
        end = lines[i + 1]["t"] if i + 1 < len(lines) else min(call["duration"], ln["t"] + 30)
        sec = max(0, end - ln["t"])
        talk[ln["who"]] = talk.get(ln["who"], 0) + sec
        if sec > longest[0]:
            longest = (sec, ln["who"])
    total = sum(talk.values()) or 1
    ours = sum(v for k, v in talk.items() if k in internal)
    return {"share": {k: round(100 * v / total) for k, v in talk.items()},
            "our_share": round(100 * ours / total),
            "questions": sum(ln["text"].count("?") for ln in lines if ln["who"] in internal),
            "longest": {"seconds": longest[0], "who": longest[1]}}
