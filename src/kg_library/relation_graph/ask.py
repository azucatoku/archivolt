"""The questions N1 to N8, each answered from one query (queries/N1.rq ...) over the graph.

  python3 -m relation_graph.ask N1 --statement W.../points/3        python3 -m relation_graph.ask N5 --work W...
  N1 --statement | N2 --theme or --work | N3 --question | N4, N5, N6, N8 --work | N7 --question or --statement
  [--graph FILE.nq] [--json] [--all: with N6 the citations, with N8 every description that is not confirmed]

What is not confirmed stands under its own heading and is no ground for an answer. Exit 0 found or nothing found, 1 an
argument that cannot be, 2 the query did not run, or the graph is not whole."""

import json
import os
import re
import sys

from okg import config, rdf
from okg.arq import run_arq, value
from relate.kinds import KINDS
from relate.months import arxiv_version
from relation_graph import store as S

TAKES = {"N1": ("statement",), "N2": ("theme", "work"), "N3": ("question",), "N4": ("work",), "N5": ("work",),
         "N6": ("work",), "N7": ("question", "statement"), "N8": ("work",)}
ARGS = ("statement", "work", "theme", "question")
ASKS = {"N1": "Can this statement be passed on as it stands?",
        "N2": "Which questions have answers that disagree, and what does each position rest on?",
        "N3": "How has the answer to this question moved over time?",
        "N4": "How did this method do when measured by a party other than its makers?",
        "N5": "What does this work say it did not do: who has done it since, and what is still open?",
        "N6": "Where does this method, data or measure come from, and who has taken it up?",
        "N7": "Do these results share authors, data or measures?",
        "N8": "Has another work described this work wrongly?"}
NOTHING = "not found in what was read"
# what N1 tells of a statement, in this order; the marks (export.py) count the same things by these names
SAYS = {"describes_wrongly": "A passage it rests on describes another work wrongly", "goes_against": "Goes against it", "narrows": "Narrows it",
        "supports": "Supports it", "questions_measure": "Questions its measure", "fills_gap": "Fills a gap it names",
        "misdescribes": "Describes it wrongly", "itself": "It goes against or supports another statement itself"}


class Refused(Exception):
    pass


class Row(dict):
    """One thing found: each variable of the query with its values, sorted; ``row["x"]`` is the first value or None."""

    def __getitem__(self, name):
        v = self.get(name)
        return v[0] if v else None

    def all(self, name):
        return self.get(name) or []


# ---- the query -----------------------------------------------------------

def query_text(cfg, name, args):
    def file(n):
        with open(os.path.join(S.QUERIES_DIR, n), encoding="utf-8") as f:
            return f.read()
    text = re.sub(r"#include (\w+\.rqi)", lambda m: "\n" + file(m[1]), file(name + ".rq"))
    values = {"B": cfg.base, **{a.upper(): rdf.literal(args.get(a) or "") for a in ARGS}}    # "" is no id: it finds nothing
    return re.sub(r"\$(B|%s)\$" % "|".join(a.upper() for a in ARGS), lambda m: values[m[1]], text)


def known(cfg, graph):
    """The works, questions and themes the graph names, to tell a wrong id from an answer that finds nothing. A graph with
    other than the lines it was made with raises: cut off between two lines it is still good N-Quads, and would find nothing."""
    out, held = {"work": set(), "question": set(), "theme": set()}, 0
    ident, theme = S.term(cfg, "id"), S.term(cfg, "theme")
    kinds = {f"<{cfg.base}id/source/": "work", f"<{cfg.base}id/question/": "question"}
    with open(graph, encoding="utf-8") as f:
        for held, line in enumerate(f, 1):
            kind = next((k for start, k in kinds.items() if line.startswith(start)), None)
            if kind and (ident in line or theme in line):
                _, p, o, _ = rdf.parse_line(line)
                if p in (ident, theme):
                    out["theme" if p == theme else kind].add(rdf.literal_parts(o)[0])
    with open(graph[:-3] + ".counts.json", encoding="utf-8") as f:
        made = json.load(f)["statements_in_the_graph"]
    if held != made:
        raise RuntimeError(f"{graph} is not whole: it has {held} lines and was made with {made}; python3 library/use.py makes it again")
    return out


