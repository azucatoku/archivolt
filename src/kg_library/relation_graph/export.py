"""The graph from store/judged/, the ledger and the cards: checked first, then written, then counted by a query.

  python3 -m relation_graph.export --out FILE.nq [--judged DIR] [--ledger FILE] [--cards DIR]

library/use.py runs it for a new set; the graph in use is never written over. Writes FILE.nq (N-Quads, sorted, no blank nodes), FILE.counts.json, and FILE.marks.json, by which entry/kg.py says under a
statement that there is something to ask; the same input gives the same bytes. When the check refuses a line, or the counts
in the graph are not those of the files, nothing is written and the exit is 1."""

import collections
import json
import os
import sys

from okg import config, rdf
from okg.arq import run_arq, value
from relate.kinds import COMPARED, WHOLE_WORK
from relation_graph import store as S
from relation_graph.check import Check


class Graph:
    def __init__(self, cfg):
        self.cfg, self.quads = cfg, set()

    def add(self, zone, cls, ident, **values):
        """A node with its values. A value is text, a number, or a (class, id) pair for another node; a list gives one
        statement each; what is None is left out. A work or a passage is spoken of in both zones."""
        n, z = S.node(self.cfg, cls, ident), S.zone(self.cfg, zone)
        for name, v in values.items():
            for x in v if isinstance(v, (list, set)) else [v]:
                if x is not None:
                    o = S.node(self.cfg, *x) if isinstance(x, tuple) else \
                        rdf.literal(str(x), datatype=rdf.XSD + "integer") if isinstance(x, int) else rdf.literal(x)
                    self.quads.add((n, S.term(self.cfg, name), o, z))
        if zone == "source" or cls not in ("Work", "Statement", "Passage"):
            self.quads.add((n, f"<{rdf.RDF_TYPE}>", S.term(self.cfg, cls), z))
        return n


def judges(judged, *roles):
    return sorted({f"{j['by']} ({j['company']})" for j in judged if j["role"] in roles})


def limits_held(lib, limits, work):
    """are the limits in the graph that its card states? `limits`: the works of which they were taken in"""
    return "no" if work not in limits else "yes" if lib.card(work) else "no card"


