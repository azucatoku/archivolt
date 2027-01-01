"""Finding and reading in this library (standard library only; reads the store, never changes it).

  python lib.py find WORDS... [--work W...] [--limit N] [--phrase] [--all]   works by their title, passages, pages with tables and card statements holding the words
  python lib.py read ID... [--around N]                           any number of ids, each one of these:
       E...#n         a passage (and N before and after it), with its source, and its page from the picture when that has a table or formulas
       W.../points/3  a statement by its place on the card, and the passages it rests on
       W...           the card in short: each statement with its place and its passages' ids, without the quotations
  python lib.py about W...                                        what the cards of other works say about this work
  python lib.py used                                              the statements recorded while using the library, their state
  python lib.py write-list                                        write LIST.tsv and GROUPS.tsv again from the store

find: all words must occur; if too few passages hold them all, any of the words (said in the output). `word*` finds
every ending; "two words" in quotes beside another word is a phrase, --phrase takes all as one phrase. --all also searches replaced editions.
A word is found also where a hyphen parts it, as at the end of a printed line; passages that have it only so come after the others.
Each part says how many there are and how many of them are shown; --limit N shows more of every part.
about: only names that somebody confirmed to be this work; [how the statement speaks of it: the name as printed (= work W...)]."""
import argparse, collections, json, ntpath, os, re, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def db():
    p = os.path.join(HERE, "ledger", "ledger.sqlite")
    if not os.path.isfile(p):
        sys.exit(f"no store at {p}")
    from urllib.request import pathname2url
    con = sqlite3.connect("file:" + pathname2url(p) + "?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN")                     # one read transaction: a command sees one state of the store
        con.execute("SELECT count(*) FROM event").fetchone()
    except sqlite3.OperationalError as x:
        if "locked" in str(x):
            sys.exit("the store is being written by another command; try again in a moment")
        if os.path.exists(p + "-journal"):
            sys.exit("a recording was cut off and left the store half written: run `python ledger/ledger.py export`, "
                     "which puts it back to its last whole state, then ask again")
        sys.exit(f"the store {p} cannot be read: {x}")
    return con


def mark(ident):
    """What else is known of a statement (W.../points/3) or a passage (E...#n), in one line that is printed under it: nothing
    here. A program that loads this file may put a function of its own in this place."""
    return ""


LINES = 3                                        # so many lines of a page read from its picture are shown for the words that it holds


def one(s):
    return " ".join(str(s or "").split())


def inside(p):
    """a recorded path as a path in this folder, or None when it names a place elsewhere (also of another system)"""
    p = p.replace("\\", "/")
    if ntpath.splitdrive(p)[0] or p.startswith("/"):
        try:
            p = os.path.relpath(p, HERE).replace("\\", "/") if os.path.isabs(p) else ".."
        except ValueError:                       # another drive
            p = ".."
        if p == ".." or p.startswith("../"):
            return None
    return p[2:] if p.startswith("./") else p


def originals(path=os.path.join(HERE, "ledger", "originals.tsv")):
    """{edition: its line of this file}, which says where the original of a text lies in the records folder"""
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        head, *rows = [x.rstrip("\n").split("\t") for x in f if x.strip()] or [[]]
    return {x["edition"]: x for r in rows for x in [dict(zip(head, r))]}


def put(name, text):
    """write a file of this folder whole or not at all"""
    p = os.path.join(HERE, name)
    with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(p + ".tmp", p)


def tables(path=os.path.join(HERE, "ledger", "tables.jsonl")):
    """the pages with tables and formulas as they read from their pictures, a line each; none in a library made before"""
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def from_picture(x):
    """such a page in one line"""
    return f"page {x['page']} as it reads from its picture (tables/{x['work']}.md)" + (f"  (not confirmed; open: {'; '.join(x['open'])})" if x["open"] else "")


