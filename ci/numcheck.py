import re
import unicodedata
from decimal import Decimal

DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")
QUOTES = {ord(a): b for a, b in {"‘": "'", "’": "'", "‚": "'", "´": "'",
          "“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "­": None}.items()}
WORDS = {w: i for i, w in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
UNITS = [("%", r"%|per ?cent\b"), ("bp", r"basis points?\b|bps?\b"), ("pt", r"percentage points?\b|points?\b|pts?\b|pp\b"),
         ("tn", r"trillions?\b|tn\b"), ("bn", r"billions?\b|bn\b"), ("m", r"millions?\b|mn\b|m\b"), ("k", r"thousands?\b|k\b")]
SCALES = {"tn": r"trillion|\btn\b", "bn": r"billion|\bbn\b", "m": r"million|\bmn\b|[€$£]m\b", "k": r"thousand"}
CURRENCY = {"EUR": r"€|\beur\b|\beuros?\b", "USD": r"\$|\busd\b|\bdollars?\b", "GBP": r"£|\bgbp\b|\bpounds?\b",
            "CHF": r"\bchf\b|\bfrancs?\b", "JPY": r"¥|\bjpy\b|\byen\b"}
NUMBER = re.compile(
    r"(?P<open>\(\s*)?(?P<sign>(?<![\w)])[+-]\s?)?(?P<cur>[€$£¥]|\b(?:eur|usd|gbp|chf|jpy)\s?)?\s?(?P<sign2>[+-](?=\d))?"
    r"(?<![a-z0-9.,])(?P<num>\d+(?:[.,']\d+)*(?: \d{3}(?![\d.,']))*)(?![\d])")
UP = re.compile(r"\b(up|rose|rises?|rising|risen|grew|grow[ns]?|growing|growth|increas\w*|gain\w*|higher|climb\w*|improv\w*|accelerat\w*|soar\w*|surg\w*|jump\w*|rall(?:y|ied|ies)|expand\w*|advanc\w*)\b")
DOWN = re.compile(r"\b(down|fell|falls?|falling|fallen|declin\w*|decreas\w*|drop\w*|lower\w*|below|slip\w*|plung\w*|slump\w*|tumbl\w*|slid|slide[sd]?|sliding|sank|sink\w*|sunk|dipp?\w*|retreat\w*|dwindl\w*|shr[aiu]nk\w*|contract(?:ed|ion)|negative\w*|reduc\w*|cut|weaker|minus)\b")
CODE = re.compile(r"\b([a-z]+\d+)\b")
NTH = {"1": "first|1st", "2": "second|2nd", "3": "third|3rd", "4": "fourth|4th"}


def normalise(text, join=True, sep=None):
    """One plain form for both sides: ligatures, quote marks, dashes, case, spaces.
    join=True also joins words split by a hyphen ('re -election'); only find_quote and key matching want that.
    Numbers, units and directions use join=False, and a spaced dash between words is a separator."""
    text = unicodedata.normalize("NFKC", text.translate(DASHES).translate(QUOTES)).casefold()
    if join:
        text = re.sub(r"(?<=[^\W\d_])\s*-\s*(?=[^\W\d_])", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if sep is None:
        sep = not join
    if sep:
        text = re.sub(r"(?<=\S) - (?=[^\W\d_])", " ; ", text)
    return text


def _point(q, i):
    """True if q[i] is a . , ' between two digits (a decimal point or a thousands mark)."""
    return 0 < i < len(q) - 1 and q[i] in ".,'" and q[i - 1].isdigit() and q[i + 1].isdigit()


def find_quote(quote, page):
    """True if the quote is on the page. Spaces may differ, but never between two digits."""
    q, page = normalise(quote), normalise(page, join=False, sep=False)
    if not q:
        return False
    out = []
    for i, ch in enumerate(q):
        if ch == " ":
            out.append(r"\s+" if q[i - 1].isdigit() and q[i + 1].isdigit()
                       else r"\s*(?:-\s*)?" if q[i - 1].isalpha() and q[i + 1].isalpha() else r"\s*")
            continue
        out.append(re.escape(ch))
        if i + 1 < len(q) and q[i + 1] != " " and not (ch.isdigit() and q[i + 1].isdigit()) \
                and not _point(q, i) and not _point(q, i + 1):
            out.append(r"\s*(?:-\s*)?" if ch.isalpha() and q[i + 1].isalpha() else r"\s*")
    start = r"(?<![\d.,(+-])" if q[0] in "€$£¥" or q[0].isdigit() else ""
    if q[0] in "€$£¥" or re.match(r"\d[\d.,']*\s?(?:%|per ?cent|bps?\b|pts?\b|m\b|bn\b|mn\b|million|billion)|\d+[.,]\d", q):
        start += r"(?<![(+-]\s)"  # '- 5%' and '( 0.3%' are signed figures, not a quote that starts at 5%
    if re.match(r"\d{3}(?!\d)", q):
        start += r"(?<!\d\s)"
    start += r"(?<!\w)" if q[0].isalnum() else ""
    end = r"(?![.,']?\d)(?!\s[.,']?\d{3}(?!\d))(?!\s[.,']\d)(?!\s?%)" if q[-1].isdigit() else ""
    end += r"(?!\w)" if q[-1].isalnum() else ""
    return re.search(start + "".join(out) + end, page) is not None


def to_decimal(raw):
    raw = raw.replace(" ", "").replace("'", "")
    if "," in raw and "." in raw:
        dec = max(raw.rfind(","), raw.rfind("."))
        raw = re.sub(r"[.,]", "", raw[:dec]) + "." + raw[dec + 1:]
    elif re.fullmatch(r"[1-9]\d{0,2}(,\d{3})+", raw) or raw.count(".") > 1 or raw.count(",") > 1:
        raw = re.sub(r"[.,]", "", raw)
    return Decimal(raw.replace(",", "."))


def numbers(text, table=False):
    """Every number as {value, unit, cur, sign, raw}. table=True also splits '417 403' into two."""
    text, found = normalise(text, join=False), []
    for m in NUMBER.finditer(text):
        rest = text[m.end():]
        unit, used = None, 0
        closed = bool(m["open"] and rest.startswith(")"))
        after = rest[1:] if closed else rest
        for name, pattern in UNITS:
            u = re.match(r"\s?-?(?:" + pattern + ")", after)
            if u:
                unit, used = name, u.end() + (1 if closed else 0)
                break
        tail = rest[used:]
        cur = next((c for c, p in CURRENCY.items() if re.match(p, (m["cur"] or "").strip() or "~")
                    or re.match(r"\s?(?:" + p + ")", tail)), None)
        sign = (m["sign"] or m["sign2"] or "").strip()
        formatted = unit or m["cur"] or re.search(r"[.,']", m["num"])
        if m["open"] and not sign and formatted and (closed and unit or re.match(r"\s*(\)|$)", tail)):
            sign = "-"
        item = {"unit": unit, "cur": cur, "sign": sign, "raw": text[m.start("num"):m.end() + used],
                "dir": direction_at(text, m.start("num")), "own": direction_at(text, m.start("num"), False)}
        found.append(dict(item, value=to_decimal(m["num"])))
        parts = m["num"].split(" ")
        if table and len(parts) > 1 and not re.match(r"\s?[^\W\d_]|[\s.,;:)]*$", rest):
            found += [dict(item, value=to_decimal(p), unit=unit if i == len(parts) - 1 else None, sign="") for i, p in enumerate(parts)]
    for m in re.finditer(r"\b(" + "|".join(WORDS) + r")\b", text):
        w = m[1]
        found.append({"value": Decimal(WORDS[w]), "unit": None, "cur": None, "sign": "", "raw": w, "dir": direction_at(text, m.start()),
                      "own": direction_at(text, m.start(), False)})
    return found


def direction(text):
    up, down = bool(UP.search(text)), bool(DOWN.search(text))
    return "+" if up and not down else "-" if down and not up else ""


CLAUSE = re.compile(r"[;:]|,\s|\s(?:while|whereas|but|though|although|yet)\s")


def direction_at(text, pos, fallback=True):
    """Direction of the number at pos: the nearest up/down word in its own clause, else of the whole text."""
    start = max([m.end() for m in CLAUSE.finditer(text, 0, pos)] or [0])
    nxt = CLAUSE.search(text, pos)
    end = nxt.start() if nxt else len(text)
    best = None
    for sign, pattern in (("+", UP), ("-", DOWN)):
        for w in pattern.finditer(text, start, end):
            dist = pos - w.end() if w.end() <= pos else w.start() - pos + 0.5
            if best is None or dist < best[0]:
                best = (dist, sign)
    return best[1] if best else direction(text) if fallback else ""


QUARTER = {"first": "1", "1st": "1", "second": "2", "2nd": "2", "third": "3", "3rd": "3", "fourth": "4", "4th": "4"}


def periods(text):
    """Write 'third quarter', '3rd quarter', '3Q26' and 'Q3 26' all as 'q3' (with a 4-digit year if given)."""
    text = normalise(text, join=False)
    text = re.sub(r"\b(first|second|third|fourth|[1-4](?:st|nd|rd|th))[ -]+(quarter|half)\b",
                  lambda m: m[2][0] + QUARTER[m[1]], text)
    text = re.sub(r"\b([1-4])([qh])(?:\s?'?(\d{4}|\d{2}))?\b",
                  lambda m: m[2] + m[1] + (" " + ("20" + m[3] if len(m[3]) == 2 else m[3]) if m[3] else ""), text)
    return text


def has_code(code, text):
    """Q3, H1 and similar labels. Q3 also matches 'third quarter' and '3rd quarter'."""
    if re.search(r"\b" + re.escape(code) + r"\b", text):
        return True
    m = re.fullmatch(r"([qh])([1-4])", code)
    word = {"q": "quarter", "h": "half"}
    return bool(m and re.search(r"\b(?:" + NTH[m[2]] + r")[ -]?" + word[m[1]], text))


def check_numbers(claim, evidence, context, signs=True):
    """None if every number in claim is in evidence, else the reason. context = whole page, for table headings."""
    c_text, e_text, ctx = periods(claim), periods(evidence), normalise(context, join=False)
    scales, curs = declared(ctx)
    for code in CODE.findall(c_text):
        if not has_code(code, e_text):
            return "'%s' is not in the quote" % code
    pool = numbers(e_text, table=True)
    for c in numbers(c_text):
        same = [e for e in pool if e["value"] == c["value"]]
        if not same:
            return "number %s is not in the quote" % c["raw"]
        same = [e for e in same if e["unit"] == c["unit"] or
                (c["unit"] in SCALES and e["unit"] is None and c["unit"] in scales)]
        if not same:
            return "the unit of %s differs from the quote" % c["raw"]
        same = [e for e in same if c["cur"] is None or e["cur"] == c["cur"] or
                (e["cur"] is None and c["cur"] in curs)]
        if not same:
            return "the currency of %s differs from the quote" % c["raw"]
        if signs and not any(sign_ok(c, e, c_text) for e in same):
            return "the direction (up or down) of %s differs from the quote" % c["raw"]
    return None


CUR_W = r"(?:[€$£¥]|us dollars?|euros?|dollars?|pounds?|swiss francs?|francs?|yen|eur|usd|gbp|chf|jpy)"
SC_W = r"(?:thousand|million|billion|trillion|mn|bn)s?\b"
HEAD = re.compile(r"\bin\s+(?:" + CUR_W + r"\s?)?" + SC_W + r"(?:\s+of\s+" + CUR_W + r"(?!\w))?"
                  r"|\bin\s+" + CUR_W + r"\s?(?:m|bn|k)\b"
                  r"|(?<!\w)[€$£¥]\s?(?:m|bn|k)\b|\b(?:eur|usd|gbp|chf|jpy)\s?(?:m|bn|k)\b")
HEAD_SCALE = {"tn": r"trillion|\btn\b", "bn": r"billion|\bbn\b", "m": r"million|\bmn\b|\bm\b", "k": r"thousand|\bk\b"}


def declared(ctx):
    """(scales, currencies) a page states in heading forms such as 'in millions of euros' or '€m'.
    With no heading form, a scale or currency counts only if it is the only one the page mentions."""
    heads = [m[0] for m in HEAD.finditer(ctx)]
    scales = {k for k, p in HEAD_SCALE.items() if any(re.search(p, h) for h in heads)}
    curs = {k for k, p in CURRENCY.items() if any(re.search(p, h) for h in heads)}
    if not scales:
        said = {k for k, p in SCALES.items() if re.search(p, ctx)}
        scales = said if len(said) == 1 else set()
    if not curs:
        said = {k for k, p in CURRENCY.items() if re.search(p, ctx)}
        curs = said if len(said) == 1 else set()
    return scales, curs


def sign_ok(c, e, c_text):
    down = c["sign"] == "-" or (not c["sign"] and c["own"] == "-")
    if down and c["unit"] in ("%", "bp", "pt") and e["sign"] != "-" and e["dir"] != "-":
        return False
    if e["sign"] == "-" and c["sign"] != "-" and not DOWN.search(c_text):
        return False
    a, b = c["sign"] or c["dir"], e["sign"] or e["dir"]
    return not (a and b and a != b)