def fetch(cfg, graph, name, args):
    """[Row]: the bindings of the query put together by what they are about"""
    rows = {}
    for b in run_arq(cfg, graph, query_text(cfg, name, args)):
        r = rows.setdefault(tuple(b.get(k) for k in ("row", "n", "w", "x")), {})
        for k, term in b.items():
            if not rdf.is_iri(term):
                r.setdefault(k, set()).add(value(term))
    return [Row({k: sorted(v) for k, v in r.items()}) for r in rows.values()]


# ---- pieces of the text --------------------------------------------------

def later(r):
    """What shows that the text we hold is a later version than the one that came out first, or None."""
    v = arxiv_version(r["version"])
    if v and v > 1:
        return f"arXiv v{v}"
    return f"of {r['held']}" if r["held"] and r["month"] and r["held"] > int(r["month"][:4]) else None


def month(r):
    if not r["month"]:
        return "date not confirmed"
    late = f"; the text held is {later(r)}" if later(r) else ""
    return r["month"] + ("" if r["date_status"] == S.CONFIRMED else ", month not confirmed") + late


def by_month(r):
    """What has no confirmed month comes last."""
    return (r["date_status"] != S.CONFIRMED, r["month"] or "", r["work"], r["id"] or "")


def work(r, result=False):
    """A work with its month; ``result`` where a result is set in time, which a later version may have brought."""
    late = ", month of the result not confirmed" if result and later(r) else ""
    return f"{r['work']}  {r['title']} ({month(r)}{late})"


def passages(r, whose="passages", which="passage"):
    def place(p):
        return p.split("#")[0], int(p.split("#")[1])
    return f"{whose}: " + ", ".join(sorted(r.all(which), key=place))


def reported(r):
    return f" (reported from {r['party'] or 'others'}, not its own)" if r["whose"] == "reported" else ""


def relation(r, own="READ", about=True, result=False):
    """The lines that tell one relation; ``about`` False where the statement of the other work was printed already."""
    out = [f"- {' or '.join(r.all('kind'))}: {work(r, result)}"]
    if r["missing"]:
        out.append("  missing: " + r["missing"])
    out.append("  how: " + r["how"] + (f" (written for '{r['proposed']}')" if [r["proposed"]] != r.all("kind") else ""))
    if r["task"]:
        out.append(f"  set side by side: task {r['task']}, data {r['data']}, measure {r['measure']}")
    if r["from"]:
        out.append(f"  {own} says [{r['from']}]: {r['from_text']}")
    if r["to"] and about:
        out += [f"  about [{r['to']}]: {r['to_text']}", "  " + passages(r, "passages of what it is about", "to_passage")]
    return out + [f"  {passages(r, 'passages of ' + own)}  ({r['id']})"]


def description(r, quotations, original):
    """The lines that tell what a work says of ``original`` and what was found when it was held against its text."""
    out = [f"  told on READ's card in {', '.join(r.all('from'))}: {' / '.join(r.all('from_text'))}"] if r["from"] else []
    out += ["  missing: " + r["missing"]] if r["missing"] else []
    for q in sorted((q for q in quotations if q["id"] == r["id"]), key=lambda q: (q["read_quote_passage"], q["other_quote"])):
        out += [f"  {who} [{q[name + '_passage']}]: \"{' '.join(q[name].split())}\""
                for name, who in (("read_quote", "READ's words"), ("other_quote", "the original's words"))]
    out += ["  " + w for w in r.all("why")] + (["  note: " + r["note"]] if r["note"] else [])
    if r["earlier"]:
        out.append(f"  IT {'HOLDS' if r['earlier_holds'] == 'yes' else 'DOES NOT HOLD'} AGAINST THE EARLIER VERSION: "
                   f"{r['earlier']}: {r['earlier_says']} (read by {r['earlier_by']})")
    elif later(original) or not original["month"]:
        out.append("  READ MAY HAVE READ AN EARLIER VERSION, with other words or numbers")
    return out + [f"  {passages(r, 'passages of READ')}  ({r['id']})"]


def part(title, rows, show=relation, none=None):
    """A heading with its confirmed rows; ``none`` is said when there are none."""
    rows = sorted((r for r in rows if r["status"] in (None, S.CONFIRMED)), key=by_month)
    if not rows and none is None:
        return []
    return ["", f"{title} ({len(rows)})"] + ([x for r in rows for x in show(r)] if rows else ["  " + none])


