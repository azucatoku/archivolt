#!/usr/bin/env python3
"""Source ledger: which source, which version and which passage everything in a
product rests on (specification: DESIGN.md beside this file).

One file, Python 3 standard library only. Used as a command-line tool
(``python3 ledger.py <command> ...``; ``--help`` on every command) and
importable (``main(argv)`` returns the exit status).

The store is ``<out>/ledger/ledger.sqlite``; ``init`` also copies this file to
``<out>/ledger/ledger.py`` and every command that changes the store rewrites
``<out>/ledger/export/*.jsonl``. ``<out>`` is ``--out``; without it, the folder
above this file when this file sits beside a store (the copy made by ``init``),
else ``out``. Nothing is written outside ``<out>``.

How the store keeps history: the rows of ``work``, ``edition``, ``occurrence``,
``passage``, ``item``, ``use``, ``relation`` and ``verdict`` are written once and
never changed. Every value that can change (titles, labels, statuses, states,
a relation's evidence) is a row of ``change`` (event number, entity, id, field,
value); its current value is the latest row, and the views ``work_now``,
``edition_now``, ``item_now``, ``use_now`` and ``relation_now`` show the rows
with their current values. Every command that changes the store appends one row
to ``event``. Reading ``change`` up to an event gives the store as it was then.

Exit status: 0 done, 1 refused (the message says what to do instead), 2 usage.
"""

import argparse
import difflib
import hashlib
import heapq
import importlib.machinery
import json
import multiprocessing
import os
import re
import shutil
import sqlite3
import stat as stat_mod
import sys
import time
import unicodedata
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from fractions import Fraction
from urllib.request import pathname2url

VERSION = "1"
ID_HEX = 12                      # hex digits of an id (section 2)
STORE_DIR = "ledger"
STORE_FILE = "ledger.sqlite"
EXPORT_DIR = "export"
NOT_CONFIRMED = "not confirmed"
WORK_KINDS = ("paper", "tool_doc", "other")
STAGES = ("preprint", "published", "release", "other", "unknown")
ITEM_KINDS = ("claim", "summary", "card", "list_field", "answer", "note", "other")
MODES = ("quote", "paraphrase", "context")
REL_KINDS = ("same_work_other_form", "restates", "derived_from", "cites", "series_next")
NEEDS_BOTH = ("same_work_other_form", "restates", "derived_from")
VERDICTS = ("valid", "invalid", "revised")
DYNAMIC = "dynamic"
REMOVED = "removed"
# passages (section 5)
PASSAGE_MAX, PASSAGE_MIN_CUT, PASSAGE_MIN = 1200, 400, 200
PAGE_RE = re.compile(r"^\[page (\d+)\]$")
ENDS_RE = re.compile(r"[.?!:][\"'”’»)\]]*$")
# replacement and scans (sections 6, 7)
PAIR_MIN = 0.6
TITLE_RATIO = 0.85
JACCARD_MIN = 0.15
SHINGLE = 5
TITLE_MIN_WORDS = 4
# the reference lists of a text (section 5): the heading, the headings that end a list, and what lines of entries look like
REF_HEAD_RE = re.compile(r"^\s*(?:#+\s*)?(?:\d+\.?\s*)?(references|bibliography|참고문헌)\s*:?\s*$", re.I)
REF_PERHAPS_RE = re.compile(r"^\s*[A-H](?:\.\d+)?\.?\s*$")                       # "A" may be an author's initial
REF_APPENDIX_RE = re.compile(r"^\s*(?:Appendix|APPENDIX|Appendices|APPENDICES|Supplementary|SUPPLEMENTARY)\b"
                             r"|^\s*[A-H]\.?(?:\s+[A-Z][A-Z&-]+){2}"                 # "B ADDITIONAL RELATED WORK"
                             r"|^\s*(?:Chapter|CHAPTER)\s+\d+\s*$")
REF_MARK_RES = [re.compile(r"^\s*" + x) for x in (r"\[\d{1,4}\]\s*(?:[^\s,;.)\]]|$)", r"\d{1,3}[.)]\s", r"•")]   # [12]  12.  •
REF_SIGN_RE = re.compile(                                                         # "Surname, A."  "A. Surname,"  a venue word
    r"[A-Z][a-zA-Z'\-]+,\s+[A-Z]\.|\b[A-Z]\.\s?(?:[A-Z]\.\s?)?[A-Z][a-zA-Z'\-]+,|Proceedings|Proc\.|Conference|Conf\.|Journal|"
    r"arXiv|preprint|\bIn:|\bpp\.|\b[vV]ol\.|\bdoi\b|DOI|https?://|\bPress\b|Workshop|Transactions|Trans\.|IEEE|ACM|Springer|"
    r"Elsevier|Symposium|Lecture Notes|LNCS|CEUR|ISBN|Association|University|NeurIPS|ICML|ICLR|AAAI|ACL|EMNLP|VLDB|SIGMOD|WWW")
REF_OTHER_RE = re.compile(                          # a year, "et al.", names at the start, a comma or "and" at the end
    r"\b(?:19|20)\d\d[a-z]?\b|\bet al\.|^(?:[A-Z][\w'.\-]*\s){1,3}[A-Z][\w'\-]+[,.](?:\s|$)|(?:,|\band)\s*$")
REF_START, REF_START_SHARE = 20, 0.35             # a list starts: of the next 20 lines, the share that looks like entries
REF_STAY, REF_STAY_SHARE = 40, 0.25               # it goes on: of the next 40 lines
REF_AGAIN_LIKE, REF_AGAIN_SIGNS, REF_AGAIN_LABELS = 12, 9, 4      # it is taken up again: of 20 lines, 12 like entries, and
                                                  # 9 with a sign (author's initials, venue) or 4 with a [12]
