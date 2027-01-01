"""Program checks of CARDS.md section 4 on card JSON, and what the card programs share about cards.

usage: python cards/check_cards.py [--look] [CARD.json ...]   prints the failures per card (default: every card in cards/
that is of its work's current edition);
exit 1 if there are any. A quote corrected by ALIGNMENT is written back into the file; with --look nothing is written.

Checks, per card:
  form       the fields and values of forms.json (`card`), which holds the lists of them; and what rests on a second field: work and edition are the work
             and its current edition; limits_none_stated is true exactly when limits is empty; party is there when reported; a quote stands with mode
             quote only and has at most 400 characters, counted with blanks evened; at least one evidence entry is not 'context' (a statement cannot
             rest on conditions alone); no statement stands twice on the card, and no evidence entry twice under a statement (the ledger has each once). What fails in the form of a statement is a failure of that statement, all else one of the card.
  quote      every quote stands in its passage: whitespace evened (every run of blanks and line breaks, U+00A0
             and zero-width characters U+200B-U+200D, U+2060, U+FEFF counted as blanks, one space); letter case
             and punctuation count. A quote must also pass the ledger's own comparison (ledger.normalise), since
             the statement is recorded there. ALIGNMENT: a quote that passes the first and fails the second (the
             ledger keeps indented lines apart: JSON, YAML, code, licence texts) is replaced by the passage's own
             text for the same words (same characters, the passage's line breaks and indentation); only if that
             fails too does it fail as 'quote not exact for the ledger'. So also a quote with a Korean word whole that its passage
             parts at a line end, where no hyphen stands.
  numbers    every number in a statement's text stands in one of its evidence passages. The number rule:
             - a number in the statement is a run of digits, optionally with thousands groups (',' or U+202F or
               U+2009 followed by exactly three digits) and one decimal part ('.' followed by digits), that is
               not glued to a letter, digit, '_' or '.' before it nor to a letter, digit or '_' after it; the run
               is taken whole (no backtracking: '16.4k', '3.8M', '0.6B', '71.5x' are glued to a letter and are not
               numbers; a dotted run such as '0.17.2' or '1.3.0' is one token). So digits inside names and
               identifiers (GPT-4o, Graph-R1, v1.3.0, 8B, 3rd, F1) are not numbers; '2026', '1,440', '93.8',
               '0.85', '950' and '966' in '950-966' are.
             - canonical form: thousands separators removed; a decimal is kept as printed (93.8 does not match
               93.80); a percent sign is ignored on both sides (71% matches 71 and 71 %).
             - in the passage every run of digits with the same thousands/decimal grouping counts, glued or
               not (so 'Llama-3' and 'GPT-4' in a passage hold 3 and 4).
             - number words (three, twelve) are not checked.
             - NAME RULE: a number not in the evidence passages passes when it stands with the word before it
               somewhere in the edition (see name_number_in_edition).
  length     LENGTH RULE: see length_over (a card-level failure).
  references no statement rests only on reference-list passages (the ledger's rule, ledger/DESIGN.md section 5).
"""
import json, os, re, subprocess, sys, unicodedata
from collections import Counter, defaultdict

import common as S
import forms
from cards.passages import length
from common import LG, ZW
from pointer import PARTS

# a run of digits is taken whole, without going back into it: the group in (?=...) and \1 (Python 3.9 has no (?>...))
NUM_ST = re.compile(r"(?<![A-Za-z0-9_.])(?=(\d+(?:[,\u202f\u2009]\d{3})*(?:\.\d+)*))\1(?![A-Za-z0-9_])")
NUM_PS = re.compile(r"\d+(?:[,\u202f\u2009]\d{3})*(?:\.\d+)*")
HEADING = re.compile(
    r"^\s*(?:#{1,6}\s+\S.{0,78}"                                   # markdown heading
    r"|\d{1,2}(?:\.\d{1,2}){0,3}\.?\s+[A-Z][^\n]{1,78}"            # 3.2 Method
    r"|[IVX]{1,5}\.\s+[A-Z][^\n]{1,78}"                            # IV. Results
    r"|(?:Abstract|Introduction|Related [Ww]ork|Background|Preliminaries|Methods?|Methodology|Approach|"
    r"Experiments?|Experimental [Ss]etup|Evaluation|Results(?: and [Dd]iscussion)?|Discussion|Conclusions?|"
    r"Concluding [Rr]emarks|Limitations|Future [Ww]ork|Acknowledg(?:e)?ments?|References|Bibliography|Appendix"
    r"(?: [A-Z])?|Overview|Installation|Usage|Features|Getting [Ss]tarted|Quick ?start|Prerequisites|"
    r"Configuration|Architecture|License|Contributing|Examples?|FAQ|Next steps|Related content|"
    r"ABSTRACT|INTRODUCTION|CONCLUSIONS?|REFERENCES|RELATED WORK|METHODS?|RESULTS|DISCUSSION|LIMITATIONS)"
    r"[ \t]*:?)\s*$")