def open_part(rows, show=relation):
    rows = sorted((r for r in rows if r["status"] == S.NOT_CONFIRMED), key=by_month)
    return ["", f"NOT CONFIRMED, no ground for an answer ({len(rows)})"] + [x for r in rows for x in show(r)] if rows else []


# ---- the eight answers ---------------------------------------------------
# each takes rows(kind of row) and the arguments, and gives the lines of its text

def n1(rows, args):
    asked = rows("asked")
    out = [work(asked[0]), f"  [{args['statement']}]{reported(asked[0])} {asked[0]['text']}", "  " + passages(asked[0])] if asked else \
        [f"{args['statement']}: no judged line names this statement, so the graph does not hold its words; the card does."]
    to, back, told = rows("to it"), rows("from it"), rows("description")

    def wrong(r):
        return [f"- of {work(r)}"] + (description(r, rows("quotation"), r) if r["row"] == "description" else relation(r, "it")[1:])
    out += part(SAYS["describes_wrongly"].upper() + ": not to be passed on without what the original says", told, wrong)
    for kind in (k for k in SAYS if k in KINDS):
        out += part(SAYS[kind], [r for r in to if r["kind"] == kind], lambda r: relation(r, about=False))
    out += part(SAYS["itself"], back, lambda r: relation(r, "it"))
    if not any(r["status"] == S.CONFIRMED for r in to + back):
        out += ["", f"Nothing that supports it, goes against it or narrows it: {NOTHING}."]

    def show(r):
        if r["row"] in ("to it", "from it"):
            return relation(r, "READ" if r["row"] == "to it" else "it")
        head, *rest = wrong(r)
        return ["- perhaps a wrong description " + head[2:]] + rest
    return out + open_part(to + back + told + rows("first look only"), show)


def placed(r, place="", result=False):
    """The lines that tell one statement under a position."""
    return [f"    - {place}{work(r, result)}", f"      [{r['statement']}]{reported(r)} {r['text']}", "      " + passages(r)] + \
        ([f"      missing: {r['missing']}"] if r["missing"] else [])


def positions(found, order):
    """Each question with its positions, and their statements under the position or by month. Answers disagree only where
    two positions have a confirmed statement each; the other questions come last, under a heading that says so."""
    contested, single, asks, dated = [], [], {}, order == "month"
    for r in found:
        asks.setdefault((r["theme"], r["asks"], r["question"]), []).append(r)
    for (theme, words, ident), q in sorted(asks.items()):
        sure = sorted((r for r in q if r["status"] == S.CONFIRMED), key=by_month)
        rest = sorted((r for r in q if r["status"] != S.CONFIRMED), key=by_month)
        out = ["", f"{ident}  {words}", f"  theme {theme}; {len(sure)} of {len(q)} statements confirmed under their position"]
        heads = sorted({r["number"]: f"{r['position']}\n    found when: {r['holds_when']}" for r in q}.items())
        held = {r["number"] for r in sure}
        for n, head in heads:
            if n in held:
                out += [f"  Position {n}: {head}"] + [x for r in sure if r["number"] == n and not dated for x in placed(r)]
        if dated:
            out += ["", "  By the month of the work"] + [x for r in sure for x in placed(r, f"position {r['number']}: ", True)]
        if len(held) < len(heads):
            out.append("  POSITION NOT CONFIRMED: no statement is confirmed under it")
            out += [f"  Position {n}? {head}" for n, head in heads if n not in held]
        if rest:
            out += [f"  NOT CONFIRMED, no ground for an answer ({len(rest)})"]
            out += [x for r in rest for x in placed(r, f"position {r['number']}? ", dated)]
        (contested if len(held) > 1 else single).extend(out)
    if single:
        single = ["", "NOT CONFIRMED THAT ANSWERS DISAGREE: fewer than two positions have a confirmed statement"] + single
    return (contested + single)[1:]


def n2(rows, args):
    return positions(rows("placing"), "position") or [f"No contested question: {NOTHING}."]


def n3(rows, args):
    def show(r):
        head, *rest = relation(r, result=True)
        return [head] + (["  not confirmed: that both ends stand under this question"] if r["in_place"] != "true" else []) + rest
    found = rows("relation")
    sure = [r for r in found if r["status"] == S.CONFIRMED and r["in_place"] == "true"]
    rest = [Row(r, status=[S.NOT_CONFIRMED]) for r in found if r not in sure]
    return positions(rows("placing"), "month") + part(
        "How these works bear on these statements, by month: what is new in data, measure or method", sure, show, NOTHING) + \
        open_part(rest, show)