def build(cfg, c):
    """The graph of the lines a check has passed, how many of each sort the lines themselves say there must be, how many
    citations of the ledger have no citing passage left, and the marks: for each statement how often N1 tells what of it (by the names of
    ask.SAYS, and `not_confirmed`), the questions it is confirmed under and its passages; the questions themselves; and the passages
    whose words describe another work wrongly."""
    g, lib, want = Graph(cfg), c.lib, collections.Counter()
    told, under, wrong_there = collections.defaultdict(collections.Counter), collections.defaultdict(set), collections.defaultdict(list)
    named = {"Work": set(), "Statement": set(), "Passage": set()}       # what the lines speak of
    works, statements, passages = named.values()

    def add(cls, ident, x=None, key=None, **values):
        """one judged line: with its status (as the check leaves it), what is missing and who judged; gives back the status"""
        status = None
        if x is not None:
            again = c.again.get(key)
            status = S.NOT_CONFIRMED if again else x["status"]
            values.update(status=status, missing=again and "to judge again: " + again or x["missing"], judgedBy=judges(x["judged"], "judge"))
            want[f"{cls} {status}"] += 1
        else:
            want[cls] += 1
        for v in values.values():
            for p in v if isinstance(v, list) else [v]:
                if isinstance(p, tuple) and p[0] in named:
                    named[p[0]].add(p[1])
        g.add("judged", cls, ident, id=ident, **values)
        return status

    def tell(sid, what, status):
        if sid:
            told[sid][what if status == S.CONFIRMED else S.NOT_CONFIRMED] += 1

    def one(cls, ident):
        return ident and (cls, ident)

    for _, x in c.lines["reads"]:
        beside = {w for r in x["read"] for w in r["beside"]}
        works.update([x["work"], *beside])
        want["read whole"] += 1
        g.add("judged", "Work", x["work"], readBy=[r["by"] for r in x["read"]], readOn=[r["on"] for r in x["read"]], beside=[("Work", w) for w in beside])
    # what a gap could have been filled in: the limits of the works read whole, of those beside them and those spoken of
    limits = set(works) | {x["other"] for _, x in c.lines["relations"]}
    looked = {S.source_key(x["reader"], x["other"], s["statement"], s["text_sha"], s["passages"]): x["id"]
              for _, x in c.lines["described"] for s in x["sources"]}
    for _, x in c.lines["relations"]:
        if x["status"] == S.REJECTED:
            continue
        near = x["close"] or {}
        kinds = S.kinds_named(x)
        look = "misdescribes" in kinds and looked.get(
            S.source_key(x["reader"], x["other"], x["from"], x["text_sha"]["from"], x["from_passages"]))
        status = add("Relation", x["id"], x, ("relations", x["id"]), kind=kinds, reader=("Work", x["reader"]),
            other=("Work", x["other"]), fromStatement=one("Statement", x["from"]), toStatement=one("Statement", x["to"]),
            passage=[("Passage", p) for p in x["from_passages"]], how=x["how"], proposedAs=x["proposed"][0]["kind"],       # the first wrote `how`
            heldAgainst=one("Description", look or None),
            sameTask=near.get("task"), sameData=near.get("data"), sameMeasure=near.get("measure"))
        if set(kinds) - set(WHOLE_WORK):
            tell(x["to"], x["kind"], status)
        if set(kinds) & set(COMPARED):          # agreeing and disagreeing go both ways
            tell(x["from"], "itself", status)
        if "misdescribes" in kinds and not look:                          # else the description tells it
            tell(x["from"], "describes_wrongly", status)
    for _, x in c.lines["questions"]:
        for p in x["positions"]:
            pid = f"{x['id']}/{p['n']}"
            for s in (s for s in p["statements"] if s["statement"]):       # one taken out of its card has no place left
                if S.CONFIRMED == add("Placing", f"{pid}/{s['statement']}", s, ("questions", x["id"], p["n"], s["statement"]),
                                      position=("Position", pid), statement=("Statement", s["statement"])):
                    under[s["statement"]].add(x["id"])
            add("Position", pid, question=("Question", x["id"]), number=p["n"], position=p["position"], holdsWhen=p["holds_when"])
        add("Question", x["id"], theme=x["theme"], question=x["question"])
    for _, x in c.lines["described"]:
        early, doubted = x["earlier_version"], any(j["answer"] == "wrong" for j in x["judged"])
        for n, q in enumerate(x["quotes"]):     # a node each: what stands together must stay together
            add("Quotation", f"{x['id']}/{n}", description=("Description", x["id"]), readQuote=q["read"]["text"], otherQuote=q["other"]["text"],
                readQuotePassage=("Passage", q["read"]["passage"]), otherQuotePassage=("Passage", q["other"]["passage"]))
        status = add("Description", x["id"], x, ("described", x["id"]), reader=("Work", x["reader"]), other=("Work", x["other"]),
            fromStatement=[("Statement", s["statement"]) for s in x["sources"] if s["statement"]],
            passage=[("Passage", p) for s in x["sources"] for p in s["passages"]], verdict=x["verdict"],
            why=[f"{j['by']}: {j['why']}" for j in x["judged"] if j["why"] and j["role"] == "judge"],
            doubted="yes" if doubted else None,
            defendedBy=judges(x["judged"], "defender"), reviewedBy=judges(x["judged"], "reader"),
            earlierVersion=early and early["version"], earlierHolds=early and ("yes" if early["holds"] else "no"),
            earlierSays=early and early["says"], earlierBy=early and f"{early['by']} on {early['on']}, {early['how']}", note=x["note"])
        for sid in {s["statement"] for s in x["sources"]} if doubted else ():
            tell(sid, "describes_wrongly", status)
        for p in {q["read"]["passage"] for q in x["quotes"]} if doubted and status == S.CONFIRMED else ():
            wrong_there[p].append(x["other"])       # whoever reads the words themselves, which perhaps no statement of a card rests on
    for _, x in c.lines["dates"]:
        works.add(x["work"])
        want[f"date {x['status']}"] += 1
        g.add("judged", "Work", x["work"], firstPublic=x["first"], dateStatus=x["status"], dateSource=x["source"],
              dateMissing=x["missing"], heldYear=x["edition_year"])
    for _, x in c.lines["people"]:
        if "open" in x:
            add("OpenName", "-".join(sorted(x["open"])), person=[("Person", p) for p in x["open"]], why=x["why"])
        else:
            add("Person", x["id"], name=x["names"], wrote=[("Work", w) for w in x["works"]],
                basis=[f"{' and '.join(b['works'])}: {b['why']}" for b in x["basis"]])      # a reason speaks of two works

    judged, without = set(works), 0
    for rel, a, b, where in lib.citations():
        if a in judged or b in judged:
            if not where:                       # no relation without a passage (charter, point 3): a new version lost it
                without += 1
                continue
            works |= {a, b}
            passages.update(where)
            want["Citation"] += 1
            g.add("source", "Citation", rel, citing=("Work", a), cited=("Work", b), passage=[("Passage", p) for p in where])
    marks = {"questions": {x["id"]: {"theme": x["theme"], "question": x["question"], "positions": len(x["positions"])} for _, x in c.lines["questions"]}, "statements": {},
             "passages": {p: sorted(set(some)) for p, some in sorted(wrong_there.items())}}
    statements |= {f"{w}/limits/{i}" for w in limits for i, _ in enumerate(lib.card(w).get("limits") or [])}
    for sid in statements:
        s, (work, part, _) = lib.statement(sid), sid.split("/")
        where = {e["passage"] for e in s["evidence"]}
        works.add(work)
        passages |= where
        g.add("source", "Statement", sid, id=sid, ofWork=("Work", work), part=part, text=s["text"], whose=s.get("whose"),
              party=s.get("party"), passage=[("Passage", p) for p in sorted(where)])
        if sid in told or sid in under:
            marks["statements"][sid] = dict(told[sid], questions=sorted(under[sid]), passages=sorted(where))
    for pid in passages:
        g.add("source", "Passage", pid, id=pid)
    for w in works:
        t = lib.works[w]
        g.add("source", "Work", w, id=w, title=t["title"], authors=t["authors"], version=lib.versions.get(w), limitsHeld=limits_held(lib, limits, w))
    g.add("source", "Library", "library", papers=sum(w["kind"] == "paper" for w in lib.works.values()))
    want.update(Work=len(works), Statement=len(statements), Passage=len(passages), Library=1)
    return g, dict(sorted(want.items())), without, marks


