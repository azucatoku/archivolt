"""A library of one's own: `kg new`, `add`, `card`, `make`. Asks no model. The cards are written by the one the person works with, by the rule that `kg card` prints.

  HOME/
    settings.json, okg.json     where things lie; okg.json names Java and Apache Jena, which only the graph needs
    records/                    the originals, as they were given
    store/                      what the library is made from: out/ (texts and ledger), cards/, judged/, originals.tsv, ABOUT.md; used/, what `note` and `report` wrote;
                                and begun.json while `add` is at work: what it has to do. When it was cut off, the next `add` or `make` ends it
    sets/TIME/                  what `kg make` made of it: library/ and graph/. Nothing in it is changed afterwards; the one before stays for who still reads in it
    made.json                   {"on": when, "version": of these programs, "set": the one in use, "from": {file of the store: its SHA-256}}"""

import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata

from cards.passages import length
from box.box import Stop, alone, held, pages_of
from package.start import ROOT, made, version, wanting

HOME = os.environ["KG_HOME"]
STORE = os.path.join(HOME, "store")
ORIGINALS = os.path.join(STORE, "originals.tsv")
SETS, MADE, BEGUN = os.path.join(HOME, "sets"), os.path.join(HOME, "made.json"), os.path.join(STORE, "begun.json")
COLUMNS = ("work", "edition", "kind", "original", "sha256", "pages", "source_url", "captured", "year", "venue", "doi", "paper_id", "how")
JUDGED = ("reads", "relations", "questions", "described", "dates", "people", "readings")
ABOUT = "# What this library holds\n\n(Write here what its texts are about, how they were chosen and what is not in it. `kg` prints this page before its guide; `kg make` takes it in.)\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def line(x):
    return " ".join(str(x or "").split())


def program(*args, home=HOME, **more):
    return subprocess.run([sys.executable, *args], cwd=ROOT, text=True, encoding="utf-8",
                          env={**os.environ, "KG_HOME": home, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}, **more)


def common():
    """cards/common.py: the working store of this library"""
    if not os.path.isfile(os.path.join(HOME, "settings.json")):
        raise Stop(wanting(HOME, None))
    sys.path.insert(0, os.path.join(ROOT, "cards"))
    import common as S
    return S


# ---- new

def new(a):
    """an empty library, whole or not at all"""
    folder, part = (os.path.abspath(a.folder), os.path.abspath(a.folder) + ".part") if a.folder else (HOME, HOME + ".part")
    if os.path.lexists(folder) and (not os.path.isdir(folder) or os.listdir(folder)):
        raise Stop(f"{folder} is not empty")
    if folder != HOME:                                              # the rest of this goes by HOME
        return program("-I", os.path.join(ROOT, "package", "start.py"), "new", *["--example"] * a.example, home=folder).returncode
    if os.path.lexists(part):
        raise Stop(f"{part} is left from a making that was cut off: look at it, and delete it first")
    write(os.path.join(part, "settings.json"), json.dumps({"root": "store", "texts": "store/out/texts", "records": "records"}, indent=1) + "\n")
    write(os.path.join(part, "okg.json"), json.dumps({"base_iri": "https://kg.invalid/", "tools": {"java": "tools/jre/bin/java" + ".exe" * (os.name == "nt"), "jena_home": "tools/jena"}}, indent=1) + "\n")
    for x in ("records", "sets", "store/cards", "store/out/texts"):
        os.makedirs(os.path.join(part, x))
    for x in ("ties.jsonl", "labels.jsonl", *(f"judged/{x}.jsonl" for x in JUDGED)):
        write(os.path.join(part, "store", x), "")
    write(os.path.join(part, "store", "originals.tsv"), "\t".join(COLUMNS) + "\n")
    write(os.path.join(part, "store", "ABOUT.md"), ABOUT)
    r = program("-I", os.path.join(ROOT, "ledger", "ledger.py"), "init", "--out", os.path.join(part, "store", "out"), capture_output=True)
    if r.returncode:
        raise Stop(f"the store could not be made in {part}: {line(r.stderr)}")
    if os.path.isdir(folder):
        os.rmdir(folder)
    os.rename(part, folder)
    if a.example:
        here = os.path.join(ROOT, "package", "example")
        shutil.copyfile(os.path.join(here, "ABOUT.md"), os.path.join(STORE, "ABOUT.md"))
        with open(os.path.join(here, "list.json"), encoding="utf-8") as f:
            for x in json.load(f):
                add(arguments(["add", os.path.join(here, x["file"]), "--new", *x["with"]]))
        for path in sorted(glob.glob(os.path.join(here, "cards", "*.json"))):
            card(arguments(["card", path]))
        make(arguments(["make"]))
    print(f"{HOME} is ready: `kg find`, `kg` for the guide" if a.example else
          f"{HOME} is ready. Say in {os.path.join(STORE, 'ABOUT.md')} what it is for; then `kg add FILE --title T`, and `kg make`")
    if os.path.normcase(HOME) != os.path.normcase(os.path.expanduser(os.path.join("~", "kg"))):
        print(f"set the variable KG_HOME to {HOME}, so that `kg` finds it" + ", only for as long as you try it: every `kg` looks there then" * a.example)