def joined(r, a, b):
    """Why one person wrote both works: the reason that joins the two, or the reasons that lead from one to the other."""
    ways, seen = [(a, [])], {a}
    for at, way in ways:                        # grows while it is walked; the shortest way comes first
        for x in r.all("basis"):
            one, two, why = re.split(" and |: ", x, maxsplit=2)
            to = two if one == at else one if two == at else None
            if to == b:
                return "; ".join(way + [x]) if way else why
            if to and to not in seen:
                seen.add(to)
                ways.append((to, way + [x]))
    return "; ".join(r.all("basis"))


def n4(rows, args):
    makers, found = rows("asked")[0], rows("measures")
    shared, names = {}, {}
    for kind, into in (("shared author", shared), ("same name", names)):
        for r in rows(kind):
            why = joined(r, makers["work"], r["work"]) if into is shared else "; ".join(r.all("basis"))
            into.setdefault(r["work"], []).append(f"{' / '.join(r.all('name'))} ({why})")

    def show(r):
        if r["work"] in shared:
            who = "SHARES AN AUTHOR WITH THE MAKERS: " + ", ".join(sorted(shared[r["work"]]))
        elif "true" != r["compared"] or "true" != makers["compared"]:
            who = "whether an author is shared: not confirmed, the authors of one of the two are not known"
        else:
            who = "no author shared with the makers, as far as the authors were matched"
        more = [f"  the same name on both, not confirmed as one person: {', '.join(sorted(names[r['work']]))}"] \
            if r["work"] in names else []
        head, *rest = relation(r)
        return [head, f"  by {r['authors']}", "  " + who] + more + rest
    return [work(makers), f"  made by {makers['authors']}"] + part("Measured by", found, show, NOTHING) + open_part(found, show)


def came(filler, asked):
    """What the months say of a filler and the work whose gap it fills; None when it came later."""
    if S.CONFIRMED != filler["date_status"] or S.CONFIRMED != asked["date_status"]:
        return "which of the two came first is not confirmed"
    if filler["month"] == asked["month"]:
        return "both came out in the same month"
    return "EARLIER: it came out before the work asked about" if filler["month"] < asked["month"] else None


def n5(rows, args):
    asked, limits, found = rows("asked")[0], rows("limit"), rows("filler")
    sure = sorted((r for r in found if r["status"] == S.CONFIRMED), key=by_month)

    def show(r):
        head, *rest = relation(r, about=False)
        when = [f"  {came(r, asked)}"] if came(r, asked) else []
        return ["  " + x for x in [head] + when + rest]

    def gap(sid, text, own=""):
        by = [r for r in sure if r["to"] == sid]
        since = [r for r in by if not came(r, asked)]        # what may have come first has not filled it since
        return [f"- [{sid}]{own} {text}"] + ([] if since else [f"  filled since: {NOTHING}"]) + [x for r in by for x in show(r)]
    out = [work(asked), "", f"Limits its card states ({len(limits)})"]
    if asked["limits_held"] == "no card":
        out.append("  not known: the text that is held now has no card; read the text")
    elif asked["limits_held"] != "yes":
        out.append("  the graph does not hold them: its card lay beside no work that was read whole; read the card")
    elif not limits:
        out.append("  none")
    for r in sorted(limits, key=lambda r: int(r["id"].split("/")[2])):
        out += gap(r["id"], r["text"], reported(r))
    others = sorted({(r["to"], r["to_text"]) for r in sure} - {(r["id"], r["text"]) for r in limits})
    if others:
        out += ["", f"Gaps found under another statement of its card ({len(others)})"] + [x for g in others for x in gap(*g)]
    return out + open_part(found, lambda r: show(r) + [f"    about [{r['to']}]: {r['to_text']}"])


def n6(rows, args):
    asked, uses = rows("asked")[0], rows("takes from") + rows("taken up by")
    out = [work(asked)]
    out += part("What it takes over", rows("takes from"), none=NOTHING if any(r["was_read"] for r in rows("read")) else "not known: this work was not read whole")
    out += part("Who takes over from it", rows("taken up by"), none=NOTHING) + open_part(uses)
    out += ["", "Citations without such a confirmed relation (what was cited for is not judged)"]
    for kind in ("cites", "cited by"):
        found = sorted(rows(kind), key=by_month)
        out.append(f"  {kind} {len(found)}" + ("" if args["all"] or not found else " (--all lists them)"))
        out += [f"  - {work(r)}; {passages(r, 'passages of the citing work')}" for r in found] if args["all"] else []
    return out