UNSET = object()
NO_END = 10 ** 9                                 # the end of a list that runs to the end of the text
ARXIV_RE = re.compile(r"(?:arxiv\s*:?\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(v\d+)?(?!\d)", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
# the scan for citations (section 6.6): the marks of entries and of the body, authors and years
UPPER = "A-Z" + "".join(chr(c) for c in (*range(0xC0, 0x250), *range(0x1E00, 0x1F00)) if chr(c).isupper())
ACCENTS = "\u0300-\u036f´`¨ˇˆ˜¸˚˝"                # an accent on its own, as extraction leaves it beside its letter
NAME = rf"[{UPPER}{ACCENTS}][\w'’‘{ACCENTS}\-\u2010\u2011]*"
PARTICLES = "van von de del della der den di da dos du la le el al bin ten ter zu af".split()
INITIALS_RE = re.compile(rf"(?:-?[{UPPER}]\.)+(?:-?[{UPPER}])?|[{UPPER}]{{1,3}}|Jr\.?|Sr\.?")   # "J."  "J.-P."  "KM"
YEAR = r"(?:19|20)\d\d"
NO_NAMES = ("in", "in:", "proceedings", "proc.", "url", "available", "accessed", "retrieved", "published")
LISTED_RE = re.compile(rf"\s*{NAME}\s[{UPPER}]{{1,3}}(?:,?\s(?:and\s|&\s)?{NAME}(?:[\s-]{NAME})?\s[{UPPER}]{{1,3}})*(?:,?\s+et al\.?)?,?\s\({YEAR}")
                                                 # "Maker AB, Other C (2020)": entries that end without a full stop
NAMES_RE = re.compile(rf"\s*(?:{NAME},\s[{UPPER}]\.|(?:{NAME}(?:\s(?:{NAME}|[{UPPER}]\.))+,\s+){{2}})")
                                                 # "Maker, A."  "Ann Maker, Bob Other, ": this can be no title
HYPHENS = "-\u00ad\u2010\u2011"
BRACKET_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
LABEL_RES = [re.compile(r"^\s*\[(\d{1,4})\]"), re.compile(r"^\s*(\d{1,3})[.)](?:\s|$)"),      # [12]  12.  12)
             re.compile(rf"^\s*(\d{{1,3}})\s+(?=[{UPPER}])")]                                     # 12 Ann Maker
LABELS_RE = re.compile("|".join(x.pattern for x in LABEL_RES))
LABEL_GAPS = (999, 3, 3)                         # a label of each kind follows another when it is at most this much higher
TAG_RE = re.compile(rf"^\s*\[([^\W\d][^\[\]\d]{{1,80}}\d{{2,4}}[a-z]?|{YEAR}[a-z]?)\]")          # [Maker et al., 2020]  [MO20]  [2020a]
BULLET_RE = re.compile(r"^\s*[•●▪■]\s*()")
TAGS_MIN = 5
TAG_MARKS_RE = re.compile(r"\[([^\W\d_][\w+\-]*\d\d[a-z]?(?:\s*[,;]\s*[^\W\d_][\w+\-]*\d\d[a-z]?)*)\]")   # [MO20, Oth21]
ROUND_RE = re.compile(r"\((\d{1,3}(?:\s*[-–,;]\s*\d{1,3})*)\)")                             # (12)  (3, 5)  (8–10)
ROUND_SHARE = 0.5                                # numbers in round brackets are marks when they name so many of the entries
SORTED_SHARE = 0.7                               # an author-year list is sorted: the share of its first lines in order
TAIL_LINES = 6                                   # so many lines at most are taken to the last entry of a list
YEAR_TO_TITLE = 30                               # characters between the year of an entry and the title after it
READERS, READERS_FROM = 24, 60                   # processes that read the texts, and from how many editions on
YEAR_RE = re.compile(rf"(?<![\w.\-–/])({YEAR})([a-z])?(?![\w/–]|[.\-]\d)")
YEAR_PLACE_RE = re.compile(rf"\(({YEAR})([a-z])?[,)]|(?:[.,]|\bal)\s+({YEAR})([a-z])?\.(?=\s|$)")  # "(2020)"  "Maker. 2020."
YEARS = rf"{YEAR}[a-z]?(?!\w)(?:\s*[,;&]\s*(?:and\s+)?(?:{YEAR}[a-z]?|[a-z])(?!\w))*"
MARK_RE = re.compile(                            # Maker et al. (2020)   Maker and Other, 2020a,b   Maker, Other & Third 2020
    rf"(?<![\w'’\-])({NAME})(?:\s+et\s+al\b\.?|((?:,\s+{NAME}){{0,12}},?\s+(?:and|&)\s+"
    rf"(?:(?:{NAME}|[{UPPER}]\.|{'|'.join(PARTICLES)})\s+){{0,3}}{NAME}))?(?:['’]s)?,?\s*[(\[]?\s*({YEARS})")
AUDIT_LINE_MIN = 40
AUDIT_SHOW = 3

# blanks: spaces, tabs and the Unicode spaces that extracted text carries
BLANK_CHARS = (" \t\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
               "\u202f\u205f\u3000")         # the tab and every Unicode space separator (Zs)
BLANKS_RE = re.compile("[" + BLANK_CHARS + "]+")
INDENT_RE = re.compile("^[" + BLANK_CHARS + "]*")


class Refused(Exception):
    """A request the ledger does not carry out (exit 1); the message says what to do instead. ``data`` (a dict)
    is added to the JSON output, e.g. every refused line of a batch."""

    def __init__(self, message, data=None):
        super().__init__(message)
        self.data = data or {}


class Usage(Exception):
    """A malformed command line (exit 2)."""


# ---------------------------------------------------------------------------------------------------------------
# Text: hashes, normalisation (section 4), passages (section 5), identifiers, shingles

def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_text(t):
    return sha256_bytes(t.encode("utf-8"))


def nfc(v):
    return unicodedata.normalize("NFC", v) if isinstance(v, str) else v


def normalise(text):
    """Section 4: NFC; CR LF and CR to LF; trailing blanks removed; runs of blanks inside a line collapsed to one,
    leading indentation kept; empty lines collapsed; the lines of a paragraph joined with one blank (a line that
    begins with indentation keeps its own line, so code keeps its shape); a hyphen at a line end is not rejoined;
    empty lines at the start and end removed, the first line keeping its indentation."""
    t = nfc(text).replace("\r\n", "\n").replace("\r", "\n")
    paras, cur = [], []
    for raw in t.split("\n"):
        line = raw.rstrip(BLANK_CHARS)
        if not line.strip(BLANK_CHARS):
            if cur:
                paras.append("".join(cur))
                cur = []
            continue
        ind = INDENT_RE.match(line).group(0)
        body = BLANKS_RE.sub(" ", line[len(ind):])
        if not cur:
            cur.append(ind + body)
        elif ind:
            cur.append("\n" + ind + body)
        else:
            cur.append(" " + body)
    if cur:
        paras.append("".join(cur))
    return "\n\n".join(paras)


def norm_sha(text):
    return sha256_text(normalise(text))


def split_lines(text):
    """The lines of a text with their own endings (LF, CR LF or CR only; a form feed is not a line end)."""
    return re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", text)


def _strip_end(s):
    return re.sub(r"(?:\r\n|\r|\n)$", "", s)


def split_passages(text):
    """Section 5. Returns [{seq, page, line_start, line_end, text}] (lines counted from 1; text exact)."""
    lines = split_lines(text)
    bare = [_strip_end(x) for x in lines]
    pages, page, cur = [], None, []
    for i, b in enumerate(bare):
        m = PAGE_RE.match(b.strip())
        if m:
            pages.append((page, cur))
            page, cur = int(m.group(1)), []
        else:
            cur.append(i)
    pages.append((page, cur))

    def length(s, e):
        return len("\n".join(bare[s:e + 1]))
    out = []
    for page, idxs in pages:
        blocks, blk = [], []
        for i in idxs:
            if bare[i].strip(BLANK_CHARS) == "":
                if blk:
                    blocks.append((blk[0], blk[-1]))
                    blk = []
            else:
                blk.append(i)
        if blk:
            blocks.append((blk[0], blk[-1]))
        no_empty = not any(bare[i].strip(BLANK_CHARS) == "" for i in idxs)
        pieces = []
        for s, e in blocks:
            if not (no_empty or length(s, e) > PASSAGE_MAX):
                pieces.append((s, e))
                continue
            start = s
            for i in range(s, e + 1):
                n = length(start, i)
                if (n >= PASSAGE_MIN_CUT and ENDS_RE.search(bare[i].rstrip(BLANK_CHARS))) or n >= PASSAGE_MAX:
                    pieces.append((start, i))
                    start = i + 1
            if start <= e:
                pieces.append((start, e))
        joined, carry = [], None
        for s, e in pieces:
            if carry is not None:
                s = carry
            if length(s, e) < PASSAGE_MIN:
                carry = s
            else:
                joined.append((s, e))
                carry = None
        if carry is not None:
            if joined:
                joined[-1] = (joined[-1][0], pieces[-1][1])
            else:
                joined.append((carry, pieces[-1][1]))
        for s, e in joined:
            out.append({"page": page, "line_start": s + 1, "line_end": e + 1,
                        "text": _strip_end("".join(lines[s:e + 1]))})
    for n, p in enumerate(out, 1):
        p["seq"] = n
    return out


FLOW_RE = re.compile("[" + BLANK_CHARS + "\r\n]+")


def flow_text(text):
    """Section 5: the text after NFC with every run of blanks and line breaks replaced by one blank, none at its
    ends."""
    return FLOW_RE.sub(" ", nfc(text)).strip(" ")


def _field(p, key):
    """A field of a passage row (sqlite3.Row or dict), None when the row has no such field."""
    try:
        return p[key]
    except (KeyError, IndexError):
        return None


def block_map(passages):
    """The blocks of an edition (section 5), rebuilt from its passages in sequence order: a block is a run of
    non-empty lines of one page; two passages continue one block when the second starts on the line after the
    first ends (a page mark or an empty line between them ends the block). Returns (blocks, spans): blocks
    ``[{"flow": flow text, "indented": a line begins with indentation}]`` in the order of the text, across pages;
    spans ``{passage_id: [(block index, start, end)]}``, the part of each block's flow text the passage holds
    (offsets into the flow text, end exclusive); each block also keeps its ``lines`` (for the normalised text of
    a block with indentation). Rows without line numbers start a block of their own."""
    blocks, spans, parts = [], {}, []
    cur, prev_end = None, None
    for p in passages:
        ls = _field(p, "line_start")
        if ls is None or prev_end is None or ls != prev_end + 1:
            cur = None
        mine = []
        for raw in split_lines(p["text"]):
            line = _strip_end(raw)
            if not line.strip(BLANK_CHARS):
                cur = None
                continue
            if cur is None:
                blocks.append({"flow": None, "indented": False, "lines": []})
                parts.append([0, []])
                cur = len(blocks) - 1
            if line[0] in BLANK_CHARS:
                blocks[cur]["indented"] = True
            blocks[cur]["lines"].append(line)
            f = flow_text(line)
            length, fl = parts[cur]
            start = length + (1 if fl else 0)
            fl.append(f)
            parts[cur][0] = start + len(f)
            if mine and mine[-1][0] == cur:
                mine[-1] = (cur, mine[-1][1], start + len(f))
            else:
                mine.append((cur, start, start + len(f)))
        spans[p["passage_id"]] = mine
        prev_end = _field(p, "line_end")
    for b, (_, fl) in zip(blocks, parts):
        b["flow"] = " ".join(fl)
    return blocks, spans


def kept_blocks(old_blocks, new_blocks):
    """Section 5: {old block index: new block index} of the blocks kept from one edition to the other: the flow text
    is that of exactly one block of each, and either neither block has a line that begins with indentation or the
    two are equal as normalised text (section 4), so that code never counts as kept on its words alone."""
    oc = Counter(b["flow"] for b in old_blocks)
    nc = Counter(b["flow"] for b in new_blocks)
    where = {b["flow"]: i for i, b in enumerate(new_blocks) if nc[b["flow"]] == 1}
    kept = {}
    for i, b in enumerate(old_blocks):
        f = b["flow"]
        if oc[f] != 1 or nc[f] != 1:
            continue
        nbk = new_blocks[where[f]]
        if (not b["indented"] and not nbk["indented"]) or \
                normalise("\n".join(b["lines"])) == normalise("\n".join(nbk["lines"])):
            kept[i] = where[f]
    return kept


def lies_in(spans, kept, new_index):
    """Section 7.1(b) for one old passage with ``spans`` (its block spans): the new passages its text lies in, in
    order (the first is the one it begins in), or None when it is not resegmented: a block it holds text of is not
    kept, or those blocks do not follow one another in the new edition in the same order with no other block between
    them. ``new_index``: {new block index: [(start, end, new passage id)]} in sequence order."""
    if not spans or any(b not in kept for b, _, _ in spans):
        return None
    dest = [kept[b] for b, _, _ in spans]
    if any(dest[k + 1] != dest[k] + 1 for k in range(len(dest) - 1)):
        return None
    out = []
    for b, s, e in spans:
        for ns, ne, pid in new_index.get(kept[b], []):
            if ns < e and s < ne and pid not in out:
                out.append(pid)
    return out or None


def new_block_index(new_spans, new):
    index = {}
    for n in new:
        for b, s, e in new_spans[n["passage_id"]]:
            index.setdefault(b, []).append((s, e, n["passage_id"]))
    return index


def identifiers(text):
    """{identifier: set of versions} of arXiv ids (``arxiv:NNNN.NNNNN``) and DOIs (``doi:10.x/y``, lower case)."""
    out = {}
    for m in ARXIV_RE.finditer(text):
        out.setdefault("arxiv:" + m.group(1), set()).update([m.group(2).lower()] if m.group(2) else [])
    for m in DOI_RE.finditer(text):
        out.setdefault("doi:" + m.group(1).rstrip(".,;)]}").lower(), set())
    return out


def words(text):
    return re.findall(r"\w+", normalise(text).lower())


def shingles(text):
    w = words(text)
    return {" ".join(w[i:i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)}


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def title_key(t):
    return normalise(t or "").lower()


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_id(letter, fields, hexlen=None):
    """Section 2: a letter and the first hex digits of the SHA-256 of a JSON array (UTF-8, NFC, no blanks)."""
    return letter + sha256_text(identity_json(fields))[:hexlen or ID_HEX]


def identity_json(fields):
    return json.dumps([nfc(f) for f in fields], ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------------------------------------------
# The store

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE event(n INTEGER PRIMARY KEY, at TEXT NOT NULL, command TEXT NOT NULL, args TEXT NOT NULL,
                   touched TEXT NOT NULL);
CREATE TABLE ids(id TEXT PRIMARY KEY, identity TEXT NOT NULL);
CREATE TABLE change(event INTEGER NOT NULL, entity TEXT NOT NULL, id TEXT NOT NULL, field TEXT NOT NULL, value TEXT);
CREATE INDEX change_key ON change(entity, id, field, event);
CREATE TABLE work(work_id TEXT PRIMARY KEY, created_event INTEGER NOT NULL);
CREATE TABLE edition(edition_id TEXT PRIMARY KEY, work_id TEXT NOT NULL, text_sha256 TEXT NOT NULL UNIQUE,
                     norm_sha256 TEXT NOT NULL, created_event INTEGER NOT NULL);
CREATE TABLE occurrence(edition_id TEXT NOT NULL, path TEXT NOT NULL, stage TEXT NOT NULL, note TEXT,
                        created_event INTEGER NOT NULL, PRIMARY KEY(edition_id, path));
CREATE TABLE passage(passage_id TEXT PRIMARY KEY, edition_id TEXT NOT NULL, seq INTEGER NOT NULL, page INTEGER,
                     line_start INTEGER NOT NULL, line_end INTEGER NOT NULL, text TEXT NOT NULL,
                     exact_sha256 TEXT NOT NULL, norm_sha256 TEXT NOT NULL);
CREATE INDEX passage_edition ON passage(edition_id, seq);
CREATE TABLE item(item_id TEXT PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, file TEXT NOT NULL,
                  absence_about TEXT, unsupported INTEGER NOT NULL, created_event INTEGER NOT NULL);
CREATE TABLE use(use_id TEXT PRIMARY KEY, item_id TEXT NOT NULL, target_kind TEXT NOT NULL, target_id TEXT NOT NULL,
                 mode TEXT NOT NULL, quote TEXT, target_fingerprint TEXT NOT NULL, created_event INTEGER NOT NULL);
CREATE INDEX use_target ON use(target_kind, target_id);
CREATE TABLE carried(use_id TEXT PRIMARY KEY, from_use_id TEXT NOT NULL, event INTEGER NOT NULL);
CREATE TABLE pairing(event INTEGER NOT NULL, old_edition TEXT NOT NULL, new_edition TEXT NOT NULL, old_passage TEXT,
                     new_passage TEXT, result TEXT NOT NULL, score REAL);
CREATE TABLE relation(rel_id TEXT PRIMARY KEY, kind TEXT NOT NULL, from_work TEXT NOT NULL, to_work TEXT NOT NULL,
                      created_event INTEGER NOT NULL);
CREATE TABLE cite_passage(cite_id TEXT PRIMARY KEY, rel_id TEXT NOT NULL, passage_id TEXT NOT NULL,
                          edition TEXT NOT NULL, origin TEXT NOT NULL, carried_from TEXT,
                          created_event INTEGER NOT NULL);
CREATE TABLE verdict(verdict_id TEXT PRIMARY KEY, target TEXT NOT NULL, verdict TEXT NOT NULL,
                     seen_fingerprint TEXT NOT NULL, by TEXT NOT NULL, note TEXT, replaced_by TEXT, at TEXT NOT NULL,
                     created_event INTEGER NOT NULL);
CREATE TABLE verdict_applied(verdict_id TEXT NOT NULL, event INTEGER NOT NULL, state_before TEXT, replaced_by TEXT,
                             PRIMARY KEY(verdict_id, event));
"""
NOW_FIELDS = OrderedDict([
    ("work", ("kind", "title", "title_evidence", "authors", "authors_evidence")),
    ("edition", ("label", "label_evidence", "supersedes", "change_kind", "status")),
    ("item", ("state",)),
    ("use", ("state",)),
    ("relation", ("status", "to_edition", "from_passage", "to_passage", "decided_by", "criterion")),
    ("cite_passage", ("open", "by_hand")),
])
KEYS = {"work": "work_id", "edition": "edition_id", "item": "item_id", "use": "use_id", "relation": "rel_id",
        "cite_passage": "cite_id"}
TABLES = ("event", "ids", "change", "work", "edition", "occurrence", "passage", "item", "use", "carried", "pairing",
          "relation", "cite_passage", "verdict", "verdict_applied")
ORDER = {"event": "n", "change": "event, rowid", "pairing": "event, rowid", "passage": "edition_id, seq",
         "verdict_applied": "event, verdict_id", "occurrence": "created_event, edition_id, path"}


def _view_sql(entity):
    key = KEYS[entity]
    cols = ", ".join(f"(SELECT c.value FROM change c WHERE c.entity='{entity}' AND c.id=t.{key} AND c.field='{f}' "
                     f"ORDER BY c.event DESC, c.rowid DESC LIMIT 1) AS {f}" for f in NOW_FIELDS[entity])
    return f"CREATE VIEW {entity}_now AS SELECT t.*, {cols} FROM {entity} t;"


def default_out():
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.isfile(os.path.join(here, STORE_FILE)):
        return os.path.dirname(here)
    return "out"


def store_path(out):
    return os.path.join(out, STORE_DIR, STORE_FILE)


def is_link(path):
    """A symbolic link, a junction or any other reparse point (never followed)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat_mod.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def links_under_store(out):
    """Paths under ``<out>/ledger/`` (that folder included) that are links: writing there could leave ``<out>``."""
    folder = os.path.join(out, STORE_DIR)
    found = [folder] if is_link(folder) else []
    if not found and os.path.isdir(folder):
        for d, dirs, fs in os.walk(folder):
            for name in dirs + fs:
                if is_link(os.path.join(d, name)):
                    found.append(os.path.join(d, name))
    return found


def inside(path, folder):
    """True when ``path``, resolved, lies inside ``folder``, resolved."""
    p, f = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
    return p == f or p.startswith(f.rstrip(os.sep) + os.sep)


def connect_read(path):
    """A read-only connection inside one read transaction, so that everything read through it is one state of the
    store (section 2). A store that another command is writing is waited for, then refused; a store that a writing
    command left half done is refused. ``immutable=1`` (no locks, no recovery) only where nothing can be written."""
    path = os.path.realpath(path)                         # the journal lies beside the file itself, not beside a link
    if not os.path.isfile(path):
        raise Refused(f"no ledger store at {path}; run 'init' first, or give --out (the folder that holds ledger/)")
    uri = "file:" + pathname2url(os.path.abspath(path)) + "?mode=ro"

    def opened(extra=""):
        con = sqlite3.connect(uri + extra, uri=True, timeout=BUSY_WAIT_S)
        try:
            con.execute("BEGIN")
            con.execute("SELECT count(*) FROM event").fetchone()
            return con
        except BaseException:
            con.close()
            raise
    try:
        return opened()
    except sqlite3.Error as exc:
        if is_busy(exc):
            raise Refused(BUSY)
        if os.path.exists(path + "-journal"):
            raise Refused(f"a writing command was cut off and left the store at {path} half written; run "
                          f"'ledger.py export' (where the store can be written): it puts the store back to its last "
                          "whole state, then ask again")
        if not writable(path):
            try:
                return opened("&immutable=1")
            except sqlite3.Error:
                pass
    raise Refused(f"the store at {path} cannot be opened even read-only; check the path and the file's permissions")


def writable(path):
    return os.access(path, os.W_OK) and os.access(os.path.dirname(os.path.abspath(path)), os.W_OK)


_OPEN = []                       # every connection a command opened; closed when main() returns
_WARNINGS = []                   # said with the command's output (e.g. exports behind a read-only store)
STALE_WARNING = ("the exports in ledger/export may be behind the store (an earlier command could not write them); "
                 "the store is the authority")
LOCK_FILE = "ledger.lock"
LOCK_WAIT_S = 60
READ_LOCK_WAIT_S = 2
BUSY_WAIT_S = 60                 # how long SQLite waits for a reader or a writer of the store file itself
BUSY = "the store is busy: another command is writing it, or reading it for long; try again in a moment"


def is_busy(exc):
    return isinstance(exc, sqlite3.OperationalError) and ("locked" in str(exc) or "busy" in str(exc))


class ExportFailed(Exception):
    """The store holds the change, the exports could not be written (exit 1)."""


class Lock:
    """One exclusive lock per store (``<out>/ledger/ledger.lock``), from before a changing command's transaction
    until after its exports: two writers never interleave."""

    def __init__(self, out, wait=None):
        self.path = os.path.join(out, STORE_DIR, LOCK_FILE)
        self.f = open(self.path, "a+b")
        try:
            deadline = time.time() + (LOCK_WAIT_S if wait is None else wait)
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        self.f.seek(0)
                        msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.time() >= deadline:
                        raise Refused("another ledger command holds the store's lock; try again when it has "
                                      "finished")
                    time.sleep(0.05)
        except BaseException:
            self.f.close()
            raise

    def release(self):
        if self.f.closed:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        finally:
            self.f.close()


def stale(con):
    """True when the store's exports are flagged as behind it."""
    r = con.execute("SELECT value FROM meta WHERE key='exports_stale'").fetchone()
    return bool(r and r[0] == "1")


def set_stale(path, value):
    con = sqlite3.connect(path, timeout=BUSY_WAIT_S)
    try:
        con.execute("INSERT OR REPLACE INTO meta VALUES ('exports_stale', ?)", ("1" if value else "0",))
        con.commit()
    finally:
        con.close()


def repair_exports(st):
    """All exports rewritten and the stale flag cleared (the caller holds the lock)."""
    write_exports(st, None)
    set_stale(st.path, False)


class Store:
    """One open store. ``write=True`` starts an event: changes are logged with its number and the whole command
    is one transaction (a refusal leaves the store as it was). Without it, one read transaction: one state of the
    store; ``copy=True`` (a long reading command) reads a copy in memory, so that writers need not wait for it."""

    def __init__(self, out, write=False, command=None, args=None, check=False, copy=False):
        self.out = out
        self.path = store_path(out)
        self.write = write
        self.check = check
        if check:
            # a changing command run as a check (ingest --check): a read command for the store, which is copied
            # into memory and changed there only; no lock, no export repair, nothing written (section 6.2)
            src = connect_read(self.path)
            if stale(src):
                _WARNINGS.append(STALE_WARNING)
            self.con = in_memory(src)
            self.lock = None
            self.con.execute("BEGIN")
            self.event = (self.con.execute("SELECT coalesce(max(n), 0) FROM event").fetchone()[0]) + 1
            self.counts = {}
            self.command, self.args, self.touched = command, list(args or []), {}
        elif write:
            if not os.path.isfile(self.path):
                raise Refused(f"no ledger store at {self.path}; run 'init' first, or give --out")
            if not writable(self.path):
                raise Refused("the store is read-only; read commands still work (items, show, editions, search, "
                              "impact, audit); make a writable copy of the product to change it")
            if links_under_store(out):
                raise Refused(f"a path under {os.path.join(out, STORE_DIR)} is a link; the ledger writes only into "
                              "real folders under --out: replace the link by a folder")
            self.lock, self.con = Lock(out), None
            try:
                self.con = sqlite3.connect(self.path, isolation_level=None, timeout=BUSY_WAIT_S)
                if stale(self.con):               # an earlier command's exports failed: repair them first
                    repair_exports(self)
                # changed pages stay in memory until the commit: written early (SQLite's cache is 2 MB) they would
                # lock every reader out until this command ends
                self.con.execute("PRAGMA cache_spill=OFF")
                self.con.execute("BEGIN IMMEDIATE")
            except BaseException:
                if self.con is not None:
                    self.con.close()
                self.lock.release()
                raise
            self.event = (self.con.execute("SELECT coalesce(max(n), 0) FROM event").fetchone()[0]) + 1
            self.counts = {t: self.con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
            self.command, self.args, self.touched = command, list(args or []), {}
        else:
            self.con = connect_read(self.path)
            self.event = None
            self.lock = None
            if stale(self.con):
                self.con.close()                          # its read transaction would block the repair
                repaired = False
                if writable(self.path) and not links_under_store(out):
                    try:
                        lock = Lock(out, READ_LOCK_WAIT_S)
                        try:
                            repair_exports(self)
                            repaired = True
                        finally:
                            lock.release()
                    except Exception:                     # a held lock or a failing export: answer anyway
                        repaired = False
                if not repaired:
                    _WARNINGS.append(STALE_WARNING)
                self.con = connect_read(self.path)
            if copy:
                self.con = in_memory(self.con)
        _OPEN.append(self.con)
        self.con.row_factory = sqlite3.Row
        self.now = {}
        self.undo = []                           # what `set` overwrote since the last savepoint
        self.in_lists = {}                       # {edition: its passages in reference lists}, as asked
        self._applied = None
        for r in self.con.execute("SELECT entity, id, field, value FROM change ORDER BY event, rowid"):
            self.now[(r[0], r[1], r[2])] = r[3]

    # -- reading
    def q(self, sql, *params):
        return self.con.execute(sql, params).fetchall()

    def one(self, sql, *params):
        return self.con.execute(sql, params).fetchone()

    def get(self, entity, ident, field):
        return self.now.get((entity, ident, field))

    def fts(self):
        return self.one("SELECT value FROM meta WHERE key='fts'")[0] == "fts5"

    # -- writing
    def touch(self, *ids):
        for i in ids:
            self.touched.setdefault(i)

    def register_id(self, ident, fields):
        """Record an id with its identity; two different identities giving one id are refused (section 2)."""
        identity = identity_json(fields)
        row = self.one("SELECT identity FROM ids WHERE id=?", ident)
        if row is not None and row[0] != identity:
            raise Refused(f"two different identities give the id {ident}; change a field of the new record "
                          "(for an item: its text or file) so that its id differs")
        if row is None:
            self.con.execute("INSERT INTO ids VALUES (?, ?)", (ident, identity))

    def set(self, entity, ident, field, value):
        if self.now.get((entity, ident, field), object()) == value and (entity, ident, field) in self.now:
            return False
        self.con.execute("INSERT INTO change VALUES (?, ?, ?, ?, ?)", (self.event, entity, ident, field, value))
        self.undo.append(((entity, ident, field), self.now.get((entity, ident, field), UNSET)))
        self.now[(entity, ident, field)] = value
        self.touch(ident)
        return True

    def finish(self):
        """Derived states, the event row, the transaction, the exports (a check: nothing, the copy is dropped)."""
        if self.check:
            self.abort()
            return
        recompute(self)
        self.con.execute("INSERT INTO event VALUES (?, ?, ?, ?, ?)",
                         (self.event, now_utc(), self.command, json.dumps(self.args, ensure_ascii=False),
                          json.dumps(list(self.touched), ensure_ascii=False)))
        changed = {t for t in TABLES if self.con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] != self.counts[t]}
        changed |= {r[0] for r in self.con.execute("SELECT DISTINCT entity FROM change WHERE event=?", (self.event,))}
        self.con.execute("INSERT OR REPLACE INTO meta VALUES ('exports_stale', '1')")
        self.con.execute("COMMIT")
        try:
            write_exports(self, changed)
            set_stale(self.path, False)
        except Exception as exc:
            raise ExportFailed(f"the store holds the change, but its exports could not be written "
                               f"({type(exc).__name__}: {exc}); run 'export' to repair them")
        finally:
            self.lock.release()

    def abort(self):
        try:
            self.con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        if self.lock is not None:
            self.lock.release()

    # -- savepoints: a batch line is applied whole or not at all
    def savepoint(self):
        self.con.execute("SAVEPOINT line")
        self.undo.clear()
        return len(self.touched)

    def release(self):
        self.con.execute("RELEASE line")

    def rollback_to(self, saved):
        self.con.execute("ROLLBACK TO line")
        self.con.execute("RELEASE line")
        for key, old in reversed(self.undo):
            if old is UNSET:
                del self.now[key]
            else:
                self.now[key] = old
        self.undo.clear()
        for i in list(self.touched)[saved:]:
            del self.touched[i]
        self._applied = None

    def close(self):
        self.con.close()

    # -- lookups
    def edition(self, eid):
        return self.one("SELECT * FROM edition WHERE edition_id=?", eid)

    def passage(self, pid):
        return self.one("SELECT * FROM passage WHERE passage_id=?", pid)

    def item(self, iid):
        return self.one("SELECT * FROM item WHERE item_id=?", iid)

    def use(self, uid):
        return self.one("SELECT * FROM use WHERE use_id=?", uid)

    def relation(self, rid):
        return self.one("SELECT * FROM relation WHERE rel_id=?", rid)

    def work_exists(self, wid):
        return self.one("SELECT 1 FROM work WHERE work_id=?", wid) is not None

    def editions_of(self, wid):
        return self.q("SELECT * FROM edition WHERE work_id=? ORDER BY created_event, edition_id", wid)

    def passages_of(self, eid):
        return self.q("SELECT * FROM passage WHERE edition_id=? ORDER BY seq", eid)

    def work_of_passage(self, pid):
        p = self.passage(pid)
        return self.edition(p["edition_id"])["work_id"] if p else None

    def applied(self):
        """{verdict target: [(event, verdict row)]} in the order the verdicts were applied."""
        if self._applied is None:
            self._applied = {}
            for r in self.q("SELECT a.event, v.* FROM verdict_applied a JOIN verdict v USING (verdict_id) "
                            "ORDER BY a.event, a.rowid"):
                self._applied.setdefault(r["target"], []).append((r["event"], r))
        return self._applied

    def state_changed_at(self, entity, ident, field="state"):
        r = self.one("SELECT max(event) FROM change WHERE entity=? AND id=? AND field=?", entity, ident, field)
        return r[0] or 0


def in_memory(src):
    """A copy of the store in memory; ``src`` is closed."""
    con = sqlite3.connect(":memory:", isolation_level=None)
    try:
        src.backup(con)
    finally:
        src.close()
    return con


def write_exports(st, tables=None):
    """``export/<table>.jsonl``, one per table (only ``tables`` when given: those a command changed); a table with
    values that change is written with their current values (its ``*_now`` view)."""
    folder = os.path.join(st.out, STORE_DIR, EXPORT_DIR)
    if links_under_store(st.out):
        raise Refused(f"a path under {os.path.join(st.out, STORE_DIR)} is a link; exports are not written")
    os.makedirs(folder, exist_ok=True)
    con = sqlite3.connect(st.path, timeout=BUSY_WAIT_S)
    con.row_factory = sqlite3.Row
    try:
        for t in TABLES:
            if tables is not None and t not in tables and os.path.isfile(os.path.join(folder, t + ".jsonl")):
                continue
            src = f"{t}_now" if t in NOW_FIELDS else t
            order = KEYS[t] if t in NOW_FIELDS else ORDER.get(t, "rowid")
            rows = con.execute(f"SELECT * FROM {src} ORDER BY {order}").fetchall()
            tmp = os.path.join(folder, t + ".jsonl.tmp")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                for r in rows:
                    f.write(json.dumps(dict(r), ensure_ascii=False, sort_keys=True) + "\n")
            for attempt in range(20):           # a reader of the old file (an indexer) may hold it for a moment
                try:
                    os.replace(tmp, os.path.join(folder, t + ".jsonl"))
                    break
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.05)
    finally:
        con.close()


# ---------------------------------------------------------------------------------------------------------------
# Derived states (section 3): items from their uses, uses of items from those items

def item_state(unsupported, absence, uses):
    """Section 3. ``uses``: [(use state, target kind, target item's state or None)]. A ``carried`` use is history
    and never counts as support."""
    if unsupported:
        return "unsupported"
    states = [s for s, _, _ in uses]
    if "suspect" in states:
        return "suspect"
    valid = [(k, ts) for s, k, ts in uses if s == "valid"]
    if absence or any(k == "passage" or ts != "unsupported" for k, ts in valid):
        return "ok"
    if valid:
        return "unsupported"                  # its only support is unsupported items
    return "invalid"


def recompute(st):
    """Item states, and the states of uses whose target is an item, to a fixed point; changes are logged.

    A use of an item is suspect while that item is suspect or invalid and valid while it is ok (or unsupported),
    unless a verdict on the use itself was applied at or after the item's last change of state: then the verdict
    holds (valid; invalid for invalid and revised)."""
    items = {r["item_id"]: r for r in st.q("SELECT item_id, unsupported, absence_about FROM item")}
    uses = st.q("SELECT use_id, item_id, target_kind, target_id FROM use")
    by_item = {}
    for u in uses:
        by_item.setdefault(u["item_id"], []).append(u)
    use_state = {u["use_id"]: st.get("use", u["use_id"], "state") for u in uses}
    istate = {i: st.get("item", i, "state") for i in items}
    last_change = {i: st.state_changed_at("item", i) for i in items}
    applied = st.applied()
    for _ in range(len(items) + len(uses) + 2):
        changed = False
        new_istate = {i: item_state(r["unsupported"], r["absence_about"],
                                    [(use_state[u["use_id"]], u["target_kind"],
                                      istate.get(u["target_id"]) if u["target_kind"] == "item" else None)
                                     for u in by_item.get(i, [])]) for i, r in items.items()}
        for i, s in new_istate.items():
            if s != istate[i]:
                istate[i] = s
                last_change[i] = st.event
                changed = True
        for u in uses:
            if u["target_kind"] != "item":
                continue
            v = (applied.get(u["use_id"]) or [None])[-1]
            if v is not None and v[0] >= last_change.get(u["target_id"], 0):
                want = "valid" if v[1]["verdict"] == "valid" else "invalid"
            else:
                want = "suspect" if istate.get(u["target_id"]) in ("suspect", "invalid") else "valid"
            if use_state[u["use_id"]] != want:
                use_state[u["use_id"]] = want
                changed = True
        if not changed:
            break
    for uid, s in use_state.items():
        st.set("use", uid, "state", s)
    for i, s in istate.items():
        st.set("item", i, "state", s)


# ---------------------------------------------------------------------------------------------------------------
# Shared pieces

def parse_use(spec, refs=False):
    """``passage:PID:quote:"text"``, ``passage:PID:paraphrase``, ``item:IID:context`` -> (kind, id, mode, quote).
    With ``refs`` (a batch), ``ref:NAME:MODE`` names another line of the file, and a use may be an object
    ``{target, mode, quote}`` with target ``passage:PID``, ``item:IID`` or ``ref:NAME``."""
    kinds = ("passage", "item", "ref") if refs else ("passage", "item")
    if isinstance(spec, dict):
        target, mode, quote = spec.get("target"), spec.get("mode"), spec.get("quote")
        if not isinstance(target, str) or target.split(":", 1)[0] not in kinds or ":" not in target \
                or mode not in MODES or set(spec) - {"target", "mode", "quote"}:
            raise Usage(f"use {json.dumps(spec)}: give {{target: passage:PID | item:IID | ref:NAME, mode: "
                        f"{' | '.join(MODES)}, quote}}")
        if (mode == "quote") != isinstance(quote, str) or (mode == "quote" and not quote.strip()):
            raise Usage(f"use {json.dumps(spec)}: a quote use needs quote (the words); other modes have none")
        return target.split(":", 1)[0], target.split(":", 1)[1], mode, quote
    if not isinstance(spec, str):
        raise Usage(f"use {spec!r}: a use is a string such as passage:PID:paraphrase, or an object")
    parts = spec.split(":", 3)
    if len(parts) < 3 or parts[0] not in kinds or parts[2] not in MODES:
        raise Usage(f"--use {spec!r}: write passage:PID:MODE or item:IID:MODE with MODE one of {', '.join(MODES)}, "
                    'and for quote add :"the words", e.g. passage:E1a2b3c4d5e6f#3:quote:"reaches 71%"')
    quote = None
    if parts[2] == "quote":
        if len(parts) < 4 or not parts[3].strip():
            raise Usage(f'--use {spec!r}: a quote use needs the words: passage:PID:quote:"the words"')
        quote = parts[3]
        if len(quote) >= 2 and quote[0] == quote[-1] == '"':
            quote = quote[1:-1]
    elif len(parts) == 4:
        raise Usage(f"--use {spec!r}: only a quote use carries words")
    return parts[0], parts[1], parts[2], quote


def target_fingerprint(st, kind, tid):
    if kind == "passage":
        p = st.passage(tid)
        if p is None:
            raise Refused(f"no passage {tid}; find passage ids with 'search' or 'show EDITION'")
        return p["norm_sha256"], p["text"]
    it = st.item(tid)
    if it is None:
        raise Refused(f"no item {tid}; list items with 'items'")
    return sha256_text(it["text"]), it["text"]


def reaches(st, start, goal):
    """True when item ``start`` rests, through uses of items, on item ``goal``."""
    seen, todo = set(), [start]
    while todo:
        i = todo.pop()
        if i == goal:
            return True
        if i in seen:
            continue
        seen.add(i)
        todo += [r[0] for r in st.q("SELECT target_id FROM use WHERE item_id=? AND target_kind='item'", i)]
    return False


def add_use(st, item_id, kind, tid, mode, quote, carried_from=None):
    """Register one use (refused when its quote is not in its target); returns its id, or None when it exists
    and ``carried_from`` is given (a carried use already registered)."""
    fp, ttext = target_fingerprint(st, kind, tid)
    if kind == "item":
        if tid == item_id or reaches(st, tid, item_id):
            raise Refused(f"item {item_id} would rest on itself through {tid}; an item may not support itself")
    if mode == "quote":
        nq = normalise(quote)
        if not nq or nq not in normalise(ttext):
            raise Refused(f"the quote is not in {tid} (compared on normalised text); copy the words exactly from "
                          f"'show {tid}', or use mode paraphrase")
    fields = [item_id, kind, tid, mode, quote]
    uid = make_id("U", fields)
    st.register_id(uid, fields)
    if st.use(uid) is not None:
        if carried_from:
            return None
        raise Refused(f"use {uid} exists already (same item, target, mode and quote)")
    st.con.execute("INSERT INTO use VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (uid, item_id, kind, tid, mode, quote, fp, st.event))
    if carried_from:
        st.con.execute("INSERT INTO carried VALUES (?, ?, ?)", (uid, carried_from, st.event))
    st.set("use", uid, "state", "valid")
    st.touch(uid)
    return uid


def replaced_uses(st, uids):
    """The uses among ``uids`` of a passage of a replaced edition: recorded as asked, but said in the output, since no
    later replacement will look at them again."""
    out = []
    for uid in uids:
        u = st.use(uid)
        if u["target_kind"] != "passage":
            continue
        eid = st.passage(u["target_id"])["edition_id"]
        if st.get("edition", eid, "status") == "current":
            continue
        pr = latest_pairing(st, u["target_id"])
        out.append(OrderedDict([("use", uid), ("item", u["item_id"]), ("passage", u["target_id"]),
                                ("replaced_by", pr["new_edition"] if pr else None),
                                ("now", pr["new_passage"] if pr else None), ("result", pr["result"] if pr else None)]))
    return out


def replaced_text(rows):
    return "".join(f"\nuse {r['use']} rests on {r['passage']}, a passage of a REPLACED edition (now "
                   f"{r['replaced_by']}: {r['now'] or 'the passage'} {r['result']}); read the new edition and rest the "
                   "statement on it" for r in rows)


def evidence_ok(st, pid, work_id, edition_id=None, what="evidence"):
    if pid == NOT_CONFIRMED:
        return
    p = st.passage(pid)
    if p is None:
        raise Refused(f"{what}: no passage {pid}; give a passage id (see 'show EDITION') or '{NOT_CONFIRMED}'")
    if edition_id and p["edition_id"] != edition_id:
        raise Refused(f"{what}: passage {pid} is not in edition {edition_id}; give a passage of that edition")
    if st.edition(p["edition_id"])["work_id"] != work_id:
        raise Refused(f"{what}: passage {pid} is not in work {work_id}; give a passage of that work")


def reference_lists(passages):
    """Section 5: [(line of the heading or of the first entry, line after the last entry)] of the reference lists of an
    edition, by what the lines look like: a list starts at a heading that entries follow, runs while the lines after
    look like entries, and is taken up again where they do so strongly (a table or a figure stood in it)."""
    lines = [(p["line_start"] + k, _strip_end(x)) for p in passages for k, x in enumerate(split_lines(p["text"]))
             if x.strip()]
    head = [bool(REF_HEAD_RE.match(x)) for _, x in lines]
    if not any(head):
        return []
    n = len(lines)
    mark = [next((k for k, r in enumerate(REF_MARK_RES) if r.match(x)), None) for _, x in lines]
    sign = [bool(REF_SIGN_RE.search(x)) for _, x in lines]
    like = [mark[k] in (0, 1) or sign[k] or bool(REF_OTHER_RE.search(x)) for k, (_, x) in enumerate(lines)]

    def marks(i):
        """how the entries after line i are marked: the kind of mark that at least two of the next lines carry"""
        w = mark[i:i + REF_START]
        return next((k for k in range(len(REF_MARK_RES)) if w.count(k) >= 2), None)

    def entries_follow(i):
        i += i < n and lines[i][1].strip().isdigit()               # the page number under a running header
        w = like[i:i + REF_START]
        return bool(w) and (sum(w) >= REF_START_SHARE * len(w) or marks(i) is not None)

    def goes_on(i, kind):
        if kind is not None:
            return kind in mark[i:i + REF_STAY]
        w = like[i:i + REF_STAY]
        return sum(w) >= REF_STAY_SHARE * len(w) or len(w) < 10    # the last lines of the text

    def taken_up(i):
        j = i + REF_START
        return like[i] and j <= n and sum(like[i:j]) >= REF_AGAIN_LIKE and not any(head[i:j]) \
            and (sum(sign[i:j]) >= REF_AGAIN_SIGNS or mark[i:j].count(0) >= REF_AGAIN_LABELS)

    def heading(i, kind):
        """a heading that ends the list: an appendix, a chapter"""
        if not REF_PERHAPS_RE.match(lines[i][1]):
            return bool(REF_APPENDIX_RE.match(lines[i][1]))
        w = like[i + 1:i + 1 + REF_START]
        return bool(REF_APPENDIX_RE.match(" ".join(x for _, x in lines[i:i + 2]))) or \
            sum(w) < REF_START_SHARE * len(w) and (kind is None or kind not in mark[i + 1:i + 1 + REF_START])
    out, i, first, last = [], head.index(True), None, None         # first, last: of the list being read
    while i < n:
        if first is None:
            if head[i] and entries_follow(i + 1) or taken_up(i):
                first = last = i
                kind = marks(i + 1)
        elif heading(i, kind) or not goes_on(i, kind):
            k = last + 1                                           # the window ran out: the last entries themselves
            while k < min(n, last + 6) and not heading(k, kind):
                last = k if sign[k] else last
                k += 1
            out.append((lines[first][0], lines[last + 1][0] if last + 1 < n else NO_END))
            i, first = last, None
        elif like[i] or head[i]:                                   # a running header "References" does not end it
            last = i
        i += 1
    return out + ([(lines[first][0], NO_END)] if first is not None else [])


def in_lists(line, lists):
    return any(a <= line < b for a, b in lists)


def outside_lists(p, lists):
    """The text of a passage without the lines that lie in a reference list."""
    return "".join(x for k, x in enumerate(split_lines(p["text"])) if not in_lists(p["line_start"] + k, lists))


def reference_passages(passages, lists=None):
    """The ids of the passages in the reference lists of an edition: those that begin in one and lie mostly in it."""
    lists = reference_lists(passages) if lists is None else lists
    return {p["passage_id"] for p in passages if in_lists(p["line_start"], lists)
            and 2 * len(outside_lists(p, lists)) <= len(p["text"])}


def head_identifiers(passages):
    """{identifier: set of versions} in the first two passages of an edition (its front matter), never in a reference
    list."""
    out = {}
    lists = reference_lists(passages) if any(REF_HEAD_RE.match(_strip_end(x)) for p in passages[:2]
                                             for x in split_lines(p["text"])) else []
    for p in passages[:2]:
        for k, v in identifiers(outside_lists(p, lists)).items():
            out.setdefault(k, set()).update(v)
    return out


def in_reference_list(st, pid):
    eid = st.passage(pid)["edition_id"]
    if eid not in st.in_lists:                                     # an edition's text never changes
        st.in_lists[eid] = reference_passages(st.passages_of(eid))
    return pid in st.in_lists[eid]


def work_identifiers(st, wid):
    """Identifiers of a work: those in the first two passages of each of its editions (its front matter), never
    in its reference list."""
    out = {}
    for e in st.editions_of(wid):
        for k, v in head_identifiers(st.passages_of(e["edition_id"])).items():
            out.setdefault(k, set()).update(v)
    return out


def current_editions(st, wid):
    eds = [e for e in st.editions_of(wid) if st.get("edition", e["edition_id"], "status") == "current"]
    return eds or st.editions_of(wid)


def form_groups(st):
    """Section 3, another form: ({work: sorted works of its group}, {work: [relation ids joining its group]}): the
    work records joined, to any depth, by confirmed ``same_work_other_form`` relations. A work joined to none is a
    group of its own (with no relation)."""
    parent = {r[0]: r[0] for r in st.q("SELECT work_id FROM work")}

    def root(w):
        while parent[w] != w:
            parent[w] = parent[parent[w]]
            w = parent[w]
        return w
    joins = []
    for r in st.q("SELECT rel_id, from_work, to_work FROM relation WHERE kind='same_work_other_form' ORDER BY rel_id"):
        if st.get("relation", r[0], "status") == "confirmed" and r[1] in parent and r[2] in parent:
            joins.append(r)
            parent[root(r[1])] = root(r[2])
    members, rels = {}, {}
    for w in parent:
        members.setdefault(root(w), []).append(w)
    for rid, fw, _ in joins:
        rels.setdefault(root(fw), []).append(rid)
    groups = {w: sorted(members[root(w)]) for w in parent}
    return groups, {w: rels.get(root(w), []) for w in parent}


def form_group(st, wid):
    """The works that are one work with ``wid`` (itself included)."""
    return set(form_groups(st)[0].get(wid, [wid]))


def edition_text(st, eid):
    return "\n\n".join(p["text"] for p in st.passages_of(eid))


# ---------------------------------------------------------------------------------------------------------------
# Commands

def cmd_init(a):
    folder = os.path.join(a.out, STORE_DIR)
    path = os.path.join(folder, STORE_FILE)
    if os.path.lexists(folder) and links_under_store(a.out):       # before anything is made
        raise Refused(f"{folder} is or holds a link; the ledger makes its store only in a real folder under --out")
    if os.path.exists(path):
        raise Refused(f"a store exists already at {path}; use it, or give another --out")
    os.makedirs(folder, exist_ok=True)
    lock = Lock(a.out)                             # init is a changing command like the others
    try:
        if os.path.exists(path):
            raise Refused(f"a store exists already at {path}; use it, or give another --out")
        con = sqlite3.connect(path)
        try:
            con.executescript(SCHEMA)
            for e in NOW_FIELDS:
                con.execute(_view_sql(e))
            try:
                con.execute("CREATE VIRTUAL TABLE passage_fts USING fts5(passage_id UNINDEXED, text)")
                fts = "fts5"
            except sqlite3.OperationalError:
                con.execute("CREATE TABLE passage_fts(passage_id TEXT, text TEXT)")
                fts = "none"
            con.executemany("INSERT INTO meta VALUES (?, ?)", [("version", VERSION), ("fts", fts),
                                                               ("exports_stale", "1")])
            con.execute("INSERT INTO event VALUES (1, ?, 'init', ?, '[]')", (now_utc(), json.dumps(a.argv)))
            con.commit()
        except BaseException:
            con.close()
            os.remove(path)                        # a store half made is not left behind
            raise
        con.close()
        me = os.path.abspath(__file__)
        copy = os.path.abspath(os.path.join(folder, "ledger.py"))
        if os.path.normcase(me) != os.path.normcase(copy):
            shutil.copyfile(me, copy)
        page = os.path.join(os.path.dirname(me), "README.md")       # the tool's page goes with it
        page_copy = os.path.abspath(os.path.join(folder, "README.md"))
        if not os.path.isfile(page):
            page_copy = None
            _WARNINGS.append(f"README.md is not beside {me}; the product holds the tool without its page")
        elif os.path.normcase(os.path.abspath(page)) != os.path.normcase(page_copy):
            shutil.copyfile(page, page_copy)
        st = Store.__new__(Store)
        st.out, st.path = a.out, path
        try:
            repair_exports(st)
        except Exception as exc:
            raise ExportFailed(f"the store was made, but its exports could not be written ({type(exc).__name__}: "
                               f"{exc}); run 'export' to repair them")
    finally:
        lock.release()
    return ({"store": path, "tool_copy": copy, "readme_copy": page_copy, "search": fts},
            f"store made: {path} (search: {fts}); tool and page copied: {copy}"
            + (f", {page_copy}" if page_copy else " (no page beside the tool)"))


def kept_path(path, out):
    """Section 3, occurrence: the path recorded for a file: relative to ``out`` when the file lies inside it, however
    it was typed (also through a link), so that it still holds when the folder is moved; else as typed."""
    for resolve in (os.path.realpath, os.path.abspath):
        p, o = resolve(path), resolve(out)
        if os.path.normcase(p).startswith(os.path.normcase(o).rstrip(os.sep) + os.sep):
            return os.path.relpath(p, o).replace("\\", "/")
    return path.replace("\\", "/")


def held_paths(st, out):
    """{path as ``kept_path`` gives it, letter case as this system compares it: {the editions recorded for it}}"""
    held = {}
    for eid, p in st.con.execute("SELECT edition_id, path FROM occurrence"):
        held.setdefault(os.path.normcase(kept_path(p, out) if os.path.isabs(p) else p), set()).add(eid)
    return held


def cmd_ingest(a):
    if a.stage not in STAGES:
        raise Usage(f"--stage must be one of {', '.join(STAGES)}")
    if (a.label is None) != (a.label_evidence is None):
        raise Usage(f"--label and --label-evidence go together (evidence: a passage id or '{NOT_CONFIRMED}')")
    if a.check:                 # a check looks at the store first, so that a refusal below still says its warning
        con = connect_read(store_path(a.out))
        if stale(con):
            _WARNINGS.append(STALE_WARNING)
        con.close()
    files = []
    for p in a.paths:
        if os.path.isdir(p):
            for d, dirs, fs in os.walk(p):
                dirs.sort()
                files += [os.path.join(d, f) for f in sorted(fs)]
        elif os.path.isfile(p):
            files.append(p)
        else:
            raise Refused(f"no file or folder {p}")
    st = Store(a.out, True, "ingest", a.argv, check=a.check)
    try:
        report, refused = [], []
        new_editions = []
        held = held_paths(st, a.out)
        for path in files:
            try:
                with open(path, "rb") as f:
                    raw = f.read()
            except OSError as exc:              # cannot be opened or read: refused like any other file
                refused.append({"path": path, "why": f"cannot be read ({type(exc).__name__}: {exc.strerror or exc})"})
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                refused.append({"path": path, "why": "not UTF-8 text; convert it to UTF-8 text first"})
                continue
            rel = kept_path(path, a.out)
            tsha = sha256_bytes(raw)
            ex = st.one("SELECT * FROM edition WHERE text_sha256=?", tsha)
            others = held.setdefault(os.path.normcase(rel), set())
            if others and not (ex and ex["edition_id"] in others):
                refused.append({"path": path, "why": f"the path {rel} is recorded for other bytes (edition "
                                f"{min(others)}), so this file was changed in place; save the new text under a file "
                                "name of its own, put the old file back, and ingest the new one"})
                continue
            if ex is not None:
                if st.one("SELECT 1 FROM occurrence WHERE edition_id=? AND path=?", ex["edition_id"], rel):
                    report.append({"path": rel, "result": "already registered", "edition": ex["edition_id"],
                                   "work": ex["work_id"]})
                    continue
                st.con.execute("INSERT INTO occurrence VALUES (?, ?, ?, ?, ?)",
                               (ex["edition_id"], rel, a.stage, a.note, st.event))
                others.add(ex["edition_id"])
                st.touch(ex["edition_id"])
                report.append({"path": rel, "result": "occurrence of an existing edition (same bytes)",
                               "edition": ex["edition_id"], "work": ex["work_id"]})
                continue
            eid = make_id("E", [tsha])
            st.register_id(eid, [tsha])
            nsha = norm_sha(text)
            same = st.one("SELECT edition_id FROM edition WHERE norm_sha256=? ORDER BY created_event", nsha)
            wid = a.work or "W" + eid[1:1 + ID_HEX]
            new_work = not st.work_exists(wid)
            if not a.work and not new_work:
                raise Refused(f"the default work id {wid} of {rel} is held by another work already; give --work "
                              "(the work it belongs to, or a new id)")
            if new_work:
                st.register_id(wid, ["work", wid])
                st.con.execute("INSERT INTO work VALUES (?, ?)", (wid, st.event))
                st.set("work", wid, "kind", a.kind)
                for f in ("title", "title_evidence", "authors", "authors_evidence"):
                    st.set("work", wid, f, None)
            first = not st.editions_of(wid)
            st.con.execute("INSERT INTO edition VALUES (?, ?, ?, ?, ?)", (eid, wid, tsha, nsha, st.event))
            st.con.execute("INSERT INTO occurrence VALUES (?, ?, ?, ?, ?)", (eid, rel, a.stage, a.note, st.event))
            others.add(eid)
            for p in split_passages(text):
                pid = f"{eid}#{p['seq']}"
                st.con.execute("INSERT INTO passage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (pid, eid, p["seq"], p["page"], p["line_start"], p["line_end"], p["text"],
                                sha256_text(p["text"]), norm_sha(p["text"])))
                st.con.execute("INSERT INTO passage_fts VALUES (?, ?)", (pid, p["text"]))
            for f, v in (("label", None), ("label_evidence", None), ("supersedes", None),
                         ("change_kind", "first" if first else "unknown"), ("status", "current")):
                st.set("edition", eid, f, v)
            if a.label is not None:
                evidence_ok(st, a.label_evidence, wid, eid, "--label-evidence")
                st.set("edition", eid, "label", a.label)
                st.set("edition", eid, "label_evidence", a.label_evidence)
            st.touch(eid, wid)
            row = {"path": rel, "result": "new edition", "edition": eid, "work": wid, "new_work": new_work,
                   "passages": st.one("SELECT count(*) FROM passage WHERE edition_id=?", eid)[0]}
            if same is not None:
                row["same_text_other_formatting"] = same[0]
            report.append(row)
            new_editions.append((eid, wid, text))
        cache = {}
        cands = edition_candidates(st, new_editions, cache)
        with_work = []
        if a.work:                  # the same comparison for the editions of the work named
            for eid, wid, _ in new_editions:
                others = [e["edition_id"] for e in st.editions_of(wid) if e["edition_id"] != eid]
                if others:
                    with_work.append(OrderedDict([("edition", eid), ("work", wid),
                                                  ("compared", [compare_editions(st, eid, o, cache)
                                                                for o in others])]))
        if refused and not report:
            raise Refused("; ".join(f"{r['path']}: {r['why']}" for r in refused))
        st.finish()
    except BaseException:
        st.abort()
        raise
    lines = ["check only: nothing was registered; the ids are those the files would get"] if a.check else []
    for r in report:
        extra = f" (same text, other formatting as {r['same_text_other_formatting']})" \
            if r.get("same_text_other_formatting") else ""
        if r["result"] != "new edition":
            extra += " (an edition held already: not compared)"
        lines.append(f"{r['path']}: {r['result']} {r.get('edition', '')} work {r.get('work', '')}{extra}")
    lines += [f"refused {r['path']}: {r['why']}" for r in refused]
    for c in cands:
        lines.append(f"candidate: {c['edition']} may belong to work {c['work']}, as a new edition or as another "
                     f"form ({', '.join(c['why'])}); decide it yourself")
        lines += [comparison_text(x) for x in c["compared"]]
    for w in with_work:
        lines.append(f"{w['edition']} compared with the editions of work {w['work']}:")
        lines += [comparison_text(x) for x in w["compared"]]
    out = OrderedDict([("check", bool(a.check)), ("files", report), ("refused", refused), ("candidates", cands),
                       ("work_comparison", with_work)])
    return out, "\n".join(lines), (1 if refused else 0)


def edition_shingles(st, eid, cache):
    """(shingles of the edition's text, [(passage row, its shingles)]): the text is its passages, so page marks do
    not count."""
    if eid not in cache:
        ps = st.passages_of(eid)
        cache[eid] = (shingles("\n\n".join(p["text"] for p in ps)), [(p, shingles(p["text"])) for p in ps],
                      head_identifiers(ps))
    return cache[eid]


def first_line(text):
    return next((ln.strip(BLANK_CHARS) for ln in text.splitlines() if ln.strip(BLANK_CHARS)), "")


COMPARE_SHOW = 10


def compare_editions(st, eid, other, cache):
    """Section 6.2: the file (edition ``eid``) compared with an edition ``other``: the share of the file's five-word
    shingles that the edition holds and the share of the edition's that the file holds (None for a side without
    shingles); on each side the first ten passages less than half of whose shingles the other side holds (passage
    without shingles not listed); the versions that the identifiers in the first two passages of each name."""
    fsh, fps, fids = edition_shingles(st, eid, cache)
    esh, eps, eids = edition_shingles(st, other, cache)
    both = len(fsh & esh)
    equal = st.edition(eid)["norm_sha256"] == st.edition(other)["norm_sha256"]

    def share(sh):                   # 1 only for equal texts: a small change must not read as "nothing changed"
        return None if not sh else 1.0 if equal else min(round(both / len(sh), 4), 0.9999)

    def not_held(ps, against):
        out = [OrderedDict([("passage", p["passage_id"]), ("first_line", first_line(p["text"]))])
               for p, sh in ps if sh and 2 * len(sh & against) < len(sh)]
        return out[:COMPARE_SHOW], len(out)
    f_not, f_n = not_held(fps, esh)
    e_not, e_n = not_held(eps, fsh)
    return OrderedDict([
        ("edition", other), ("status", st.get("edition", other, "status")),
        ("file_held_by_edition", share(fsh)), ("edition_held_by_file", share(esh)),
        ("file_passages_not_held", f_not), ("file_passages_not_held_count", f_n),
        ("edition_passages_not_held", e_not), ("edition_passages_not_held_count", e_n),
        ("versions", OrderedDict([("file", {k: sorted(v) for k, v in sorted(fids.items())}),
                                  ("edition", {k: sorted(v) for k, v in sorted(eids.items())})]))])


def share_text(x, equal=True):
    """a share with two digits; 1.00 only for equal texts"""
    return "n/a" if x is None else "1.00" if x == 1 and equal else f"{min(x, 0.99):.2f}"


def comparison_text(c):
    def listed(rows, n):
        if not rows:
            return "none"
        s = "; ".join(f"{r['passage']} \"{r['first_line'][:60]}\"" for r in rows)
        return s + (f" (first {len(rows)} of {n})" if n > len(rows) else "")

    def versions(ids):
        return ", ".join(f"{k} {' '.join(v) if v else '(no version)'}" for k, v in ids.items()) or "no identifier"
    v = c["versions"]
    return (f"  vs {c['edition']} ({c['status']}): file held by the edition {share_text(c['file_held_by_edition'])}, "
            f"edition held by the file {share_text(c['edition_held_by_file'])}; file passages not held: "
            f"{listed(c['file_passages_not_held'], c['file_passages_not_held_count'])}; edition passages not held: "
            f"{listed(c['edition_passages_not_held'], c['edition_passages_not_held_count'])}; versions: file "
            f"{versions(v['file'])}; edition {versions(v['edition'])}")


def edition_candidates(st, new_editions, cache=None):
    """Candidates that a new edition belongs to an existing work, as a new edition or as another form: title
    similarity, shared identifiers, text overlap; each with the comparison of the file with every edition of that
    work, current or superseded and marked which (another form may be of an earlier edition). Listed only; never
    decided."""
    cache = {} if cache is None else cache
    out = []
    works = [r[0] for r in st.q("SELECT work_id FROM work ORDER BY work_id")]
    wcache = {}

    def wdata(w):
        if w not in wcache:
            texts = [edition_text(st, e["edition_id"]) for e in current_editions(st, w)]
            sh = set()
            for t in texts:
                sh |= shingles(t)
            wcache[w] = (sh, work_identifiers(st, w), st.get("work", w, "title"))
        return wcache[w]
    for eid, wid, text in new_editions:
        head_line = next((ln.strip() for ln in text.splitlines() if ln.strip() and not PAGE_RE.match(ln.strip())), "")
        sh = shingles(text)
        ids = {}
        for p in split_passages(text)[:2]:
            ids.update(identifiers(p["text"]))
        for w in works:
            if w == wid:
                continue
            wsh, wids, wtitle = wdata(w)
            why = []
            if wtitle and difflib.SequenceMatcher(None, title_key(head_line), title_key(wtitle),
                                                  autojunk=False).ratio() >= TITLE_RATIO:
                why.append("title alike")
            shared = sorted(set(ids) & set(wids))
            if shared:
                why.append("shared identifier " + ", ".join(shared))
            j = jaccard(sh, wsh)
            if j >= JACCARD_MIN:
                equal = st.edition(eid)["norm_sha256"] in {e["norm_sha256"] for e in current_editions(st, w)}
                why.append(f"text overlap {share_text(j, equal)}")
            if why:
                out.append(OrderedDict([("edition", eid), ("work", w), ("why", why),
                                        ("compared", [compare_editions(st, eid, e["edition_id"], cache)
                                                      for e in st.editions_of(w)])]))
    return out


def apply_work_set(st, work, title=None, title_evidence=None, authors=None, authors_evidence=None, kind=None):
    if not st.work_exists(work):
        raise Refused(f"no work {work}; list works with 'editions'")
    changed = False
    for f, v, ev in (("title", title, title_evidence), ("authors", authors, authors_evidence)):
        if v is None and ev is None:
            continue
        if v is None or ev is None:
            raise Refused(f"{f} needs its evidence (--{f}-evidence, in a batch {f}_evidence: a passage id of this "
                          f"work, or '{NOT_CONFIRMED}')")
        evidence_ok(st, ev, work, what=f"{f}_evidence")
        changed |= st.set("work", work, f, v)
        changed |= st.set("work", work, f + "_evidence", ev)
    if kind is not None:
        if kind not in WORK_KINDS:
            raise Refused(f"kind must be one of {', '.join(WORK_KINDS)}")
        changed |= st.set("work", work, "kind", kind)
    if not changed:
        raise Refused("nothing to change: give title/title_evidence, authors/authors_evidence or kind with a new "
                      "value")


def apply_edition_set(st, edition, label, label_evidence):
    e = st.edition(edition)
    if e is None:
        raise Refused(f"no edition {edition}; list editions with 'editions'")
    if not isinstance(label, str) or label_evidence is None:
        raise Refused(f"label needs label_evidence (a passage id of this edition, or '{NOT_CONFIRMED}')")
    evidence_ok(st, label_evidence, e["work_id"], edition, "label_evidence")
    if not (st.set("edition", edition, "label", label) | st.set("edition", edition, "label_evidence",
                                                                 label_evidence)):
        raise Refused("nothing to change: the edition has this label and evidence already")


def cmd_work_set(a):
    st = Store(a.out, True, "work set", a.argv)
    try:
        apply_work_set(st, a.work, a.title, a.title_evidence, a.authors, a.authors_evidence, a.kind)
        st.finish()
    except BaseException:
        st.abort()
        raise
    return show_row(Store(a.out), a.work), f"work {a.work} set"


def cmd_edition_set(a):
    st = Store(a.out, True, "edition set", a.argv)
    try:
        apply_edition_set(st, a.edition, a.label, a.label_evidence)
        st.finish()
    except BaseException:
        st.abort()
        raise
    return show_row(Store(a.out), a.edition), f"edition {a.edition} labelled {a.label!r}"


WORK_SET_FIELDS = ("work", "title", "title_evidence", "authors", "authors_evidence", "kind")
EDITION_SET_FIELDS = ("edition", "label", "label_evidence")


def set_batch(a, what, fields, apply, types):
    lines = read_jsonl(a.from_file)
    errors, done = [], []
    st = Store(a.out, True, f"{what} set", a.argv)
    try:
        for n, d, problem in lines:
            if problem:
                errors.append((n, problem))
                continue
            problems = type_problems(d, types) + ([f"give {fields[0]}"] if fields[0] not in d else [])
            if problems:
                errors.append((n, "; ".join(problems)))
                continue
            saved = st.savepoint()                       # a refused line leaves nothing behind
            try:
                apply(st, *(d.get(f) for f in fields))
                st.release()
                done.append(d[fields[0]])
            except Refused as exc:
                st.rollback_to(saved)
                errors.append((n, str(exc)))
        if errors:
            batch_refused(errors, f"{what} set")
        st.finish()
    except BaseException:
        st.abort()
        raise
    return {"set": done}, f"{len(done)} {what} set in one event"


def cmd_works(a):
    return set_batch(a, "works", WORK_SET_FIELDS, apply_work_set, WORK_SET_TYPES)


def check_item(d, out):
    """The checks of add-item that need no store, for one item ``d`` (kind, text, file, uses, absence_about,
    unsupported). Returns (identity fields, parsed uses). Raises Refused or Usage."""
    kind, text, file_ = d.get("kind"), d.get("text"), d.get("file") or ""
    if kind not in ITEM_KINDS:
        raise Usage(f"kind must be one of {', '.join(ITEM_KINDS)}")
    if not isinstance(text, str) or not text.strip():
        raise Usage("text is needed")
    if not isinstance(file_, str):
        raise Usage("file must be a path inside --out")
    uses = [parse_use(u, d.get("_refs", False)) for u in (d.get("uses") or [])]
    if d.get("unsupported") and (uses or d.get("absence_about")):
        raise Refused("unsupported is for an item that rests on nothing; drop it, or drop the uses/absence_about")
    if not uses and not d.get("absence_about") and not d.get("unsupported"):
        raise Refused("an item needs at least one --use (what it rests on) or --absence-about WORK; if it rests on "
                      "nothing, give --unsupported (in a batch: \"unsupported\": true) so it is recorded as such")
    if file_ and not inside(os.path.join(out, file_), out):
        raise Refused(f"file {file_} lies outside {out}; give the path of the file inside --out (e.g. notes/a.md)")
    return [kind, text, file_], uses


def insert_item(st, fields, absence, unsupported):
    """Register and insert one item (store checks of add-item); returns its id."""
    if absence and not st.work_exists(absence):
        raise Refused(f"absence_about: no work {absence}")
    iid = make_id("I", fields)
    st.register_id(iid, fields)            # first: two different items with one id are refused
    if st.item(iid) is not None:
        raise Refused(f"item {iid} exists already (same kind, text and file); add uses with 'add-use {iid}'")
    st.con.execute("INSERT INTO item VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (iid, fields[0], fields[1], fields[2], absence, 1 if unsupported else 0, st.event))
    st.touch(iid)
    return iid


def cmd_add_item(a):
    fields, uses = check_item({"kind": a.kind, "text": a.text, "file": a.file, "uses": a.use or [],
                               "absence_about": a.absence_about, "unsupported": a.unsupported}, a.out)
    st = Store(a.out, True, "add-item", a.argv)
    try:
        iid = insert_item(st, fields, a.absence_about, a.unsupported)
        uids = [add_use(st, iid, *u) for u in uses]
        st.finish()
    except BaseException:
        st.abort()
        raise
    r = Store(a.out)
    old = replaced_uses(r, uids)
    return ({"item": iid, "state": r.get("item", iid, "state"), "uses": uids, "uses_of_replaced_editions": old},
            f"item {iid} ({r.get('item', iid, 'state')}) with {len(uids)} use(s)" + replaced_text(old))


def read_jsonl(path):
    """[(line number, object or None, problem or None)] of a JSON-lines file; empty lines are skipped."""
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:     # no newline translation: a bare CR
            lines = [x[:-1] if x.endswith("\r") else x for x in f.read().split("\n")]   # is not a line end
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read {path} as UTF-8 text ({type(exc).__name__})")
    out = []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            out.append((n, None, f"not JSON ({exc.msg})"))
            continue
        out.append((n, obj, None if isinstance(obj, dict) else "not a JSON object"))
    if not out:
        raise Refused(f"{path} holds no line")
    return out


def batch_refused(errors, what):
    errors = sorted(errors)
    raise Refused(f"{len(errors)} line(s) of the {what} file refused, nothing written: "
                  + "; ".join(f"line {n}: {m}" for n, m in errors),
                  {"lines": [{"line": n, "reason": m} for n, m in errors]})


ITEM_FIELDS = ("ref", "kind", "text", "file", "uses", "absence_about", "unsupported")
STR, OPT_STR, BOOL, LIST = "a string", "a string or null", "true or false", "a list"
ITEM_TYPES = {"ref": STR, "kind": STR, "text": STR, "file": OPT_STR, "uses": LIST, "absence_about": OPT_STR,
              "unsupported": BOOL}
WORK_SET_TYPES = {"work": STR, "title": OPT_STR, "title_evidence": OPT_STR, "authors": OPT_STR,
                  "authors_evidence": OPT_STR, "kind": OPT_STR}
EDITION_SET_TYPES = {"edition": STR, "label": STR, "label_evidence": STR}


def type_problems(d, types):
    """Section 6.5: every field of a batch line checked as data, before any rule: [problem]."""
    out = [f"unknown field(s) {', '.join(sorted(set(d) - set(types)))}; the fields are {', '.join(types)}"] \
        if set(d) - set(types) else []
    for k, want in types.items():
        if k not in d:
            continue
        v = d[k]
        ok = {STR: isinstance(v, str), OPT_STR: v is None or isinstance(v, str), BOOL: isinstance(v, bool),
              LIST: isinstance(v, list)}[want]
        if not ok:
            out.append(f"{k} must be {want}, not {type(v).__name__}")
    for i, u in enumerate(d.get("uses") or [] if isinstance(d.get("uses"), list) else []):
        if isinstance(u, dict):
            if not isinstance(u.get("target"), str) or not isinstance(u.get("mode"), str) \
                    or not (u.get("quote") is None or isinstance(u.get("quote"), str)):
                out.append(f"uses[{i}]: target and mode must be strings, quote a string or null")
            elif u.get("mode") != "quote" and u.get("quote") is not None:
                out.append(f"uses[{i}]: only a quote use carries words (mode {u.get('mode')!r} has a quote)")
        elif not isinstance(u, str):
            out.append(f"uses[{i}] must be a string or an object, not {type(u).__name__}")
    return out


def cmd_add_items(a):
    """Section 6.5, batch: every line checked with add-item's rules; all or nothing; one event."""
    lines = read_jsonl(a.from_file)
    errors, specs, refs = [], [], {}
    for n, d, problem in lines:
        if problem:
            errors.append((n, problem))
            continue
        problems = type_problems(d, ITEM_TYPES)
        if problems:
            errors.append((n, "; ".join(problems)))
            continue
        try:
            fields, uses = check_item(dict(d, _refs=True), a.out)
            ref = d.get("ref")
            if ref is not None:
                if not isinstance(ref, str) or not ref or ref in refs:
                    raise Usage(f"ref {ref!r} is empty or used by line {refs[ref][0]}" if ref in refs
                                else "ref must be a non-empty name")
                refs[ref] = (n, make_id("I", fields))
            specs.append((n, d, fields, uses))
        except (Refused, Usage) as exc:
            errors.append((n, str(exc)))
    seen, dups = {}, set()
    for n, d, fields, _ in specs:
        iid = make_id("I", fields)
        if iid in seen:
            errors.append((n, f"the same item (kind, text and file) as line {seen[iid]}"))
            dups.add(n)
        seen.setdefault(iid, n)
    specs = [s for s in specs if s[0] not in dups]
    st = Store(a.out, True, "add-items", a.argv)
    try:
        made, ok_lines = [], {}
        for n, d, fields, _ in specs:
            saved = st.savepoint()
            try:
                ok_lines[n] = insert_item(st, fields, d.get("absence_about"), d.get("unsupported"))
                st.release()
            except Refused as exc:
                st.rollback_to(saved)
                errors.append((n, str(exc)))
        bad = {n for n, _ in errors}
        for n, d, fields, uses in specs:
            if n not in ok_lines:
                continue
            uids, saved, line_errors = [], st.savepoint(), []
            for kind, tid, mode, quote in uses:           # the line's uses are applied whole or not at all
                try:
                    if kind == "ref":
                        if tid not in refs:
                            raise Refused(f"ref:{tid} names no line of the file")
                        if refs[tid][0] in bad:
                            raise Refused(f"ref:{tid} names line {refs[tid][0]}, which is refused")
                        kind, tid = "item", refs[tid][1]
                    uids.append(add_use(st, ok_lines[n], kind, tid, mode, quote))
                except Refused as exc:
                    line_errors.append((n, str(exc)))
            if line_errors:
                st.rollback_to(saved)
                errors += line_errors
            else:
                st.release()
            made.append(OrderedDict([("line", n), ("ref", d.get("ref")), ("item", ok_lines[n]), ("uses", uids)]))
        if errors:
            batch_refused(errors, "add-items")
        st.finish()
    except BaseException:
        st.abort()
        raise
    r = Store(a.out)
    for m in made:
        m["state"] = r.get("item", m["item"], "state")
    states = Counter(m["state"] for m in made)
    old = replaced_uses(r, [u for m in made for u in m["uses"]])
    return ({"items": made, "uses_of_replaced_editions": old}, f"{len(made)} item(s) recorded in one event: "
            + ", ".join(f"{v} {k}" for k, v in sorted(states.items())) + replaced_text(old))


def cmd_add_use(a):
    uses = [parse_use(u) for u in a.use or []]
    if not uses:
        raise Usage("give at least one --use")
    st = Store(a.out, True, "add-use", a.argv)
    try:
        if st.item(a.item) is None:
            raise Refused(f"no item {a.item}; list items with 'items'")
        uids = [add_use(st, a.item, *u) for u in uses]
        st.finish()
    except BaseException:
        st.abort()
        raise
    r = Store(a.out)
    old = replaced_uses(r, uids)
    return ({"item": a.item, "state": r.get("item", a.item, "state"), "uses": uids, "uses_of_replaced_editions": old},
            f"item {a.item} ({r.get('item', a.item, 'state')}): added {', '.join(uids)}" + replaced_text(old))


# -- replacement (section 7)

RESEG, ACROSS = "resegmented", "resegmented across"
CARRIED_RESULTS = ("unchanged", RESEG)             # step 2: uses carried, evidence re-pointed


def pair_passages(old, new):
    """[(old row or None, new row or None, result, score)] (section 7.1); see ``pair_detail``."""
    return pair_detail(old, new)["pairs"]


def pair_detail(old, new):
    """Section 7.1 over the passage rows of the old and the new edition (sequence order). Returns {"pairs": [(old row
    or None, new row or None, result, score)], "lies_in": {old passage id: [new passage ids]} for every resegmented
    passage, "not_kept": {passage id: number of blocks not kept that it holds text of}, both editions}.

    (a) unchanged: equal norm_sha256, one to one in sequence order (each old passage takes the first free new one),
    only when the two hold text of a kept block and the same text of the same kept blocks (equal passages without
    kept text go to (c), where they pair as changed with a score of 1); (b) resegmented / resegmented across (pair: the
    new passage its text begins in); (c) changed (difflib ratio >= 0.6, greedy, best first; ties: nearest relative
    position by exact integer cross-products, then lowest seqs) among the old passages left over and the new passages
    not paired under (a); removed; added: a new passage paired under neither (a) nor (c) that holds text of a block
    that is not kept.

    (c) is exactly the greedy over every scored pair, but lazy: a pair's ratio is computed only when its upper bound
    (the length bound and quick_ratio's character-multiset bound, both exact integers) could still beat the best
    pair already scored, so lightly changed editions need few full comparisons."""
    ob, ospans = block_map(old)
    nb, nspans = block_map(new)
    kept = kept_blocks(ob, nb)
    back = {v: k for k, v in kept.items()}

    def okey(p):
        return tuple(x for x in ospans[p["passage_id"]] if x[0] in kept)

    def nkey(n):
        return tuple((back[b], s, e) for b, s, e in nspans[n["passage_id"]] if b in back)
    not_kept = {p["passage_id"]: len({b for b, _, _ in ospans[p["passage_id"]] if b not in kept}) for p in old}
    not_kept.update({n["passage_id"]: len({b for b, _, _ in nspans[n["passage_id"]] if b not in back}) for n in new})
    out = []
    by_hash_new = {}
    for p in new:
        by_hash_new.setdefault(p["norm_sha256"], []).append(p)
    used_new, left = set(), []
    for p in old:
        cands = [n for n in by_hash_new.get(p["norm_sha256"], []) if n["passage_id"] not in used_new]
        if cands:
            k = okey(p)                  # equal passages without kept text go to (c), where they are looked at
            cands = [n for n in cands if k and nkey(n) == k]
        if cands:
            used_new.add(cands[0]["passage_id"])
            out.append((p, cands[0], "unchanged", 1.0))
        else:
            left.append(p)
    index = new_block_index(nspans, new)
    new_by_id = {n["passage_id"]: n for n in new}
    resegmented, rest_old = {}, []
    for p in left:
        where = lies_in(ospans[p["passage_id"]], kept, index)
        if where is None:
            rest_old.append(p)
            continue
        resegmented[p["passage_id"]] = where
        out.append((p, new_by_id[where[0]], RESEG if len(where) == 1 else ACROSS, None))
    rest_new = [n for n in new if n["passage_id"] not in used_new]
    no, nn = max(len(old), 1), max(len(new), 1)
    rows = {p["passage_id"]: p for p in rest_old + rest_new}
    norm = {pid: normalise(p["text"]) for pid, p in rows.items()}
    chars = {pid: Counter(t) for pid, t in norm.items()}
    bounds = []                                # (-upper bound, distance, old seq, new seq, old id, new id)
    for o in rest_old:
        a, ca = norm[o["passage_id"]], chars[o["passage_id"]]
        for n in rest_new:
            b = norm[n["passage_id"]]
            total = len(a) + len(b)
            if not a or not b or 10 * min(len(a), len(b)) < 3 * total:      # 2M/T >= 0.6 needs 10M >= 3T
                continue
            inter = sum((ca & chars[n["passage_id"]]).values())
            if 10 * inter < 3 * total:
                continue
            dist = abs((2 * o["seq"] - 1) * nn - (2 * n["seq"] - 1) * no)
            bounds.append((-Fraction(2 * inter, total), dist, o["seq"], n["seq"], o["passage_id"], n["passage_id"]))
    heapq.heapify(bounds)
    scored, taken_o, taken_n = [], set(), set()

    def free(e):
        return e[4] not in taken_o and e[5] not in taken_n
    while True:
        while bounds and not free(bounds[0]):
            heapq.heappop(bounds)
        while scored and not free(scored[0]):
            heapq.heappop(scored)
        if not bounds and not scored:
            break
        if scored and (not bounds or scored[0][:4] < bounds[0][:4]):
            e = heapq.heappop(scored)
            taken_o.add(e[4])
            taken_n.add(e[5])
            out.append((rows[e[4]], rows[e[5]], "changed", float(-e[0])))
            continue
        e = heapq.heappop(bounds)
        a, b = norm[e[4]], norm[e[5]]
        m = sum(x.size for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
        if 10 * m >= 3 * (len(a) + len(b)):
            heapq.heappush(scored, (-Fraction(2 * m, len(a) + len(b)), e[1], e[2], e[3], e[4], e[5]))
    out += [(o, None, "removed", None) for o in rest_old if o["passage_id"] not in taken_o]
    out += [(None, n, "added", None) for n in rest_new if n["passage_id"] not in taken_n
            and not_kept[n["passage_id"]]]        # a new passage of kept blocks only brings nothing new
    return {"pairs": out, "lies_in": resegmented, "not_kept": not_kept}


def text_lies_in(st, old_pid, new_eid):
    """The passages of edition ``new_eid`` that the text of the old passage lies in (section 7.1(b)), or None."""
    p = st.passage(old_pid)
    old, new = st.passages_of(p["edition_id"]), st.passages_of(new_eid)
    ob, ospans = block_map(old)
    nb, nspans = block_map(new)
    return lies_in(ospans[old_pid], kept_blocks(ob, nb), new_block_index(nspans, new))


def cmd_replace(a):
    st = Store(a.out, True, "replace", a.argv)
    try:
        new, old = st.edition(a.new_edition), st.edition(a.supersedes)
        if new is None or old is None:
            raise Refused(f"no edition {a.new_edition if new is None else a.supersedes}; list editions with "
                          "'editions'")
        if new["edition_id"] == old["edition_id"]:
            raise Refused("an edition cannot replace itself")
        if new["work_id"] != old["work_id"]:
            if new["work_id"] in form_group(st, old["work_id"]):
                raise Refused(f"{a.new_edition} is in work {new['work_id']} and {a.supersedes} in work "
                              f"{old['work_id']}, which are joined as forms of one work (section 3): another form is "
                              "not a replacement, nothing supersedes anything; a replacement is within one work id, "
                              f"so replace {a.supersedes} only by a new edition ingested with --work {old['work_id']}")
            raise Refused(f"{a.new_edition} is in work {new['work_id']} and {a.supersedes} in work {old['work_id']}; "
                          "a replacement is within one work: ingest the new file with --work "
                          f"{old['work_id']} first")
        if st.get("edition", old["edition_id"], "status") != "current":
            raise Refused(f"{a.supersedes} is superseded already; replace the current edition of the work")
        if st.get("edition", new["edition_id"], "status") != "current" or \
                st.get("edition", new["edition_id"], "supersedes"):
            raise Refused(f"{a.new_edition} has been used in a replacement already")
        wid = old["work_id"]
        impact_before = impact(st, old["edition_id"])
        detail = pair_detail(st.passages_of(old["edition_id"]), st.passages_of(new["edition_id"]))
        pairs = detail["pairs"]
        across = {pid: where for pid, where in detail["lies_in"].items() if len(where) > 1}
        for o, n, res, score in pairs:
            st.con.execute("INSERT INTO pairing VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (st.event, old["edition_id"], new["edition_id"], o and o["passage_id"],
                            n and n["passage_id"], res, score))
        carried, suspect = [], []
        for o, n, res, _ in pairs:
            if o is None:
                continue
            for u in st.q("SELECT * FROM use WHERE target_kind='passage' AND target_id=? ORDER BY use_id",
                          o["passage_id"]):
                if st.get("use", u["use_id"], "state") != "valid":
                    continue
                if res == ACROSS:          # no one passage holds what was used: nothing is carried (step 2)
                    st.set("use", u["use_id"], "state", "suspect")
                    suspect.append({"use": u["use_id"], "item": u["item_id"], "passage": o["passage_id"],
                                    "result": res, "paired_with": n["passage_id"],
                                    "why": across_reason(across[o["passage_id"]])})
                    continue
                dest = make_id("U", [u["item_id"], "passage", n["passage_id"], u["mode"], u["quote"]]) if n else None
                if res in CARRIED_RESULTS and dest and st.use(dest) is not None and \
                        st.get("use", dest, "state") == "invalid":
                    st.set("use", u["use_id"], "state", "suspect")            # its destination cannot carry it
                    suspect.append({"use": u["use_id"], "item": u["item_id"], "passage": o["passage_id"],
                                    "result": res, "paired_with": n["passage_id"],
                                    "why": f"the item's use {dest} of the "
                                           + ("unchanged passage" if res == "unchanged" else
                                              "passage that holds the unchanged text now") + " is invalid"})
                    continue
                if res == RESEG and u["mode"] == "quote" and \
                        normalise(u["quote"]) not in normalise(n["text"]):              # a guard: never expected
                    st.set("use", u["use_id"], "state", "suspect")
                    suspect.append({"use": u["use_id"], "item": u["item_id"], "passage": o["passage_id"],
                                    "result": res, "paired_with": n["passage_id"],
                                    "why": "the quote is not found in the passage that holds the text now"})
                    continue
                if res in CARRIED_RESULTS:
                    uid = add_use(st, u["item_id"], "passage", n["passage_id"], u["mode"], u["quote"],
                                  carried_from=u["use_id"])
                    st.set("use", u["use_id"], "state", "carried")      # history from now on (section 3)
                    carried.append({"from_use": u["use_id"], "use": uid, "item": u["item_id"],
                                    "passage": n["passage_id"], "note": None if uid else "registered already"})
                else:
                    st.set("use", u["use_id"], "state", "suspect")
                    suspect.append({"use": u["use_id"], "item": u["item_id"], "passage": o["passage_id"],
                                    "result": res, "paired_with": n and n["passage_id"]})
        review = replace_relations(st, wid, old["edition_id"], pairs, across)
        # textual: no passage changed, removed or added (every old one unchanged or resegmented, across or not)
        found = "textual" if all(r in ("unchanged", RESEG, ACROSS) for _, _, r, _ in pairs) else "substantive"
        not_kept = detail["not_kept"]
        new_seq = {n["passage_id"]: n["seq"] for _, n, _, _ in pairs if n is not None}
        to_read = {n["passage_id"] for _, n, r, _ in pairs if r == "added"}
        to_read |= {n["passage_id"] for o, n, r, _ in pairs        # something added beside a change (step 6)
                    if r == "changed" and not_kept[n["passage_id"]] > not_kept[o["passage_id"]]}
        st.set("edition", old["edition_id"], "status", "superseded")
        st.set("edition", new["edition_id"], "status", "current")
        st.set("edition", new["edition_id"], "supersedes", old["edition_id"])
        st.set("edition", new["edition_id"], "change_kind", found)
        st.touch(old["edition_id"], new["edition_id"])
        before_items = {i: st.get("item", i, "state") for i in (r[0] for r in st.q("SELECT item_id FROM item"))}
        before_uses = {u: st.get("use", u, "state") for u in (r[0] for r in st.q("SELECT use_id FROM use"))}
        for (rid,) in st.q("SELECT rel_id FROM relation WHERE kind='cites'"):
            cite_summary(st, rid)
        recompute(st)
        result = OrderedDict([
            ("work", wid), ("old_edition", old["edition_id"]), ("new_edition", new["edition_id"]),
            ("change_kind", found), ("change_given", a.change),
            ("change_given_differs", bool(a.change and a.change != found)),
            ("pairs", OrderedDict((k, sum(1 for _, _, r, _ in pairs if r == k))
                                  for k in ("unchanged", "changed", "removed", "added"))),
            ("resegmented", OrderedDict((k, sum(1 for _, _, r, _ in pairs if r == k)) for k in (RESEG, ACROSS))),
            ("pairing", [OrderedDict([("old", o and o["passage_id"]), ("new", n and n["passage_id"]), ("result", r),
                                      ("score", round(s, 4) if s is not None else None)]
                                     + ([("lies_in", across[o["passage_id"]])] if r == ACROSS else []))
                         for o, n, r, s in pairs]),
            ("carried_uses", carried),
            ("suspect_uses", suspect),
            ("spread", {"uses": sorted(u for u, s in before_uses.items()
                                       if s != "suspect" and st.get("use", u, "state") == "suspect"
                                       and u not in {x["use"] for x in suspect}),
                        "items": sorted(i for i, s in before_items.items()
                                        if s != "suspect" and st.get("item", i, "state") == "suspect")}),
            ("suspect_items", sorted(i for i in before_items if st.get("item", i, "state") == "suspect")),
            ("relations_for_review", [dict(v, status=st.get("relation", k, "status")) for k, v in review.items()]),
            ("new_to_read", sorted(to_read, key=lambda pid: new_seq[pid])),
            ("ask_again", [r[0] for r in st.q("SELECT item_id FROM item WHERE absence_about=? ORDER BY item_id",
                                              wid)]),
            ("impact_of_old_edition", impact_before),
        ])
        result["review_list"] = review_list(st, result)
        st.finish()
    except BaseException:
        st.abort()
        raise
    p, rs = result["pairs"], result["resegmented"]
    rl = result["review_list"]
    text = [f"{result['new_edition']} replaces {result['old_edition']} ({found}"
            + (f"; --change {a.change} given, the finding holds" if result["change_given_differs"] else "") + ")",
            f"passages: {p['unchanged']} unchanged, {rs[RESEG]} resegmented, {rs[ACROSS]} resegmented across, "
            f"{p['changed']} changed, {p['removed']} removed, {p['added']} added",
            f"carried uses: {len(carried)}; suspect uses: {len(suspect)} (+{len(result['spread']['uses'])} through "
            f"items); suspect items: {', '.join(result['suspect_items']) or 'none'}",
            "review list (take each suspect use id to 'review', each relation id to 'review' or 'decide'):"]
    for s in rl["suspect_uses"]:
        if s["target_kind"] == "passage":
            text.append(f"  suspect use {s['use']} (item {s['item']}): {s['old']} -> {s['new']}; {s['reason']}")
        else:
            text.append(f"  suspect use {s['use']} (item {s['item']}): rests on item {s['old']}; {s['reason']}")
    for r in rl["relations"]:
        text.append(f"  relation {r['relation']} ({r['kind']}, {r['from_work']} -> {r['to_work']}): "
                    + "; ".join(r["why"]))
    text.append("  new to read: " + (", ".join(rl["new_to_read"]) or "none"))
    text.append("  ask again: " + (", ".join(rl["ask_again"]) or "none"))
    return result, "\n".join(text)


def across_reason(passages, what="the text"):
    return f"{what} is unchanged and now lies across the passages {', '.join(passages)}"


def review_list(st, result):
    """Section 7's review list with every id a review needs (printed the same in text and JSON)."""
    uses = []
    for s in result["suspect_uses"]:
        uses.append(OrderedDict([("use", s["use"]), ("item", s["item"]), ("target_kind", "passage"),
                                 ("old", s["passage"]),
                                 ("new", s["paired_with"] if s["result"] != "removed" else "removed"),
                                 ("reason", s.get("why") or f"the passage was {s['result']}")]))
    for uid in result["spread"]["uses"]:
        u = st.use(uid)
        uses.append(OrderedDict([("use", uid), ("item", u["item_id"]), ("target_kind", "item"),
                                 ("old", u["target_id"]), ("new", None),
                                 ("reason", f"the item it rests on is {st.get('item', u['target_id'], 'state')}")]))
    return OrderedDict([("suspect_uses", uses), ("relations", result["relations_for_review"]),
                        ("new_to_read", result["new_to_read"]), ("ask_again", result["ask_again"])])


def add_cite(st, rid, pid, pin, origin, carried_from=None):
    """One citing passage of a cites relation with one pin (an edition or dynamic), open; reopened if closed."""
    cid = make_id("C", [rid, pid, pin])
    if st.one("SELECT 1 FROM cite_passage WHERE cite_id=?", cid) is None:
        st.register_id(cid, [rid, pid, pin])
        st.con.execute("INSERT INTO cite_passage VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (cid, rid, pid, pin, origin, carried_from, st.event))
    st.set("cite_passage", cid, "open", "1")
    if origin == "hand":
        st.set("cite_passage", cid, "by_hand", "1")      # given by hand: a rescan never closes it
    st.touch(rid)
    return cid


def citing_rows(st, rid):
    """Open citing rows of a relation: [(cite id, passage, pin, origin)]."""
    return [(r[0], r[1], r[2], r[3]) for r in st.q("SELECT cite_id, passage_id, edition, origin FROM cite_passage "
                                                   "WHERE rel_id=? ORDER BY created_event, cite_id", rid)
            if st.get("cite_passage", r[0], "open") == "1"]


def current_citing(st, rid):
    """The open citing passages of a cites relation in editions that are not superseded: [(passage, pin)]."""
    out = []
    for _, pid, pin, _ in citing_rows(st, rid):
        p = st.passage(pid)
        if p is not None and st.get("edition", p["edition_id"], "status") != "superseded":
            out.append((pid, pin))
    return out


def cite_summary(st, rid):
    """A cites relation's to_edition: the one edition all its current citing passages name, else dynamic."""
    pins = {e for _, e in current_citing(st, rid)}
    if pins:
        st.set("relation", rid, "to_edition", next(iter(pins)) if len(pins) == 1 else DYNAMIC)


def in_refs_reason(what, pair):
    return (f"{what} is not re-pointed: its pair {pair} is in the reference list, and a citing passage is in the "
            "body")


def replace_relations(st, wid, old_eid, pairs, across=None):
    """Section 7, steps 2 and 5, for relations: evidence and citing passages that are unchanged or resegmented
    carried (re-pointed) to the new edition (from a passage resegmented across nothing is re-pointed: listed with the
    passages its text lies in; a citing passage, and the from_passage of a cites relation, whose pair is in the
    reference list stays and is listed), and the relations to review with the reasons. Runs before the old edition
    is superseded."""
    across = across or {}
    unchanged = {o["passage_id"]: n["passage_id"] for o, n, r, _ in pairs if r in CARRIED_RESULTS}
    gone = {o["passage_id"] for o, _, r, _ in pairs if o and r in ("changed", "removed")}
    group = form_group(st, wid)
    review = OrderedDict()
    for r in st.q("SELECT * FROM relation ORDER BY rel_id"):
        rid = r["rel_id"]
        if st.get("relation", rid, "status") == "rejected":
            continue
        why = []
        for side in ("from_passage", "to_passage"):
            pid = st.get("relation", rid, side)
            if pid in gone:
                why.append(f"evidence {side} is changed or removed")
            elif pid in across:
                why.append(across_reason(across[pid], f"the text of evidence {side} {pid}"))
            elif pid in unchanged and r["kind"] == "cites" and side == "from_passage" \
                    and in_reference_list(st, unchanged[pid]):
                why.append(in_refs_reason(f"evidence {side} {pid}", unchanged[pid]))   # section 3: in the body
            elif pid in unchanged:
                st.set("relation", rid, side, unchanged[pid])
                why.append(f"evidence {side} re-pointed to the new edition")
        if r["kind"] == "cites":
            citing = current_citing(st, rid)
            if r["from_work"] == wid:
                reported = set()
                for _, pid, ed, origin in citing_rows(st, rid):
                    if st.passage(pid)["edition_id"] != old_eid:
                        continue
                    if pid in unchanged and in_reference_list(st, unchanged[pid]):
                        if pid not in reported:          # not re-pointed: a citing passage is in the body
                            reported.add(pid)
                            why.append(in_refs_reason(f"citing passage {pid}", unchanged[pid]))
                    elif pid in unchanged:
                        cid = add_cite(st, rid, unchanged[pid], ed, origin, carried_from=pid)
                        if st.get("cite_passage", make_id("C", [rid, pid, ed]), "by_hand") == "1":
                            st.set("cite_passage", cid, "by_hand", "1")
                    elif pid not in reported:
                        reported.add(pid)
                        why.append(across_reason(across[pid], f"the text of citing passage {pid}") if pid in across
                                   else f"citing passage {pid} is changed or removed")
            if r["to_work"] == wid:
                pins = {ed for _, ed in citing} or {st.get("relation", rid, "to_edition")}
                if old_eid in pins:
                    why.append("a citing passage is pinned to the old edition")
                if DYNAMIC in pins:
                    why.append("a citing passage is pinned to dynamic")
        if r["kind"] == "same_work_other_form" and wid in (r["from_work"], r["to_work"]):
            why.append("another form of the replaced work" if st.get("relation", rid, "status") == "confirmed"
                       else "a candidate form of the replaced work (not confirmed)")
        elif r["kind"] == "same_work_other_form" and st.get("relation", rid, "status") == "confirmed" \
                and r["from_work"] in group and r["to_work"] in group:
            why.append("joins other forms of the replaced work (section 3, another form)")
        if why:
            review[rid] = {"relation": rid, "kind": r["kind"], "from_work": r["from_work"], "to_work": r["to_work"],
                           "why": why}
    return review


# -- impact (section 6.8)

def impact(st, target):
    """Every recorded dependency on an edition or a work, with its reason and state (section 6.8): uses of its
    passages, items asserting absence about the work, items reached from those through uses of items in any state,
    relations, field evidence; unsupported items (recorded and derived) counted apart."""
    e = st.edition(target)
    if e is not None:
        wid, eds = e["work_id"], [e["edition_id"]]
    elif st.work_exists(target):
        wid, eds = target, [x["edition_id"] for x in st.editions_of(target)]
    else:
        raise Refused(f"no edition or work {target}; list them with 'editions'")
    pids = {r[0] for ed in eds for r in st.q("SELECT passage_id FROM passage WHERE edition_id=?", ed)}
    rows, items = [], OrderedDict()
    for u in st.q("SELECT * FROM use WHERE target_kind='passage' ORDER BY use_id"):
        if u["target_id"] not in pids:
            continue
        it = st.item(u["item_id"])
        rows.append({"kind": "use", "use": u["use_id"], "item": u["item_id"], "item_kind": it["kind"],
                     "passage": u["target_id"], "mode": u["mode"], "state": st.get("use", u["use_id"], "state"),
                     "item_state": st.get("item", u["item_id"], "state"), "reason": f"uses passage {u['target_id']}"})
        items.setdefault(u["item_id"], f"uses passage {u['target_id']}")
        if it["kind"] == "list_field":
            rows.append({"kind": "list_field", "item": it["item_id"], "passage": u["target_id"],
                         "state": st.get("use", u["use_id"], "state"),
                         "reason": "a list field whose evidence is this passage"})
    for (iid,) in st.q("SELECT item_id FROM item WHERE absence_about=? ORDER BY item_id", wid):
        rows.append({"kind": "absence", "item": iid, "state": st.get("item", iid, "state"),
                     "reason": "asserts that this work does not contain something"})
        items.setdefault(iid, "asserts absence")
    frontier = list(items)
    while frontier:
        nxt = []
        for t in frontier:
            for u in st.q("SELECT * FROM use WHERE target_kind='item' AND target_id=? ORDER BY use_id", t):
                rows.append({"kind": "item", "item": u["item_id"], "use": u["use_id"], "through": t,
                             "state": st.get("use", u["use_id"], "state"),
                             "item_state": st.get("item", u["item_id"], "state"), "reason": f"rests on item {t}"})
                if u["item_id"] not in items:            # every edge listed; the traversal is not repeated
                    items[u["item_id"]] = f"through item {t}"
                    nxt.append(u["item_id"])
        frontier = nxt
    for f in ("title", "authors"):
        ev = st.get("work", wid, f + "_evidence")
        if ev in pids:
            rows.append({"kind": "work_field", "work": wid, "field": f, "passage": ev,
                         "reason": f"the work's {f} has this passage as evidence"})
    for ed in st.q("SELECT edition_id FROM edition WHERE work_id=?", wid):
        ev = st.get("edition", ed[0], "label_evidence")
        if ev in pids:
            rows.append({"kind": "edition_field", "edition": ed[0], "field": "label", "passage": ev,
                         "reason": "an edition label has this passage as evidence"})
    for r in st.q("SELECT * FROM relation ORDER BY rel_id"):
        rid = r["rel_id"]
        status, te = st.get("relation", rid, "status"), st.get("relation", rid, "to_edition")
        if status == "rejected":
            continue
        if r["kind"] == "cites" and r["to_work"] == wid:
            citing = current_citing(st, rid)
            pins = {ed for _, ed in citing} or {te}
            if e is not None and not pins & {target, DYNAMIC, None}:
                continue
            rows.append({"kind": "relation", "relation": rid, "relation_kind": "cites", "from_work": r["from_work"],
                         "to_edition": te, "status": status,
                         "citing_passages": [{"passage": p, "edition": ed} for p, ed in citing],
                         "reason": f"{r['from_work']} cites this work"})
        elif r["kind"] in NEEDS_BOTH and wid in (r["from_work"], r["to_work"]):
            rows.append({"kind": "relation", "relation": rid, "relation_kind": r["kind"],
                         "from_work": r["from_work"], "to_work": r["to_work"], "status": status,
                         "reason": f"{r['kind']} ({status})"})
    return OrderedDict([("target", target), ("work", wid), ("rows", rows), ("items", list(items)),
                        ("unsupported_items", unsupported_counts(st)),
                        ("note", "complete for recorded dependencies only; unsupported items rest on nothing "
                                 "recorded and are counted apart")])


def unsupported_counts(st):
    rec = {r[0] for r in st.q("SELECT item_id FROM item WHERE unsupported=1")}
    derived = {r[0] for r in st.q("SELECT item_id FROM item WHERE unsupported=0")
               if st.get("item", r[0], "state") == "unsupported"}
    return OrderedDict([("recorded", len(rec)), ("derived", len(derived)), ("items", sorted(rec | derived))])


def cmd_impact(a):
    st = Store(a.out)
    r = impact(st, a.target)
    lines = [f"{x['kind']}: " + ", ".join(f"{k}={v}" for k, v in x.items() if k not in ("kind", "reason"))
             + f"  ({x['reason']})" for x in r["rows"]]
    u = r["unsupported_items"]
    lines.append(f"items reached: {', '.join(r['items']) or 'none'}; unsupported items (apart): "
                 f"{u['recorded']} recorded, {u['derived']} derived; {r['note']}")
    return r, "\n".join(lines)


# -- relations

def check_evidence(st, kind, from_work, to_work, fp, tp, confirm):
    for pid, w, side in ((fp, from_work, "from"), (tp, to_work, "to")):
        if pid is not None:
            if st.passage(pid) is None:
                raise Refused(f"--{side}-passage: no passage {pid}")
            if st.work_of_passage(pid) != w:
                raise Refused(f"--{side}-passage: {pid} is not in work {w}")
    if not confirm:
        return
    if kind in NEEDS_BOTH and (fp is None or tp is None):
        raise Refused(f"confirming {kind} needs both evidence passages: --from-passage (in {from_work}) and "
                      f"--to-passage (in {to_work})")
    if kind == "cites":
        if fp is None:
            raise Refused("confirming cites needs --from-passage: the passage of the citing work that uses the "
                          "result (in the body, not only the reference list)")
        if in_reference_list(st, fp):
            raise Refused(f"{fp} is in the reference list; give the body passage that uses the result")


def cmd_relate(a):
    st = Store(a.out, True, "relate", a.argv)
    try:
        for w in (a.from_work, a.to_work):
            if not st.work_exists(w):
                raise Refused(f"no work {w}; list works with 'editions'")
        if a.from_work == a.to_work:
            raise Refused("a relation is between two works")
        if a.to_edition not in (None, DYNAMIC):
            e = st.edition(a.to_edition)
            if e is None or e["work_id"] != a.to_work:
                raise Refused(f"--to-edition: {a.to_edition} is not an edition of {a.to_work} (or give 'dynamic')")
        check_evidence(st, a.kind, a.from_work, a.to_work, a.from_passage, a.to_passage, False)
        te = (a.to_edition or DYNAMIC) if a.kind == "cites" else a.to_edition
        citing = [(a.from_passage, te)] if a.kind == "cites" and a.from_passage else []
        rid = new_relation(st, a.kind, a.from_work, a.to_work, te, a.from_passage, a.to_passage, a.by, a.criterion,
                           citing)
        existing = None
        if rid is None:
            if a.kind != "cites" or not citing:
                raise Refused("this relation exists already (same kind and works, and edition for kinds other than "
                              "cites); use 'decide' on it")
            existing = make_id("R", ["cites", a.from_work, a.to_work])   # the citing passage was added to it
        st.finish()
    except BaseException:
        st.abort()
        raise
    if existing:
        return ({"relation": existing, "status": "existing", "citing_passage_added": a.from_passage},
                f"citing passage {a.from_passage} added to the existing relation {existing}")
    return {"relation": rid, "status": "candidate"}, f"relation {rid} recorded as candidate; confirm with 'decide'"


def new_relation(st, kind, fw, tw, te, fp, tp, by, criterion, citing=(), origin="hand"):
    """Record a candidate relation and return its id, or None when the relation of this identity exists: then a
    ``cites`` relation gets the citing passages it lacks (one relation per pair, section 3). ``citing``: [(passage,
    edition named or dynamic)]."""
    fields = [kind, fw, tw] if kind == "cites" else [kind, fw, tw, te]
    rid = make_id("R", fields)
    st.register_id(rid, fields)
    exists = st.relation(rid) is not None
    if not exists:
        st.con.execute("INSERT INTO relation VALUES (?, ?, ?, ?, ?)", (rid, kind, fw, tw, st.event))
        for f, v in (("status", "candidate"), ("to_edition", te), ("from_passage", fp), ("to_passage", tp),
                     ("decided_by", by), ("criterion", criterion)):
            st.set("relation", rid, f, v)
    added = False
    for pid, ed in citing:
        before = len(citing_rows(st, rid))
        add_cite(st, rid, pid, ed, origin)
        added |= len(citing_rows(st, rid)) != before
    if kind == "cites" and (added or not exists):
        cite_summary(st, rid)
        if exists and fp and not st.get("relation", rid, "from_passage"):
            st.set("relation", rid, "from_passage", fp)
    st.touch(rid)
    return None if exists else rid


def cmd_decide(a):
    if a.confirm == a.reject:
        raise Usage("give exactly one of --confirm and --reject")
    st = Store(a.out, True, "decide", a.argv)
    try:
        r = st.relation(a.relation)
        if r is None:
            raise Refused(f"no relation {a.relation}; list candidates with 'show' or the export relation.jsonl")
        fp = a.from_passage or st.get("relation", a.relation, "from_passage")
        tp = a.to_passage or st.get("relation", a.relation, "to_passage")
        check_evidence(st, r["kind"], r["from_work"], r["to_work"], fp, tp, a.confirm)
        if r["kind"] == "cites" and a.from_passage and a.from_passage not in {p for p, _ in
                                                                             current_citing(st, a.relation)}:
            add_cite(st, a.relation, a.from_passage, st.get("relation", a.relation, "to_edition") or DYNAMIC, "hand")
            cite_summary(st, a.relation)
        st.set("relation", a.relation, "status", "confirmed" if a.confirm else "rejected")
        st.set("relation", a.relation, "from_passage", fp)
        st.set("relation", a.relation, "to_passage", tp)
        st.set("relation", a.relation, "decided_by", a.by)
        st.set("relation", a.relation, "criterion", a.criterion)
        st.touch(a.relation)
        st.finish()
    except BaseException:
        st.abort()
        raise
    status = "confirmed" if a.confirm else "rejected"
    return {"relation": a.relation, "status": status, "from_passage": fp, "to_passage": tp}, \
        f"relation {a.relation} {status}"


# -- scans (section 6.6)

def running_lines(passages):
    """The numbers of the lines that belong to no entry though they stand between its lines: the page number at the top
    or the foot of a page, and what stands there on at least three pages, whatever its digits ("Published as a
    conference paper at ...")."""
    pages, seen = {}, {}
    for p in passages:
        pages.setdefault(p["page"], []).extend((p["line_start"] + k, x) for k, x in enumerate(split_lines(p["text"]))
                                               if x.strip())
    for lines in pages.values():
        for n, x in {*lines[:2], *lines[-2:]}:
            seen.setdefault(re.sub(r"\d+", "#", x.strip()), set()).add(n)
    out = {n for x, ns in seen.items() if len(ns) >= 3 and len(re.findall(r"[^\W\d_]{3,}", x)) >= 3 for n in ns}
    return out | {n for lines in pages.values() if len(pages) > 1 for n, x in {lines[0], lines[-1]}
                  if re.fullmatch(r"\s*\d{1,4}\s*", x) and not re.fullmatch(rf"\s*{YEAR}\s*", x)}


def reference_lines(passages, first, end):
    """[(line number, text)] of one reference list, given by its lines, without empty lines, headings and the running
    lines of the pages. A list ends at the last line that looks like an entry (section 5): when that line does not end
    one, the lines next to it, up to the one that does or to an appendix, belong to the last entry."""
    drop = running_lines(passages)
    lines = [(p["line_start"] + k, _strip_end(line)) for p in passages for k, line in enumerate(split_lines(p["text"]))
             if p["line_start"] + k >= first and p["line_start"] + k not in drop
             and line.strip() and not REF_HEAD_RE.match(_strip_end(line))]
    n = sum(1 for at, _ in lines if at < end)
    for _ in range(TAIL_LINES):
        if n == 0 or n == len(lines) or ends_entry(lines[n - 1][1]) or after_gap(lines, n) \
                or REF_APPENDIX_RE.match(lines[n][1]):
            break
        n += 1
    return lines[:n]


def numbered_lines(lines):
    """{index of a line: its label} of the lines that begin a numbered entry; empty when the list is not numbered. The
    labels of a list are of one kind and run on: a line that begins with a year or with a page number carried over
    from the line before stands next to no label it could follow or come before."""
    best = {}
    for label_re, gap in zip(LABEL_RES, LABEL_GAPS):
        got = [(i, int(m.group(1))) for i, (_, x) in enumerate(lines) for m in [label_re.match(x)] if m]
        got = [(i, v) for i, v in got if not 1900 <= v < 2100]
        bare = {i for i, _ in got if not label_re.sub("", lines[i][1], count=1).strip()}
        got = [(i, v) for i, v in got if not (i in bare and i + 1 in bare)]       # a column of numbers beside the list
        runs, last = {}, None
        for (i, v), after in zip(got, [v for _, v in got[1:]] + [None]):
            if last is not None and 0 < v - last <= gap or after is not None and 0 < after - v <= gap:
                runs[i], last = str(v), v
        first = [i for i, _ in got if i == 0]
        if len(runs) < (2 if first else TAGS_MIN):
            runs = {i: str(v) for i, v in got} if first and len(got) == 1 else {}
        if len(runs) > len(best):
            best = runs
    return best


def tagged_lines(lines):
    """{index of a line: its label} of the lines that begin an entry with a tag or a bullet. A tag of one word ([MO20]) is
    the label that the body's marks carry; one that gives author and year, or the year alone, is read as such, and the
    label is None, as for a bullet."""
    tags = {}
    for i, (_, x) in enumerate(lines):
        m = TAG_RE.match(line_text(lines[i:i + 2])) or BULLET_RE.match(x)
        if m:
            tags[i] = m.group(1) or " "
    return {i: None if re.search(rf"\s|^{YEAR}", t) else t for i, t in tags.items()} if len(tags) >= TAGS_MIN else {}


def fold(name):
    """A name as it is compared: without accents, hyphens and apostrophes, in lower case."""
    t = re.sub(r"['’]s$", "", nfc(name)).translate(str.maketrans("ıøØłŁđĐ", "ioOlLdD"))
    return re.sub(rf"[{HYPHENS}{ACCENTS}\s'’‘.,;]", "", unicodedata.normalize("NFD", t)).casefold()


def first_author(text):
    """(surname, the first letters it may be sorted under, whether just one more author follows) of the author that a
    text begins with, or None: at most seven words that are names, initials and particles, up to a comma, a full
    stop, "and" or a year. The surname is the last of the names ("Ann B. Maker,"  "Maker, A."  "Maker AB,"  "van der
    Maker, A."); of three or more, the last but one may be its first half."""
    names, particles, tokens, at = [], [], text.split(None, 12)[:12], 0
    if tokens and tokens[0].lower() in NO_NAMES:
        return None
    for at, t in enumerate(tokens[:7]):
        if names and (t.lower() in ("and", "&", "et") or re.match(rf"[(\[]|{YEAR}", t)):
            break
        word, stop = t.rstrip(",;"), t[-1] in ",;"
        if at == 0 and stop and re.fullmatch(rf"[{UPPER}]{{2,3}}", word):
            names.append(word)                   # "KIM, X.": a surname in capitals, no initials
        elif word in PARTICLES:
            particles.append(word)
        elif re.fullmatch(NAME + r"\.?", word) and not re.search(r"\d", word) and not INITIALS_RE.fullmatch(word):
            names.append(word.rstrip("."))
            stop = stop or word.endswith(".")
        elif not INITIALS_RE.fullmatch(word):
            return None
        if stop and names:
            at += 1
            break
    else:
        return None
    while at < len(tokens) and INITIALS_RE.fullmatch(tokens[at].rstrip(",;")):
        at += 1                                  # "Maker, A. and Other, B."
    if at + 1 < len(tokens) and tokens[at + 1].lower() in ("and", "&") and tokens[at][-1] not in ",;.":
        at += 1                                  # "Maker, Ann and Other, Bob"
    two = at < len(tokens) and tokens[at].lower() in ("and", "&")
    return names[-1], {fold(n)[:1] for n in (names[-1:] + names[1:-1][-1:] + particles[:1])}, two


def ends_entry(text, after="", gap=False):
    """Whether an entry may end with this text: at a full stop, a number or an address; not at an initial, nor at the year
    that stands between the authors and the title ("Ann Maker. 2020."), unless a row of names comes ``after`` or an
    empty line (``gap``)."""
    x = " ".join(text.split()[-3:])
    if re.search(rf"\.\s\(?{YEAR}[a-z]?\)?\.$", x):
        return gap or bool(NAMES_RE.match(after))
    return bool(re.search(r"(?:[.?!)\]”\"’\d]|[/=_]\S*[^\s,;:]|\w\.\w\S*[^\s,;:])$", x)) \
        and not re.search(rf"(?:^|[\s.\-])[{UPPER}]\.$", x)


def line_text(lines):
    return "\n".join(x for _, x in lines)


def after_gap(lines, i):
    """Whether an empty line, or the end of a page, stands before a line."""
    return i > 0 and lines[i][0] != lines[i - 1][0] + 1


def author_lines(lines):
    """{index} of the lines that begin an entry of an author-year list: a line that begins with an author after a line
    that may end an entry. Such lists are sorted by surname, so of these lines the longest run in the order of
    the alphabet counts (a publisher or a place after a full stop falls out), and those after an empty line; all of
    them when the list is not sorted."""
    found, apart = [], set()
    for i in range(len(lines)):
        text = join_cut(line_text(lines[i:i + 4]))
        if i == 0 or ends_entry(line_text(lines[max(0, i - 2):i]), text, after_gap(lines, i)) \
                or LISTED_RE.match(text) and not re.search(r"(?:[,;&-]|\band)\s*$", lines[i - 1][1]):
            author = first_author(text)
            if author:
                found.append((i, author[1]))
                if after_gap(lines, i):
                    apart.add(i)
    best = {}                                    # {letter: the longest run that ends under it}
    for i, letters in found:
        runs = [(c, max((r for d, r in best.items() if d <= c), key=len, default=[]) + [i]) for c in sorted(letters)]
        for c, r in runs:
            if len(r) > len(best.get(c, [])):
                best[c] = r
    run = max(best.values(), key=len, default=[])
    return apart | set(run) if len(run) >= SORTED_SHARE * len(found) else {i for i, _ in found}


def reference_entries(passages, first, end):
    """[[label or None, first line, text]] of one reference list, given by its lines: entries begin at a numeric label
    ([n], n. or n)) when the list is numbered; at a tag ([Maker et al., 2020], [MO20]) when it has tags; else at a
    line that begins with an author, or, when too few lines do, at an empty line."""
    lines = reference_lines(passages, first, end)
    begin = numbered_lines(lines) or tagged_lines(lines)
    if not begin and lines:
        begin = dict.fromkeys(author_lines(lines) | {0})
        gaps = [i for i in range(len(lines)) if after_gap(lines, i) and ends_entry(line_text(lines[max(0, i - 2):i]))]
        if len(begin) < max(TAGS_MIN, len(gaps) / 2):
            begin.update((i, None) for i in gaps)
    at = sorted(begin)
    return [[begin[i], lines[i][0], line_text(lines[i:j])] for i, j in zip(at, at[1:] + [len(lines)])]


def list_meant(line, holding, lists):
    """Which reference list a mark in the body means: of the lists that hold its entry, the next one after it (a list at
    the end of each chapter), else the last one before it (an appendix after the list)."""
    return next((n for n in holding if lists[n][0] > line), holding[-1])


def bracket_numbers(text, bracket_re=BRACKET_RE):
    """The labels that stand in square brackets in a text: numbers, ranges written out, and tags such as MO20."""
    out = set()
    for m in bracket_re.finditer(text):
        if re.search(r"(?<!\d)0", m.group(1)):
            continue                             # "[0, 1]" is an interval: no list counts from 0
        for part in re.split(r"\s*[,;]\s*", m.group(1)):
            bits = re.split(r"\s*[-–]\s*", part)
            if len(bits) == 2 and bits[0].isdigit() and bits[1].isdigit() and int(bits[1]) - int(bits[0]) < 200:
                out.update(str(i) for i in range(int(bits[0]), int(bits[1]) + 1))
            elif bits[0].isdigit():
                out.add(bits[0])
    for m in TAG_MARKS_RE.finditer(text):
        out.update(re.split(r"\s*[,;]\s*", m.group(1)))
    return out


def cmd_scan(a):
    st = Store(a.out, True, "scan " + a.what, a.argv)
    try:
        res = scan_refs(st, a.processes) if a.what == "refs" else scan_overlaps(st)
        st.finish()
    except BaseException:
        st.abort()
        raise
    text = f"scan {a.what}: {len(res['written'])} new candidate(s), {res['existing']} known already"
    if a.what == "refs":
        text += f", author-year marks resolved {res['author_year_resolved']}, unresolved " \
                f"{res['author_year_unresolved']}"
        for k in res["kept_open"]:
            text += f"\n{k['relation']}: {k['passage']} stays open, a decision rests on it, though the scan no longer finds it"
    for w in res["written"]:                     # enough to go straight to 'decide'
        if a.what == "refs":
            text += (f"\n{w['relation']} cites: {w['from_work']} -> {w['to_work']} (edition {w['to_edition']}); "
                     f"citing passages: {', '.join(w['citing_passages']) or 'none in the body'}")
        elif w["kind"] == "same_work_other_form":
            early = w.get("early_overlap")
            text += (f"\n{w['relation']} {w['kind']}: {w['from_work']} -> {w['to_work']} ({'; '.join(w['why'])}); "
                     f"identifying passages: {w['proposed_evidence'][0]} and {w['proposed_evidence'][1]}; "
                     f"early overlap: {' and '.join(early) if early else 'none'}; best overlap: "
                     f"{' and '.join(w['best_overlap']) if w['best_overlap'] else 'none'}")
        else:
            text += (f"\n{w['relation']} {w['kind']}: {w['from_work']} -> {w['to_work']} ({'; '.join(w['why'])}); "
                     f"best overlap (proposed evidence): {w['proposed_evidence'][0]} and "
                     f"{w['proposed_evidence'][1]}")
    return res, text


def collapse(text):
    """Lower case, every run of blanks and line breaks (hanging indents included) one blank."""
    return re.sub(r"\s+", " ", nfc(text or "")).strip().lower()


def join_cut(text):
    """The words that a line end cuts in two put together, with their hyphen."""
    return re.sub(rf"(?<=\w)[{HYPHENS}][ \t]*\n\s*(?=\w)", "-", nfc(text))


# what may stand before and after a title: in an entry the title is its complete title field (preceded by the start of the
# entry or a field separator, followed by the end of a field, not by more words, and not by a colon and a subtitle); in
# the body it is whole words, and no part of an address or of a name in code
BEFORE_IN_ENTRY_RE = re.compile(r"(?:^|[.,;\"'\u201c\u2018()\]]|[.)]:)[^\w.,;:]*$")
AFTER_IN_ENTRY_RE = re.compile(r"[^\w.,;:?!\"'\u201d\u2019)\]]*(?:[.,;?!\"'\u201d\u2019)\]]|$)|\s*\(?" + YEAR + r"\b|\s*https?:")


class Letters:
    """A text as titles are looked for in it: only its letters and digits, in lower case and without accents, so that a
    title is found whatever its line breaks, hyphens, dashes, quotes and blanks ("Assist-\\nants", "Graph RAG" for
    "GraphRAG"). What stands before and after a place is read in the text itself."""

    def __init__(self, text):
        self.text = unicodedata.normalize("NFKD", collapse(text))
        self.letters = re.sub(r"[\W_]+", "", self.text)
        self._places = None

    def stretch(self, k, n):
        """(start, end) in the text of ``n`` letters from the ``k``-th on."""
        if self._places is None:
            self._places = [m.start() for m in re.finditer(r"[^\W_]", self.text)]
        return self._places[k], self._places[k + n - 1] + 1

    def find(self, title, in_entry):
        """Where a title (a ``Letters``) stands as a title in this text, an entry or a passage of the body; or None."""
        n, k = len(title.letters), self.letters.find(title.letters)
        while k >= 0:
            a, b = self.stretch(k, n)
            if (self.ends_entry_field if in_entry else self.in_running_text)(a, b, title):
                return a
            k = self.letters.find(title.letters, k + 1)
        return None

    def ends_entry_field(self, a, b, title):
        return bool(BEFORE_IN_ENTRY_RE.search(self.text[max(0, a - 40):a]) and AFTER_IN_ENTRY_RE.match(self.text, b))

    def in_running_text(self, a, b, title):
        x, y = title.stretch(0, len(title.letters))
        if re.search(r"\w$", self.text[:a][-1:]) or re.match(r"\w", self.text[b:b + 1]):
            return False
        if title.text.endswith("?") and not re.match(r"[^\w?]{0,3}\?", self.text[b:b + 4]):
            return False                                           # "what is an ontology" is no title
        if ":" in title.text[x:y] and not re.search(r"[:(\-\u2010-\u2015]", self.text[a:b]):
            return False                                           # "Maker: query service" is not "the maker query service"
        return self.text[a:b] == title.text[x:y] or not re.search(r"[_/]", self.text[max(0, a - 1):b])


def entry_author_year(etext):
    """(surname, year, letter after the year or "", whether it has just two authors) of an entry without a label, when they
    can be told: of its tag, else its first author and the year in brackets or on its own after a full stop, else
    its last year. The numbers in identifiers and addresses are no years."""
    tag = TAG_RE.match(etext)
    m = tag and MARK_RE.search(tag.group(1))
    if m:
        y = re.match(rf"({YEAR})([a-z]?)", m.group(3))
        return m.group(1), y.group(1), y.group(2), bool(m.group(2))
    text = join_cut(BULLET_RE.sub("", etext[tag.end():] if tag else etext))
    author = first_author(text)
    text = re.sub(r"https?://\S+|\b10\.\d{4,9}/\S+|\b(?:arxiv:\s*|abs/)\S+", " ", text, flags=re.I)
    years = list(YEAR_RE.finditer(re.split(r"\b(?:doi|DOI|URL|ISSN|ISBN)\b", text)[0])) or list(YEAR_RE.finditer(text))
    if not author or not years:
        return None
    m = YEAR_PLACE_RE.search(text)
    year, letter = (m.group(1) or m.group(3), m.group(2) or m.group(4)) if m else years[-1].groups()
    return author[0], year, letter or "", author[2]


def author_year_marks(text):
    """[(surname, surnames of the other authors named, whether these are all, year, letter)] of the author-year marks of a
    text. A single name after "and" is no first author when a name stands before it ("Maker, and Other 2020")."""
    out, text = [], join_cut(text)
    for m in MARK_RE.finditer(text):
        if re.fullmatch(r"[\s,(\[]*", text[m.end(1):m.start(3)]) \
                and re.search(rf"(?:{NAME}|\b[{UPPER}]\.),?\s+(?:and|&)\s+$", text[max(0, m.start() - 60):m.start()]):
            continue
        year, others = None, [fold(x) for x in re.findall(NAME, m.group(2) or "") if len(x) > 1]
        for y in re.finditer(rf"({YEAR})?([a-z])?(?!\w)", m.group(3)):
            year = y.group(1) or year
            if y.group(0):
                out.append((fold(m.group(1)), others, not re.search(r"\bet\s+al\b", m.group(0)), year, y.group(2) or ""))
    return out


def names_in(etext):
    """(the names in an entry, those of them that stand as an author does: before a comma, a stop, "and" or initials)."""
    text = join_cut(etext)
    return {fold(x) for x in re.findall(NAME, text)}, \
        {fold(x) for x in re.findall(rf"({NAME})(?=\s*[.,;:(]|\s+(?:and|&|et|[{UPPER}]{{1,3}})(?!\w))", text)}


class Reading:
    """One edition as the scan reads it: its body passages, its reference lists and their entries, and what the marks in
    the body point to."""

    def __init__(self, passages):
        self.lists = reference_lists(passages)
        inside = reference_passages(passages, self.lists)
        self.body = [p for p in passages if p["passage_id"] not in inside]
        self.text = {p["passage_id"]: outside_lists(p, self.lists) for p in self.body}
        self.letters = {k: Letters(v) for k, v in self.text.items()}
        self.ids = {k: set(identifiers(v)) for k, v in self.text.items()}
        self.entries, self.holding = [], {}      # holding: {label or (surname, year): its entries, as their places}
        for n, span in enumerate(self.lists):
            for label, _, etext in reference_entries(passages, *span):
                told = entry_author_year(LABELS_RE.sub("", etext) if label else etext)
                for key in {label, told and (fold(told[0]), told[1])} - {None}:
                    self.holding.setdefault(key, []).append(len(self.entries))
                self.entries.append((n, label, told, etext))
        self.entry_letters = [Letters(x[3]) for x in self.entries]
        self.entry_ids = [set(identifiers(x[3])) for x in self.entries]
        self.all_ids = set().union(*self.ids.values(), *self.entry_ids)
        self.whole = "\n".join(x.letters for x in [*self.entry_letters, *self.letters.values()])
        self._pointed = None

    def pointed(self):
        """{entry: the body passages whose marks mean it}, in the order of the text."""
        if self._pointed is None:
            self._pointed = {}
            labels = {k: bracket_numbers(v) for k, v in self.text.items()}
            held, self.by_label = {x[1] for x in self.entries if x[1]}, True
            if held and not held & set().union(*labels.values()):       # numbered, and no number in square brackets
                labels = {k: bracket_numbers(v, ROUND_RE) for k, v in self.text.items()}
                self.by_label = len(held & set().union(*labels.values())) >= ROUND_SHARE * len(held)
            for p in self.body:
                meant = {k for label in labels[p["passage_id"]] for k in self.in_list_meant(p, label)} if self.by_label else set()
                for mark in author_year_marks(self.text[p["passage_id"]]):
                    meant.update(k for k in self.entry_meant(p, mark) if not (self.entries[k][1] and self.by_label))
                for k in meant:
                    self._pointed.setdefault(k, []).append(p)
        return self._pointed

    def entry_meant(self, p, mark):
        """The entry that an author-year mark means: the one entry of its list with the surname, the year and the other
        authors named (the last of them where an author stands: "Black," or "Black B", not "Black Holes"). Of several,
        the letter after the year may tell, and whether the mark and the entry name two authors; an entry printed
        twice counts once."""
        surname, others, all_named, year, letter = mark
        ks = self.in_list_meant(p, (surname, year))
        if others:
            ks = [k for k in ks for named, authors in [names_in(self.entries[k][3])]
                  if named.issuperset(others) and others[-1] in authors]
        if letter:
            ks = [k for k in ks if self.entries[k][2][2] in ("", letter)]
        for tells in (lambda t: t[2] == letter, lambda t: t[3] == (all_named and len(others) == 1)):
            if not self.one_entry(ks):
                ks = [k for k in ks if tells(self.entries[k][2])]
        return ks if self.one_entry(ks) else []

    def one_entry(self, ks):
        """Whether entries are one, printed once or more (a later one may run on into the text after the list)."""
        texts = [self.entry_letters[k].letters for k in ks]
        return len({x[:min(map(len, texts))] for x in texts}) == 1

    def in_list_meant(self, p, key):
        ks = self.holding.get(key)
        if not ks:
            return []
        n = list_meant(p["line_start"], [self.entries[k][0] for k in ks], self.lists)
        return [k for k in ks if self.entries[k][0] == n]


def two_in_one(letters, title, ids):
    """Whether an entry without a label seems to be two entries read as one, so that the author and the year told are those
    of the first: a year stands before the title without standing right before it; or, when the entry is known by an
    identifier only, it holds several arXiv ids."""
    a = title and letters.find(title, True)
    if a is None:
        return sum(x.startswith("arxiv:") for x in ids) > 1
    first = YEAR_RE.search(letters.text, 0, a)
    return bool(first) and not TAG_RE.match(letters.text) and a - first.end() > YEAR_TO_TITLE


def citations(reading, own_ids, src, targets, known):
    """What one edition of the work ``src`` cites: {work: {citing passage, or None when none is found: (whys, editions
    named)}}, and how many author-year entries of works held resolved to a passage and how many did not. A title
    that means another work as well (a tool's page that bears a paper's title, a work that bears the title of ``src``
    itself) proves nothing new: it only keeps what is on record, ``known``: {work: {citing passage: its editions}}."""
    out, counts = {}, [0, 0]
    own_title = next((t.letters for w, t, *_ in targets if w == src and t), None)
    for w, title, namesake, ids, eds in targets:
        doubtful = title and (namesake or title.letters == own_title)
        ids = ids - own_ids
        shared = ids & reading.all_ids
        if w == src or not shared and not (title and title.letters in reading.whole):
            continue
        hits, kept = {}, {}

        def hit(p, why, pins):
            pid = p and p["passage_id"]
            if doubtful and why.startswith("title"):
                if pid in known.get(w, {}):
                    kept[pid] = ({why}, set(known[w][pid]))
                return
            h = hits.setdefault(pid, (set(), set()))
            h[0].add(why)
            h[1].update(pins or {DYNAMIC})

        def names(letters, found_ids, in_entry):
            both = sorted(shared & found_ids)        # complete identifiers only, as the text gives them
            if both:
                return f"identifier {both[0]}"
            return "title" if title and letters.find(title, in_entry) is not None else None
        for k, (n, label, told, etext) in enumerate(reading.entries):
            why = names(reading.entry_letters[k], reading.entry_ids[k], True)
            if not why:
                continue
            found, pins = reading.pointed().get(k, []), pins_in(eds, etext)
            if not label and two_in_one(reading.entry_letters[k], title, reading.entry_ids[k]):
                found = []
            for p in found:
                hit(p, f"{why} in reference [{label}]; body mark [{label}]" if label and reading.by_label else
                    f"{why} in reference ({told[0]} {told[1]})", pins)
            if not found:
                hit(None, f"{why} in reference [{label}]; no body passage carries [{label}]" if label else
                    f"{why} in a reference; no mark in the body told", pins)
            if not label:
                counts[0 if found else 1] += 1
        for p in reading.body:
            pid = p["passage_id"]
            why = names(reading.letters[pid], reading.ids[pid], False)
            if why:
                hit(p, f"{why} in the body", pins_in(eds, reading.text[pid]))
        for _, pins in hits.values():                # dynamic only when the citation names no edition held
            if len(pins) > 1:
                pins.discard(DYNAMIC)
        hits = {**kept, **hits}
        if hits:
            out[w] = hits
    return out, counts


_TARGETS = []                    # the works looked for, in a process that only reads


def _start_reader(targets):
    _TARGETS[:] = targets


def _read_edition(job):
    passages, src, own_ids, known = job
    return citations(Reading(passages), own_ids, src, _TARGETS, known)


def _found_by_name():
    """Whether another process finds this file under its module name, as it must to run its functions."""
    spec = __name__ != "__main__" and importlib.machinery.PathFinder.find_spec(__name__)
    return __name__ == "__main__" or bool(spec and spec.origin and os.path.samefile(spec.origin, __file__))


def read_editions(jobs, targets, processes=None):
    """``_read_edition`` of every job, in their order. The texts are read by several processes when there are many; the
    store itself is opened by none of them."""
    n = processes or (min(READERS, os.cpu_count() or 1) if len(jobs) >= READERS_FROM else 1)
    if n > 1 and _found_by_name():
        try:
            pool = multiprocessing.get_context("spawn").Pool(n, _start_reader, (targets,))
        except (ImportError, OSError):               # a system without shared memory or semaphores
            pool = None
        if pool:
            with pool:
                yield from pool.imap(_read_edition, jobs, chunksize=4)
            return
    _start_reader(targets)
    yield from map(_read_edition, jobs)


def scan_refs(st, processes=None):
    works = [r[0] for r in st.q("SELECT work_id FROM work ORDER BY work_id")]
    own = {w: set(work_identifiers(st, w)) for w in works}
    titles = {w: Letters(t) for w in works for t in [st.get("work", w, "title")] if t and len(words(t)) >= TITLE_MIN_WORDS}
    # a tool's page that bears the title of a paper held: the title names the paper, and makes no new candidate of the page
    papers = {t.letters for w, t in titles.items() if st.get("work", w, "kind") == "paper"}
    namesakes = {w for w, t in titles.items() if t.letters in papers and st.get("work", w, "kind") != "paper"}
    targets = [(w, titles.get(w), w in namesakes, own[w], edition_names(st, w)) for w in works]
    related = {}                                 # {work: {work it is on record as citing: {citing passage: its editions}}}
    for r in st.q("SELECT rel_id, from_work, to_work FROM relation WHERE kind='cites'"):
        places = related.setdefault(r[1], {}).setdefault(r[2], {None: set()})
        for _, pid, pin, _ in citing_rows(st, r[0]):
            places.setdefault(pid, set()).add(pin)
    editions = [(e["work_id"], e["edition_id"]) for e in st.q("SELECT * FROM edition ORDER BY created_event, edition_id")]
    jobs = [([dict(p) for p in st.passages_of(eid)], src, own[src], related.get(src, {})) for src, eid in editions]
    written, kept_open, existing, resolved, unresolved = [], [], 0, 0, 0
    for (src, eid), (cited, counts) in zip(editions, read_editions(jobs, targets, processes)):
        resolved, unresolved = resolved + counts[0], unresolved + counts[1]
        for w in sorted({*cited, *related.get(src, {})}):
            hits = cited.get(w, {})
            found = {(pid, pin) for pid, (_, pins) in hits.items() if pid for pin in pins}
            rid = make_id("R", ["cites", src, w])
            if st.relation(rid) is not None:
                # a rescan: what the text supports now is open; its own pins in this edition that it no longer
                # supports are closed in history; the passage that a decision rests on stays open and is told
                closed = 0
                decided = st.get("relation", rid, "status") != "candidate" and st.get("relation", rid, "from_passage")
                for cid, pid, pin, origin in citing_rows(st, rid):
                    if origin == "scan" and st.get("cite_passage", cid, "by_hand") != "1" \
                            and st.passage(pid)["edition_id"] == eid and (pid, pin) not in found:
                        if pid == decided and pid not in hits:
                            kept_open.append({"relation": rid, "passage": pid})
                            continue
                        st.set("cite_passage", cid, "open", "0")
                        closed += 1
                for pid, pin in sorted(found):
                    add_cite(st, rid, pid, pin, "scan")
                if found or closed:
                    cite_summary(st, rid)
                if hits:
                    existing += 1
                continue
            if not hits:
                continue
            citing = sorted(found, key=lambda x: (int(x[0].split("#")[1]), x[1]))
            all_pins = {pin for _, pins in hits.values() for pin in pins}
            rid = new_relation(st, "cites", src, w, next(iter(all_pins)) if len(all_pins) == 1 else DYNAMIC,
                               citing[0][0] if citing else None, None, "scan refs",
                               "; ".join(sorted({y for whys, _ in hits.values() for y in whys})), citing, "scan")
            written.append({"relation": rid, "from_work": src, "to_work": w,
                            "to_edition": st.get("relation", rid, "to_edition"),
                            "citing_passages": sorted({c[0] for c in citing}, key=lambda x: int(x.split("#")[1])),
                            "editions_named": [c[1] for c in citing]})
    return {"written": written, "kept_open": kept_open, "existing": existing, "author_year_resolved": resolved,
            "author_year_unresolved": unresolved}


def edition_names(st, work):
    """[(edition, its label, the text of its first two passages)]: what a citation can name an edition of a work by."""
    return [(e["edition_id"], st.get("edition", e["edition_id"], "label") or "",
             "\n".join(p["text"] for p in st.passages_of(e["edition_id"])[:2])) for e in st.editions_of(work)]


def pins_in(eds, text):
    """Every edition of a work (``eds``: its ``edition_names``) that the text names: its label as a complete token, or a
    versioned identifier (``arXiv:...v2``) that the edition's label or first passages carry; a version token only as
    a complete token (``v1`` not in ``v10``)."""
    low, out = collapse(text), set()
    for eid, label, _ in eds:
        if label and collapse(label) in low \
                and re.search(r"(?<![\w.])" + re.escape(collapse(label)) + r"(?!\w|\.\d)", low):
            out.add(eid)
    for ident, vers in identifiers(text).items():
        value = ident.split(":", 1)[1]
        for v in sorted(vers):
            versioned = re.compile(r"(?<![\d.])" + re.escape(value + v) + r"(?!\d)", re.I)
            for eid, label, head in eds:
                if versioned.search(label) or re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w|\.\d)", label.lower()) \
                        or versioned.search(head):
                    out.add(eid)
    return out


def version_pins(st, work, text):
    """Every edition of ``work`` that the text names."""
    return pins_in(edition_names(st, work), text)


def version_pin(st, work, text):
    """One edition the text names, or None (the first by id when it names several)."""
    pins = version_pins(st, work, text)
    return min(pins) if pins else None


def scan_overlaps(st):
    works = [r[0] for r in st.q("SELECT work_id FROM work ORDER BY work_id")]
    data = {}
    for w in works:
        eds = current_editions(st, w)
        ps = [p for e in eds for p in st.passages_of(e["edition_id"])]
        sh = set()
        for e in eds:
            sh |= shingles(edition_text(st, e["edition_id"]))
        first = st.passages_of(eds[0]["edition_id"]) if eds else []
        data[w] = (sh, work_identifiers(st, w), title_key(st.get("work", w, "title")), ps, first)
    written, existing = [], 0
    for i, w1 in enumerate(works):
        for w2 in works[i + 1:]:
            sh1, id1, t1, ps1, first1 = data[w1]
            sh2, id2, t2, ps2, first2 = data[w2]
            why = []
            shared = sorted(set(id1) & set(id2))
            if shared:
                why.append("shared identifier " + ", ".join(shared))
            if t1 and t2:
                r = difflib.SequenceMatcher(None, t1, t2, autojunk=False).ratio()
                if r >= TITLE_RATIO:
                    why.append(f"titles alike ({r:.2f})")
            j = jaccard(sh1, sh2)
            if j >= JACCARD_MIN:
                why.append(f"five-word shingle Jaccard {j:.2f}")
            if not why:
                continue
            kind = "same_work_other_form" if (shared or any(x.startswith("titles") for x in why)) else "restates"
            fw, tw = max(w1, w2), min(w1, w2)
            fps, tps = (ps1, ps2) if fw == w1 else (ps2, ps1)
            ffirst, tfirst = (first1, first2) if fw == w1 else (first2, first1)
            best = best_overlap(fps, tps)
            if best is None and fps and tps:          # no overlap at all: the lowest sequence numbers
                best = [fps[0]["passage_id"], tps[0]["passage_id"]]
            row = {"kind": kind, "from_work": fw, "to_work": tw, "why": why, "best_overlap": best}
            if kind == "same_work_other_form" and ffirst and tfirst:
                # the passages that identify each work (title and authors), stored as the evidence; the best early
                # pair (typically the abstract) and the best pair overall shown beside them, for the agent to choose
                row["proposed_evidence"] = [ffirst[0]["passage_id"], tfirst[0]["passage_id"]]
                row["early_overlap"] = best_overlap(ffirst[:3], tfirst[:3])
            else:
                row["proposed_evidence"] = best or [None, None]
            fp, tp = row["proposed_evidence"]
            rid = new_relation(st, kind, fw, tw, None, fp, tp, "scan overlaps", "; ".join(why))
            if rid:
                written.append(dict(row, relation=rid))
            else:
                existing += 1
    return {"written": written, "existing": existing}


def best_overlap(fps, tps):
    """[from passage, to passage] of the highest five-word shingle overlap (ties: lowest sequence numbers), or
    None when no pair overlaps."""
    best = None
    tsh = [(q, shingles(q["text"])) for q in tps]
    for p in fps:
        psh = shingles(p["text"])
        for q, qsh in tsh:
            s = jaccard(psh, qsh)
            key = (-s, p["seq"], q["seq"])
            if s > 0 and (best is None or key < best[0]):
                best = (key, p["passage_id"], q["passage_id"])
    return [best[1], best[2]] if best else None


# -- review (section 6.9)

def seen_fingerprint(st, target):
    """What a verdict looks at. A use of an item: the item's normalised text. A use of a passage: its paired
    passage in a newer edition, or ``removed``, or the passage itself. A relation: both evidence passages and every
    current citing passage with its pin, each followed through every later replacement to the passage it is paired
    with now, or ``removed`` (section 3)."""
    u = st.use(target)
    if u is not None:
        if u["target_kind"] == "item":
            return sha256_text(normalise(st.item(u["target_id"])["text"]))
        pr = latest_pairing(st, u["target_id"])
        if pr is not None and pr["result"] == "removed":
            return REMOVED
        if pr is not None:
            return st.passage(pr["new_passage"])["norm_sha256"]
        return st.passage(u["target_id"])["norm_sha256"]
    def as_paired(pid):
        # followed through every later replacement to the passage it is paired with now, or removed (section 3)
        if not pid or st.passage(pid) is None:
            return None
        seen = set()
        while pid not in seen:
            seen.add(pid)
            pr = latest_pairing(st, pid)
            if pr is None:
                break
            if pr["result"] == "removed":
                return REMOVED
            pid = pr["new_passage"]
        return st.passage(pid)["norm_sha256"]
    parts = [as_paired(st.get("relation", target, side)) for side in ("from_passage", "to_passage")]
    parts.append(sorted([as_paired(pid), pin] for pid, pin in current_citing(st, target)))
    return sha256_text(identity_json(parts))


def latest_pairing(st, pid):
    return st.one("SELECT new_passage, new_edition, result FROM pairing WHERE old_passage=? "
                  "ORDER BY event DESC, rowid DESC LIMIT 1", pid)


def successor(st, uid):
    """The use that carries a carried use now (following the chain), or None when it cannot be told."""
    cur, seen = uid, set()
    while cur not in seen:
        seen.add(cur)
        r = st.one("SELECT use_id FROM carried WHERE from_use_id=? ORDER BY event DESC LIMIT 1", cur)
        nxt = r[0] if r else None
        if nxt is None:                          # carried to a use that was registered already
            u = st.use(cur)
            pr = latest_pairing(st, u["target_id"]) if u["target_kind"] == "passage" else None
            cand = make_id("U", [u["item_id"], "passage", pr["new_passage"], u["mode"], u["quote"]]) \
                if pr is not None and pr["new_passage"] else None
            nxt = cand if cand and st.use(cand) is not None else None
        if nxt is None:
            return cur if cur != uid else None
        if st.get("use", nxt, "state") != "carried":
            return nxt
        cur = nxt
    return None


def check_replacement(st, u, r, target, replaced_by):
    if not replaced_by:
        raise Refused("--verdict revised needs --replaced-by: the use (of the same item) or relation that takes its "
                      "place")
    if u is not None:
        nu = st.use(replaced_by)
        if nu is None or nu["item_id"] != u["item_id"] or nu["use_id"] == target:
            raise Refused(f"--replaced-by must be another use of item {u['item_id']}; add it first with "
                          f"'add-use {u['item_id']} --use ...'")
        if st.get("use", replaced_by, "state") != "valid":
            raise Refused(f"--replaced-by {replaced_by} is {st.get('use', replaced_by, 'state')}, not valid; name a "
                          "valid use of the same item")
    elif st.relation(replaced_by) is None or replaced_by == target:
        raise Refused("--replaced-by must be another relation; record it first with 'relate'")
    elif st.get("relation", replaced_by, "status") == "rejected":
        raise Refused(f"--replaced-by {replaced_by} is rejected; name a relation that is not")


def apply_valid(st, u, target):
    """A ``valid`` verdict on a passage use (section 3, verdict), always checked against the present pairing:
    when the passage has a pair in a newer edition, the use is carried to it (the paired edition current, the quote
    found there, the item's use of it not invalid); a removed passage refuses ``valid``, and so does a passage
    resegmented across unless the use is a quote found in its pair. Returns the new use id or None."""
    pr = latest_pairing(st, u["target_id"])
    if pr is None:
        st.set("use", target, "state", "valid")
        return None
    if pr["result"] == "removed":
        raise Refused(f"the passage of {target} was removed in the new edition, so it cannot be valid: give --verdict "
                      "invalid, or --verdict revised --replaced-by a new use")
    if st.get("edition", pr["new_edition"], "status") != "current":
        raise Refused(f"the passage {pr['new_passage']} paired with this use's passage has itself been replaced; give "
                      "--verdict revised --replaced-by a use of the current edition's passage")
    if pr["result"] == ACROSS and (u["mode"] != "quote" or normalise(u["quote"]).strip()
                                   not in normalise(st.passage(pr["new_passage"])["text"])):
        where = text_lies_in(st, u["target_id"], pr["new_edition"]) or [pr["new_passage"]]
        raise Refused(f"the text of {u['target_id']} is unchanged but now lies across the passages "
                      f"{', '.join(where)}, and no one passage holds what {target} used"
                      + (" (its quote is not in the pair " + pr["new_passage"] + ")" if u["mode"] == "quote" else
                         f" (a {u['mode']} use)")
                      + ": give --verdict revised --replaced-by a use of the passages it lies in (add it first with "
                        f"'add-use {u['item_id']} --use ...')")
    if u["mode"] == "quote" and normalise(u["quote"]).strip() not in normalise(st.passage(pr["new_passage"])["text"]):
        raise Refused(f"the quote of {target} is not in the paired passage {pr['new_passage']}: give --verdict revised "
                      "--replaced-by a new use with the words the new edition has")
    dest = make_id("U", [u["item_id"], "passage", pr["new_passage"], u["mode"], u["quote"]])
    if st.use(dest) is not None and st.get("use", dest, "state") == "invalid":
        raise Refused(f"the item's use {dest} of the paired passage is invalid; review that use, or give --verdict "
                      "revised --replaced-by a valid use")
    new = add_use(st, u["item_id"], "passage", pr["new_passage"], u["mode"], u["quote"], carried_from=target)
    st.set("use", target, "state", "carried")
    return new or dest


def cmd_review(a):
    if len(a.ids) != 1 or re.search(r"[*?%,\s]", a.ids[0]):
        raise Refused("review takes exactly one use or relation id per call (no pattern, no list); run it once "
                      "per id")
    target = a.ids[0]
    st = Store(a.out, True, "review", a.argv)
    try:
        u, r = st.use(target), st.relation(target)
        if u is None and r is None:
            raise Refused(f"no use or relation {target}; a verdict is given on one use or one relation")
        if u is not None and st.get("use", target, "state") == "carried":
            succ = successor(st, target)
            raise Refused(f"{target} is carried: it is history and gets no verdict; review the use that carries it "
                          f"now" + (f": {succ}" if succ else ""))
        seen = seen_fingerprint(st, target)
        before = st.get("use", target, "state") if u is not None else st.get("relation", target, "status")
        reused = False
        if a.verdict is None:
            if a.replaced_by:
                raise Refused("--replaced-by goes with --verdict revised")
            last = st.one("SELECT v.*, a.state_before AS before, a.replaced_by AS applied_replaced_by FROM verdict v "
                          "JOIN verdict_applied a USING (verdict_id) WHERE v.target=? ORDER BY a.event DESC LIMIT 1",
                          target)
            if last is None:
                raise Refused(f"no earlier verdict on {target}; give --verdict valid, invalid or revised")
            if last["seen_fingerprint"] != seen or last["before"] != before:
                raise Refused(f"the situation of {target} is not the one its latest verdict judged (what is seen or "
                              "its state changed); give --verdict")
            verdict, replaced_by, reused = last["verdict"], last["applied_replaced_by"], True
        else:
            verdict, replaced_by = a.verdict, a.replaced_by
            if verdict != "revised" and replaced_by:
                raise Refused("--replaced-by goes only with --verdict revised")
        if verdict == "revised":
            check_replacement(st, u, r, target, replaced_by)       # a reused revised is checked again
        if reused:
            vid = last["verdict_id"]
        else:
            fields = [target, verdict, seen, a.by]
            vid = make_id("V", fields)
            st.register_id(vid, fields)
            if st.one("SELECT 1 FROM verdict WHERE verdict_id=?", vid) is None:
                st.con.execute("INSERT INTO verdict VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (vid, target, verdict, seen, a.by, a.note, replaced_by, now_utc(), st.event))
        st.con.execute("INSERT INTO verdict_applied VALUES (?, ?, ?, ?)", (vid, st.event, before, replaced_by))
        st._applied = None
        new_use = None
        if u is not None and u["target_kind"] == "passage":
            if verdict == "valid":
                new_use = apply_valid(st, u, target)
            else:
                st.set("use", target, "state", "invalid")
        elif u is None and verdict in ("invalid", "revised"):
            st.set("relation", target, "status", "rejected")
        st.touch(target, vid)
        st.finish()
    except BaseException:
        st.abort()
        raise
    rd = Store(a.out)
    item = u["item_id"] if u is not None else None
    out = {"target": target, "verdict": verdict, "verdict_id": vid, "seen_fingerprint": seen,
           "reused_earlier_verdict": reused, "replaced_by": replaced_by, "new_use": new_use,
           "state": rd.get("use", target, "state") if u is not None else rd.get("relation", target, "status"),
           "item": item, "item_state": rd.get("item", item, "state") if item else None}
    text = (f"no --verdict: the earlier verdict {vid} ({verdict}) on the same situation was applied again"
            if reused else f"verdict {vid} ({verdict}) recorded") + \
        (f"; the item now rests on {new_use}" if new_use else "") + \
        f"; {target} is now {out['state']}" + (f"; item {item} is {out['item_state']}" if item else "")
    return out, text


# -- audit (section 6.10)

def cmd_audit(a):
    if a.files and not os.path.isdir(a.files):
        raise Refused(f"--files: no folder {a.files}; give the folder whose text is to be compared")
    st = Store(a.out, copy=True)
    f = OrderedDict()
    items = st.q("SELECT * FROM item ORDER BY item_id")
    uses = st.q("SELECT * FROM use ORDER BY use_id")
    has_use = {u["item_id"] for u in uses}
    f["items_without_uses"] = [i["item_id"] for i in items if i["item_id"] not in has_use and not i["absence_about"]
                               and not i["unsupported"]]
    f["unsupported_items"] = unsupported_counts(st)
    f["uses_with_missing_target"] = [u["use_id"] for u in uses if
                                     (st.passage(u["target_id"]) if u["target_kind"] == "passage"
                                      else st.item(u["target_id"])) is None]
    rels = st.q("SELECT * FROM relation ORDER BY rel_id")
    f["relations_pinned_dynamic"] = [r["rel_id"] for r in rels
                                     if st.get("relation", r["rel_id"], "to_edition") == DYNAMIC
                                     and st.get("relation", r["rel_id"], "status") != "rejected"]
    bad = []
    for r in rels:
        if st.get("relation", r["rel_id"], "status") != "confirmed":
            continue
        fp, tp = st.get("relation", r["rel_id"], "from_passage"), st.get("relation", r["rel_id"], "to_passage")
        if (r["kind"] in NEEDS_BOTH and not (fp and tp)) or (r["kind"] == "cites" and not fp):
            bad.append(r["rel_id"])
    f["relations_confirmed_without_evidence"] = bad
    cache, wrong_file = {}, []
    for i in items:
        if not i["file"]:
            continue
        p = os.path.join(a.out, i["file"])
        why = None
        if not inside(p, a.out) or is_link(p):
            why = "outside --out or a link"
        else:
            if p not in cache:
                try:
                    with open(p, "r", encoding="utf-8-sig") as fh:
                        cache[p] = normalise(fh.read())
                except (OSError, UnicodeDecodeError):
                    cache[p] = None
            if cache[p] is None:
                why = "cannot be read as UTF-8 text"
            elif normalise(i["text"]).strip() not in cache[p]:
                why = "the file does not contain the item's text"
        if why:
            wrong_file.append({"item": i["item_id"], "file": i["file"], "why": why})
    f["items_not_in_their_file"] = wrong_file
    f["works_with_more_than_one_current_edition"] = []
    for (wid,) in st.q("SELECT work_id FROM work ORDER BY work_id"):
        cur = [e["edition_id"] for e in st.editions_of(wid)
               if st.get("edition", e["edition_id"], "status") == "current"]
        if len(cur) > 1:
            f["works_with_more_than_one_current_edition"].append({"work": wid, "current_editions": cur})
    # two forms of one work are one support, not two (section 3, another form)
    groups, _ = form_groups(st)
    by_item = OrderedDict()
    for u in uses:
        if u["target_kind"] != "passage" or st.get("use", u["use_id"], "state") != "valid":
            continue
        w = st.work_of_passage(u["target_id"])
        if w is not None:
            by_item.setdefault(u["item_id"], []).append((w, u["use_id"]))
    several = []
    for iid in sorted(by_item):
        for g in sorted({tuple(groups[w]) for w, _ in by_item[iid]}):
            ws = sorted({w for w, _ in by_item[iid] if w in g})
            if len(ws) > 1:
                several.append({"item": iid, "works": ws,
                                "uses": sorted(x for w, x in by_item[iid] if w in g)})
    f["items_resting_on_more_than_one_form"] = several
    if a.files:
        f["unregistered_output"] = unregistered(st, a.files, a.out, items)
    named = {"works_with_more_than_one_current_edition":
             lambda x: f"{x['work']} ({', '.join(x['current_editions'])})",
             "items_resting_on_more_than_one_form": lambda x: f"{x['item']} ({', '.join(x['works'])})"}
    lines = [f"{k}: {len(v) if isinstance(v, list) else v}"
             + (": " + "; ".join(named[k](x) for x in v) if k in named and v else "") for k, v in f.items()
             if k not in ("unregistered_output", "unsupported_items")]
    lines.append(f"unsupported items: {f['unsupported_items']['recorded']} recorded, "
                 f"{f['unsupported_items']['derived']} derived")
    if a.files:
        u = f["unregistered_output"]
        lines.append(f"unregistered output: {len(u['whole_files'])} whole file(s), {u['lines']} line(s) in "
                     f"{len(u['files_with_lines'])} file(s), {len(u['not_text'])} not text")
    return f, "\n".join(lines)


def unregistered(st, folder, out, items):
    """Text under ``folder`` that no item accounts for (section 6.10). ``<out>/ledger`` is left out by its exact
    path; a link under ``folder`` refuses the audit."""
    links = []
    for d, dirs, fs in os.walk(folder):
        links += [os.path.join(d, n) for n in dirs + fs if is_link(os.path.join(d, n))]
    if links or is_link(folder):
        raise Refused(f"{len(links) or 1} link(s) under {folder} (e.g. {(links or [folder])[0]}); audit reads real "
                      "files only: replace the links by the files they point to, or audit another folder")
    texts = [x for x in (normalise(i["text"]).strip() for i in items) if x]
    shas = {r[0] for r in st.q("SELECT text_sha256 FROM edition")}
    norms = {r[0] for r in st.q("SELECT norm_sha256 FROM edition")}
    ledger_dir = os.path.normcase(os.path.realpath(os.path.join(out, STORE_DIR)))
    res = {"whole_files": [], "files_with_lines": [], "lines": 0, "not_text": [], "source_copies": 0}
    for d, dirs, fs in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if os.path.normcase(os.path.realpath(os.path.join(d, x))) != ledger_dir)
        for name in sorted(fs):
            p = os.path.join(d, name)
            rel = os.path.relpath(p, folder).replace("\\", "/")
            with open(p, "rb") as fh:
                raw = fh.read()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                res["not_text"].append(rel)
                continue
            if sha256_bytes(raw) in shas or norm_sha(text) in norms:
                res["source_copies"] += 1
                continue
            ntext = normalise(text)
            if not any(x in ntext for x in texts):
                res["whole_files"].append(rel)
                continue
            missing = []
            for line in text.splitlines():
                nl = normalise(line).strip()
                if len(nl) >= AUDIT_LINE_MIN and not any(nl in x for x in texts):
                    missing.append(nl)
            if missing:
                res["files_with_lines"].append({"file": rel, "lines": len(missing), "first": missing[:AUDIT_SHOW]})
                res["lines"] += len(missing)
    return res


# -- reading

def as_of_bound(st, eid):
    if st.edition(eid) is None:
        raise Refused(f"no edition {eid}; list editions with 'editions'")
    r = st.one("SELECT min(event) FROM change WHERE entity='edition' AND id=? AND field='status' AND "
               "value='superseded'", eid)
    return r[0]


def states_before(st, bound):
    out = {}
    for r in st.q("SELECT entity, id, field, value FROM change WHERE event < ? ORDER BY event, rowid", bound):
        out[(r[0], r[1], r[2])] = r[3]
    return out


def cmd_items(a):
    st = Store(a.out, copy=True)
    bound, view = None, None
    if a.as_of:
        bound = as_of_bound(st, a.as_of)
        if bound is not None:
            view = states_before(st, bound)

    def state(entity, ident):
        return (view if view is not None else st.now).get((entity, ident, "state"))
    rows, unsupported = [], []
    for it in st.q("SELECT * FROM item ORDER BY item_id"):
        if bound is not None and it["created_event"] >= bound:
            continue
        s = state("item", it["item_id"])
        entry = OrderedDict([("item", it["item_id"]), ("kind", it["kind"]), ("text", it["text"]),
                             ("file", it["file"]), ("absence_about", it["absence_about"]), ("state", s)])
        if s == "unsupported":
            unsupported.append(entry)
            continue
        us = []
        for u in st.q("SELECT * FROM use WHERE item_id=? ORDER BY use_id", it["item_id"]):
            if bound is not None and u["created_event"] >= bound:
                continue
            us_state = state("use", u["use_id"])
            if a.as_of and us_state != "valid":
                continue
            us.append(OrderedDict([("use", u["use_id"]), ("target_kind", u["target_kind"]),
                                   ("target", u["target_id"]), ("mode", u["mode"]), ("quote", u["quote"]),
                                   ("state", us_state)]))
        entry["uses"] = us
        if a.as_of and s != "ok":
            continue
        rows.append(entry)
    out = OrderedDict([("as_of", a.as_of), ("before_event", bound), ("items", rows), ("unsupported", unsupported)])
    lines = [f"{r['item']} [{r['state']}] {r['kind']}: {r['text'][:70]}  ({len(r['uses'])} use(s))" for r in rows]
    lines += [f"{r['item']} [unsupported] {r['kind']}: {r['text'][:70]}" for r in unsupported]
    if a.as_of:
        lines.insert(0, f"as of {a.as_of}: " + (f"before event {bound}" if bound else "now (it is current)"))
    return out, "\n".join(lines)


def history(st, ident):
    return [dict(r) for r in st.q("SELECT event, field, value FROM change WHERE id=? ORDER BY event, rowid", ident)]


def show_row(st, ident):
    if "#" in ident and st.passage(ident) is not None:
        p = dict(st.passage(ident))
        p["uses"] = [dict(u) | {"state": st.get("use", u["use_id"], "state")}
                     for u in st.q("SELECT * FROM use WHERE target_kind='passage' AND target_id=?", ident)]
        return {"type": "passage", **p}
    for entity, table, key in (("edition", "edition", "edition_id"), ("item", "item", "item_id"),
                               ("use", "use", "use_id"), ("relation", "relation", "rel_id"),
                               ("work", "work", "work_id")):
        r = st.one(f"SELECT * FROM {table} WHERE {key}=?", ident)
        if r is None:
            continue
        out = {"type": entity, **dict(r)}
        for f in NOW_FIELDS[entity]:
            out[f] = st.get(entity, ident, f)
        if entity == "edition":
            out["occurrences"] = [dict(x) for x in st.q("SELECT * FROM occurrence WHERE edition_id=?", ident)]
            out["passages"] = [dict(x) for x in st.q("SELECT passage_id, seq, page, line_start, line_end, "
                                                       "substr(text, 1, 80) AS start FROM passage WHERE edition_id=? "
                                                       "ORDER BY seq", ident)]
        if entity == "work":
            out["editions"] = [x[0] for x in st.editions_of(ident)]
        if entity == "item":
            out["uses"] = [dict(u) | {"state": st.get("use", u["use_id"], "state")}
                           for u in st.q("SELECT * FROM use WHERE item_id=? ORDER BY use_id", ident)]
        if entity in ("use", "relation"):
            out["verdicts"] = [dict(v) for v in st.q("SELECT * FROM verdict WHERE target=? ORDER BY created_event",
                                                     ident)]
            out["verdict_applications"] = applications(st, ident)
        if entity == "relation":
            out["citing_passages"] = [{"passage": x[0], "edition": x[1]} for x in current_citing(st, ident)]
            out["citing_history"] = [dict(x) for x in st.q("SELECT * FROM cite_passage WHERE rel_id=?",
                                                         ident)]
        out["history"] = history(st, ident)
        return out
    v = st.one("SELECT * FROM verdict WHERE verdict_id=?", ident)
    if v is not None:
        return {"type": "verdict", **dict(v), "applications": [a for a in applications(st, v["target"])
                                                               if a["verdict_id"] == ident]}
    raise Refused(f"no record with id {ident}; ids look like E..., E...#3, I..., U..., R..., V... or a work id")


def applications(st, target):
    """Every application of a verdict on ``target``, with the state before and the replacement it named."""
    return [dict(r) for r in st.q("SELECT a.event, a.verdict_id, v.verdict, a.state_before, a.replaced_by FROM "
                                  "verdict_applied a JOIN verdict v USING (verdict_id) WHERE v.target=? "
                                  "ORDER BY a.event", target)]


def cmd_show(a):
    r = show_row(Store(a.out), a.id)
    return r, json.dumps(r, ensure_ascii=False, indent=1, default=str)


def cmd_editions(a):
    if a.action == "set":
        if not a.from_file:
            raise Usage("editions set needs --from FILE.jsonl (one object per line: edition, label, label_evidence)")
        return set_batch(a, "editions", EDITION_SET_FIELDS, apply_edition_set, EDITION_SET_TYPES)
    if a.from_file:
        raise Usage("--from goes with 'editions set'")
    st = Store(a.out)
    works = []
    groups, joins = form_groups(st)
    # the works that are one work in several forms are listed together (section 3, another form)
    order = sorted((r[0] for r in st.q("SELECT work_id FROM work")), key=lambda w: (groups[w][0], w))
    for wid in order:
        eds = []
        for e in st.editions_of(wid):
            eid = e["edition_id"]
            eds.append(OrderedDict([("edition", eid)] + [(f, st.get("edition", eid, f)) for f in NOW_FIELDS["edition"]]
                                   + [("paths", [x[0] for x in st.q("SELECT path FROM occurrence WHERE edition_id=? "
                                                                    "ORDER BY path", eid)]),
                                      ("passages", st.one("SELECT count(*) FROM passage WHERE edition_id=?",
                                                          eid)[0])]))
        rels = [OrderedDict([("relation", rid), ("from_work", r["from_work"]), ("to_work", r["to_work"])])
                for rid in joins[wid] for r in [st.relation(rid)]]
        works.append(OrderedDict([("work", wid)] + [(f, st.get("work", wid, f)) for f in NOW_FIELDS["work"]]
                                 + [("editions", eds), ("one_work_with", [x for x in groups[wid] if x != wid]),
                                    ("joined_by", rels)]))
    lines = []
    for w in works:
        lines.append(f"{w['work']} ({w['kind']}) {w['title'] or '[no title]'}")
        if w["one_work_with"]:
            lines.append(f"  one work with {', '.join(w['one_work_with'])} (another form), joined by confirmed "
                         "same_work_other_form " + ", ".join(f"{r['relation']} ({r['from_work']} -> {r['to_work']})"
                                                           for r in w["joined_by"]))
        for e in w["editions"]:
            lines.append(f"  {e['edition']} {e['status']} {e['change_kind']} {e['label'] or ''} "
                         f"{len(e['paths'])} file(s), {e['passages']} passages: {', '.join(e['paths'][:2])}")
    return {"works": works}, "\n".join(lines)


def cmd_passages(a):
    st = Store(a.out)
    e = st.edition(a.edition)
    if e is None:
        raise Refused(f"no edition {a.edition}; list editions with 'editions'")
    ps = st.passages_of(a.edition)
    if a.first is not None:
        ps = ps[:max(a.first, 0)]
    rows = [OrderedDict([("passage", p["passage_id"]), ("seq", p["seq"]), ("page", p["page"]),
                         ("lines", f"{p['line_start']}-{p['line_end']}"), ("text", p["text"])]) for p in ps]
    text = "\n\n".join(f"== {r['passage']}  page {r['page']}  lines {r['lines']}\n{r['text']}" for r in rows)
    return {"edition": a.edition, "work": e["work_id"], "status": st.get("edition", a.edition, "status"),
            "passages": rows}, text


def cmd_search(a):
    st = Store(a.out)
    rows = []
    if st.fts():
        for q in (a.query, '"' + a.query.replace('"', '""') + '"'):
            try:
                rows = st.q("SELECT passage_id, snippet(passage_fts, 1, '[', ']', ' ... ', 12) AS snip FROM "
                            "passage_fts WHERE passage_fts MATCH ? ORDER BY rank LIMIT ?", q, a.limit)
                break
            except sqlite3.OperationalError:
                continue
    else:
        rows = st.q("SELECT passage_id, substr(text, 1, 120) AS snip FROM passage_fts WHERE text LIKE ? LIMIT ?",
                    f"%{a.query}%", a.limit)
    out = []
    for r in rows:
        p = st.passage(r[0])
        e = st.edition(p["edition_id"])
        out.append(OrderedDict([("passage", r[0]), ("work", e["work_id"]),
                                ("status", st.get("edition", e["edition_id"], "status")), ("page", p["page"]),
                                ("lines", f"{p['line_start']}-{p['line_end']}"), ("snippet", r[1])]))
    return {"query": a.query, "hits": out}, "\n".join(f"{h['passage']} ({h['work']}, {h['status']}, lines "
                                                      f"{h['lines']}): {h['snippet']}" for h in out) or "no hit"


def cmd_export(a):
    path = store_path(a.out)
    if not os.path.isfile(path):
        raise Refused(f"no ledger store at {path}; run 'init' first, or give --out")
    if not writable(path):
        raise Refused("the store is read-only; the exports in ledger/export/ cannot be rewritten here")
    if links_under_store(a.out):
        raise Refused(f"a path under {os.path.join(a.out, STORE_DIR)} is a link; exports are not written")
    lock = Lock(a.out)
    try:
        st = Store.__new__(Store)
        st.out, st.path = a.out, path
        set_stale(path, True)                      # first: an export cut off half way must not look complete
        repair_exports(st)
    except Refused:
        raise
    except Exception as exc:
        raise ExportFailed(f"the exports could not be written ({type(exc).__name__}: {exc}); the store is "
                           "unchanged and flagged, run 'export' again once the cause is fixed")
    finally:
        lock.release()
    return {"export": os.path.join(a.out, STORE_DIR, EXPORT_DIR)}, "exports rewritten (all tables)"


# ---------------------------------------------------------------------------------------------------------------
# Command line

EXAMPLES = {
    "init": "python3 ledger.py init --out out/",
    "ingest": "python3 ledger.py ingest --check pile/new/a_v2.txt   # look first: candidates with the comparison\n"
              "         python3 ledger.py ingest pile/papers/a.txt --work A --stage published --kind paper",
    "replace": "python3 ledger.py replace E5f0c... --supersedes E1a2b...",
    "work set": "python3 ledger.py work set A --title 'A Study' --title-evidence 'E1a2b...#1'",
    "edition set": "python3 ledger.py edition set E1a2b... --label 'arXiv v2' --label-evidence 'not confirmed'",
    "add-item": "python3 ledger.py add-item --kind claim --text 'A reaches 71%' --file out/a.md "
                "--use 'passage:E1a2b...#3:quote:\"reaches 71%\"'",
    "add-use": "python3 ledger.py add-use I3c4d... --use item:I9e8f...:paraphrase",
    "add-items": "python3 ledger.py add-items --from items.jsonl   # one JSON object per line, as add-item",
    "works set": "python3 ledger.py works set --from works.jsonl   # {\"work\": \"A\", \"title\": ..., "
                 "\"title_evidence\": ...}",
    "editions set": "python3 ledger.py editions set --from editions.jsonl   # {\"edition\": ..., \"label\": ..., "
                    "\"label_evidence\": ...}",
    "passages": "python3 ledger.py passages E1a2b... --first 5",
    "scan refs": "python3 ledger.py scan refs",
    "scan overlaps": "python3 ledger.py scan overlaps",
    "relate": "python3 ledger.py relate --kind derived_from --from-work B --to-work A",
    "decide": "python3 ledger.py decide R0a1b... --confirm --by me --criterion 'same DOI' "
              "--from-passage 'E..#1' --to-passage 'E..#1'",
    "impact": "python3 ledger.py impact A",
    "review": "python3 ledger.py review U7d6c... --verdict valid --by me",
    "audit": "python3 ledger.py audit --files out/",
    "items": "python3 ledger.py items --as-of E1a2b...",
    "show": "python3 ledger.py show 'E1a2b...#3'",
    "editions": "python3 ledger.py editions",
    "search": "python3 ledger.py search 'reliability'",
    "export": "python3 ledger.py export",
}


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", default=argparse.SUPPRESS,
                        help="the folder that holds ledger/ (default: the folder above this file when it sits beside "
                             "a store, else out)")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print JSON")
    ap = argparse.ArgumentParser(prog="ledger.py", parents=[common], description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="commands: " + ", ".join(EXAMPLES) + ". See README.md and DESIGN.md.")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def cmd(name, fn, helptext, parent=None):
        p = (parent or sub).add_parser(name.split()[-1], parents=[common], help=helptext, description=helptext,
                                       epilog="example: " + EXAMPLES[name],
                                       formatter_class=argparse.RawDescriptionHelpFormatter)
        p.set_defaults(fn=fn)
        return p

    cmd("init", cmd_init, "make the store under --out (out/ledger/) and copy this tool there")
    p = cmd("ingest", cmd_ingest, "register source files: editions, occurrences and passages; prints candidates "
            "that a file belongs to an existing work (as a new edition or as another form), each compared with "
            "every edition of that work, current or superseded (shares of five-word shingles held both ways, "
            "passages the other side "
            "does not hold, versions named); --check prints the same and registers nothing")
    p.add_argument("paths", nargs="+", metavar="PATH", help="files or folders (folders are walked in name order)")
    p.add_argument("--check", action="store_true",
                   help="a read command: print what ingest would print (the same ids), register nothing, change no "
                        "file; use it on a file whose kind is not known before deciding where it goes")
    p.add_argument("--work", help="the work a new edition belongs to (made if new; for an existing work only an "
                                  "edition that will replace its current one); default: a new work W...")
    p.add_argument("--kind", choices=WORK_KINDS, default="other", help="kind of a new work (default other)")
    p.add_argument("--stage", default="unknown", help="preprint, published, release, other or unknown")
    p.add_argument("--note", help="a note kept with each occurrence")
    p.add_argument("--label", help="the edition's label, e.g. 'arXiv v2' (needs --label-evidence)")
    p.add_argument("--label-evidence", help=f"a passage id of the edition, or '{NOT_CONFIRMED}'")
    p = cmd("replace", cmd_replace, "a new edition replaces an old one of the same work (section 7): one review "
            "list. A passage whose text stands unchanged in the new edition, only cut otherwise, is 'resegmented' "
            "(its uses carried like those of an unchanged one) or 'resegmented across' (it lies across several new "
            "passages: its uses are suspect and its relations listed, with the passages named)")
    p.add_argument("new_edition", metavar="NEW_EDITION")
    p.add_argument("--supersedes", required=True, metavar="OLD_EDITION")
    p.add_argument("--change", choices=("textual", "substantive"), help="what you expect; the finding holds")
    w = sub.add_parser("work", help="work set: title, authors (with evidence), kind")
    wsub = w.add_subparsers(dest="sub", required=True)
    p = cmd("work set", cmd_work_set, "set a work's title, authors (each with evidence) or kind", wsub)
    p.add_argument("work", metavar="WORK")
    p.add_argument("--title")
    p.add_argument("--title-evidence", help=f"a passage id of this work, or '{NOT_CONFIRMED}'")
    p.add_argument("--authors")
    p.add_argument("--authors-evidence", help=f"a passage id of this work, or '{NOT_CONFIRMED}'")
    p.add_argument("--kind", choices=WORK_KINDS)
    e = sub.add_parser("edition", help="edition set: label with evidence")
    esub = e.add_subparsers(dest="sub", required=True)
    p = cmd("edition set", cmd_edition_set, "set an edition's label with evidence", esub)
    p.add_argument("edition", metavar="EDITION")
    p.add_argument("--label", required=True)
    p.add_argument("--label-evidence", required=True, help=f"a passage id of this edition, or '{NOT_CONFIRMED}'")
    p = cmd("add-item", cmd_add_item, "record one thing the product says, with what it rests on")
    p.add_argument("--kind", required=True, help=", ".join(ITEM_KINDS))
    p.add_argument("--text", required=True)
    p.add_argument("--file", help="where it appears, relative to --out (e.g. notes/a.md)")
    p.add_argument("--absence-about", metavar="WORK", help="the item says WORK does not contain something")
    p.add_argument("--use", action="append", metavar="SPEC",
                   help='passage:PID:quote:"words" | passage:PID:paraphrase | passage:PID:context | item:IID:MODE')
    p.add_argument("--unsupported", action="store_true", help="it rests on nothing recorded; kept as unsupported")
    p = cmd("add-use", cmd_add_use, "add uses to an existing item")
    p.add_argument("item", metavar="ITEM")
    p.add_argument("--use", action="append", metavar="SPEC", required=True)
    p = cmd("add-items", cmd_add_items, "record many items from a JSON-lines file in one event (all or nothing); "
            "a line may carry ref, and a use may target ref:NAME of another line")
    p.add_argument("--from", dest="from_file", required=True, metavar="FILE.jsonl")
    w2 = sub.add_parser("works", help="works set --from FILE.jsonl: titles, authors, kinds of many works")
    w2sub = w2.add_subparsers(dest="sub", required=True)
    p = cmd("works set", cmd_works, "set many works from a JSON-lines file in one event (all or nothing)", w2sub)
    p.add_argument("--from", dest="from_file", required=True, metavar="FILE.jsonl")
    s = sub.add_parser("scan", help="scan refs | scan overlaps: write relation candidates")
    ssub = s.add_subparsers(dest="what", required=True)
    p = cmd("scan refs", cmd_scan, "find works cited in other works' text (identifiers, titles): cites candidates", ssub)
    p.add_argument("--processes", type=int, metavar="N",
                   help="how many processes read the texts (default: by the size of the store); the result is the same")
    cmd("scan overlaps", cmd_scan, "find works that are the same work in another form or restate one", ssub)
    p = cmd("relate", cmd_relate, "add a relation by hand (as a candidate; confirm it with decide)")
    p.add_argument("--kind", required=True, choices=REL_KINDS)
    p.add_argument("--from-work", required=True)
    p.add_argument("--to-work", required=True)
    p.add_argument("--to-edition", help="the edition meant, or 'dynamic' when the reference does not say")
    p.add_argument("--from-passage")
    p.add_argument("--to-passage")
    p.add_argument("--by")
    p.add_argument("--criterion")
    p = cmd("decide", cmd_decide, "confirm or reject a relation, with who decided and the rule applied")
    p.add_argument("relation", metavar="REL")
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--reject", action="store_true")
    p.add_argument("--by", required=True)
    p.add_argument("--criterion", required=True)
    p.add_argument("--from-passage")
    p.add_argument("--to-passage")
    p = cmd("impact", cmd_impact, "everything recorded as resting on an edition or a work, with reasons")
    p.add_argument("target", metavar="EDITION_OR_WORK")
    p = cmd("review", cmd_review, "give a verdict on ONE use or relation")
    p.add_argument("ids", nargs="+", metavar="ID")
    p.add_argument("--verdict", choices=VERDICTS,
                   help="omit it to apply again the latest earlier verdict given on the same thing seen")
    p.add_argument("--by", required=True)
    p.add_argument("--replaced-by", help="with revised: the use (same item) or relation that takes its place")
    p.add_argument("--note")
    p = cmd("audit", cmd_audit, "report gaps: items without uses, missing targets, dynamic pins, works holding "
            "more than one current edition, items resting on more than one form of one work, unregistered output")
    p.add_argument("--files", metavar="DIR", help="also look for text under DIR that no item accounts for")
    p = cmd("items", cmd_items, "list items with their uses; --as-of EDITION: as they were before it was replaced")
    p.add_argument("--as-of", metavar="EDITION")
    p = cmd("show", cmd_show, "show one record (work, edition, passage, item, use, relation, verdict) with history")
    p.add_argument("id", metavar="ID")
    p = cmd("editions", cmd_editions, "list works and their editions, works that are one work in several forms "
            "together with the relations that join them; 'editions set --from FILE.jsonl' sets many labels in one "
            "event")
    p.add_argument("action", nargs="?", choices=["set"])
    p.add_argument("--from", dest="from_file", metavar="FILE.jsonl")
    p = cmd("passages", cmd_passages, "an edition's passages with ids, page, line range and text")
    p.add_argument("edition", metavar="EDITION")
    p.add_argument("--first", type=int, metavar="N", help="only the first N passages")
    p = cmd("search", cmd_search, "full-text search over passages (SQLite FTS5)")
    p.add_argument("query", metavar="QUERY")
    p.add_argument("--limit", type=int, default=20)
    cmd("export", cmd_export, "rewrite ledger/export/*.jsonl")
    return ap


def main(argv=None):
    """Run one command; returns the exit status. Warnings belong to this invocation: they are said with its output,
    refusals included, and never carried into the next call in the same process."""
    _WARNINGS[:] = []
    try:
        return _main(argv)
    finally:
        _WARNINGS[:] = []
        while _OPEN:
            try:
                _OPEN.pop().close()
            except sqlite3.Error:
                pass


def _take_warnings():
    warnings, _WARNINGS[:] = list(dict.fromkeys(_WARNINGS)), []
    return warnings


def _main(argv):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = build_parser()
    try:
        a = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    a.out = getattr(a, "out", None) or default_out()
    a.json = getattr(a, "json", False)
    a.argv = argv
    check = bool(getattr(a, "check", False))
    marker = "check only, nothing registered: " if check else ""

    def say(warnings):
        for w in warnings:
            print(f"ledger: warning: {w}", file=sys.stderr)
    try:
        try:
            res = a.fn(a)
        except sqlite3.OperationalError as exc:
            if not is_busy(exc):
                raise
            raise Refused(BUSY)
    except Refused as exc:
        warnings = _take_warnings()
        if a.json:
            data = dict({"ok": False, "refused": str(exc)}, **exc.data)
            if check:
                data["check"] = True
            if warnings:
                data["warnings"] = warnings
            print(json.dumps(data, ensure_ascii=False))
        print(f"ledger: refused: {marker}{exc}", file=sys.stderr)
        say(warnings)
        return 1
    except Usage as exc:
        print(f"ledger: {marker}{exc}", file=sys.stderr)
        say(_take_warnings())
        return 2
    except ExportFailed as exc:
        warnings = _take_warnings()
        if a.json:
            print(json.dumps(dict({"ok": False, "error": str(exc), "store_changed": True},
                                  **({"warnings": warnings} if warnings else {})), ensure_ascii=False))
        print(f"ledger: error: {exc}", file=sys.stderr)
        say(warnings)
        return 1
    finally:
        while _OPEN:
            try:
                _OPEN.pop().close()
            except sqlite3.Error:
                pass
    data, text = res[0], res[1]
    status = res[2] if len(res) > 2 else 0
    warnings = _take_warnings()
    if a.json:
        if warnings and isinstance(data, dict):
            data = dict(data, warnings=warnings)
        print(json.dumps(data, ensure_ascii=False, indent=1, default=str))
    else:
        print(text)
    say(warnings)
    return status


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):          # the texts are in many scripts, whatever the console's code page
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
