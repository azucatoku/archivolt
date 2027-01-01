"""What stands beside a passage: the page it is on, as it reads from its picture (store/text/beside.jsonl, extract/beside.py), when that page has a table or formulas; and, when it
names Table 3, the page on which "Table 3" begins a line. The passages have the words of a table without its rows and columns. A page is known by the original, so it
holds for every edition of that original.

  Beside(lines, originals)       the lines of beside.jsonl, and {edition: the SHA-256 of its original}; `here()`: those of the store
  of(edition)                    every Page of a paper, in their order
  touched(edition, page, text)   those beside a passage of that page with these words
  shown(page), head(page)        a page as a model or a person sees it, and the line above it"""

import collections
import os
import re

import common as S
from cards import passages
from cards.pointer import sha

PATH = os.path.join(S.ROOT, "text", "beside.jsonl")
TABLE = r"Tab(?:le|\.)\s*([A-Z]?\.?\d+(?:\.\d+)*|[IVXLC]+)\b"
NAMED, BEGINS = re.compile(r"\b" + TABLE, re.I), re.compile(r"(?m)^\W*" + TABLE, re.I)
Page = collections.namedtuple("Page", "id original work page text status open")        # `id`: "T" and 16 characters of the SHA-256 of what is shown of it


def head(x):
    return f"page {x.page}, read from its picture" + (f" (not confirmed; open: {'; '.join(x.open)})" if x.open else "")


def shown(x):
    return f"[{x.id}] {head(x)}\n{x.text}"


class Beside:
    def __init__(self, lines, originals):
        self.originals, self.pages = originals, {}
        for x in sorted(lines, key=lambda x: x["page"]):
            x = Page("", *(x[k] for k in Page._fields[1:]))
            self.pages.setdefault(x.original, []).append(x._replace(id="T" + sha(head(x) + "\n" + x.text)[:16]))

    def of(self, edition):
        return self.pages.get(self.originals.get(edition), [])

    def touched(self, edition, page, text):
        named = {n.upper() for n in NAMED.findall(text)}
        return [x for x in self.of(edition) if x.page == page or named & {n.upper() for n in BEGINS.findall(x.text)}]


def here():
    """what stands beside the texts of the store"""
    return Beside(S.jsonl(PATH), passages.originals(os.path.join(S.ROOT, "originals.tsv")))
