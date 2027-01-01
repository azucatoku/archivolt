"""The material of one project: what it rests on, and what was decided. GUIDE.md beside this file says how to work with it.

  python box.py new PROJECT             makes PROJECT/자료함 with this program and the guide, and names it in PROJECT/CLAUDE.md
  python box.py add FILE --title T --from WHERE [--day D] [--version V] [--terms T] [--until D] [--text FILE]
                    [--replaces S1 ... [--keeps S2 ...]] [--amends S1 --what "p. 32: ...; p. 40: ..." [--amends S2 --what ...]]
  python box.py see S3 PAGE "..."       what is to be seen there: a drawing, a photograph, a table; a later note takes the place of the earlier one
  python box.py find WORDS...           in the sources in force and the decisions in force
  python box.py read S3 [PAGE] | D7
  python box.py decide [FILE]           notes a decision, or a list of them; without a file: the form
  python box.py check [--reviewed WHO STATE]  what is open, and the state of the box; --reviewed: WHO has read all decisions again beside the sources, as they were in STATE
  python box.py copy                    the second copy, at the place that far.txt beside this file names; `check` says when there is something new to copy
  python box.py back NAME PROJECT       makes PROJECT/자료함 out of the copy of the project NAME, when it was lost

sources.jsonl and decisions.jsonl only grow; what is in force follows from them. A source that was replaced lies in old/
and has no text any more, so that no search finds it. 한눈에.md is written anew each time, for reading. --day: when it was
got, if not today; --version: which edition, or its date. Python 3.10 or newer; PyMuPDF for the text of a PDF."""
import argparse, contextlib, datetime, hashlib, io, json, os, re, shlex, shutil, subprocess, sys, tarfile, tempfile, unicodedata, urllib.parse, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
FORM = {"by": "who decided: the architect, or the model", "what": "what was decided, with its number", "why": "in a sentence or two",
        "rests_on": [{"source": "S3", "page": "12", "quote": "the words as they stand there, in their own language"},
                     {"source": "S3", "page": "14", "seen": "what was read off a drawing, a photograph or a table, and where on the page"},
                     {"assumption": "what nothing supports yet"}],
        "replaces": None}
NEAR = ("box.py", "GUIDE.md", "far.txt")                    # what a new box gets from here
OWN = (".lock", ".copied")                                  # of this folder alone, and in no copy
PLAIN = str.maketrans("‘’“”–—−", "''\"\"---")


class Stop(Exception):
    """what is wrong with what was asked"""


def second():
    """[the command that reaches the second copies (keep.py on another computer), and folders that it needs in PATH], a line each, as BOX_FAR or far.txt beside this file says it;
    [] when there is no such place"""
    path = os.path.join(HERE, "far.txt")
    return (os.environ.get("BOX_FAR") or (held(path).decode("utf-8-sig") if os.path.exists(path) else "")).strip().splitlines()


@contextlib.contextmanager
def alone(folder):
    """one command at a time, for several come at once and each counts the lines to give its number; the lock ends with the program, however it ends"""
    with open(os.path.join(folder, ".lock"), "a+b") as f:
        if os.name == "nt":
            import msvcrt
            for left in range(30, -1, -1):
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)       # it tries for ten seconds
                    break
                except OSError:
                    if not left:
                        raise Stop("another command has been at work here for five minutes: nothing was done")
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        yield


def today():
    return os.environ.get("BOX_TODAY") or str(datetime.date.today())


def even(text):
    """without blanks and line ends, which part the same words differently in a PDF and in a quotation; signs and points stay"""
    return re.sub(r"[\s\u00ad]", "", unicodedata.normalize("NFKC", text).translate(PLAIN).casefold())


def stands(quote, text):
    """does the quotation stand in the text, also over a word parted at a line end, and not as a piece of a longer number"""
    q = re.escape(even(quote))
    q = (r"(?<![\d.,+-])" if quote.strip()[0].isdigit() else "") + q + (r"(?![.,]?\d)" if re.search(r"\d[.,]?\s*$", quote) else "")
    return any(re.search(q, even(t)) for t in (text, re.sub(r"(?<=[^\W\d_])-[ \t]*\n\s*(?=[^\W\d_])", "", text)))