class Lib:
    def __init__(self):
        self.con, self.next, self.uses, self.originals = db(), None, None, originals()
        self.now = collections.defaultdict(dict)
        for r in self.con.execute("SELECT id, field, value FROM change WHERE entity IN ('work','edition') ORDER BY event, rowid"):
            self.now[r[0]][r[1]] = r[2]
        self.work_of = dict(self.con.execute("SELECT edition_id, work_id FROM edition").fetchall())
        self.files = collections.defaultdict(list)
        for e, p in self.con.execute("SELECT edition_id, path FROM occurrence ORDER BY rowid"):
            q = inside(p)                        # None: where the file lay before this library was made
            if q and q not in self.files[e]:
                self.files[e].append(q)

    def standing(self, e):
        """what stands behind the name of a work whose passage is of an edition that is no longer in use, else nothing. An
        earlier copy of the same original is no other version: only our text of it was mended"""
        if self.now[e].get("status") == "current":
            return ""
        now = self.current(self.work_of[e])
        same = self.originals.get(e, {}).get("sha256")
        if now and same and same == self.originals.get(now, {}).get("sha256"):
            return f"  EARLIER COPY of the same text, mended since: {now}"
        return "  REPLACED EDITION"

    def current(self, w):
        """the edition of a work that is in use, or None"""
        return next((e for e, x in self.work_of.items() if x == w and self.now[e].get("status") == "current"), None)

    def title(self, w):
        t = self.now[w].get("title")
        if t and t != "not confirmed":
            return one(t)
        e = [e for e, x in self.work_of.items() if x == w]
        f = next((self.files[x][0] for x in e if self.files[x]), w)
        return f"[no confirmed title] {f}"

    def file(self, e):
        return self.files[e][0] if self.files[e] else "(file not in this folder)"

    def statements(self):
        """(item id, work, text) of the library's own cards; a `card` recorded by a project is not one of them"""
        works = set(self.work_of.values())
        for i, f, t in self.con.execute("SELECT item_id, file, text FROM item WHERE kind='card' ORDER BY rowid"):
            if f.startswith("cards/") and f.endswith(".md") and f[6:-3] in works:
                yield i, f[6:-3], t

    def joined(self, kind):
        """[(from work, to work)] of the confirmed relations of a kind"""
        return [tuple(r) for r in self.con.execute(
            "SELECT from_work, to_work FROM relation r WHERE kind=? AND (SELECT value FROM change c WHERE c.entity='relation' "
            "AND c.id=r.rel_id AND c.field='status' ORDER BY c.event DESC, c.rowid DESC LIMIT 1)='confirmed' ORDER BY rel_id",
            (kind,))]

    def later(self, w):
        """later versions of this work that are works of their own here (`series_next`), the next one first"""
        if self.next is None:
            self.next = self.joined("series_next")
        out = [w]
        for x in out:                            # grows while it is read
            out += [b for a, b in self.next if a == x and b not in out]
        return out[1:]

    def later_line(self, w):
        return ["a later version is here: " + ", ".join(f"{x} ({self.title(x)})" for x in self.later(w))] if self.later(w) else []

    def card(self, w):
        return os.path.isfile(os.path.join(HERE, "cards", w + ".md"))

    def said_as(self, w):
        """{item id: ("points/3", "finding", "reported from: X" or None)}: what the card page of a work says about each of its statements"""
        out, line = {}, ""
        with open(os.path.join(HERE, "cards", w + ".md"), encoding="utf-8") as f:
            for x in f:
                if x.startswith("- ("):
                    line = x
                m = re.match(r"  - item (I[0-9a-f]+);", x)
                t = m and self.text(m.group(1))
                h = t and re.match(r"- \((\w+/\d+), (.*)\)(?: \[(reported from: .*)\])? $", line.rstrip("\n")[:-len(one(t))], re.S)
                if h:
                    out[m.group(1)] = h.groups()
        return out

    def text(self, i):
        r = self.con.execute("SELECT text FROM item WHERE item_id=?", (i,)).fetchone()
        return r and r[0]

    def item(self, place):
        """the item id of the statement at a place, W.../points/3, or None"""
        w, _, part = place.partition("/")
        return next((i for i, said in self.said_as(w).items() if said[0] == part), None) if w in self.work_of.values() and self.card(w) else None

    def has(self, ident):
        """is it a work, a statement by its place, or a passage of this library"""
        return bool(ident in self.work_of.values() or self.item(ident) or
                    self.con.execute("SELECT 1 FROM passage WHERE passage_id=?", (ident,)).fetchone())

    def state(self, entity, i):
        r = self.con.execute("SELECT value FROM change WHERE entity=? AND id=? AND field='state' ORDER BY event DESC, rowid DESC "
                             "LIMIT 1", (entity, i)).fetchone()
        return r[0] if r else None

    def rests(self, i):
        """the passages a statement rests on"""
        if self.uses is None:                    # all at once: the store has no index by statement
            self.uses = collections.defaultdict(list)
            for x, u, p in self.con.execute("SELECT item_id, use_id, target_id FROM use WHERE target_kind='passage' ORDER BY target_id, rowid"):
                self.uses[x].append((u, p))
        us = []
        for u, p in self.uses[i]:
            if self.state("use", u) in ("valid", "suspect") and p not in us:
                us.append(p)
        return us

    def show(self, i, w, t, said, short=False):
        """print a card statement: its id, its place on the card (from said_as), its state, what its card says about it, the text, the
        passages; `short`: without its id and its work, under the head of its card"""
        us, s, e = self.rests(i), self.state("item", i), self.card_edition(w)
        place = f"{w}/{said[0]}" if said else ""
        more = place and mark(place)
        head = place if short else "  ".join(x for x in (i, place, self.title(w)) if x) + f" (cards/{w}.md)" + (self.standing(e) if e else "")
        print(head + ("" if s == "ok" else f"  STATE {s}: " + (
               "no valid support is left" if s == "invalid" else "its source was replaced, check it")) +
              (("  " if short else "\n   ") + f"[{'; '.join(x for x in said[1:] if x)}]" if said else "") + f"\n   {one(t)}" +
              (f"\n   rests on {', '.join(us)}" if us else "") + (f"\n   {more}" if more else ""))

    def card_edition(self, w):
        """the edition a card was written from (its head line), or None"""
        if not self.card(w):
            return None
        with open(os.path.join(HERE, "cards", w + ".md"), encoding="utf-8") as f:
            m = re.search(r"edition (E[0-9a-f]+)", f.read(4000))
        return m.group(1) if m else ""


