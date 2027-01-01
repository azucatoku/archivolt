"""What the programs of this package share: the files of store/judged/, the library they speak of, the names in the graph."""

import argparse
import importlib.util
import json
import os
from urllib.parse import quote

from cards import passages, pointer
from cards.pointer import SID, letters, sha, whole
from okg import config
from relate import months, rests
from relate.kinds import CONFIRMED, NOT_CONFIRMED, REJECTED

HERE = os.path.dirname(os.path.abspath(__file__))
QUERIES_DIR = os.path.join(HERE, "queries")
# the folder that holds the store, and that which holds library and graph. In ours they are one, beside the code; only package/start.py names others
DATA = os.path.join(os.environ.get("KG_PLACE") or os.path.dirname(config.ROOT), "")
MADE = os.environ.get("KG_MADE") or DATA
JUDGED = os.path.join(DATA, "store", "judged")
LEDGER = os.path.join(MADE, "library", "ledger", "ledger.sqlite")
CARDS = os.path.join(DATA, "store", "cards")
LEDGER_TOOL = os.path.join(config.ROOT, "ledger", "ledger.py")
GRAPH = os.path.join(MADE, "graph", "judged.nq")

# what goes into the graph; readings.jsonl, which a person writes, goes into these through relate.record
FILES = ("reads", "relations", "questions", "described", "dates", "people")


def load(folder):
    """{file name without its ending: [(line number, object)]}; a file that is missing or not JSON lines raises."""
    out = {}
    for name in FILES:
        path, out[name] = os.path.join(folder, name + ".jsonl"), []
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                try:
                    out[name].append((n, json.loads(line)))
                except ValueError:
                    raise ValueError(f"{path} line {n} is not JSON") from None
    return out


def options(doc, **defaults):
    """The command line of a program here: one option with a default for each place it reads or writes."""
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name, default in defaults.items():
        ap.add_argument("--" + name, default=default)
    return ap


def follow(x, lib):
    """Every pointer in a line as of today: to a statement (cards/pointer.py), None when there is none any more; to a passage (cards/passages.py)."""
    for sid, sha, there, field in rests.statements(x):
        there[field] = lib.today(sid, sha)
    for p, there, field in rests.passages(x):
        there[field] = lib.mended.follow(p)[0]


def kinds_named(r):
    """The kinds a relation goes under: its own, or while the judges differ each one a judge named."""
    return sorted(({j["answer"] for j in r["judged"]} | {r["kind"]}) - {"none", None}) if r["status"] == NOT_CONFIRMED else [r["kind"]]


def source_key(reader, other, statement, text_sha, passages):
    """What says that a relation and a description are about the same words: the statement of READ as of today; when it is on
    the card no more, its words; when there never was one, the passages."""
    return reader, other, statement or text_sha or tuple(passages)


def load_ledger_tool():
    """The ledger tool as a module (one file outside any package)."""
    spec = importlib.util.spec_from_file_location("ledger_tool_for_graph", LEDGER_TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Library:
    """The ledger (read-only), the cards and, beside their folder, what reviews/ says of statements that were changed
    and originals.tsv of texts that were mended."""

    def __init__(self, ledger=LEDGER, cards=CARDS):
        self.folder, self._cards = cards, {}
        store = os.path.dirname(os.path.abspath(cards))
        self.changed, self.waiting = pointer.changes(store), pointer.waiting(store)
        self.con = load_ledger_tool().connect_read(ledger)
        self.mended = passages.Passages(self.con, os.path.join(store, "originals.tsv"))
        self.works = {w: {"kind": k, "title": t, "authors": a} for w, k, t, a in
                      self.con.execute("SELECT work_id, kind, title, authors FROM work_now")}
        self.editions = {e: (w, s) for e, w, s in self.con.execute("SELECT edition_id, work_id, status FROM edition_now")}

        self.held = {w: e for e, (w, s) in sorted(self.editions.items()) if s == "current"}
        # what the text we hold prints as its version, which the year in the index of the records often is not
        self.versions = dict(self.con.execute("SELECT work_id, label FROM edition_now WHERE status='current' AND label<>'' "
                                              "AND label<>'not confirmed' ORDER BY edition_id"))

    def passage(self, pid):
        """(its work, whether its edition is still in force, its text), or None"""
        r = self.con.execute("SELECT edition_id, text FROM passage WHERE passage_id=?", (pid,)).fetchone()
        return r and (self.editions[r[0]][0], self.editions[r[0]][1] != "superseded", r[1])

    def first_printed(self, work):
        """(month, passage) of the earliest first publication that the opening of the text prints, or (None, None)"""
        return months.first_printed(self.held.get(work), lambda p: (self.passage(p) or [""])[-1])

    def card(self, work):
        """the card of the text we hold; that of an earlier edition is none: what it says may hold no longer"""
        if work not in self._cards:
            path = os.path.join(self.folder, work + ".json")
            self._cards[work] = {}
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    card = json.load(f)
                if card.get("edition") == self.held.get(work):
                    self._cards[work] = card
        return self._cards[work]

    def statement(self, sid):
        """The statement of a card by its id, work/part/number from 0, or None."""
        m = SID.fullmatch(sid or "")
        part = self.card(m[1]).get(m[2]) or [] if m and m[1] in self.works else []
        return part[int(m[3])] if m and int(m[3]) < len(part) else None

    def today(self, sid, text_sha):
        now = pointer.follow(sid, text_sha, self.card(sid.split("/")[0]) if sid else {}, self.changed)
        return now if not text_sha or self.statement(now) else None

    def citations(self):
        """(id, citing work, cited work, [citing passages]) of the ledger's confirmed citations"""
        where = {}
        for rel, pid in self.con.execute("SELECT rel_id, passage_id FROM cite_passage_now WHERE open='1'"):
            pid, same = self.mended.follow(pid)
            if same and self.editions[pid.split("#")[0]][1] != "superseded":
                where.setdefault(rel, set()).add(pid)
        for rel, a, b in self.con.execute("SELECT rel_id, from_work, to_work FROM relation_now WHERE kind='cites' "
                                          "AND status='confirmed' ORDER BY rel_id"):
            yield rel, a, b, sorted(where.get(rel, ()))


# ---- names in the graph --------------------------------------------------
# <base>id/<segment>/<id, percent-encoded>; the segment is the class in small letters, but for these three.

SEGMENT = {"Work": "source", "Passage": "place", "Citation": "relation"}


def local_id(ident):
    """An id as one IRI segment: every character but letters, digits and ``-._~`` percent-encoded (UTF-8)."""
    return quote(ident, safe="-._~")


def node(cfg, cls, ident):
    return f"<{cfg.base}id/{SEGMENT.get(cls, cls.lower())}/{local_id(ident)}>"


def term(cfg, name):
    return f"<{cfg.base}judged#{name}>"


def zone(cfg, name):
    return f"<{cfg.base}zone/{name}>"
