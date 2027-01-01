"""Makes the library: one folder with the texts, the cards, the lists, the ledger and the programs to use them, from the
working store and its cards. Calls no model, and only reads the working store.

  python library/make_library.py build OUT     OUT must not exist. library/use.py runs it, and puts what it makes in use together with the graph

It works in OUT.tmp and renames that at the end, so OUT is there only when it is whole. The library's store is a copy
of the working one, into which every card's statements are recorded; the working store itself holds none, because an
item can never be changed or taken back: a corrected card simply comes with the next build. The copy knows only the
places of the texts in the library, not where they lay before. The working store, the cards and the texts are named in
config/settings.json. Needs a few minutes."""
import json, ntpath, os, re, shutil, sqlite3, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(CODE, "cards"))
sys.dont_write_bytecode = True
import check_cards as C
import common as S
import record_cards as R
from cards import beside as B
from common import LG

NOTE = """> **In this library** the store is there already: no `init`, and no `--out`. Where this page says `out/`, read this
> folder; the tool is `ledger/ledger.py`. The two scans read every work, scan overlaps for many minutes, and nothing
> else can be recorded meanwhile. `DESIGN.md` lies beside the tool's source, not here.

"""
PARTS = (("what_it_is", "What it is"), ("points", "Points"), ("limits", "Limits the source states of its own work"),
         ("about_others", "What it says about other works"))