LETTER = r"[^\W\d_]"


def pattern(w):
    """a word or phrase as it may stand in a text: also parted by a hyphen, as at a line end; a Korean word goes on in the next line without one"""
    gap = lambda m: r"(?:[-\u00ad\u2010]\s*|\n)?" if re.match("[가-힣]{2}", m.string[m.start() - 1:]) else r"(?:[-\u00ad\u2010]\s*)?"
    toks = [re.sub(f"(?<={LETTER})(?={LETTER})", gap, x) for x in re.findall(r"\w+", w)]
    return re.compile(r"\b" + r"\W+".join(toks) + ("" if w.endswith("*") else r"\b"), re.I)


def parted(term):
    """a term of fts_words as the index has it where a hyphen parts its words: each of them, whole or in two"""
    star = "*" * term.endswith("*")
    return " AND ".join("(" + " OR ".join([f'"{x}"{star}'] + [f'"{x[:i]} {x[i:]}"{star}' for i in range(1, len(x)) if x[i - 1:i + 1].isalpha()]) + ")"
                        for x in re.findall(r"\w+", term))


def fts_words(words):
    out = []
    for w in words:
        star = w.endswith("*")
        toks = re.findall(r"\w+", w)
        if toks and "*" in w.rstrip("*"):
            sys.exit(f"* works only at the end of a word or of a phrase, not inside: {w}")
        if toks:
            out.append('"' + " ".join(toks) + '"' + ("*" if star else ""))
    return out


