"""The check of store/judged/: what may not go into the graph, with the line and the reason (DESIGN.md, "The checks").

  python3 -m relation_graph.check [--judged DIR] [--ledger FILE] [--cards DIR]

Exit 0 when nothing is refused. What must be judged again (a statement whose text changed, a passage of a replaced
edition, or one that was mended) is no refusal: it is listed, and goes into the graph as not confirmed."""

import glob
import os
import re
import sys

import forms
from relate import rests
from relate.kinds import COMPARED, KINDS, WHOLE_WORK
from relate.months import PRINTED, not_read_by
from relation_graph import store as S


class Bad(Exception):
    """What is wrong with a line."""


def need(ok, why):
    if not ok:
        raise Bad(why)


class Check:
    def __init__(self, lines, lib):
        self.lines, self.lib, self.refused = lines, lib, []
        self.again = {}                         # (file, id) -> why the line must be judged again
        self.seen = set()
        good = {name: [(n, x) for n, x in lines[name] if self.formed(name, n, x)] for name in S.FILES}
        self.persons = {x["id"] for _, x in good["people"] if "id" in x}
        self.dated = {x["work"]: x for _, x in good["dates"]}
        self.wrong = {}                         # the words of READ confirmed as a wrong description -> the line that says so
        for name in sorted(S.FILES, key="described".__ne__):      # first: the relations "misdescribes" lean on it
            for n, x in good[name]:
                try:
                    for s in rests.judged_on(x):
                        s["mended"] = ", ".join(rests.mended(lib, s))
                    S.follow(x, lib)
                    getattr(self, name)(x)
                except Bad as e:
                    self.refused.append(f"{name}.jsonl line {n}: {e}")
        self.refused += query_kinds()

    def formed(self, name, n, x):
        """whether a line has the form that forms.json gives it; without it nothing else of the line can be looked at"""
        wrong = forms.faults("people_open" if name == "people" and isinstance(x, dict) and "open" in x else name, x)
        if wrong:
            self.refused.append(f"{name}.jsonl line {n}: " + "; ".join(forms.said(*w) for w in wrong))
        return not wrong

    # ---- what the lines have in common ----
    def once(self, what, ident):
        need((what, ident) not in self.seen, f"{what} {ident} stands on an earlier line too")
        self.seen.add((what, ident))

    def work(self, *works):
        for w in works:
            need(w in self.lib.works, f"the library has no work {w!r}")

    def statement(self, sid, work=None):
        s = self.lib.statement(sid)
        need(s is not None, f"no card has the statement {sid!r}")
        need(work is None or sid.split("/")[0] == work, f"the statement {sid} is not of {work}")
        return s

    def stands(self, name, x, *ident):
        """the key of a line, which has to be judged again when words that it rests on were mended"""
        key = (name, *(ident or [x["id"]]))
        if x["mended"]:
            self.again[key] = f"the text was mended in {x['mended']}"
        return key

    def passages(self, pids, work, key):
        for pid in pids:
            p = self.lib.passage(pid)
            need(p, f"the library has no passage {pid!r}")
            need(p[0] == work, f"the passage {pid} is not of {work}")
            if not p[1]:
                self.again.setdefault(key, f"the passage {pid} is of a replaced edition")

    def text(self, sid, sha, key, whole=None):
        """`whole`: the work that is meant as a whole where there is no statement"""
        need(sid is None or sha, f"the pointer to {sid} has no SHA of its text")
        if sid is None:
            if sha != (whole and S.sha(S.whole(self.lib.card(whole)))):
                self.again.setdefault(key, "the statement that was judged was taken out of its card" + (
                    f", or what the card says that {whole} is has changed" if whole else ""))
        elif S.sha(self.statement(sid)["text"]) != sha:
            self.again.setdefault(key, f"the text of the statement {sid} is no longer the one that was judged")
        elif (sid.split("/")[0], sha) in self.lib.waiting:
            self.again.setdefault(key, f"the statement {sid} waits to be checked against its mended text")

    def status(self, x, answer):
        """The rule of confirming: two judges, two different models, neither seeing the other's answer, one answer."""
        if x["status"] == S.NOT_CONFIRMED:
            return need(x["missing"], "not confirmed, and nothing says what is missing")
        need(x["missing"] is None, f"{x['status']}, and yet something is missing")
        if answer:                              # none for a date: its source decides, not judges
            self.agree(x, "judge", answer)

    def agree(self, x, role, answer):
        them = [j for j in x["judged"] if j["role"] == role]
        need(len({j["by"] for j in them}) > 1, f"{x['status']} without two {role}s that are different models")
        need(all(j["blind"] is True for j in them), f"{x['status']} by a {role} who saw another's answer")
        need({j["answer"] for j in them} == {answer}, f"{x['status']}, but the {role}s do not both say {answer!r}")

    # ---- one method a file ----
    def reads(self, x):
        self.once("work read whole", x["work"])
        self.work(x["work"], *(w for r in x["read"] for w in r["beside"]))

    def relations(self, x):
        key = self.stands("relations", x)
        self.once("relation", x["id"])
        self.work(x["reader"], x["other"])
        need(x["reader"] != x["other"], "a work with a relation to itself")
        self.passages(x["from_passages"], x["reader"], key)
        for side, work in (("from", x["reader"]), ("to", x["other"])):
            if x[side] is not None:
                self.statement(x[side], work)
            self.text(x[side], x["text_sha"][side], key, work if side == "to" else None)
        self.status(x, x["kind"] or "none")
        if x["status"] == S.REJECTED:
            return
        for kind in S.kinds_named(x):
            need(kind in KINDS, f"the kind {kind!r} is not in the list")
        if x["status"] == S.CONFIRMED:
            need(x["to"] or key in self.again or x["kind"] in WHOLE_WORK, f"{x['kind']} without the statement of the other work it speaks to")
            if x["kind"] in COMPARED:
                need(x["close"] and {x["close"]["task"], x["close"]["measure"]} <= {"same", "close"},
                     f"{x['kind']} without saying that task and measure are close enough to compare")
            if x["kind"] == "misdescribes" and key not in self.again:
                look = self.wrong.get(S.source_key(x["reader"], x["other"], x["from"], x["text_sha"]["from"], x["from_passages"]))
                need(look, "misdescribes without a confirmed 'wrong' in described.jsonl")
                if ("described", look) in self.again:
                    self.again[key] = f"the description it leans on, {look}, is to be judged again"

    def questions(self, x):
        self.once("question", x["id"])
        need(len({p["n"] for p in x["positions"]}) == len(x["positions"]), "two positions with one number")
        for p in x["positions"]:
            there = [s["statement"] for s in p["statements"] if s["statement"]]
            need(len(set(there)) == len(there), f"position {p['n']} names a statement twice")
            for s in p["statements"]:
                self.status(s, f"position {p['n']}")
                self.text(s["statement"], s["text_sha"], self.stands("questions", s, x["id"], p["n"], s["statement"] or s["text_sha"]))

    def described(self, x):
        key = self.stands("described", x)
        self.once("description", x["id"])
        self.work(x["reader"], x["other"])
        for s in x["sources"]:
            self.passages(s["passages"], x["reader"], key)
            if s["statement"] is not None:
                self.statement(s["statement"], x["reader"])
            self.text(s["statement"], s["text_sha"], key)
        self.status(x, x["verdict"] or "right or wrong")
        need(bool(x["verdict"]) == (x["status"] == S.CONFIRMED), f"the verdict {x['verdict']!r}, and yet {x['status']}")
        need(x["quotes"] or x["status"] != S.CONFIRMED, "confirmed without a pair of quotations")
        for q, work in ((pair[side], x[of]) for pair in x["quotes"] for side, of in (("read", "reader"), ("other", "other"))):
            self.passages([q["passage"]], work, key)
            need(key in self.again or S.letters(q["text"]) and S.pointer.stands(q["text"], self.lib.passage(q["passage"])[2]),
                 f"a quotation does not stand in {q['passage']}")
        early = x["earlier_version"]
        if x["verdict"] == "wrong":             # to call a work wrong takes more: nobody could defend its words
            self.agree(x, "defender", "none")
            need(all(j["answer"] == "wrong" for j in x["judged"] if j["role"] == "reader"), "confirmed as wrong against a reader's objection")
            need(early and early["holds"] is True or not not_read_by(
                self.dated.get(x["reader"], {}).get("first"), self.lib.versions.get(x["other"]),
                self.dated.get(x["other"], {}).get("edition_year")),
                "confirmed as wrong against a text READ cannot have read, or may not have, without an earlier version that holds")
            self.wrong.update((S.source_key(x["reader"], x["other"], s["statement"], s["text_sha"], s["passages"]), x["id"]) for s in x["sources"])

    def dates(self, x):
        self.once("date of the work", x["work"])
        self.work(x["work"])
        self.status(x, None)
        printed = self.lib.first_printed(x["work"])
        need(not printed[0] or x["first"] and printed[0] >= x["first"], f"the text prints an earlier date, {printed[0]}, in {printed[1]}")
        need(x["source"] != PRINTED or printed == (x["first"], x["passage"]), "a date printed in the text that does not stand there")
        if x["status"] == S.CONFIRMED:
            need(x["first"] and len(x["first"]) == 7 and x["source"], "a confirmed date without its month or its source")
            need(x["edition_year"] is None or int(x["first"][:4]) <= x["edition_year"], "first public after the version we hold")

    def people(self, x):
        if "open" in x:
            need(len(set(x["open"])) == 2, "an open pair is two people")
            return need(all(p in self.persons for p in x["open"]), "an open pair names a person who has no line")
        self.once("person", x["id"])
        self.work(*x["works"])
        reached, before = {x["works"][0]}, 0
        while len(reached) > before:            # follow the basis from one work to the next
            before = len(reached)
            reached |= {w for b in x["basis"] if reached & set(b["works"]) for w in b["works"]}
        need(reached >= set(x["works"]), "one person for several works without a basis that joins them")


def query_kinds(folder=S.QUERIES_DIR):
    """Every kind serves a question, and no question asks for a kind that is not in the list."""
    used = set()
    for path in sorted(glob.glob(os.path.join(folder, "N*.rq"))):
        with open(path, encoding="utf-8") as f:
            for values in re.findall(r"VALUES \?k \{([^}]*)\}", f.read()):
                used |= set(re.findall(r'"([^"]*)"', values))
    return [f"no query uses the kind {k}" for k in KINDS if k not in used] + \
           [f"a query asks for the kind {k}, which is not in the list" for k in sorted(used - set(KINDS))]


def main(argv=None):
    a = S.options(__doc__, judged=S.JUDGED, ledger=S.LEDGER, cards=S.CARDS).parse_args(argv)
    c = Check(S.load(a.judged), S.Library(a.ledger, a.cards))
    for x in c.refused:
        print("refused:", x)
    for key, why in sorted(c.again.items(), key=str):
        print("to judge again:", *key, "-", why)
    print(f"{sum(map(len, c.lines.values()))} lines, {len(c.refused)} refused, {len(c.again)} to judge again")
    return 1 if c.refused else 0


if __name__ == "__main__":
    sys.exit(main())
