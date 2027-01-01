"""What the programs of cards/ share: the working store.

Its places are those of config/settings.json: `root` is its folder (out/, cards/, calls/, labels.jsonl, ties.jsonl,
originals.tsv). The models are asked through models/: the writer writes and repairs, the reader reads a second time. The
store is only read here; it is written by the ledger tool of this repository, and only the store under `root`."""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
TOOL = os.path.join(CODE, "ledger", "ledger.py")
sys.path[:0] = [x for x in (os.path.dirname(TOOL), CODE) if x not in sys.path]
import ledger as LG
from cards.passages import Passages
from config.settings import CALLS, RECORDS, ROOT, TEXTS, full

OUT, CARDS = (os.path.join(ROOT, x) for x in ("out", "cards"))
NC = LG.NOT_CONFIRMED
ZW = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8", errors="replace")


def brief(name):
    with open(os.path.join(HERE, "briefs", name), encoding="utf-8") as f:
        return f.read()


def rules():
    """what a model that writes a card is told: sections 1 and 2 of CARDS.md, word for word"""
    with open(os.path.join(HERE, "CARDS.md"), encoding="utf-8") as f:
        return re.search(r"^## 1\..*?(?=^## 3\.)", f.read(), re.S | re.M).group(0).strip()


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def low(s):
    """for comparing words: blanks evened, zero-width characters as blanks, letter case ignored"""
    return re.sub(r"\s+", " ", ZW.sub(" ", s or "")).strip().casefold()


def pieces(texts, most):
    """the names of `texts` {name: text}, in their order, cut into pieces of at most `most` characters (or of one text)"""
    out, size = [[]], 0
    for name, text in texts.items():
        if out[-1] and size + len(text) > most:
            out.append([])
            size = 0
        out[-1].append(name)
        size += len(text)
    return out


def pages(text):
    """[(its number, where its words begin, where they end)] of every page that a line `[page N]` begins, as the ledger reads
    such lines"""
    out, at = [], 0
    for line in LG.split_lines(text):
        at += len(line)
        m = LG.PAGE_RE.match(line.strip())
        if m:
            if out:
                out[-1][2] = at - len(line)
            out.append([int(m[1]), at, len(text)])
    return [tuple(x) for x in out]


# -- the store
def rows(*selects):
    """the rows of each select, as dicts, all of one state of the store; [rows] when there are several"""
    con = LG.connect_read(LG.store_path(OUT))
    con.row_factory = LG.sqlite3.Row
    try:
        got = [[dict(r) for r in con.execute(s)] for s in selects]
    finally:
        con.close()
    return got if len(got) > 1 else got[0]


def in_texts(path):
    """a path that the store recorded, as a path inside the texts folder. None when it lies elsewhere: the store keeps the
    paths of other computers as history, and they count nowhere. (Of a file inside out/ it records the path from there.)"""
    p = full(path, OUT)
    return p[len(TEXTS):] if os.path.normcase(p).startswith(os.path.normcase(TEXTS)) else None


def text_files():
    """every file of the texts folder, as a path inside it"""
    return sorted(os.path.join(d, n).replace("\\", "/")[len(TEXTS):] for d, _, names in os.walk(TEXTS) for n in names)


PLACES = ("SELECT e.edition_id, e.work_id, e.status, e.text_sha256, o.path FROM edition_now e LEFT JOIN occurrence o "
          "USING(edition_id) ORDER BY o.rowid")


def placed(places):
    """{edition: [its files, as paths inside the texts folder]} from the rows of PLACES, and what to say when a current
    edition has none (else None)"""
    files, lost = {}, {}
    for r in places:
        p = r["path"] and in_texts(r["path"])
        if p and p not in files.setdefault(r["edition_id"], []):
            files[r["edition_id"]].append(p)
        if r["status"] == "current":
            lost[r["edition_id"]] = r["work_id"]
    lost = sorted(w for e, w in lost.items() if not files.get(e))
    return files, lost and (
        f"{len(lost)} works have no text in {TEXTS} by what the store holds (after a move it holds only the old places): "
        f"{' '.join(lost[:10])}{' ...' if lost[10:] else ''}\nIf their texts lie there and nothing new does, let the store take in the places:\n"
        f"  python ledger/ledger.py ingest \"{TEXTS[:-1]}\" --out \"{OUT}\"\n"
        "New files must be out of the folder then: this command would make each a work of its own, unasked. Put them back "
        "after it and run cards/ingest.py.")


CURRENT = "SELECT * FROM edition_now WHERE status='current' ORDER BY created_event, edition_id"


def current(editions):
    """{work: its current edition} from the rows of CURRENT; stops when a work has two, as between the two commands that
    take in a new version"""
    cur = {}
    for e in editions:
        w, new = e["work_id"], e["edition_id"]
        if w in cur:
            sys.exit(f"STOP: work {w} has two current editions, {cur[w]} and {new}. Say which one replaces the other, such as\n"
                     f"  python ledger/ledger.py replace {new} --supersedes {cur[w]} --out \"{OUT}\"")
        cur[w] = new
    return cur


def texts():
    """{edition: [its passages in order]}, {work: its current edition}, {work: its record}"""
    ps = {}
    passages, eds, works = rows("SELECT * FROM passage ORDER BY edition_id, seq",
                                CURRENT, "SELECT * FROM work_now")
    for p in passages:
        ps.setdefault(p["edition_id"], []).append(p)
    return ps, current(eds), {w["work_id"]: w for w in works}


def mended():
    """where the passages of texts that were mended stand today (cards/passages.py)"""
    con = LG.connect_read(LG.store_path(OUT))
    try:
        return Passages(con, os.path.join(ROOT, "originals.tsv"))
    finally:
        con.close()


def ledger(*args, check=True):
    """a command of the ledger tool on the store under `root`: (exit status, output, errors)"""
    r = subprocess.run([sys.executable, "-I", TOOL, *args, "--out", OUT], capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        sys.exit(f"ledger {' '.join(args[:3])}: exit {r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    return r.returncode, r.stdout, r.stderr


def ledger_batch(*args, lines):
    """`works set`, `editions set`: one line per change, all in one event"""
    path = os.path.join(CALLS, "_".join(args) + ".jsonl")
    os.makedirs(CALLS, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in lines)
    print(ledger(*args, "--from", path)[1].splitlines()[0])