def even(s):
    return re.sub(r"\s+", " ", ZW.sub(" ", unicodedata.normalize("NFC", s))).strip()


def headings(passages, refs):
    """[(passage id, heading line, line no)] for heading-like lines outside the reference list (HEADING, or a
    section number alone on a line followed by a title line). Left out: section numbers with a zero part
    (0.8, 1.0: table values), lines that occur three times or more in the edition, page numbers at either end set aside (running headers), and a
    bare section word that repeats the title of the heading just before it."""
    bare = lambda t: re.sub(r"^\d+\s+|\s+\d+$", "", t)  # a running header with its page number
    allines = Counter(bare(LG._strip_end(x).strip()) for p in passages for x in LG.split_lines(p["text"]))
    out = []
    for p in passages:
        if p["passage_id"] in refs:
            continue
        lines = [LG._strip_end(x) for x in LG.split_lines(p["text"])]
        for k, ln in enumerate(lines):
            s = ln.strip()
            if not s or allines[bare(s)] >= 3:
                continue
            num = re.match(r"(\d{1,2}(?:\.\d{1,2}){0,3})\.?(?:\s|$)", s)
            if num and any(int(x) == 0 for x in num.group(1).split(".")):
                continue
            h = None
            if re.fullmatch(r"\d{1,2}(?:\.\d{1,2}){0,3}\.?", s) and k + 1 < len(lines) and \
                    re.match(r"[A-Z][A-Za-z].{1,70}$", lines[k + 1].strip()) and not lines[k + 1].strip().endswith(".") \
                    and allines[bare(lines[k + 1].strip())] < 3:
                h = s + " " + lines[k + 1].strip()
            elif len(s) <= 80 and HEADING.match(s) and not LG.REF_HEAD_RE.match(s):
                h = s
            if h is None:
                continue
            if out and out[-1][0] == p["passage_id"] and p["line_start"] + k - out[-1][2] <= 2 and \
                    out[-1][1].lower().endswith(h.lower()):
                continue
            out.append((p["passage_id"], h, p["line_start"] + k))
    return out


def canon(n):
    n = re.sub(r"[,\u202f\u2009](?=\d{3}(?!\d))", "", n)
    return n


def numbers_in_statement(text):
    return [m.group(1) for m in NUM_ST.finditer(text)]


def numbers_in_passage(text):
    return {canon(m.group(0)) for m in NUM_PS.finditer(text)}


BLANKS = r"[\s\u200b\u200c\u200d\u2060\ufeff]+"


def align(quote, ptext):
    """the passage's exact text that equals the quote with blanks evened, and with a line end inside a Korean word left out, or None"""
    toks = even(quote).split(" ")
    m = re.search(BLANKS.join(re.sub("(?<=[가-힣])(?=[가-힣])", lambda _: r"\n?", re.escape(x)) for x in toks), unicodedata.normalize("NFC", ptext))
    return m.group(0).strip() if m else None


def quote_ok(quote, ptext):
    """(cards rule ok, ledger ok)"""
    a = even(quote) in even(ptext)
    b = LG.normalise(quote) in LG.normalise(ptext)
    return a, b


def statements(card):
    for part in PARTS:
        sts = card.get(part)
        if isinstance(sts, list):
            for i, st in enumerate(sts):
                yield part, i, st