def of_them(n, shown):
    """how many there are, and so that nobody takes a part for the whole, how many of them are shown"""
    return f"{n}, {shown} of them (--limit N shows more)" if n > shown else str(n)


def find(a):
    L, terms = Lib(), []
    words = a.words
    if a.phrase:
        words = [" ".join(words)]
    elif len(words) == 1 and '"' in words[0]:
        words = [x + star or y for x, star, y in re.findall(r'"([^"]+)"(\*?)|(\S+)', words[0])]
    elif len(words) == 1:
        words = words[0].split()
    terms = fts_words(words)
    if not terms:
        sys.exit("give at least one word")
    try:
        L.con.execute("SELECT rowid FROM passage_fts LIMIT 1").fetchone()
    except sqlite3.OperationalError as x:
        sys.exit(f"this Python's SQLite has no full-text search (FTS5), which find needs: {x}")
    works = set(a.work or [])
    if works - set(L.work_of.values()):
        sys.exit(f"no work {', '.join(sorted(works - set(L.work_of.values())))} here; ids look like W1a2b3c4d5e6f, and LIST.tsv has them all")
    p = os.path.join(HERE, "ledger", "reference_lists.txt")     # passages inside reference lists: shown last
    refs = set(open(p, encoding="utf-8").read().split()) if os.path.isfile(p) else set()

    pats = [pattern(w) for w in words if re.findall(r"\w+", w)]
    holding = lambda text: sum(bool(p.search(text)) for p in pats)

    def passages(how, enough):
        """[(passage, its row in the index, the query)] of all that hold the words, `how` AND or OR: the best first, then those where a hyphen parts one, those
        in reference lists last; `enough`: so many of the words have to stand there"""
        def wanted(e):
            return (not works or L.work_of[e] in works) and (a.all or L.now[e].get("status") == "current")
        got = {}
        for plain, q in ((True, how.join(terms)), (False, how.join(map(parted, terms)))):
            for p, n in L.con.execute("SELECT passage_id, rowid FROM passage_fts WHERE passage_fts MATCH ? ORDER BY rank", (q,)).fetchall():
                if p not in got and wanted(p.split("#")[0]) and (plain or                     # `not able` is no `notable`
                                                                 holding(L.con.execute("SELECT text FROM passage_fts WHERE rowid=?", (n,)).fetchone()[0]) >= enough):
                    got[p] = (p, n, q)
        return sorted(got.values(), key=lambda r: r[0] in refs)
    named = sorted((L.title(w), w) for w in works or set(L.work_of.values()) if holding(L.title(w)) == len(pats) and L.current(w))
    print(f"== WORKS whose title holds all the words: {of_them(len(named), a.limit)}")
    for t, w in named[:a.limit]:
        print(f"{w}  {t}; version: {version(L, L.current(w))}; {L.now[w].get('kind')}; {'has a card' if L.card(w) else 'no card'}")
    hits = passages(" AND ", len(pats))
    how = of_them(len(hits), a.limit)
    if len(hits) < min(3, a.limit) and len(terms) > 1:
        seen = {h[0] for h in hits}
        more = [h for h in passages(" OR ", 1) if h[0] not in seen]
        how = f"{len(hits)}; holding only some of them: {of_them(len(more), a.limit - len(hits))}"
        hits += more
    print(f"\n== PASSAGES holding all the words: {how}")
    for r in hits[:a.limit]:
        e = r[0].split("#")[0]
        w = L.work_of[e]
        p = L.con.execute("SELECT line_start, line_end FROM passage WHERE passage_id=?", (r[0],)).fetchone()
        words_in_it = L.con.execute("SELECT snippet(passage_fts, 1, '[', ']', ' ... ', 24) FROM passage_fts WHERE passage_fts MATCH ? AND rowid=?",
                                    (r[2], r[1])).fetchone()[0]
        old, more = L.standing(e) + ("  (in the reference list)" if r[0] in refs else ""), mark(r[0])
        print(f"{r[0]}  {L.title(w)}{old}\n   {L.file(e)} lines {p[0]}-{p[1]}; " +
              (f"card cards/{w}.md" if L.card(w) else f"no card ({w})") + f"\n   {one(words_in_it)}" + (f"\n   {more}" if more else ""))
    if not hits:
        print("none")
    some = [x for x in tables() if (not works or x["work"] in works) and holding(x["text"]) == len(pats)]
    some.sort(key=lambda x: (-max(map(holding, x["text"].split("\n"))), len(x["text"])))        # those first of which one line has them all
    print(f"\n== PAGES with tables or formulas holding all the words: {of_them(len(some), a.limit)}")
    for x in some[:a.limit]:
        best = sorted(filter(holding, x["text"].split("\n")), key=holding, reverse=True)
        print(f"{L.title(x['work'])}, {from_picture(x)}\n" + "".join(f"   {one(line)[:300]}\n" for line in best[:LINES]) +
              (f"   ({LINES} of its {len(best)} lines that hold some of the words)\n" if len(best) > LINES else ""), end="")
    # card statements: no index, the texts are read (about 20,000)
    st, part = [], collections.defaultdict(list)
    for i, w, t in L.statements():
        if works and w not in works:
            continue
        n = sum(1 for p in pats if p.search(t))
        if n == len(pats):
            st.append((len(t), i, w, t))
        elif n > 1:
            part[n].append((len(t), i, w, t))
    how = "all the words"
    if not st and part:
        how, st = f"{max(part)} of the {len(pats)} words", part[max(part)]
    st.sort()
    print(f"\n== CARD STATEMENTS holding {how}, the shortest first: {of_them(len(st), a.limit)}")
    for _, i, w, t in st[:a.limit]:
        L.show(i, w, t, L.said_as(w).get(i) if L.card(w) else None)


