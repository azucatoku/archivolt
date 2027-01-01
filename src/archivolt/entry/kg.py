"""The entry: one way in to the library and the relation graph, for a model that works on somebody's question.

  kg                          what the library holds (its ABOUT.md, where there is one), and how to go about it (GUIDE.md)
  kg find WORDS... [--work W...] [--limit N] [--phrase]
  kg read ID...               both as library/lib.py does, and one line more under a statement or a passage of which the graph knows something;
                              at the end, for a page of a tool, how old it is: what came out since by the last look (intake/look.py)
  kg ask                      the questions on which works were held against each other, and what N1 to N8 take
  kg ask N1..N8 ID [--all]    relation_graph/ask.py
  kg note FILE                one use more in store/used/uses.jsonl (-: from standard input); without a file the form
  kg report WORDS... [--at ID] one thing that is wrong, or wished for (--wish), in store/used/reports.jsonl (WORDS -: from standard input)

It finds and shows; what matters and what is right is for the reader to judge. The marks come from relation_graph/export.py."""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.dont_write_bytecode = True                  # the library is never written to
from intake.watch import Watch
from relation_graph import ask as A
from relation_graph import store as S

LIBRARY = os.path.dirname(os.path.dirname(S.LEDGER))
MARKS = S.GRAPH[:-3] + ".marks.json"
USED = os.path.join(os.path.dirname(S.JUDGED), "used")
TOOLS = os.path.join(S.DATA, "records", "00_Master_Index", "tools.json")
IDS = {"statement": "W.../points/3", "work": "W...", "question": "Q...", "theme": "THEME"}

# the form of a note, which is also its rule: every field is there and of this sort, and only what says so may be empty or null
FORM = {"question": "what was asked", "project": "the project it was asked for, or null", "by": "the model that answered",
        "answer": "in a few sentences, or where it stands", "rests_on": ["E1a2b3c4d5e6f#12", "W1a2b3c4d5e6f/points/3"],
        "against": ["the same sort of ids: what speaks against the answer"],
        "graph": {"asked": ["N1 W1a2b3c4d5e6f/points/3"], "only_there": "what it told that the search had not shown, or empty",
                  "changed": "better, worse or no", "how": "how it changed the answer, or empty"},
        "faults": [{"place": "id of the passage, statement, work, relation (J...) or question", "what": "what is wrong there"}],
        "missing": "what the library did not hold, or empty"}


def marks():
    """what the graph knows of statements, and its questions. It lies beside the library that it was made with (library/use.py)"""
    with open(MARKS, encoding="utf-8") as f:
        return json.load(f)


def library(marked=False):
    """lib.py of the library in use, with the marks in its place for them"""
    spec = importlib.util.spec_from_file_location("lib_in_use", os.path.join(LIBRARY, "lib.py"))
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    if marked:
        known, wrong_there, on = (got := marks())["statements"], got["passages"], {}
        for sid, x in known.items():
            for p in x["passages"]:
                on.setdefault(p, []).append(sid)

        def line(sid):
            x = known[sid]
            says = [f"{words.lower()} ({x[k]})" for k, words in {**A.SAYS, S.NOT_CONFIRMED: "not confirmed"}.items() if k in x]
            return "; ".join([", ".join(says) + f": kg ask N1 {sid}"] * bool(says) + [f"stands under {q}: kg ask N3 {q}" for q in x["questions"]])

        def mark(ident):
            if ident in known:
                return "graph: " + line(ident)
            says = ["graph, of what rests on this: " + " | ".join(f"{sid} {line(sid)}" for sid in on[ident])] if ident in on else []
            if ident in wrong_there:
                says.append("graph: its words describe another work wrongly: " + ", ".join(f"kg ask N8 {w}" for w in wrong_there[ident]))
            return "; ".join(says)
        lib.mark = mark
    return lib


def age(lib, args):
    """under what was read: a line for each tool of which a page was among it"""
    L, tools = lib.Lib(), {}
    if os.path.isfile(TOOLS):
        with open(TOOLS, encoding="utf-8-sig") as f:
            tools = {x["relpath"] + "/": x["id"] for x in json.load(f) if x.get("relpath")}
    works = dict.fromkeys(L.work_of.get(x.split("#")[0]) or x.split("/")[0] for x in args if x[:1] in "WE")
    own, watch, said = {w: L.originals.get(L.current(w), {}).get("original") or "" for w in works}, Watch(os.path.join(S.DATA, "store")), {}
    for w, original in own.items():
        if at := [t for t in tools if original.startswith(t)]:
            said.setdefault(tools[max(at, key=len)], {}).update({f"{w}/{x[0]}": L.text(i) for i, x in L.said_as(w).items()} if L.card(w) else {})
    for tool, statements in said.items():
        line, gone = watch.line(tool), {}
        if line:
            print(f"\nage: {line}")
        for sid, y in watch.outdated(tool, statements).items():
            gone.setdefault((y["version"], y["why"]), []).append(sid)
        for (version, why), sids in gone.items():
            print(f"no longer holds in {version}: {', '.join(sids)} ({why})")


