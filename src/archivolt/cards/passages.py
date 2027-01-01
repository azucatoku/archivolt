"""Where a passage stands today, when only our copy of its text was mended: beside cards/pointer.py, which does this for statements.

Two editions of one original (the same SHA-256 in originals.tsv) of which the ledger says that the later one replaces the other
are one text, the later one mended (extract/mend.py). A line of store/judged/, store/reviews/ or a kept answer that names a passage or an edition of the
earlier one is not written anew: whoever reads it follows it. A new version of a paper is another original, and nothing follows it.

  Passages(ledger, originals)        an open ledger, and the path of originals.tsv
  follow(passage)                    (its place today, whether its words are still the same); of an edition: (that of today, whether it is the same)
  places(passages)                   all the passages that their words stand in today, each once: a question that is asked anew shows them
  first(edition), today(edition)     the first edition of this text, and the one that holds it now
  named(x)                           the ids of the passages in `x`; a model may name several in one string
  carried(x)                         what `x` holds, with every passage by its place today; None when the words of one have changed
  name(passages)                     what they are known by, whichever edition names them: the first place of the same words
  forms(question, resting, lost)     [the question as it would be asked today, and as it was asked of the earlier texts]: an answer to any
                                     of them holds (DESIGN.md, rule 2), as `Asked.carried` gives it
  texts[edition]                     the words of an edition that was mended since
  longest[edition]                   how long the longest of the texts before it was, by length()

Carried over is only what is plainly the same; in doubt it is asked again. A passage is the same when one passage of the new edition
stands on the same page with the same words, one to one. One that was joined, split or cut elsewhere has changed, also where the ledger calls it
resegmented; so has one that stands on another page. Its places are then those changed ones of the page that
share five words in a row with it that no other passage had; all of them when none does."""

import collections
import csv
import json
import os
import re

EDITION, PASSAGE = re.compile(r"\bE[0-9a-f]{12}\b"), re.compile(r"\bE[0-9a-f]{12}#\d+")


def named(x):
    return PASSAGE.findall(x if isinstance(x, str) else json.dumps(x))


def runs(text):
    """every five words in a row"""
    ws = re.findall(r"\w+", text.casefold())
    return set(zip(*(ws[n:] for n in range(5))))


def originals(path):
    """{edition: the SHA-256 of its original}"""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {r["edition"]: r["sha256"] for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if r["sha256"]}


def length(text):
    """how long a text is, for the limit of its card (CARDS.md, section 4): its characters, of which a Korean, Chinese or Japanese one counts as three, since the
    same words take about so many more in English, in which the card is written"""
    return len(text) + 2 * len(re.findall("[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3]", text))


class Asked(list):
    """What counts as a question, today's form first. `carried(answer)`: what an answer to one of the others is worth today, or None when
    words changed that it names or quotes."""

    def __init__(self, forms, carried):
        super().__init__(forms)
        self.carried = carried


class Passages:
    def __init__(self, ledger, originals_tsv):
        self.sha = originals(originals_tsv)
        self.later, self.before = {}, {}        # edition -> the one that took its place, and back
        self.now, self.was = {}, {}             # passage -> ([its places in the next edition], the same words?); and back, for the same
        self.gone = set()                       # the passages of a page that has no words in the next edition
        self.texts, self.longest = {}, {}
        for old, new in ledger.execute("SELECT old_edition, new_edition FROM pairing GROUP BY 1, 2 ORDER BY min(event)").fetchall():
            if self.sha.get(old) and self.sha.get(old) == self.sha.get(new):
                self.later[old], self.before[new] = new, old
                self.pair(ledger, old, new)

    def pair(self, ledger, old, new):
        def pages(edition):
            out = {}
            for p, page, words, text[p] in ledger.execute("SELECT passage_id, page, norm_sha256, text FROM passage WHERE edition_id=? ORDER BY seq", (edition,)):
                out.setdefault(page, {}).setdefault(words, []).append(p)
            return out
        text = {}
        before = pages(old)
        self.texts[old] = "\n".join(text.values())
        self.longest[new] = max(sum(map(length, text.values())), self.longest.get(old, 0))
        after = pages(new)
        for page, some in before.items():
            if page not in after:                                           # mend.py leaves no page without words, but another program may read none
                self.gone.update(p for ps in some.values() for p in ps)
                continue
            for words, ps in some.items():
                qs = after[page].get(words, ())
                if len(ps) == len(qs):
                    self.now.update((p, ([q], True)) for p, q in zip(ps, qs))
                    self.was.update(zip(qs, ps))
            here = [q for qs in after[page].values() for q in qs]
            other = [q for q in here if q not in self.was] or here
            seen = collections.Counter(r for ps in some.values() for p in ps for r in runs(text[p]))
            for p in (p for ps in some.values() for p in ps if p not in self.now):
                self.now[p] = [q for q in other if any(seen[r] == 1 for r in runs(text[p]) & runs(text[q]))] or other, False

    def follow(self, passage):
        if passage in self.later:
            return self.today(passage), False
        same = True
        while passage in self.now:
            (passage, *_), still = self.now[passage]
            same = same and still
        return passage, same and passage not in self.gone

    def places(self, passages):
        return list(dict.fromkeys(q for p in passages for q in (self.places(self.now[p][0]) if p in self.now else [p])))

    def today(self, edition):
        while edition in self.later:
            edition = self.later[edition]
        return edition

    def first(self, edition):
        while edition in self.before:
            edition = self.before[edition]
        return edition

    def carried(self, x):
        text = json.dumps(x, ensure_ascii=False)
        if all(self.follow(p)[1] for p in named(text)):
            return json.loads(PASSAGE.sub(lambda m: self.follow(m[0])[0], text))

    def name(self, passages):
        def first(p):
            while p in self.was:
                p = self.was[p]
            return p
        return [first(p) for p in self.places(passages)]

    def forms(self, question, resting=(), lost=None):
        """`resting`: the passages that it rests on beside those it names. An earlier form is one only while all of them had the same words
        then. `lost(words)`: whether the `quote` of an answer stood in the text before it was mended, and stands there no more."""
        out = [(question, tuple(resting))]
        for q, rest in out:
            for e in dict.fromkeys(EDITION.findall(q)):
                if e in self.before and all(p in self.was for p in (*named(q), *rest) if p.startswith(e + "#")):
                    back = lambda p: self.was[p] if p.startswith(e + "#") else p
                    form = re.sub(rf"\b{e}\b", self.before[e], PASSAGE.sub(lambda m: back(m[0]), q)), tuple(map(back, rest))
                    out += [form] if form not in out else []
        return Asked(dict.fromkeys(q for q, _ in out), lambda answer: None if lost and lost(answer["quote"]) else self.carried(answer))
