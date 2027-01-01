"""Cards as items of a ledger: one item of kind `card` per statement, file cards/<work>.md, its evidence as the uses.
Used by library/make_library.py, which writes all cards into the store of a new library; the working store holds
none, because an item can never be changed or taken back."""
import json
from collections import Counter

import check_cards as C


def items(cards):
    """the lines for the ledger's `add-items`, for {work: card}"""
    for w in sorted(cards):
        for _, _, st in C.statements(cards[w]):
            yield {"kind": "card", "text": st["text"], "file": f"cards/{w}.md",
                   "uses": [dict({"target": "passage:" + e["passage"], "mode": e["mode"]},
                                 **({"quote": e["quote"]} if e["mode"] == "quote" else {})) for e in st["evidence"]]}


def write(cards, path):
    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for it in items(cards):
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
            n += 1
    return n


def differences(con, cards):
    """(uses of the cards that the store lacks, uses of card items in the store that no card has), as Counters of
    (file, statement, target, mode, quote); both empty when every statement is one item with exactly its evidence"""
    want = Counter((it["file"], it["text"], u["target"], u["mode"], u.get("quote")) for it in items(cards) for u in it["uses"])
    have = Counter(tuple(r) for r in con.execute(
        "SELECT i.file, i.text, u.target_kind || ':' || u.target_id, u.mode, u.quote FROM item i "
        "LEFT JOIN use u ON u.item_id=i.item_id WHERE i.kind='card'"))
    return want - have, have - want