def name_number_in_edition(text, n, edtext):
    """NAME RULE: the number stands with the word before it somewhere in the edition: the statement's word just
    before the number (a run of non-blanks, trailing commas and colons taken off) followed by the number, with
    blanks evened, an optional '(' between them and letter case ignored, occurs in the edition's whole text."""
    for m in re.finditer(r"(\S+)\s+\(?" + re.escape(n) + r"(?![0-9])", text):
        word = m.group(1).rstrip(",:;")
        if not word or not re.search(r"[A-Za-z]", word):
            continue
        pat = re.escape(even(word).casefold()) + r" ?\(? ?" + re.escape(n.casefold()) + r"(?![0-9])"
        if re.search(pat, edtext):
            return True
    return False


def check_statement(st, wrong, pmap, refs, edtext=""):
    """failures of one statement: list of (code, detail). `wrong`: the faults of its form (forms.py); what they touch is not looked at further"""
    f, bad = [("form", forms.said(*x)) for x in wrong], {place[:2] for place, _ in wrong}
    if () in bad:
        return f
    if st.get("whose") == "reported" and st.get("party", "") is None:
        f.append(("party", "whose is reported but party is missing"))
    if ("evidence",) in bad:
        return f
    texts, nonctx, nonref, seen = [], 0, 0, set()
    for e in (e for i, e in enumerate(st["evidence"]) if ("evidence", i) not in bad):
        if e["mode"] == "quote" and 0 < len(even(e.get("quote") or "")) <= 400 and e["passage"] in pmap and quote_ok(e["quote"], pmap[e["passage"]]) != (True, True):
            span = align(e["quote"], pmap[e["passage"]])
            if span is not None and quote_ok(span, pmap[e["passage"]]) == (True, True):
                e["quote"] = span  # the passage's own text for the same words (ALIGNMENT)
        if (same := (e["passage"], e["mode"], even(e.get("quote") or ""))) in seen:
            f.append(("evidence", f"the same entry twice for {e['passage']}"))
            continue
        seen.add(same)
        if e["passage"] not in pmap:
            f.append(("evidence", f"passage {e['passage']} is not a passage of this edition"))
            continue
        mode, ptext = e["mode"], pmap[e["passage"]]
        texts.append(ptext)
        if mode != "context":
            nonctx += 1
            if e["passage"] not in refs:
                nonref += 1
        if mode == "quote":
            q = e.get("quote") or ""
            if not q.strip():
                f.append(("evidence", f"quote missing for {e['passage']}"))
            elif len(even(q)) > 400:  # counted with blanks evened, so an aligned quote keeps its length
                f.append(("quote_long", f"quote for {e['passage']} has {len(even(q))} characters (at most 400)"))
            else:
                a, b = quote_ok(q, ptext)
                if not a:
                    f.append(("quote", f"quote not in {e['passage']}: {q!r}"))
                elif not b:
                    f.append(("quote_ledger", f"quote not exact for the ledger in {e['passage']} (line breaks with indentation): {q!r}"))
        elif e.get("quote"):
            f.append(("evidence", f"quote given with mode {mode} for {e['passage']}"))
    if texts and nonctx == 0:
        f.append(("evidence", "only context entries: give at least one quote or paraphrase"))
    if texts and nonctx and nonref == 0:
        f.append(("reference_list", "rests only on reference-list passages"))
    if ("text",) not in bad and texts:
        have = set()
        for t in texts:
            have |= numbers_in_passage(t)
        miss = [n for n in numbers_in_statement(st["text"]) if canon(n) not in have
                and not name_number_in_edition(st["text"], n, edtext)]
        if miss:
            f.append(("number", f"number(s) {', '.join(miss)} not in the evidence passages"))
    return f


def card_chars(card):
    return sum(len(even(st["text"])) for _, _, st in statements(card) if isinstance(st, dict) and isinstance(st.get("text"), str))


def length_over(card, passages, longest=0):
    """LENGTH RULE (rule 6): the statement texts together (blanks evened) at most a quarter of the edition's
    characters, as cards/passages.py counts them; a card of what_it_is and at most one other statement is always allowed. It is a rule for making a card, so of a text
    that was mended since, the `longest` it ever was counts. Returns '' or the failure."""
    limit = max(sum(length(p["text"]) for p in passages), longest) / 4
    n_other = sum(len(card.get(p) or []) for p in ("points", "limits", "about_others") if isinstance(card.get(p), list))
    c = card_chars(card)
    if c > limit and n_other > 1:
        return f"the statements together have {c} characters; the limit is a quarter of the edition, {int(limit)}"
    return ""


