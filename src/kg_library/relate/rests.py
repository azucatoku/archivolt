"""What a line of store/judged/ rests on, and whether that still stands: the one place that says so, for relate/ and relation_graph/.

A line rests on statements, known by the SHA of their words, and on passages, known by their ids: those of READ, those of its quotations, and
`rests_on`, what the judges were shown or named of OTHER beside them; a description also on the edition of OTHER, which its judges read whole (a line of questions.jsonl has it for each statement). `lib` is
the library of either package."""


def statements(x):
    """[(id, SHA, where the id stands: an object and its field)]"""
    if "sources" in x:
        return [(s["statement"], s["text_sha"], s, "statement") for s in x["sources"]]
    if "positions" in x:
        return [(s["statement"], s["text_sha"], s, "statement") for p in x["positions"] for s in p["statements"]]
    if "statement" in x:                            # one of a position, or a line of readings.jsonl
        return [(x["statement"], x["text_sha"], x, "statement")]
    return [(x[k], x["text_sha"][k], x, k) for k in ("from", "to")] if "from_passages" in x else []


def of_read(x):
    """[(passage, where it stands: a list or an object, and its place or field)] of every passage of READ that a line rests on"""
    lists = [s["passages"] for s in x["sources"]] if "sources" in x else [x.get("from_passages") or x.get("passages") or []]
    return [(p, some, n) for some in lists for n, p in enumerate(some)]


def passages(x):
    """the same of all its passages"""
    quoted = [(q[side]["passage"], q[side], "passage") for q in x.get("quotes", ()) for side in ("read", "other")]
    return of_read(x) + quoted + [(p, s["rests_on"], n) for s in judged_on(x) for n, p in enumerate(s["rests_on"])] + (
        [(x["passage"], x, "passage")] if x.get("passage") else [])


def judged_on(x):
    """what of a line has `rests_on`"""
    if "positions" in x:
        return [s for p in x["positions"] for s in p["statements"]]
    return [x] if "judged" in x else []


def mended(lib, x):
    """the passages (and the edition) that a line rests on whose words were mended since"""
    return list(dict.fromkeys(p for p, *_ in passages(x) if not lib.mended.follow(p)[1]))