def one(s):
    return " ".join(str(s).split())


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run(folder, program, *args):
    r = subprocess.run([sys.executable, "-I", os.path.join(folder, program), *args], cwd=folder, capture_output=True,
                       text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"STOP: {program} {args[0]} failed:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def short_names(files):
    """{path in the texts folder: path in the library} for [(work, path)]: texts/papers/<work>_<start of its name>,
    texts/tools/<tool>/<work>_<end of its name>; of two files that would be called the same, the one taken in later gets
    _2 (_3, ...)"""
    groups, out = {}, {}

    def slug(s):
        return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._-")
    for w, f in files:
        parts = f.split("/")
        stem, ext = os.path.splitext(parts[-1])
        stem = stem[:-5] if stem.endswith(".html") else stem
        if parts[0] == "papers":
            p = f"texts/papers/{w}_{slug(stem)[:45].strip('._-')}{ext}"
        else:
            g = "/".join(parts[1:-1]) or "other"
            if g not in groups:
                s = s0 = slug(g)[:36].strip("._-")
                n = 2
                while s.lower() in {x.lower() for x in groups.values()}:
                    s, n = f"{s0}_{n}", n + 1
                groups[g] = s
            p = f"texts/tools/{groups[g]}/{w}_{slug(stem)[-45:].strip('._-')}{ext}"
        out[f] = p
    taken, first = {p.lower() for p in out.values()}, set()
    for f, p in out.items():
        if p.lower() in first:
            (stem, ext), n = os.path.splitext(p), 2
            while f"{stem}_{n}{ext}".lower() in taken:
                n += 1
            out[f] = p = f"{stem}_{n}{ext}"
            taken.add(p.lower())
        first.add(p.lower())
    return out


def copy_store(path):
    """a copy of the working store, all of one state; returns what the README says of that state"""
    src = LG.connect_read(LG.store_path(S.OUT))
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    if dst.execute("SELECT count(*) FROM item WHERE kind='card'").fetchone()[0]:
        sys.exit(f"STOP: the working store {S.OUT} holds card statements. It must not: they cannot be changed there. Put back "
                 "the store as it was before they were recorded.")
    n, at = dst.execute("SELECT n, at FROM event ORDER BY n DESC LIMIT 1").fetchone()
    dst.close()
    return f"event {n} of {at}"


def in_records(path):
    """is it a path inside the records folder, as originals.tsv writes it: from there, with /, and not leading out"""
    here = os.path.realpath(S.RECORDS)
    return not (path.startswith("/") or "\\" in path or ntpath.splitdrive(path)[0]) and \
        os.path.realpath(os.path.join(here, path)).startswith(os.path.join(here, ""))


READ = ("work", "edition", "kind", "original", "sha256", "source_url", "captured", "year", "how")   # the columns in use


def originals():
    """{edition: its line of originals.tsv}, [what is wrong there]. Each edition of the store, also a replaced one, has one
    line, which names the work it belongs to; its original lies in the records folder, or is left empty with the reason in
    `how`. Only right lines are given back."""
    path, known, seen, bad = os.path.join(S.ROOT, "originals.tsv"), {}, {}, []
    work_of = {r["edition_id"]: r["work_id"] for r in S.rows("SELECT edition_id, work_id FROM edition")}
    if not os.path.isfile(path):
        return {}, [f"no {path}"]
    with open(path, encoding="utf-8") as f:
        head, *lines = [x.rstrip("\n").split("\t") for x in f] or [[]]
    if set(READ) - set(head):
        return {}, [f"originals.tsv has no column {', '.join(x for x in READ if x not in head)}"]
    for n, line in enumerate(lines, 2):
        if line == [""]:
            continue
        if len(line) != len(head):
            bad.append(f"originals.tsv line {n} has {len(line)} fields, not {len(head)}")
            continue
        x = dict(zip(head, line))
        e = x["edition"]
        if e not in work_of:
            wrong = f"the store has no edition {e}"
        elif work_of[e] != x["work"]:
            wrong = f"{e} is of {work_of[e]}, not of {x['work']}"
        elif e in seen:
            wrong = f"a second line for {e}, after line {seen[e]}"
        elif x["original"] and not in_records(x["original"]):
            wrong = f"{x['original']} is no path inside the records folder"
        elif not x["original"] and not x["how"].strip():
            wrong = "no original, and `how` does not say why"
        else:
            wrong, known[e] = None, x
        seen.setdefault(e, n)
        if wrong:
            bad.append(f"originals.tsv line {n}: {wrong}")
    return known, bad + [f"originals.tsv has no line for {e} of {w}" for e, w in sorted(work_of.items()) if e not in seen]


def forget_places(con):
    """Takes out of the library's store where the texts lay before, and the values of the old lists that name such a place
    (`W... file: ...`, and the lines of catalog.jsonl), with what hangs on them; no event names them any more."""
    paths = {}
    for w, p in con.execute("SELECT work_id, path FROM occurrence JOIN edition USING(edition_id)"):
        paths.setdefault(w, []).append(p)
    con.execute("CREATE TEMP TABLE gone(id TEXT PRIMARY KEY)")
    for i, text in con.execute("SELECT item_id, text FROM item WHERE kind='list_field'").fetchall():
        w = re.search(r"\bW[0-9a-f]{12}\b", text)
        if w and any(p in text for p in paths.get(w[0], ())):
            con.execute("INSERT INTO gone VALUES (?)", (i,))
    con.execute("INSERT INTO gone SELECT use_id FROM use WHERE item_id IN gone")
    con.execute("INSERT INTO gone SELECT verdict_id FROM verdict WHERE target IN gone")
    left = con.execute("SELECT count(*) FROM use WHERE target_id IN gone AND use_id NOT IN gone").fetchone()[0]
    if left:
        sys.exit(f"STOP: {left} statements of the working store rest on lines of the old lists that name a place")
    for table, column in (("item", "item_id"), ("use", "use_id"), ("carried", "use_id"), ("verdict", "verdict_id"),
                          ("verdict_applied", "verdict_id"), ("change", "id"), ("ids", "id")):
        con.execute(f"DELETE FROM {table} WHERE {column} IN gone")
    gone = {i for i, in con.execute("SELECT id FROM gone")}
    for n, touched in con.execute("SELECT n, touched FROM event").fetchall():
        ids = json.loads(touched)
        if gone.intersection(ids):
            con.execute("UPDATE event SET touched=? WHERE n=?", (json.dumps([i for i in ids if i not in gone]), n))
    con.execute("DELETE FROM occurrence")
    con.commit()


def ties(works):
    """{(work, name, mark): the work of the library it names}"""
    out = {}
    for x in S.jsonl(os.path.join(S.ROOT, "ties.jsonl")):
        if x["work"] not in works or x["other_work"] not in works:
            sys.exit(f"STOP: ties.jsonl names a work the store does not hold: {json.dumps(x, ensure_ascii=False)}")
        if out.setdefault((x["work"], x["name"], x["mark"]), x["other_work"]) != x["other_work"]:
            sys.exit(f"STOP: ties.jsonl ties one name to two works: {json.dumps(x, ensure_ascii=False)}")
    return out


def shown(q, ptext):
    """a quote on one line; as a JSON string where only its own line breaks and indentation pass the ledger's check"""
    line = one(q)
    return f' "{line}"' if LG.normalise(line).strip() in LG.normalise(ptext) else " (JSON) " + json.dumps(q, ensure_ascii=False)


def tables_page(title, w, e, pages):
    """the pages of a work that stand beside its text"""
    o = [f"# Pages with tables and formulas of: {title}", "", f"work {w}, edition {e}", "",
         "As two models read them from the pictures of the pages, rows and columns in order (cells between bars). The passages have the same words without that order. "
         "Quote from the passages; where a page is not confirmed, look up the lines with [?] in the original."]
    for x in pages:
        o += ["", f"## {B.head(x)[0].upper()}{B.head(x)[1:]}", "", "~~~~", x.text, "~~~~"]
    return "\n".join(o) + "\n"


def tables(tmp, cur, passages, title):
    """tables/W....md for each work that has such pages, and ledger/tables.jsonl, by which lib.py finds them; {the works}"""
    beside, by = B.here(), {}
    for some in passages.values():
        for p in some:                          # of a replaced edition too: it may have the same original
            for x in beside.touched(p["passage_id"].split("#")[0], p["page"], p["text"]):
                by.setdefault((x.original, x.page), []).append(p["passage_id"])
    out = {w: beside.of(e) for w, e in sorted(cur.items()) if beside.of(e)}
    for w, some in out.items():
        put(os.path.join(tmp, "tables", w + ".md"), tables_page(title(w), w, cur[w], some))
    put(os.path.join(tmp, "ledger", "tables.jsonl"), "".join(json.dumps(dict(x._asdict(), work=w, beside=by.get((x.original, x.page), [])), ensure_ascii=False) + "\n" for w, some in out.items() for x in some))
    return set(out)


def card_page(M, L, w, c, ids, tie, pmap, with_tables=False):
    e = c["edition"]
    o = [f"# {L.title(w)}", "", f"work {w}, edition {e} ({L.now[w].get('kind')}); version: {M.version(L, e)}; "
         f"authors: {one(L.now[w].get('authors') or 'not confirmed')}", f"file: {'; '.join(L.files[e])}", "",
         *[f"Its pages with tables and formulas, as they read from their pictures: tables/{w}.md", ""] * with_tables,
         "A card is a way in, not the source. Open the passages a statement rests on before relying on it "
         "(`python lib.py read \"E...#n\"`).", ""]
    for part, head in PARTS:
        o.append(f"## {head}")
        if part == "limits" and not c[part]:
            o.append("none stated by the source")
        for i, s in enumerate(c[part]):
            tag = s["kind"] if part == "points" else part
            if part == "about_others":
                # only a tie is marked "(= work W...)", which lib.py about looks for: a name that prints the same is changed
                named = [(one(x["name"]).replace("(= work ", "(=work "), tie.get((w, x["name"], x["mark"]))) for x in s["others"]]
                tag = s["relation"] + " " + "; ".join(n + (f" (= work {t})" if t else "") for n, t in named)
            who = "" if s["whose"] == "own" else f" [reported from: {one(s['party'])}]"
            o.append(f"- ({part}/{i}, {one(tag)}){who} {one(s['text'])}")
            o.append(f"  - item {ids[f'cards/{w}.md', s['text']]}; rests on: " + "; ".join(
                x["passage"] + (shown(x["quote"], pmap[x["passage"]]) if x["mode"] == "quote" else f" ({x['mode']})")
                for x in s["evidence"]))
        o.append("")
    return "\n".join(o)


def lib_module(folder):
    import importlib.util
    spec = importlib.util.spec_from_file_location("lib_of_folder", os.path.join(folder, "lib.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build(out):
    tmp = out + ".tmp"
    if os.path.exists(out):
        sys.exit(f"{out} exists already; a library is always made new. Give another name, or move the old one away first")
    if os.path.exists(tmp):
        sys.exit(f"{tmp} is left from a build that was cut off; delete it first")
    for name in ("ties.jsonl", "labels.jsonl"):
        if not os.path.exists(os.path.join(S.ROOT, name)):
            sys.exit(f"STOP: no {name} in {S.ROOT}; when there is nothing to say in it, make an empty file")
    tie = ties(S.current(S.rows(S.CURRENT)))
    lost = S.placed(S.rows(S.PLACES))[1]
    if lost:
        sys.exit("STOP: " + lost)
    bad = originals()[1]
    if bad:
        sys.exit(f"STOP: {len(bad)} faults:\n  " + "\n  ".join(bad[:20] + ["..."] * (len(bad) > 20)))
    r = subprocess.run([sys.executable, os.path.join(CODE, "cards", "check_cards.py")], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"STOP: cards that fail their check:\n{r.stdout[-3000:]}{r.stderr[-2000:]}")
    store = os.path.join(tmp, "ledger", "ledger.sqlite")
    os.makedirs(os.path.dirname(store))
    state = copy_store(store)
    con = sqlite3.connect(store)
    con.row_factory = sqlite3.Row
    cur = S.current(con.execute(S.CURRENT))
    held = C.cards()
    cards = {w: c for w, c in held.items() if cur.get(w) == c["edition"]}
    old, none = sorted(set(held) - set(cards)), sorted(set(cur) - set(cards))
    # the texts of the current editions, and what lib.py reads beside the store
    placed = S.placed(con.execute(S.PLACES))[0]
    files = [(w, p) for w, e in sorted(cur.items()) for p in placed[e]]
    names = short_names(files)
    for src, dst in names.items():
        p = os.path.join(tmp, dst)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        src = S.TEXTS + src
        shutil.copyfile("\\\\?\\" + os.path.abspath(src) if os.name == "nt" else src, p)
    passages, pmap = {}, {}
    for r in con.execute("SELECT passage_id, edition_id, line_start, text, page FROM passage ORDER BY edition_id, seq"):
        passages.setdefault(r[1], []).append({"passage_id": r[0], "line_start": r[2], "text": r[3], "page": r[4]})
        pmap[r[0]] = r[3]
    forget_places(con)
    con.close()
    refs = [x for w in sorted(cur) for p in [passages[cur[w]]] for s in [LG.reference_passages(p)]
            for x in (q["passage_id"] for q in p) if x in s]
    put(os.path.join(tmp, "ledger", "reference_lists.txt"), "".join(x + "\n" for x in refs))
    current = set(cur.values())
    put(os.path.join(tmp, "ledger", "label_kinds.json"), json.dumps(
        {x["edition"]: x["label_kind"] for x in S.jsonl(os.path.join(S.ROOT, "labels.jsonl")) if x["edition"] in current}))
    put(os.path.join(tmp, "ledger", "original_names.tsv"),
        "file\toriginal_name\n" + "".join(f"{d}\t{s}\n" for s, d in names.items()))
    shutil.copyfile(os.path.join(S.ROOT, "originals.tsv"), os.path.join(tmp, "ledger", "originals.tsv"))
    shutil.copyfile(os.path.join(HERE, "lib.py"), os.path.join(tmp, "lib.py"))
    shutil.copyfile(S.TOOL, os.path.join(tmp, "ledger", "ledger.py"))
    with open(os.path.join(CODE, "ledger", "README.md"), encoding="utf-8") as f:
        put(os.path.join(tmp, "ledger", "README.md"), NOTE + f.read())
    # the library's store learns where each file lies in this folder (the same bytes as an edition it holds)
    rep = json.loads(run(tmp, "ledger/ledger.py", "ingest", "texts", "--json"))
    landed = {f["path"]: f["edition"] for f in rep["files"]}
    odd = [src for w, src in files if landed.get(names[src]) != cur[w]]
    if odd or rep["refused"]:
        sys.exit(f"STOP: {len(odd)} texts are not those the store has for their work, such as {odd[:3]} {rep['refused'][:3]}")
    # the cards: statements into the store, pages
    if cards:
        with tempfile.TemporaryDirectory() as t:
            n = R.write(cards, os.path.join(t, "cards.jsonl"))
            run(tmp, "ledger/ledger.py", "add-items", "--from", os.path.join(t, "cards.jsonl"))
        print(f"{n} statements of {len(cards)} cards recorded", flush=True)
    M = lib_module(tmp)
    L = M.Lib()
    no_original = [w for w, e in sorted(cur.items()) if not L.originals.get(e, {}).get("original")]
    ids = {(f, t): i for i, f, t in L.con.execute("SELECT item_id, file, text FROM item WHERE kind='card'")}
    beside = tables(tmp, cur, passages, L.title)
    for w, c in cards.items():
        put(os.path.join(tmp, "cards", w + ".md"), card_page(M, L, w, c, ids, tie, pmap, w in beside))
    missing, extra = R.differences(L.con, cards)
    L.con.close()
    if missing or extra:
        sys.exit(f"STOP: the store and the cards differ: {len(missing)} uses missing, {len(extra)} too many, such as "
                 f"{list(missing or extra)[:2]}")
    print(run(tmp, "lib.py", "write-list").strip())
    with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
        text = f.read()
    for k, v in (("{WORKS}", f"{len(cur):,}"), ("{CARDS}", f"{len(cards):,}"), ("{NO_CARD}", f"{len(none):,}"),
                 ("{MADE}", time.strftime("%Y-%m-%d")), ("{STATE}", state)):
        text = text.replace(k, v)
    put(os.path.join(tmp, "README.md"), text)
    if os.path.exists(os.path.join(S.ROOT, "ABOUT.md")):                         # what is true of this library alone; `kg` prints it before its guide
        shutil.copyfile(os.path.join(S.ROOT, "ABOUT.md"), os.path.join(tmp, "ABOUT.md"))
    shutil.rmtree(os.path.join(tmp, "ledger", "export"), ignore_errors=True)     # written again by the first writing command
    if os.path.exists(os.path.join(tmp, "ledger", "ledger.lock")):
        os.remove(os.path.join(tmp, "ledger", "ledger.lock"))
    for k in range(10):                                   # a virus scanner may still hold a new file
        try:
            os.rename(tmp, out)
            break
        except PermissionError:
            if k == 9:
                raise
            time.sleep(2)
    print(f"{out}: {len(cur)} works, {len(cards)} cards, from {state}")
    if none:
        print(f"works without a card of their current edition: {' '.join(none)}")
    if no_original:
        print(f"{len(no_original)} works without a known original (originals.tsv), such as {' '.join(no_original[:10])}")
    if old:
        print(f"cards left out, of a replaced edition or an unknown work: {' '.join(old)}")
    named = {(w, x["name"], x["mark"]) for w, c in cards.items() for s in c["about_others"] for x in s["others"]}
    lost = [k for k in tie if k[0] in cards and k not in named]
    if lost:
        print(f"{len(lost)} lines of ties.jsonl match no entry of their card, such as {lost[0]}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "build":
        sys.exit(__doc__)
    t0 = time.time()
    build(os.path.abspath(sys.argv[2]))
    print(f"done in {time.time() - t0:.0f} s")