def check_card(card, work, ps, cur, longest={}):
    """{'card': [failures of the whole card], 'statements': {(part, i): [failures]}}. `longest`: that of cards/passages.py, for a card that may
    have been made before its text was mended"""
    out, wrong = {"card": [], "statements": {}}, defaultdict(list)
    for place, what in forms.faults("card", card):                  # (part, number, ...) lies in a statement
        wrong[place[:2] if len(place) > 1 else ()].append((place[2:] if len(place) > 1 else place, what))
    out["card"] = [("form", forms.said(*x)) for x in wrong[()]]
    if not isinstance(card, dict):
        return out
    eid = cur.get(work)
    for name, here in (("work", work), ("edition", eid)):
        if card.get(name, here) != here:
            out["card"].append(("form", f"{name} must be {here}"))
    if isinstance(card.get("limits"), list) and card.get("limits_none_stated") is bool(card["limits"]):
        out["card"].append(("form", "limits_none_stated must be true exactly when limits is empty"))
    passages = ps[eid]
    over = length_over(card, passages, longest.get(eid, 0))
    if over:
        out["card"].append(("length", over))
    pmap = {p["passage_id"]: p["text"] for p in passages}
    refs = LG.reference_passages(passages)
    edtext = even("\n".join(p["text"] for p in passages)).casefold()
    seen = {}
    for part, i, st in statements(card):
        f = check_statement(st, wrong[part, i], pmap, refs, edtext)
        words = even(st["text"]) if isinstance(st, dict) and isinstance(st.get("text"), str) else None
        if words and seen.setdefault(words, (part, i)) != (part, i):
            f.append(("twice", "the same words as {}[{}]".format(*seen[words])))
        if f:
            out["statements"][(part, i)] = f
    return out


def cards():
    """{work: card} of cards/"""
    return {n[:-5]: S.load(os.path.join(S.CARDS, n)) for n in sorted(os.listdir(S.CARDS)) if re.fullmatch(r"W[0-9a-f]+\.json", n)}


def main():
    look = ["--look"] if "--look" in sys.argv[1:] else []
    files = [x for x in sys.argv[1:] if x not in look]
    if not files:                                         # all: in 8 processes
        cur = S.current(S.rows(S.CURRENT))
        old = [w for w, c in cards().items() if c.get("edition") != cur.get(w)]
        files = [os.path.join(S.CARDS, w + ".json") for w in cards() if w not in old]
        if old:
            print(f"{len(old)} cards of a replaced edition or an unknown work, not checked: {' '.join(old)}")
        runs = [subprocess.Popen([sys.executable, os.path.abspath(__file__), *look, *files[k::8]], stdout=subprocess.PIPE,
                                 encoding="utf-8") for k in range(min(8, len(files)))]
        lines = "".join(r.communicate()[0] for r in runs).splitlines()
        print("\n".join(x for x in lines if not x.endswith(" ok")))
        print(f"{len(files)} cards, {sum(x.endswith(' ok') for x in lines)} ok")
        sys.exit(1 if any(r.returncode for r in runs) else 0)
    (ps, cur, _), longest = S.texts(), S.mended().longest
    bad = 0
    for fn in files:
        w = os.path.basename(fn)[:-5]
        if w not in cur:
            print(w, "is not a work of the store")
            bad += 1
            continue
        loaded, card = S.load(fn), S.load(fn)             # the check may change quotes in `card`
        r = check_card(card, w, ps, cur, longest)
        if S.load(fn) != loaded:
            print(w, "was changed while it was checked: check it again")
            bad += 1
            continue
        if card != loaded and not look:
            S.save(fn, card)
            print(w, "quotes set as their passages print them")
        n = len(r["card"]) + sum(len(v) for v in r["statements"].values())
        bad += n
        print(w, "ok" if not n else f"{n} failure(s)")
        for c in r["card"]:
            print("  card:", *c)
        for (part, i), fs in sorted(r["statements"].items()):
            for c in fs:
                print(f"  {part}[{i}]:", *c)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