def counted(cfg, path):
    """The same counts, taken from the graph by a query."""
    with open(os.path.join(S.QUERIES_DIR, "counts.rq"), encoding="utf-8") as f:
        rows = run_arq(cfg, path, f.read().replace("$B$", cfg.base))
    return dict(sorted((value(r["what"]), value(r["n"])) for r in rows))


def export(cfg, judged, out, ledger=S.LEDGER, cards=S.CARDS):
    """(what was refused, the counts); the graph is put in its place only when nothing was refused and the counts agree"""
    if not out.endswith(".nq"):
        raise ValueError("the graph is a file whose name ends with .nq")
    c = Check(S.load(judged), S.Library(ledger, cards))
    try:
        g, want, without, marks = build(cfg, c) if not c.refused else [None] * 4
    finally:
        c.lib.con.close()
    if c.refused:
        return c.refused, None
    part = out[:-3] + ".part.nq"                # arq knows the form of a file by its ending
    told, marked = out[:-3] + ".part.counts.json", out[:-3] + ".part.marks.json"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)       # a place that came from a backup has none yet
    try:
        with open(part, "w", encoding="utf-8", newline="\n") as f:
            f.write(rdf.sorted_nquads(g.quads))
        have = counted(cfg, part)
        wrong = [f"{k}: {want.get(k, 0)} in the files, {have.get(k, 0)} in the graph"
                 for k in sorted(want.keys() | have.keys()) if want.get(k, 0) != have.get(k, 0)]
        if wrong:
            return wrong, None
        counts = {"counts": have, "to_judge_again": len(c.again), "citations_left_out_for_want_of_a_passage": without,
                  "statements_in_the_graph": len(g.quads)}
        with open(told, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(counts, indent=1) + "\n")
        with open(marked, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(marks, ensure_ascii=False, sort_keys=True) + "\n")
        os.replace(part, out)
        os.replace(told, out[:-3] + ".counts.json")         # ask.py holds the graph against it
        os.replace(marked, out[:-3] + ".marks.json")
    finally:
        for path in (part, told, marked):
            if os.path.exists(path):
                os.remove(path)
    return [], counts


def main(argv=None):
    ap = S.options(__doc__, judged=S.JUDGED, ledger=S.LEDGER, cards=S.CARDS)
    ap.add_argument("--out", required=True, metavar="FILE.nq")
    a = ap.parse_args(argv)
    refused, counts = export(config.load(), a.judged, a.out, a.ledger, a.cards)
    for x in refused:
        print("refused:", x)
    print(json.dumps(counts, indent=1) if counts else "nothing was written")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