def n7(rows, args):
    behind = sorted(rows("behind"), key=by_month)
    read = {r["work"] for r in rows("behind, read")}
    if len(behind) < 2:
        return [f"- {work(r)}" for r in behind] + ["", f"Fewer than two works stand behind this; a second result: {NOTHING}."]
    out = [f"The works behind ({len(behind)}; confirmed statements and results only)"]
    out += [f"- {work(r)}{'' if r['work'] in read else '; not read whole: what it uses and measures is not known'}"
            f"{'' if r['compared'] == 'true' else '; authors not known'}" for r in behind]
    names = [r["work"] for r in behind]
    for a, b in ((a, b) for i, a in enumerate(names) for b in names[i + 1:]):
        sure, near, rest = [], [], []
        for r in sorted((r for r in rows() if {r["work"], r["other_work"]} == {a, b}), key=lambda r: (r["row"], r["id"])):
            kind, what = r["row"], f"{r['id']}  {r['thing_title']}"
            if kind in ("shared author", "same name"):
                what = f"{' / '.join(r.all('name'))} ({joined(r, a, b) if kind == 'shared author' else '; '.join(r.all('basis'))})"
            elif kind.startswith("one "):
                what = f"{r['reader']} {kind[4:]} the other: {r['how']} {passages(r, 'its passages')}"
            elif kind == "set side by side":
                same = " and ".join(k for k in ("data", "measure") if r[k] == "same")
                alike = " and ".join(f"{r[k]} {k}" for k in ("data", "measure") if r[k] in ("same", "close"))
                what = f"{alike}, by the word of the model that read them ({r['id']}, {' or '.join(r.all('kind'))}): {r['how']}\n" \
                       f"    {passages(r, 'passages of ' + r['reader'])}; {passages(r, 'of the other', 'to_passage')}"
            open_ = kind == "same name" or S.NOT_CONFIRMED in (r["both"], r["status"])
            # close is not shared: such a line does not take the place of "nothing shared"
            (rest if open_ else near if kind == "set side by side" and not same else sure).append(f"  {kind}{', NOT CONFIRMED' if open_ else ''}: {what}")
        out += ["", f"{a} and {b}"] + (sure or [f"  nothing shared: {NOTHING}"]) + near + rest
    return out


def n8(rows, args):
    asked, found = rows("asked")[0], rows("description") + rows("first look only")
    sure = [r for r in found if r["status"] == S.CONFIRMED]
    wrong, right = ([r for r in sure if r["verdict"] == v] for v in ("wrong", "right"))

    # by default only those that somebody called wrong; the others are counted
    rest = [r for r in found if r["status"] != S.CONFIRMED]
    hidden = 0 if args["all"] else sum(not r["doubted"] for r in rest)
    rest = [r for r in rest if args["all"] or r["doubted"]]

    def show(r):
        if r["row"] == "first look only":
            return relation(r)
        return [f"- {work(r)}"] + description(r, rows("quotation"), asked)
    version = [f"  held against the text in the library, which prints as its version: {' '.join((asked['version'] or 'nothing').split())}",
               f"  year in the index: {asked['held'] or 'not known'}; first public: {month(asked)}"]
    more = sorted({f"{who}, {what}" for r in wrong for k, what in (("defender", "asked to defend READ, found no fair reading"),
                                                                 ("reviewer", "reading it in context, agreed")) for who in r.all(k)})
    return [work(asked)] + version + [f"  {len(found)} descriptions of it judged: {len(wrong)} confirmed as wrong, {len(right)} "
            f"confirmed as right, {len(found) - len(sure)} not confirmed"] + \
        part("Wrongly described", wrong, show, NOTHING) + (["  beside the two judges: " + "; ".join(more)] if more else []) + \
        open_part(rest, show) + ([f"  and {hidden} on which no judge said wrong (--all lists them)"] if hidden else [])


ANSWER = {"N1": n1, "N2": n2, "N3": n3, "N4": n4, "N5": n5, "N6": n6, "N7": n7, "N8": n8}