# ---- add

def text_of(path, data):
    """the words of a file that holds `data`, with a line `[page N]` before each page of a PDF"""
    end = os.path.splitext(path)[1].lower()
    if end not in (".txt", ".md", ".pdf"):
        raise Stop(f"{path}: it takes .txt, .md and .pdf. Save the words of another file as .txt first, and say with --from where they came from")
    if end != ".pdf":
        try:
            text = data.decode("utf-8-sig").replace("\r\n", "\n")
        except ValueError:
            text = "\0"
        if "\0" in text:
            raise Stop(f"{path} is no UTF-8: save it as UTF-8 first")
        return text
    try:
        pages = pages_of(path, data)
    except ImportError:
        raise Stop("a PDF needs PyMuPDF, which has a licence of its own (AGPL-3.0): install this program again with `--with pymupdf`, or save the words of the PDF as .txt, with a line [page N] before each page")
    if thin := [n for n, words in pages.items() if len(words.split()) < 10]:
        print(f"hardly any text on page {', '.join(thin)}: a picture, perhaps. What stands there is not found")
    return "".join(f"[page {n}]\n{words.rstrip()}\n\n" for n, words in pages.items())


def shown_by(S, e, words):
    """the first passage of an edition that holds these words, or `not confirmed`"""
    return next((p["passage_id"] for p in S.rows(f"SELECT * FROM passage WHERE edition_id='{e}' ORDER BY seq") if S.low(words) in S.low(p["text"])), S.NC)