def looked_for(word):
    """a word as it may stand in a text: also parted at a line end, where a Korean word has no hyphen, and with a hyphen or without"""
    gap = lambda m: r"(?:[-\u00ad]\s*|\n)?" if re.match("[가-힣]{2}", m.string[m.start() - 1:]) else r"(?:[-\u00ad]\s*)?"
    letters = re.sub(r"(?<=[^\W\d_])[-\u00ad](?=[^\W\d_])", "", unicodedata.normalize("NFKC", word).translate(PLAIN))
    return re.compile(re.sub(r"(?<=[^\W\d_])(?=[^\W\d_])", gap, re.sub(r"(?:\\?\s)+", lambda _: r"\s+", re.escape(letters))), re.I)


def sha(path):
    return hashlib.sha256(held(path)).hexdigest()


def held(path):
    with open(path, "rb") as f:
        return f.read()


def pages_of(path, data):
    """{page: text} of a PDF or a text that holds `data`, or {} of any other file"""
    end = os.path.splitext(path)[1].lower()
    if end == ".pdf":
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return {str(i): p.get_text() for i, p in enumerate(doc, 1)}
    if end not in (".txt", ".md", ".csv"):
        return {}
    text = re.sub("\r\n?", "\n", data.decode("utf-8-sig"))
    before, *parts = re.split(r"(?m)^\[page ([^\]\n]+)\](?:\n|\Z)", text)             # the form in which text/ is written too
    if parts and before.strip():
        raise Stop(f"{path}: something stands before the first line [page ...]")
    if len(set(parts[::2])) < len(parts[::2]):
        raise Stop(f"{path}: two pages have the same number")
    return dict(zip(parts[::2], parts[1::2])) if parts else {"1": before}