def ask(args):
    there, none = os.path.exists(S.GRAPH), (f"there is no graph beside this library ({S.GRAPH}): nothing was judged of how its works bear on each other. "
                                            "Nothing is broken; find and read do without it")
    if not args:
        if not there:
            print(none)
            return 0
        for q, x in sorted(marks()["questions"].items(), key=lambda q: (q[1]["theme"], q[1]["question"])):
            print(f"{q}  {x['theme']}  {x['positions']} positions  {x['question']}")
        print("\nWhat can be asked (THEME: the second word of a line above)")
        for name, takes in A.TAKES.items():
            print(f"kg ask {name} {' or '.join(IDS[t] for t in takes)}  {A.ASKS[name]}")
        return 0
    name, ident, *more = args + [""] * (2 - len(args))
    if name not in A.TAKES or not ident:
        sys.exit("it takes one of N1 to N8 and an id: kg ask N1 W.../points/3; `kg ask` alone shows them")
    what = "statement" if "/" in ident else {"W": "work", "Q": "question"}.get(ident[0], "theme")
    if what not in A.TAKES[name]:
        sys.exit(f"{name} takes {' or '.join(IDS[t] for t in A.TAKES[name])}, not {ident}: {A.ASKS[name]}")
    if what == "statement" and not library().Lib().has(ident):          # the graph has only those that it knows something of
        sys.exit(f"nothing has the id {ident}")
    if not there:
        sys.exit(none)
    return A.main([name, "--" + what, ident, *more])


def wrong(form, x, at=""):
    """what of a note is not as the form says"""
    if isinstance(form, dict):
        return [f"{at or 'the note'} is no object"] if not isinstance(x, dict) else \
            [f"{at}.{k}".lstrip(".") + f" is {'missing' if k in form else 'no field of the form'}" for k in sorted(form.keys() ^ x.keys())] + \
            [w for k in form if k in x for w in wrong(form[k], x[k], f"{at}.{k}".lstrip("."))]
    if isinstance(form, list):
        return [f"{at} is no list"] if not isinstance(x, list) else [w for i, y in enumerate(x) for w in wrong(form[0], y, f"{at}[{i}]")]
    fine = x.strip() or form.endswith("or empty") if isinstance(x, str) else x is None and form.endswith("or null")
    return [] if fine else [f"{at} is empty or no text"]


def stood(L, judged, ident):
    """what an id says today, and in which editions: a later one may say something else"""
    if "#" in ident:
        return {"editions": [ident.split("#")[0]], "text": L.con.execute("SELECT text FROM passage WHERE passage_id=?", (ident,)).fetchone()[0]}
    if ident in judged:
        x = judged[ident]                       # its words, and the editions of its passages and of the works it speaks of
        works = {x.get("reader"), x.get("other"), *(s.split("/")[0] for s, *_ in S.rests.statements(x) if s)} & L.now.keys()
        words = [x.get("kind") or x.get("verdict") or x["question"], x.get("how"), *(p["position"] for p in x.get("positions", ())),
                 *(j["why"] for j in x.get("judged", ()))]
        return {"editions": sorted({p.split("#")[0] for p, *_ in S.rests.passages(x)} | {L.card_edition(w) or L.current(w) for w in works}),
                "text": "; ".join(filter(None, words))}
    w = ident.split("/")[0]
    return {"editions": [L.card_edition(w) or L.current(w)], "text": L.text(L.item(ident)) if "/" in ident else L.title(w)}


def lost(L, idents):
    """(those that nothing has, the lines of the record of judgments by id); a relation, a question or a description is known by that record"""
    some, judged = [i for i in idents if not L.has(i)], {}
    if some:
        kept = S.load(S.JUDGED)
        judged = {y["id"]: y for name in ("relations", "questions", "described") for _, y in kept[name]}
    return [i for i in some if i not in judged], judged


def alone(f):
    """waits until no other command writes this file; it ends when the file is closed"""
    if os.name == "nt":
        import msvcrt
        while True:
            try:
                f.seek(1 << 30)                 # a place that no line reaches: what is locked there cannot be written
                return msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)        # it tries for ten seconds
            except OSError:
                pass
    import fcntl
    fcntl.flock(f, fcntl.LOCK_EX)


def whole(path):
    """does the last line have its end"""
    with open(path, "rb") as f:
        f.seek(-1, os.SEEK_END)
        return f.read() == b"\n"