def about(a):
    L = Lib()
    works = set(L.work_of.values())
    if a.work not in works:
        sys.exit(f"no work {a.work} here; ids look like W1a2b3c4d5e6f, and LIST.tsv has them all")
    tie, st = f"(= work {a.work})", []           # so a card page marks a name that is a work here; make_library keeps it out of the names
    texts = {i: t for i, _, t in L.statements()}
    for w in sorted(works - {a.work}, key=lambda w: (L.title(w).lower(), w)):
        if L.card(w):
            st += [(i, w, said) for i, said in L.said_as(w).items() if said[0].startswith("about_others/") and tie in said[1]]
    print(f"== CARD STATEMENTS of other works about {a.work}  {L.title(a.work)}: {len(st)}, of {len({w for _, w, _ in st})} works, "
          f"naming it {sum(said[1].count(tie) for *_, said in st)} times")
    for i, w, said in st:
        L.show(i, w, texts[i], said)
    if not st:
        print("none. Only names that somebody confirmed to be this work are recorded, so this does not mean that nobody speaks of "
              "it.\nNext, look for its name: python lib.py find NAME")


def read(a):
    L, pages, seen = Lib(), tables(), set()      # seen: the editions whose head was printed, and the pages shown beside a passage
    wrong = [x for x in a.ids if not L.has(x)]
    if wrong:
        sys.exit(f"nothing here has the id {', '.join(wrong)}; ids look like E1a2b3c4d5e6f#3 (a passage; put it in quotes), "
                 "W1a2b3c4d5e6f/points/3 (a statement) and W1a2b3c4d5e6f (a work)")

    def passage(pid):
        e, n = pid.split("#")[0], int(pid.split("#")[1])
        w = L.work_of[e]
        rows = L.con.execute("SELECT * FROM passage WHERE edition_id=? AND seq BETWEEN ? AND ? ORDER BY seq",
                             (e, n - a.around, n + a.around)).fetchall()
        last = L.con.execute("SELECT max(seq) FROM passage WHERE edition_id=?", (e,)).fetchone()[0]
        x, page = L.originals.get(e, {}), next(r["page"] for r in rows if r["seq"] == n)
        where = [x["original"] + (f", page {page}" if page else "")] if x.get("original") else []
        if x.get("source_url") and (x["kind"] != "paper" or not where):
            where.append(x["source_url"] + (f" (captured {x['captured'][:10]})" if x["captured"] else ""))
        head = [] if e in seen else [L.title(w), f"work {w}, edition {e} ({L.standing(e).strip() or 'current'}), version: {version(L, e)}",
                                     f"file {L.file(e)}, {last} passages"]
        print("\n".join(head + [f"original of {pid}: " + ("; ".join(where) or f"not known{': ' + x['how'] if x.get('how') else ''}")] +
                        (L.later_line(w) if head else [])))
        seen.add(e)
        for r in rows:
            more = mark(r["passage_id"])
            print(f"\n== {r['passage_id']}  lines {r['line_start']}-{r['line_end']}\n{r['text'].rstrip()}" + (f"\n\n-- {more}" if more else ""))
            for t in (t for t in pages if x.get("sha256") and t["original"] == x["sha256"] and r["passage_id"] in t["beside"]):
                known = (t["original"], t["page"])
                print(f"\n-- beside it, {from_picture(t)}" + ("; shown above" if known in seen else f"\n{t['text']}"))
                seen.add(known)

    def card(w):
        e, of = L.current(w), L.card_edition(w)
        print("\n".join([f"{w}  {L.title(w)}; version: {version(L, e)}; {L.now[w].get('kind')}", *L.later_line(w)]))
        if of is None:
            return print(f"no card; read the text: {L.file(e)}, or {e}#1 and on")
        print(f"its card without the quotations, which cards/{w}.md has{L.standing(of) if of else ''}")
        for i, said in L.said_as(w).items():
            L.show(i, w, L.text(i), said, short=True)

    for k, x in enumerate(a.ids):
        if k:
            print()
        if "#" in x:
            passage(x)
        elif "/" not in x:
            card(x)
        else:
            i, w = L.item(x), x.split("/")[0]
            L.show(i, w, L.text(i), L.said_as(w)[i])
            for p in L.rests(i):
                print()
                passage(p)