class Box:
    def __init__(self, folder):
        self.folder = folder
        rows, done = self.lines("sources.jsonl"), self.lines("decisions.jsonl")
        self.sources = {x["id"]: x for x in rows if "id" in x}
        self.newer = {old: x["id"] for x in self.sources.values() for old in x["replaces"]}
        self.all = {x["id"]: x for x in done if "id" in x}
        self.state = len(rows) + len(done)                      # both only grow: the same number is the same box
        read, self.changes, self.seen = ([x["up_to"] for x in done if "reviewed" in x] or [0])[-1], [], {}
        for n, x in enumerate(rows, 1):
            if "seen" in x:
                other, name = (x["seen"], x["page"]) in self.seen, f"{x['seen']} p.{x['page']}"
                self.seen[x["seen"], x["page"]] = x["what"]
            else:
                other, name = x["amends"] or not all(self.same(old, x["id"]) for old in x["replaces"]), x["id"]
                self.seen.update({(x["id"], page): what for (old, page), what in self.seen.items() if old in x["replaces"] and self.same(old, x["id"])})
            if other and n > read:
                self.changes.append(name)
        gone = {x["replaces"] for x in self.all.values()}
        self.decisions = {k: x for k, x in self.all.items() if k not in gone}
        last = max((n for n, x in enumerate(done) if "reviewed" in x), default=-1)
        self.changes += [x["id"] for x in done[last + 1:] if x["replaces"]]

    def path(self, *parts):
        return os.path.join(self.folder, *parts)

    def lines(self, name):
        if not os.path.isfile(self.path(name)):
            raise Stop(f"{name} is gone. Write nothing here before it is back from a copy")
        rows = []
        with open(self.path(name), "rb") as f:
            for n, x in enumerate(f, 1):
                try:
                    rows += [json.loads(x[:x.index(b"\n")])] if x.strip() else []
                except ValueError:
                    raise Stop(f"line {n} of {name} was cut off or spoiled. Write nothing here before it is back from a copy")
        if [x["n"] for x in rows] != list(range(1, len(rows) + 1)):
            raise Stop(f"the numbers `n` in {name} do not run on: a line is gone or came in twice. Write nothing here before that is put right")
        return rows

    def same(self, a, b):
        """is it the same file with the same text"""
        return all(self.sources[a][x] == self.sources[b][x] for x in ("sha256", "text_sha256"))

    def note(self, name, x):
        with open(self.path(name), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"n": len(self.lines(name)) + 1, **x}, ensure_ascii=False) + "\n")
        self.__init__(self.folder)
        self.show()

    def name(self):
        """of the project, and of its copy on the server"""
        return os.path.basename(os.path.dirname(os.path.realpath(self.folder)))        # as it is written on the disk: Windows takes School for school

    def copied(self, now=False):
        """is it on the server as it is now; `now`: it is"""
        mark, path = "\n".join([self.name(), sha(self.path("sources.jsonl")), sha(self.path("decisions.jsonl"))]), self.path(".copied")
        if now:
            with open(path, "w", encoding="utf-8") as f:
                f.write(mark)
        elif os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                now = f.read() == mark
        return now

    def original(self, sid):
        return self.path("old" if sid in self.newer else "originals", self.sources[sid]["file"])

    def text(self, sid):
        """{page: text}, as the file has it"""
        path = self.path("text", sid + ".txt")
        return pages_of(path, held(path)) if os.path.isfile(path) else {}

    def pages(self, sid):
        """{page: text} with what was seen there"""
        got = self.text(sid)
        for (s, page), what in self.seen.items():
            if s == sid:
                got[page] = f"{got.get(page, '').rstrip()}\n(seen: {what})\n".lstrip()
        return got

    def source(self, sid, page=None):
        if sid not in self.sources:
            raise Stop(f"there is no source {sid}")
        if sid in self.newer:
            raise Stop(f"{sid} is no longer in force: {self.newer[sid]} took its place")
        if page and (has := self.text(sid)) and page not in has:
            raise Stop(f"{sid} has no page {page}, only {', '.join(has)}")
        return self.sources[sid]

    def now(self, sid):
        while sid in self.newer:
            sid = self.newer[sid]
        return sid

    def amends(self, sid):
        """{source: what it changes in this one}"""
        all_ = {k: "; ".join(a["what"] for a in x["amends"] if self.now(a["source"]) == sid) for k, x in self.sources.items() if k not in self.newer}
        return {k: what for k, what in all_.items() if what}

    def marks(self, sid):
        """what has to be known before anything of this source is used"""
        until = self.sources[sid]["until"]
        return [f"{k} changes {sid}: {what}" for k, what in self.amends(sid).items()] + ([f"{sid} held until {until}"] if until and until < today() else [])

    def where(self, r):
        """(source, page) where what a decision rests on stands today, or None"""
        sid = self.now(r["source"])
        if self.same(sid, r["source"]):
            return sid, r["page"]
        return next(((sid, p) for p, t in self.text(sid).items() if "quote" in r and stands(r["quote"], t)), None)

    def rests(self, d):
        """[(what the decision rests on, what is open about it)]"""
        for r in d["rests_on"]:
            if "assumption" in r:
                yield f"가정: {r['assumption']}", ""
                continue
            at, until = self.where(r), self.sources[self.now(r["source"])]["until"]
            yield f"{' '.join(at or (r['source'], r['page']))}쪽 " + (f"“{r['quote']}”" if "quote" in r else f"(본 것) {r['seen']}"), \
                "DECIDE AGAIN: this does not stand in the version in force" if not at else f"LOOK AGAIN: {at[0]} held until {until}" if until and until < today() else ""

    def put(self, does, *paths):
        """does something with a file. What is in force stands in the two records; a file that another program has open follows at a later command"""
        try:
            does(*paths)
        except OSError as e:
            print(f"Nothing is lost; only {os.path.basename(paths[0])} stays as it was for now: {e.strerror}. Is it open in another program? Close it there and run `check`")

    def tidy(self):
        """what was replaced lies in old/ and has no text"""
        for sid in self.newer:
            file, text = self.sources[sid]["file"], self.path("text", sid + ".txt")
            if os.path.exists(self.path("originals", file)):
                self.put(os.replace, self.path("originals", file), self.path("old", file))
            if os.path.exists(text):
                self.put(os.remove, text)

    def show(self):
        out = [f"# 한눈에 ({today()})", "", "프로그램이 쓰는 글입니다. 고치지 않습니다.", ""]
        if self.changes:
            out += [f"**바뀐 것이 있습니다({', '.join(self.changes)}). 아래의 정한 것을 모두 다시 읽어야 합니다.**", ""]
        out += ["## 정한 것", ""]
        for k, d in self.decisions.items():
            out += [f"- **{k}** {d['what']} ({d['by']}, {d['day']})", f"  - 까닭: {d['why']}"]
            out += [f"  - {what}{' ⚠ ' + bad if bad else ''}" for what, bad in self.rests(d)]
        out += ["", "## 지금 유효한 자료", ""]
        for k, x in self.sources.items():
            if k not in self.newer:
                out.append(f"- **{k}** {x['title']} ({', '.join(filter(None, [x['version'], x['day'] + ' 받음', x['terms']]))}): {x['from']}")
                out += [f"  - ⚠ {m}" for m in self.marks(k)]
        def write(path):
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(out) + "\n")
        self.put(write, self.path("한눈에.md"))