def put(name, letter, x):
    """one line more in a file of store/used/"""
    x = {"date": time.strftime("%Y-%m-%dT%H:%M:%S"), **({"who": os.environ["KG_WHO"]} if "KG_WHO" in os.environ else {}), **x}
    x = {"id": letter + hashlib.sha256(json.dumps(x).encode()).hexdigest()[:12], **x}
    line = (json.dumps(x, ensure_ascii=False) + "\n").encode("utf-8")
    if len(line) > 300_000:
        sys.exit("refused, nothing was noted: too long")
    os.makedirs(USED, exist_ok=True)
    with open(os.path.join(USED, name), "ab", buffering=0) as f:
        alone(f)                                # two at once come one after the other
        end = f.seek(0, os.SEEK_END)
        if end and not whole(f.name):
            line = b"\n" + line                 # one before was cut off: it stays, and this one is a line of its own
        if f.write(line) != len(line):
            f.truncate(end)
            sys.exit("refused, nothing was noted: no room left on the disk")
    print(f"noted as {x['id']} in {os.path.join(USED, name)}")


def report(args):
    ap = argparse.ArgumentParser(prog="kg report", description="One thing that is wrong or wished for. It is written down with what stood there, "
                                 "for those who mend; go on with your work.")
    ap.add_argument("words", nargs="+", help="what you saw; - reads it from standard input")
    ap.add_argument("--at", action="append", default=[], metavar="ID", help="where: a passage, statement, work, relation or question, or in words: `kg find`, box, ...; may be given again")
    ap.add_argument("--asked", default="", help="the question you asked or the command you ran")
    ap.add_argument("--round", default="", help="how you went on without it")
    ap.add_argument("--wish", action="store_true", help="nothing is wrong; something is wished for")
    ap.add_argument("--project")
    ap.add_argument("--by", default="", help="the model that saw it")
    x = vars(ap.parse_args(args))
    x["what"] = (sys.stdin.read() if x["words"] == ["-"] else " ".join(x["words"])).strip()
    del x["words"]
    idents, stands = [i for i in x["at"] if re.match(r"([WE][0-9a-f]{12}|[DJQ][0-9a-f]{12})", i)], {}
    if idents:
        try:
            L = library().Lib()
            nothing, judged = lost(L, idents)
            if nothing:
                sys.exit("refused, nothing was noted: " + "; ".join(f"nothing has the id {i}" for i in nothing))
            stands = {i: stood(L, judged, i) for i in idents}
        except Exception as e:                  # a library that does not work is what most needs a report
            stands = {i: {"editions": [], "text": f"could not be looked up: {e}"} for i in idents}
    if not x["what"]:
        sys.exit("refused, nothing was noted: no words")
    put("reports.jsonl", "R", {**x, "stood": stands})


def note(args):
    if not args:
        return print(json.dumps(FORM, indent=1))
    try:
        with sys.stdin if args[0] == "-" else open(args[0], encoding="utf-8") as f:
            x = json.load(f)
    except ValueError as e:
        sys.exit(f"refused, nothing was noted: not JSON ({e})")
    bad = wrong(FORM, x)
    if not bad:
        if x["graph"]["changed"] not in ("better", "worse", "no"):
            bad.append("graph.changed is not better, worse or no")
        L, named = library().Lib(), x["rests_on"] + x["against"] + [y["place"] for y in x["faults"]]
        nothing, judged = lost(L, named)
        bad += [f"nothing has the id {i}" for i in nothing]
    if bad:
        sys.exit("refused, nothing was noted: " + "; ".join(bad))
    put("uses.jsonl", "K", {**x, "stood": {i: stood(L, judged, i) for i in named}})


def main(args):
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)                     # `kg find ... | head` ends quietly
    for f in (sys.stdin, sys.stdout, sys.stderr):
        f.reconfigure(encoding="utf-8")                                   # also where the system writes otherwise
    name = args[0] if args else ""
    try:
        if name in ("find", "read"):
            lib = library(marked=True)
            return lib.main(args) or (age(lib, args[1:]) if name == "read" else None)
        if name in ("ask", "note", "report"):
            return {"ask": ask, "note": note, "report": report}[name](args[1:])
        if name not in ("", "-h", "--help"):
            sys.exit(f"no command {name}; there are find, read, ask, note and report, and `kg` alone shows the guide")
        for page in (os.path.join(LIBRARY, "ABOUT.md"), os.path.join(HERE, "GUIDE.md")):
            if os.path.exists(page):
                with open(page, encoding="utf-8") as f:
                    print(f.read().strip() + "\n")
    except OSError as e:
        sys.exit(f"it did not work: {e}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