def add(a):
    """A text, its original and where it came from go into the store. The same file once more corrects what was said of it"""
    S = common()
    if not os.path.isfile(a.file):
        raise Stop(f"there is no such file: {a.file}")
    data = held(a.file)                                             # read once: the digest, the words and the original are of the same bytes
    text, digest = text_of(a.file, data), hashlib.sha256(data).hexdigest()
    with alone(HOME):
        end_begun(S)
        works, editions = ({x[k]: x for x in S.rows(f"SELECT * FROM {table}_now")} for table, k in (("work", "work_id"), ("edition", "edition_id")))
        if a.version_of and a.version_of not in works:
            raise Stop(f"there is no work {a.version_of} here")
        with tempfile.TemporaryDirectory() as t:                    # looked at from elsewhere: nothing of it is in the store before it is taken in
            code, out, err = S.ledger("ingest", "--check", write(os.path.join(t, "x.txt"), text), "--json", check=False)
        got = json.loads(out) if out.strip().startswith("{") else {"refused": err}
        if code or got["refused"]:
            raise Stop(f"{a.file} is not taken in: {line(got['refused'])}")
        one, here = got["files"][0], lambda w: f"{w} {works[w]['title']}"
        e, known = one["edition"], editions.get(one["edition"])
        w = known["work_id"] if known else a.version_of or one["work"]
        if known and (a.version_of or w) != w:
            raise Stop(f"this text is here already, as {e} of {here(w)}, and so it is no version of {a.version_of}. Nothing was changed")
        if known and (a.new or lines_of_originals()[1][e]["sha256"] != digest):
            raise Stop(f"the words of this text are here already, as {e} of {here(w)}, which came from {lines_of_originals()[1][e]['original']}. Nothing was changed")
        if known and known["status"] != "current":
            raise Stop(f"this text is here already, as {e}, an earlier version of {here(w)}. Nothing was changed")
        if not known and not one["passages"]:
            raise Stop(f"{a.file}: there is no text in it")
        kind = works[w]["kind"] if w in works else a.kind or "paper"
        if a.kind not in (None, kind):
            raise Stop(f"{here(w)} is a {kind}, and so are its versions. Nothing was changed")
        like = {x["work"]: x["why"] for x in got["candidates"] if any(y["status"] == "current" for y in x["compared"])}
        if like and not (known or a.version_of or a.new):
            raise Stop("it is like a text that is here: " + "; ".join(f"{here(x)} ({', '.join(why)})" for x, why in like.items()) +
                       ". Look at both. A newer version of it: the same command with `--version-of W...`; another work: with `--new`. Nothing was taken in")
        if not (known or a.title or a.version_of):
            raise Stop("give its title: --title \"...\"")
        todo = {"work": w, "edition": e, "text": None, "replaces": [], "said": {"title": line(a.title), "authors": line(a.authors), "label": line(a.label)},
                "original": {**({"source_url": line(a.where), "captured": str(datetime.date.today())} if a.where else {}), **({"year": line(a.year)} if a.year else {})}}
        if not known:
            stem, end = os.path.splitext(os.path.basename(a.file))
            name = f"{re.sub(r'[^\w.-]+', '_', unicodedata.normalize('NFC', stem)).strip('._-')[:60]}_{digest[:12]}"
            todo["text"] = f"out/texts/{'papers' if kind == 'paper' else 'tools'}/{name}_{e}.txt"              # of one original another program may read other words
            todo["original"].update(kind=kind, original=name + end.lower(), sha256=digest, how="given with kg add")
            todo["replaces"] = [x for x, y in editions.items() if y["work_id"] == w and y["status"] == "current"]
            write(os.path.join(STORE, todo["text"]), text)          # known to nobody until the ledger has it
            path = os.path.join(HOME, "records", name + end.lower())
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
        S.save(BEGUN, todo)
        end_begun(S)
        title = next(x["title"] for x in S.rows("SELECT * FROM work_now") if x["work_id"] == w)
    print(f"{w} {title}, edition {e}: " + ("was here already, and what was said of it now is written down" if known else f"taken in") +
          "; `kg make` puts all in use" + ("" if known else f". A card, if it is worth one: `kg card`, `kg card {w}`"))


def lines_of_originals():
    """the names of the columns of originals.tsv, and {edition: its line}"""
    with open(ORIGINALS, encoding="utf-8") as f:
        head, *rows = [x.split("\t") for x in f.read().splitlines()]
    return head, {x["edition"]: x for x in (dict(zip(head, y)) for y in rows)}