def new(project):
    if not os.path.isdir(project):
        raise Stop(f"there is no folder {project}")
    folder = os.path.join(project, "자료함")
    if os.path.exists(folder):
        raise Stop(f"{folder} is there already")
    named(project)
    for name in ("originals", "old", "text"):
        os.makedirs(os.path.join(folder, name))
    for name in NEAR:
        if os.path.exists(os.path.join(HERE, name)):
            shutil.copy(os.path.join(HERE, name), folder)
    for name in ("sources.jsonl", "decisions.jsonl"):
        open(os.path.join(folder, name), "x").close()
    with open(os.path.join(folder, "ID"), "x") as f:
        f.write(uuid.uuid4().hex)                           # so that the copy of another project of the same name is not written over
    Box(folder).show()
    print(f"{folder}; {os.path.join(project, 'CLAUDE.md')} names it")


def named(project):
    path = os.path.join(project, "CLAUDE.md")
    if os.path.exists(path):
        try:
            if "## 자료함" in held(path).decode("utf-8"):
                return
        except ValueError:
            raise Stop(f"{path} is no UTF-8, and a paragraph has to be added to it: save it as UTF-8 first, then once more")
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write("\n## 자료함\n\nBefore any design work here read `자료함/GUIDE.md` and `자료함/한눈에.md` and run `python 자료함/box.py check`. Every number and claim in "
                "the design comes from there or goes in there first; what was collected or decided and does not stand there is lost to the next session.\n")


def far(does, name, given=None):
    """what the server answers, as an open file"""
    if not second():
        raise Stop("there is no second place for copies: far.txt beside box.py would hold the command that reaches it")
    out = tempfile.TemporaryFile()
    command, *folders = second()
    r = subprocess.run([*shlex.split(command), does, urllib.parse.quote(name)], stdin=given or subprocess.DEVNULL, stdout=out, stderr=subprocess.PIPE,
                       env={**os.environ, "PATH": os.pathsep.join([os.environ["PATH"], *folders])})
    if r.returncode:
        raise Stop("no copy was made or fetched. The server says: " + (r.stderr.decode("utf-8", "replace").strip().split("\n")[-1] or f"nothing ({r.returncode})"))
    out.seek(0)
    return out


def copy(box):
    box.show()
    name, there = box.name(), {}
    for at, folders, names in os.walk(box.folder):
        folders[:] = [x for x in folders if x != "__pycache__"]
        there.update({os.path.relpath(os.path.join(at, x), box.folder).replace(os.sep, "/"): sha(os.path.join(at, x)) for x in names if x not in OWN})
    known = json.load(far("has", name))
    new = [p for p, x in there.items() if known.get(p) != x]
    with tempfile.TemporaryFile() as f:
        with tarfile.open(fileobj=f, mode="w|") as tar:
            data = json.dumps(there).encode()
            x = tarfile.TarInfo(".LIST")
            x.size = len(data)
            tar.addfile(x, io.BytesIO(data))
            for p in new:
                tar.add(box.path(p), p)
        f.seek(0)
        far("take", name, f)
    box.copied(True)
    print(f"{name}: {len(there)} files are on the server, {len(new)} of them sent now")