def used(_):
    """what was recorded beside the cards and the list's values, with what each rests on now"""
    L = Lib()
    state = {}
    for e, i, v in L.con.execute("SELECT entity, id, value FROM change WHERE entity IN ('item','use') AND field='state' ORDER BY event, rowid"):
        state[(e, i)] = v
    own = {i for i, _, _ in L.statements()}
    items = {r["item_id"]: r for r in L.con.execute("SELECT * FROM item ORDER BY rowid") if r["item_id"] not in own
             and not (r["kind"] == "list_field" and r["file"] in ("CATALOG.md", "catalog.jsonl"))}
    uses = collections.defaultdict(list)
    for r in L.con.execute("SELECT * FROM use ORDER BY rowid"):
        if r["item_id"] in items and state.get(("use", r["use_id"])) != "carried":
            uses[r["item_id"]].append(r)
    for i, r in items.items():
        print(f"{i} [{state.get(('item', i))}] {r['kind']} ({r['file'] or 'no file'}): {one(r['text'])}")
        for u in uses[i]:
            e = u["target_id"].split("#")[0]
            src = "recorded statement"
            if u["target_kind"] == "passage":
                src = L.title(L.work_of[e]) + L.standing(e)
            print(f"   {u['use_id']} [{state.get(('use', u['use_id']))}] {u['mode']} {u['target_id']}  {src}")
    print(f"{len(items)} statements; {sum(state.get(('item', i)) != 'ok' for i in items)} not ok")


_KIND = {}