def end_begun(S):
    """does what `add` wrote down in begun.json; what of it was done before a cut is not done again"""
    if os.path.exists(S.LG.store_path(S.OUT) + "-journal"):
        S.ledger("export")                                          # the ledger itself was cut off: this puts it back to its last whole state
    if not os.path.exists(BEGUN):
        return
    x = held_json(BEGUN)
    w, e, now = x["work"], x["edition"], lambda table, k, i: next((y for y in S.rows(f"SELECT * FROM {table}_now") if y[k] == i), None)
    if not now("edition", "edition_id", e):
        S.ledger("ingest", os.path.join(STORE, x["text"]), "--kind", x["original"]["kind"], "--work", w)
    head, lines = lines_of_originals()
    lines[e] = {**lines.get(e, {"work": w, "edition": e}), **x["original"]}
    write(ORIGINALS + ".tmp", "".join("\t".join(y) + "\n" for y in (head, *([y.get(k, "") for k in head] for y in lines.values()))))
    os.replace(ORIGINALS + ".tmp", ORIGINALS)
    for old in x["replaces"]:
        if now("edition", "edition_id", old)["status"] == "current":
            S.ledger("replace", e, "--supersedes", old)
        print(f"it takes the place of {old}" + (". Its card is of the earlier version: write it anew (`kg card`)" if os.path.exists(os.path.join(STORE, "cards", w + ".json")) else ""))
    for field, words in x["said"].items():
        what, k, i = ("edition", "edition_id", e) if field == "label" else ("work", "work_id", w)
        if words and words != now(what, k, i)[field]:
            S.ledger(what, "set", i, f"--{field}={words}", f"--{field}-evidence={shown_by(S, e, words)}")
    os.remove(BEGUN)


# ---- card

def form():
    """the forms that a card is made of, a line each, from forms.json"""
    import forms
    todo, out = ["card"], {}
    for name in todo:
        out[name] = forms.FORMS[name]
        todo += [x for x in dict.fromkeys(re.findall(r'#/\$defs/(\w+)', json.dumps(out[name]))) if x not in todo]
    return "\n".join(f"{name}: {json.dumps(x, ensure_ascii=False)}" for name, x in out.items())


def card(a):
    S = common()
    if not a.what:
        return print(f"{S.rules()}\n\n## 3. The form\n\nOne JSON object, `card` (JSON Schema; the other names are its parts):\n\n{form()}\n\n"
                     "`kg card W...` prints the text with the ids of its passages. Save the card as a file, and `kg card FILE.json` checks it and puts it in.\n"
                     "A text of a page or two needs no card: it is found and read whole. Never leave out a limit that the text states to make a card short enough; then rather no card.")
    if not a.what.lower().endswith(".json"):
        ps, cur, works = S.texts()
        if a.what not in cur:
            raise Stop(f"there is no work {a.what} here, and a card is a file whose name ends with .json")
        return print(f"work {a.what}, edition {cur[a.what]}: {works[a.what]['title']}\nall statements of its card together: at most {sum(length(p['text']) for p in ps[cur[a.what]]) // 4} characters (what_it_is and one more may be longer)\n" + "".join(f"\n== {p['passage_id']}\n{p['text'].rstrip()}\n" for p in ps[cur[a.what]]))
    try:
        work = (S.load(a.what) or {}).get("work")
    except (ValueError, AttributeError) as e:
        raise Stop(f"{a.what} is no card: {e}")
    if not re.fullmatch(r"W[0-9a-f]{12}", str(work)):
        raise Stop(f"{a.what} is no card: its `work` is {work}")
    with alone(HOME), tempfile.TemporaryDirectory() as t:
        path = shutil.copyfile(a.what, os.path.join(t, work + ".json"))
        r = program(os.path.join(ROOT, "cards", "check_cards.py"), path, capture_output=True)
        if r.returncode:
            raise Stop(f"the card was not put in:\n{r.stdout}{r.stderr[-1000:]}")
        S.save(os.path.join(STORE, "cards", work + ".json"), S.load(path))
    print(f"{work}: the card is in. `kg make` puts it in use")


# ---- make

def ended(what, r):
    if r.returncode:
        said = (r.stdout + r.stderr).strip()
        raise Stop(f"{what} was not made, and what is in use stays as it is:\n{said.splitlines()[-1] if 'Traceback' in said else said[-2000:]}")


