"""Where a statement of a card stands today (DESIGN.md, rule 1). A line that speaks of a statement holds a pointer: `work/part/n`,
the place counted from 0, and the SHA-256 of the statement's text. The text decides, not the place.

  follow(sid, text_sha, card, changed)       `card`: of that work; `changed`: what `changes` gave
      the same words at the same place, else at another place of that card: that place
      mended (store/reviews/cards.jsonl says so): the place of the mended statement, whose words are others
      taken out: None
      nothing known of what became of them: the pointer as it is. So is a pointer without a SHA
  changes(store)                             what the store's reviews/ says of the statements that were changed
  waiting(store)                             the statements that wait to be checked again, since the text under them was mended

  letters(text)                              what must be equal for a quotation to stand in its passage
  stands(words, text)                        whether they do so, and every number of the quotation is a whole number of the text
  whole(card)                                the words that stand for a work as a whole, where no statement is meant

Whoever follows a pointer compares the SHA with the words found there: when they are others, or there are none, the line
has to be judged again."""

import hashlib
import json
import os
import re
import unicodedata

TO_CHECK = "to_check_again"                      # the status in store/reviews/cards.jsonl (extract/mend.py writes it)
PARTS = ("what_it_is", "points", "limits", "about_others")
SID = re.compile(r"([^/]+)/(%s)/(\d+)" % "|".join(PARTS))


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# a decimal point or a plus sign, a minus sign, or what does not count
SIGNS = re.compile(r"((?<=\d)\.(?=\d)|(?<![^\W_])\+(?=\d))|(?<![^\W_])([-\u2212\u2013])(?=\d)|[\W_]")


def letters(text):
    """Letters and digits only, whatever the line breaks, hyphens, ligatures and accents of a text taken from a PDF; and what
    makes another number of them: a point between two digits, and a plus or minus sign that stands before a digit and not after
    a letter or a digit."""
    return SIGNS.sub(lambda m: m[1] or (m[2] and "-") or "", unicodedata.normalize("NFKD", text).casefold())


NUMBERS = re.compile(r"(?:(?<![^\W_])([-+\u2212\u2013]))?((?:(?<![^\W_])\.)?\d+(?:[.,]\d+)*)|([<>=\u2264\u2265]\u0338?)|[\W_]")      # NFKD makes two signs of an unequal


def literal(text):
    """as `letters`, with every number set apart, its sign and its points with it, and with the signs of a comparison: "10" does not stand in "100",
    nor "5" in "-.5", nor "p<0.001" in "p>0.001\""""
    return NUMBERS.sub(lambda m: f"|{m[1] and (m[1] if m[1] == '+' else '-') or ''}{m[2].replace(',', '')}|" if m[2] else m[3] or "",
                       unicodedata.normalize("NFKD", text).casefold())


def stands(words, text):
    return literal(words) in literal(text)


def whole(card):
    """what a judge is shown of a work that is meant as a whole"""
    return " ".join(s["text"] for s in card.get("what_it_is") or [])[:900]


def reviews(store):
    path = os.path.join(store, "reviews", "cards.jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            yield from map(json.loads, f)


def changes(store):
    """{(work, SHA of the text before): the statement now, or None: taken out}"""
    return {(x["work"], x["text_sha"]): x["after"] for x in reviews(store) if x["put_in"]}


def waiting(store):
    """{(work, SHA of its text)}"""
    return {(x["work"], x["text_sha"]) for x in reviews(store) if x["status"] == TO_CHECK}


def place(card, part, n, text_sha):
    """(part, n) where these words stand on the card: at this place, else where they moved to, or None. Of two statements
    with the same words the one that a place further up came to stand at: cards rather lose statements than gain them."""
    there = [(p, i) for p in PARTS for i, s in enumerate(card.get(p) or []) if sha(s["text"]) == text_sha]
    return min(there, key=lambda x: (x != (part, n), x[0] != part, x[1] > n, abs(x[1] - n)), default=None)


def follow(sid, text_sha, card, changed):
    m = SID.fullmatch(sid or "")
    if not m or not text_sha:
        return sid
    work, part, n = m[1], m[2], int(m[3])
    seen = set()
    while text_sha not in seen:                 # a statement may have been mended more than once
        seen.add(text_sha)
        at = place(card, part, n, text_sha)
        if at:
            return f"{work}/{at[0]}/{at[1]}"
        if (work, text_sha) not in changed:
            break
        after = changed[work, text_sha]
        if after is None:
            return None
        text_sha = sha(after["text"])
    return sid