def version(L, e):
    if not _KIND:
        _KIND.update({"": ""})
        p = os.path.join(HERE, "ledger", "label_kinds.json")
        if os.path.isfile(p):
            _KIND.update(json.load(open(p, encoding="utf-8")))
    lab = one(L.now[e].get("label"))
    if lab == "none printed":
        return "none printed in the text"
    if not lab or lab == "not confirmed":
        return "not confirmed"
    return ("no version printed; the text gives: " if _KIND.get(e) == "dated_or_placed" else "") + lab


def write_list(_=None):
    L = Lib()
    forms = collections.defaultdict(set)
    for a, b in L.joined("same_work_other_form"):
        forms[a].add(b)
        forms[b].add(a)
    for w in list(forms):                        # a form of a form is a form of the work too
        todo = list(forms[w])
        while todo:
            new = forms[todo.pop()] - forms[w] - {w}
            forms[w] |= new
            todo += new
    what = {}
    for _, w, t in L.statements():
        what.setdefault(w, one(t))               # the first statement of a card says what the work is
    eds = collections.defaultdict(list)
    for e, w in L.work_of.items():
        if L.now[e].get("status") == "current":
            eds[w].append(e)
    rows, groups = [], collections.defaultdict(lambda: [0, 0])
    for w in eds:
        for e in sorted(eds[w]):
            k = L.now[w]
            fs = L.files[e] or ["(file not in this folder)"]
            card = {None: "no", e: "yes"}.get(L.card_edition(w), "of a replaced edition")
            for g in {"/".join(f.split("/")[1:-1]) or "." if f.startswith("texts/") else "elsewhere" for f in fs}:
                groups[g][0] += 1                # a work with files in two folders counts in both
                groups[g][1] += card == "yes"
            ev = "; ".join(f"{n} {v}" for n, v in (("title", k.get("title_evidence")), ("authors", k.get("authors_evidence")),
                                                  ("version", L.now[e].get("label_evidence"))) if v and v != "not confirmed")
            x = L.originals.get(e, {})
            rows.append([w, k.get("kind") or "", card, one(k.get("title")) or "not confirmed", version(L, e),
                         x.get("year", ""), one(k.get("authors")) or "not confirmed", "; ".join(fs), x.get("original", ""),
                         e, ev or "none", " ".join(sorted(forms[w])), " ".join(L.later(w)), what.get(w, "") if card != "no" else ""])
    rows.sort(key=lambda r: (r[1], r[3].lower(), r[0], r[9]))
    head = ["work", "kind", "card", "title", "version", "year", "authors", "file", "original", "edition",
            "evidence_passages", "other_forms", "later_version", "what_it_is"]
    table = "\n".join("\t".join(r) for r in [head] + rows) + "\n"
    try:
        put("GROUPS.tsv", "folder_under_texts\tworks\twith_card\n" + "".join(f"{g}\t{n}\t{c}\n" for g, (n, c) in sorted(groups.items())))
        put("LIST.tsv", table)
    except OSError as x:
        sys.exit(f"the lists cannot be written here: {x}")
    print(f"LIST.tsv: {len(rows)} works, {sum(r[2] == 'yes' for r in rows)} with a card, "
          f"{sum(r[2] == 'no' for r in rows)} without, "
          f"{sum(r[2].startswith('of') for r in rows)} with a card of a replaced edition; GROUPS.tsv: {len(groups)} folders")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("find")
    p.add_argument("words", nargs="+")
    p.add_argument("--work", nargs="+", action="extend")
    p.add_argument("--limit", type=int, default=8)
    p.add_argument("--phrase", action="store_true")
    p.add_argument("--all", action="store_true")
    p.set_defaults(go=find)
    p = sub.add_parser("read")
    p.add_argument("ids", nargs="+", metavar="ID")
    p.add_argument("--around", type=int, default=0)
    p.set_defaults(go=read)
    p = sub.add_parser("about")
    p.add_argument("work")
    p.set_defaults(go=about)
    sub.add_parser("used").set_defaults(go=used)
    sub.add_parser("write-list").set_defaults(go=write_list)
    a = ap.parse_args(argv)
    a.go(a)


if __name__ == "__main__":
    main()