def make(a):
    """library and graph, made in a new folder; then `made.json` names that one, and by it everybody reads from then on"""
    S = common()
    from library import state
    if a.check:
        why = wanting(HOME, made(HOME))
        some = [] if why else state.changed(made(HOME)["from"])
        print(why or (f"changed since the library was made, and not in it yet: {', '.join(some)}. `kg make` puts it in use" if some else "all is in use"))
        return bool(why or some)
    with alone(HOME):
        end_begun(S)
        if not S.rows(S.CURRENT):
            raise Stop("there is no text in it yet: `kg add FILE --title T`")
        said = {"on": time.strftime("%Y-%m-%dT%H:%M:%S"), "version": version(), "set": None, "from": state.store()}     # before it is read: what changes meanwhile shows
        last, name = (made(HOME) or {}).get("set"), time.strftime("%Y-%m-%d_%H%M%S")
        while os.path.exists(os.path.join(SETS, name)):
            name += "x"
        library, graph = (os.path.join(SETS, name, x) for x in ("library", "graph"))
        os.makedirs(graph)
        r = program(os.path.join(ROOT, "library", "make_library.py"), "build", library, capture_output=True)
        ended("the library", r)
        if any(os.path.getsize(os.path.join(STORE, "judged", x + ".jsonl")) for x in JUDGED):
            ended("the graph (okg.json says where Java and Apache Jena lie)", program("-m", "relation_graph.export", "--out", os.path.join(graph, "judged.nq"), "--ledger", os.path.join(library, "ledger", "ledger.sqlite"), capture_output=True))
        else:
            write(os.path.join(graph, "judged.marks.json"), '{"passages": {}, "questions": {}, "statements": {}}\n')
        write(MADE + ".tmp", json.dumps({**said, "set": name}, indent=1) + "\n")
        for left in range(20, -1, -1):
            try:
                os.replace(MADE + ".tmp", MADE)
                break
            except PermissionError:                                 # Windows: somebody reads it at this moment
                if not left:
                    raise
                time.sleep(0.5)
        for x in os.listdir(SETS):                                  # those of before, and what was cut off
            if x not in (name, last) and re.fullmatch(r"\d{4}-\d\d-\d\d_\d{6}x*", x):
                shutil.rmtree(os.path.join(SETS, x), ignore_errors=True)
    print("\n".join(x for x in r.stdout.splitlines() if not x.startswith(("done in ", library))))
    print(f"in use: {library}")


def held_json(path):
    return json.loads(held(path).decode("utf-8"))


def arguments(argv):
    ap = argparse.ArgumentParser(prog="kg")
    sub = ap.add_subparsers(dest="do", required=True)
    p = sub.add_parser("new", help="an empty library")
    p.add_argument("folder", nargs="?", help="default: the folder that KG_HOME names, else ~/kg")
    p.add_argument("--example", action="store_true", help="with three made-up texts and their cards")
    p = sub.add_parser("add", help="takes in a text")
    p.add_argument("file", help=".txt, .md or .pdf")
    p.add_argument("--title")
    p.add_argument("--authors")
    p.add_argument("--kind", choices=("paper", "tool_doc", "other"), help="default: paper; of a newer version that of its work")
    p.add_argument("--from", dest="where", metavar="WHERE", help="where it came from: an address, or words")
    p.add_argument("--year")
    p.add_argument("--label", help="which version it is, as it says itself: v2, 2026-05-01")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--version-of", metavar="W...", help="a newer version of this work, whose place it takes")
    which.add_argument("--new", action="store_true", help="another work, also when it is like one that is here")
    p = sub.add_parser("card", help="the rule for a card, the text of a work, or takes in a card")
    p.add_argument("what", nargs="?", metavar="W... | FILE.json")
    p = sub.add_parser("make", help="makes the library of what was taken in")
    p.add_argument("--check", action="store_true", help="only says whether something waits for that; exit 1 when it does")
    return ap.parse_args(argv)


def main(argv):
    a = arguments(argv)
    try:
        return {"new": new, "add": add, "card": card, "make": make}[a.do](a)
    except (Stop, OSError) as e:
        sys.exit(f"STOP: {e}")