def rests_on(rows, about):
    """What every answer rests on: how much was read, whether the work asked about was, and who judged."""
    read = next((r for r in rows if r["row"] == "read"), Row())
    out = {"papers_in_the_library": read["papers"] or 0, "read_whole": read["read_whole"] or 0,
           "judges": sorted({j for r in rows for j in r.all("judge")})}
    if about:
        out.update(work=about, was_read_whole=bool(read["was_read"]), lay_beside=read["lay_beside"] or 0)
    return out


def rests_on_text(b):
    out = ["", "WHAT THIS RESTS ON", f"{b['read_whole']} of the library's {b['papers_in_the_library']} papers were read whole, "
           "each beside the cards of a few others; relations were looked for only there."]
    if "work" in b:
        out.append(f"{b['work']} was {'' if b['was_read_whole'] else 'not '}read whole; its card lay beside {b['lay_beside']} of them.")
    if b["judges"]:
        one_firm = len(b["judges"]) > 1 and len({j.partition(" (")[2] for j in b["judges"]}) == 1
        out.append(f"Judged by {' and '.join(b['judges'])}, neither seeing the other's answer"
                   f"{'; they are models of one company' if one_firm else ''}. They confirmed the kind, the position or the "
                   "verdict; 'how', 'set side by side' and 'found when' are one model's words.")
    return out + ["A month is that of a work's first appearance; a result may have come in with a later version.",
                  "Nothing found means not found in what was read; it does not mean absent.",
                  "Open the passages before passing anything on: python3 lib.py read 'E...#n' (in the library)."]


def ask(cfg, graph, name, statement=None, work=None, theme=None, question=None, all=False):
    """(the answer as an object, the answer as text)"""
    args = {"statement": statement, "work": work, "theme": theme, "question": question}
    if name not in TAKES:
        raise Refused(f"no question {name!r}; the questions are {', '.join(TAKES)}")
    given = [k for k, v in args.items() if v is not None]
    if len(given) != 1 or given[0] not in TAKES[name]:
        raise Refused(f"{name} takes --{' or --'.join(TAKES[name])}, and nothing else")
    if all and name not in ("N6", "N8"):
        raise Refused("--all goes with N6 and N8")
    ids, what, target = known(cfg, graph), given[0], args[given[0]]
    if what == "statement":
        m = S.SID.fullmatch(target)
        if not m or m[1] not in ids["work"]:
            raise Refused(f"{target!r} is no statement of a work in the graph; one looks like W1a2b3c4d5e6f/points/3")
    elif target not in ids[what]:
        raise Refused(f"no {what} {target!r} in the graph" + (f"; it has {', '.join(sorted(ids[what]))}" if len(ids[what]) < 40 else ""))
    about = work or (statement or "").split("/")[0]
    rows = fetch(cfg, graph, name, dict(args, work=about))
    basis, rows_of_it = rests_on(rows, about), [r for r in rows if r["row"] not in ("read", "behind, read")]
    found = [r for r in rows_of_it if r["row"] not in ("asked", "behind")]
    answer = {"question": name, "asked": {what: target}, "outcome": "found" if found else "nothing found",
              "rows": sorted((dict(r) for r in rows_of_it), key=lambda r: json.dumps(r, sort_keys=True)),
              "rests_on": basis}
    if name == "N5":                            # a limit found is an answer; whether anyone filled it since is another matter
        asked = next(r for r in rows if r["row"] == "asked")
        answer["filled_since"] = sum(r["row"] == "filler" and r["status"] == S.CONFIRMED and not came(r, asked) for r in rows)
    lines = ANSWER[name](lambda kind=None: [r for r in rows if kind in (None, r["row"])], dict(args, all=all))
    return answer, "\n".join([f"{name}  {ASKS[name]}", ""] + lines + rests_on_text(basis)) + "\n"


def main(argv=None):
    ap = S.options(__doc__, graph=S.GRAPH, **dict.fromkeys(ARGS))
    ap.add_argument("name", metavar="N1..N8")
    ap.add_argument("--all", action="store_true", help="N6: list the citations; N8: every description that is not confirmed")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        answer, text = ask(config.load(), a.graph, a.name, a.statement, a.work, a.theme, a.question, a.all)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, config.ConfigError) as e:         # ValueError: a file that is no text, or no JSON
        print(f"the question could not be asked: {e}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write((json.dumps(answer, ensure_ascii=False, indent=1) + "\n" if a.json else text).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