def back(name, project):
    whole = os.path.join(project, "자료함")
    if not os.path.isdir(project) or os.path.exists(whole):
        raise Stop(f"{whole} is there already: put it aside first" if os.path.exists(whole) else f"there is no folder {project}")
    with far("give", name) as f, tarfile.open(fileobj=f, mode="r|") as tar:
        want = json.load(tar.extractfile(tar.next()))
        folder = tempfile.mkdtemp(prefix=".자료함_", dir=project)            # it gets its name when all is there
        for x in (x for x in tar if x.name in want):
            path = os.path.join(folder, *x.name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as to:
                shutil.copyfileobj(tar.extractfile(x), to)
    for part in ("originals", "old", "text"):
        os.makedirs(os.path.join(folder, part), exist_ok=True)
    wrong = [p for p, x in want.items() if not os.path.isfile(os.path.join(folder, p)) or sha(os.path.join(folder, p)) != x]
    if wrong:
        raise Stop(f"not all is as it was when it was copied: {', '.join(wrong)}. What came lies in {folder}")
    if Box(folder).name() == name:
        Box(folder).copied(True)
    named(project)
    os.rename(folder, whole)
    print(f"{whole}: {len(want)} files. What was written after the last `copy` is not in it")


def add(box, a):
    a.replaces, a.keeps, a.amends, a.what = list(dict.fromkeys(a.replaces or [])), a.keeps or [], a.amends or [], a.what or []
    for sid in [*a.replaces, *a.keeps, *a.amends]:
        box.source(sid)
    if len(a.amends) != len(a.what) or len(set(a.amends)) < len(a.amends) or not all(a.what):
        raise Stop("--amends and --what go together, once for each source that it changes: which one, and what on which pages")
    a.day, a.until = (day and str(datetime.date.fromisoformat(day)) for day in (a.day, a.until))
    for old in a.replaces:                                  # nothing goes out of force, or stays in it, in silence
        rest = box.amends(old).keys() - {*a.replaces, *a.keeps}
        if rest:
            raise Stop(f"{', '.join(sorted(rest))} changes {old}: does the new one take its place too (--replaces {old} {' '.join(sorted(rest))}), or does it still hold (--keeps)?")
        for was in box.sources[old]["amends"]:
            if box.now(was["source"]) not in [*a.replaces, *a.amends]:
                raise Stop(f"{old} changes {box.now(was['source'])}: say with --amends and --what what the new one changes there")
    data = held(a.file)                                     # read once: another program may save it anew meanwhile
    came = hashlib.sha256(data).hexdigest()
    twin = next((k for k, x in box.sources.items() if x["sha256"] == came and box.now(k) not in a.replaces), None)
    if twin:
        raise Stop(f"this file is {twin} already")
    pages = pages_of(a.text, held(a.text)) if a.text else pages_of(a.file, data)
    sid = f"S{len(box.sources) + 1}"
    name, text = f"{sid}_{os.path.basename(a.file)}", box.path("text", sid + ".txt")
    with open(box.path("originals", name), "wb") as f:
        f.write(data)
    if pages:
        with open(text, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(f"[page {p}]\n{t.rstrip()}\n" for p, t in pages.items()))
    elif os.path.exists(text):                              # of an `add` that was cut off before this number was given
        os.remove(text)
    box.note("sources.jsonl", {"id": sid, "title": a.title, "from": a.where, "day": a.day or today(), "version": a.version, "terms": a.terms, "until": a.until,
                               "replaces": a.replaces, "amends": [{"source": sid, "what": what} for sid, what in zip(a.amends, a.what)],
                               "file": name, "sha256": came, "text_sha256": sha(text) if pages else None})
    box.tidy()
    print(f"{sid}: {len(pages)} pages")
    bare = [p for p, t in pages.items() if len(even(t)) < 40]
    if bare or not pages:
        print(f"hardly any text on {'page ' + ', '.join(bare) if pages else 'it'}: look at the original, and note what is worth finding with `see {sid} PAGE \"...\"`")
    if sid in box.changes:
        changed(box)


def changed(box):
    print("The ground has changed. Take the state from `check` FIRST; then read ALL decisions again beside the sources (한눈에.md), not only those named here; then `check --reviewed WHO STATE`.")
    show_open(box)


def see(box, sid, page, what):
    box.source(sid, page)
    before = (sid, page) in box.seen
    box.note("sources.jsonl", {"seen": sid, "page": page, "what": what, "day": today()})
    if before and box.decisions:
        changed(box)


def find(box, words):
    places = [(f"{sid} p.{page}  {x['title']}", text, box.marks(sid))
              for sid, x in box.sources.items() if sid not in box.newer for page, text in box.pages(sid).items()]
    stale = ["not read again since something changed"] if box.changes else []
    places += [(f"{k}  decided {d['day']} by {d['by']}", " ".join([d["what"], "Why:", d["why"], *(r for r, _ in box.rests(d))]),
                stale + [bad for _, bad in box.rests(d) if bad]) for k, d in box.decisions.items()]
    places = [(head, re.sub(r"[^\S\n]+", " ", unicodedata.normalize("NFKC", text).translate(PLAIN)), marks) for head, text, marks in places]
    words = [looked_for(w) for w in words]
    count = [sum(bool(w.search(unicodedata.normalize("NFKC", head)) or w.search(text)) for w in words) for head, text, _ in places]
    best = max(count, default=0)
    for n, (head, text, marks) in zip(count, places):
        if n and n == best:
            at = min((m.start() for w in words if (m := w.search(text))), default=0)
            print(f"{head}\n   ...{' '.join(text[max(0, at - 80):at + 160].split())}...", *(f"\n   ! {m}" for m in marks), sep="")
    print(f"{count.count(best) if best else 0} places with {best} of the {len(words)} words. They are looked for as written: try other words, and the other language, too.")


def read(box, ident, page=None):
    if ident in box.all:
        d = box.all[ident]
        print(f"{ident}  {d['what']}\n{d['by']}, {d['day']}. {d['why']}", *(f"- {r}{'  ! ' + bad if bad else ''}" for r, bad in box.rests(d)), sep="\n")
        print("" if ident in box.decisions else "NO LONGER IN FORCE: a later decision took its place")
        return
    x = box.source(ident, page)
    print(f"{ident}  {x['title']}  {x['version'] or ''}\n{x['from']}, {x['day']}\noriginal: {box.original(ident)}", *(f"! {m}" for m in box.marks(ident)), sep="\n")
    for p, t in box.pages(ident).items():
        if page in (None, p):
            print(f"[page {p}]\n{t}")


def wrong(box, x):
    if not isinstance(x, dict) or x.keys() != FORM.keys():
        return [f"the fields are {', '.join(FORM)}"]
    bad = [f"{k} is empty" for k in ("by", "what", "why") if not (isinstance(x[k], str) and x[k].strip())]
    if x["replaces"] is not None and x["replaces"] not in box.decisions:
        bad.append(f"replaces: {x['replaces']} is no decision in force")
    if not (isinstance(x["rests_on"], list) and x["rests_on"]):
        return bad + ["rests_on is empty: name a source or an assumption"]
    for r in x["rests_on"]:
        if not isinstance(r, dict) or r.keys() not in [f.keys() for f in FORM["rests_on"]] or not all(isinstance(v, str) and v.strip() for v in r.values()):
            bad.append(f"rests_on takes source, page and quote; or source, page and seen; or assumption; all of them words: {json.dumps(r, ensure_ascii=False)}")
        elif "source" in r:
            try:
                box.source(r["source"], r["page"])
            except Stop as e:
                bad.append(str(e))
                continue
            text = box.text(r["source"]).get(r["page"], "")
            if "quote" in r and not stands(r["quote"], text):
                bad.append(f"the quote does not stand on {r['source']} p.{r['page']}: {r['quote']!r}")
            elif "quote" in r and len(even(r["quote"])) < 10 and even(r["quote"]) not in map(even, text.split("\n")):
                bad.append(f"the quote {r['quote']!r} is too short to be found again: take the sentence")
    return bad


def decide(box, file=None):
    if not file:
        print(json.dumps(FORM, ensure_ascii=False, indent=1))
        return
    with open(file, encoding="utf-8-sig") as f:
        got = json.load(f)
    got = got if isinstance(got, list) else [got]
    bad = [f"{i}: {b}" for i, x in enumerate(got, 1) for b in wrong(box, x)]
    if bad:
        raise Stop("nothing was noted:\n" + "\n".join(bad))
    for x in got:
        did = f"D{len(box.all) + 1}"
        box.note("decisions.jsonl", {"id": did, "day": today(), **x})
        print(did, *(f"! {m}" for s in dict.fromkeys(r["source"] for r in x["rests_on"] if "source" in r) for m in box.marks(s)), sep="\n")
    if any(x["replaces"] for x in got):
        changed(box)


def show_open(box, who=None):
    """prints what is open, and gives back all of it but the reading of all decisions, which `who` has just done"""
    bad = []
    for sid, x in box.sources.items():
        for path, was, why in ((box.original(sid), x["sha256"], "an original stays as it came"),
                               (box.path("text", sid + ".txt"), None if sid in box.newer else x["text_sha256"], "without it nothing is found")):
            if was and not (os.path.isfile(path) and sha(path) == was):
                bad.append(f"{path} is gone or was changed; {why}")
    known = {x["file"] for x in box.sources.values()}
    bad += [f"originals/{n} was never added" for n in sorted(os.listdir(box.path("originals"))) if n not in known]
    bad += [f"{k} {d['what']}: {what}: {says}" for k, d in box.decisions.items() for what, says in box.rests(d) if says]
    for x in bad:
        print("open:", x)
    if box.changes and not who:
        print(f"open: {', '.join(box.changes)} changed the ground, and the {len(box.decisions)} decisions were not all read again since")
    return bad


def check(box, reviewed=None):
    who, state = reviewed or (None, None)
    if who and state != str(box.state):
        raise Stop(f"the state is {box.state}, not {state}: something was written since. Read what is new, then once more")
    bad = show_open(box, who)
    if who and bad:
        raise Stop("first what is open above")
    if who:
        box.note("decisions.jsonl", {"reviewed": today(), "by": who, "up_to": len(box.lines("sources.jsonl"))})
    box.show()
    for k, d in box.decisions.items():
        for r in d["rests_on"]:
            if "assumption" in r:
                print(f"assumed in {k}: {r['assumption']}")
    if box.state and second() and not box.copied():
        print("not yet on the server as it is now: `copy` at the end of the work")
    if os.path.exists(box.path("보낼것.txt")):
        print("a report waits in 보낼것.txt: send it, then remove the file")
    print(f"{len(box.sources) - len(box.newer)} sources and {len(box.decisions)} decisions in force" + (f"; state {box.state}" if bad or box.changes else "; nothing is open"))
    return bool(bad or box.changes)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="do", required=True)
    sub.add_parser("new").add_argument("project")
    q = sub.add_parser("add")
    q.add_argument("file")
    q.add_argument("--title", required=True)
    q.add_argument("--from", dest="where", required=True)
    for name in ("day", "version", "terms", "until", "text"):
        q.add_argument("--" + name)
    for name in ("amends", "what"):
        q.add_argument("--" + name, action="append")
    for name in ("replaces", "keeps"):
        q.add_argument("--" + name, nargs="+", action="extend")
    q = sub.add_parser("see")
    for name in ("source", "page", "what"):
        q.add_argument(name)
    sub.add_parser("find").add_argument("words", nargs="+")
    q = sub.add_parser("read")
    q.add_argument("id")
    q.add_argument("page", nargs="?")
    sub.add_parser("decide").add_argument("file", nargs="?")
    sub.add_parser("check").add_argument("--reviewed", nargs=2, metavar=("WHO", "STATE"))
    sub.add_parser("copy")
    q = sub.add_parser("back")
    for name in ("name", "project"):
        q.add_argument(name)
    a = p.parse_args(argv)
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(encoding="utf-8")
    try:
        if a.do == "new":
            return new(a.project)
        if a.do == "back":
            return back(a.name, a.project)
        if not os.path.isdir(os.path.join(HERE, "originals")):
            raise Stop("this is the program itself, not a box: `new PROJECT` makes one, with its own copy")
        with alone(HERE):
            box = Box(HERE)
            box.tidy()
            return {"add": lambda: add(box, a), "see": lambda: see(box, a.source, a.page, a.what), "find": lambda: find(box, a.words),
                    "read": lambda: read(box, a.id, a.page), "decide": lambda: decide(box, a.file), "check": lambda: check(box, a.reviewed), "copy": lambda: copy(box)}[a.do]()
    except (Stop, OSError, ValueError) as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
