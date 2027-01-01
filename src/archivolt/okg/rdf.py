"""RDF terms as N-Triples strings, and the project's data form: N-Quads, one
statement per line, sorted, no blank nodes, one standard form for each value.

A term is kept exactly as written in N-Triples (``<iri>``, ``"lex"``,
``"lex"@ko``, ``"lex"^^<dt>``), so two values are the same exactly when their
strings are the same. ``literal`` writes the one standard form: the lexical
form in Unicode NFC with only ``"``, ``\\``, line feed and carriage return
escaped (RDF 1.1 canonical N-Triples), language tags in lower case, and no
datatype for plain strings (``xsd:string`` is implied).
"""

import re
import unicodedata

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XSD = "http://www.w3.org/2001/XMLSchema#"

RDF_TYPE = RDF + "type"
XSD_STRING = XSD + "string"

_IRI_BAD = re.compile(r'[\x00-\x20<>"{}|^`\\]')
_LANG = re.compile(r"[a-zA-Z]+(-[a-zA-Z0-9]+)*")

TERM = re.compile(r'<(?:[^<>"{}|^`\\\x00-\x20]|\\u[0-9A-Fa-f]{4}|\\U[0-9A-Fa-f]{8})*>'
                  r'|_:[A-Za-z0-9_][A-Za-z0-9_.\-]*'
                  r'|"(?:[^"\\\n\r]|\\.)*"(?:@[A-Za-z]+(?:-[A-Za-z0-9]+)*|\^\^<[^<>"{}|^`\\\x00-\x20]*>)?')
_WS = re.compile(r"[ \t]*")


class FormError(ValueError):
    pass


def iri(value):
    if not value or _IRI_BAD.search(value) or ":" not in value:
        raise FormError(f"not an absolute IRI: {value!r}")
    return f"<{value}>"


def escape(lexical):
    return (lexical.replace("\\", "\\\\").replace('"', '\\"')
            .replace("\n", "\\n").replace("\r", "\\r"))


def literal(lexical, lang=None, datatype=None):
    if lang is not None and datatype is not None:
        raise FormError("a literal has a language or a datatype, not both")
    text = '"' + escape(unicodedata.normalize("NFC", lexical)) + '"'
    if lang is not None:
        if not _LANG.fullmatch(lang):
            raise FormError(f"bad language tag {lang!r}")
        return text + "@" + lang.lower()
    if datatype is not None and datatype != XSD_STRING:
        return text + "^^" + iri(datatype)
    return text


def is_iri(term):
    return term.startswith("<")


def is_blank(term):
    return term.startswith("_:")


def is_literal(term):
    return term.startswith('"')


def literal_parts(term):
    """(lexical form unescaped, language or None, datatype IRI or None) of a literal term."""
    m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"(?:@([A-Za-z0-9-]+)|\^\^<([^>]*)>)?', term, re.S)
    if not m:
        raise FormError(f"not a literal term: {term!r}")
    lex = re.sub(r'\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)', _unescape_one, m.group(1))
    return lex, m.group(2), m.group(3)


def _unescape_one(m):
    s = m.group(1)
    if s[0] in "uU":
        return chr(int(s[1:], 16))
    return {"t": "\t", "b": "\b", "n": "\n", "r": "\r", "f": "\f", '"': '"', "'": "'", "\\": "\\"}[s]


def parse_line(line):
    """The terms (3 or 4) of one N-Triples or N-Quads line, or None for an empty
    or comment line. Raises FormError for anything else."""
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    terms, i = [], 0
    while True:
        i = _WS.match(s, i).end()
        if s[i:] == ".":
            break
        m = TERM.match(s, i)
        if not m:
            raise FormError(f"cannot read the statement at character {i}: {s[:200]!r}")
        terms.append(m.group(0))
        i = m.end()
    if len(terms) not in (3, 4):
        raise FormError(f"{len(terms)} terms in a statement: {s[:200]!r}")
    if is_literal(terms[0]) or not is_iri(terms[1]) or (len(terms) == 4 and not is_iri(terms[3])):
        raise FormError(f"ill-formed statement: {s[:200]!r}")
    return terms


def nq_line(s, p, o, g):
    return f"{s} {p} {o} {g} ."


def read_lines(path):
    with open(path, "rb") as f:
        data = f.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise FormError(f"{path}: not UTF-8 ({e})") from e
    return text.split("\n") if text else []


class Quads:
    """The statements of an N-Quads file, grouped by graph, with the problems of
    form found while reading (never silently fixed)."""

    def __init__(self):
        self.by_graph = {}        # graph IRI ('' for the default graph) -> [(s, p, o)]
        self.problems = []        # strings


def read_nquads(path):
    q = Quads()
    raw = read_lines(path)
    if raw and raw[-1] == "":
        raw = raw[:-1]
    elif raw:
        q.problems.append("the file does not end with a line feed")
    previous = None
    seen = set()
    for n, line in enumerate(raw, 1):
        if line.endswith("\r"):
            q.problems.append(f"line {n}: carriage return at the end of the line")
            line = line[:-1]
        try:
            t = parse_line(line)
        except FormError as e:
            q.problems.append(f"line {n}: {e}")
            continue
        if t is None:
            q.problems.append(f"line {n}: empty or comment line")
            continue
        if any(is_blank(x) for x in t):
            q.problems.append(f"line {n}: blank node")
            continue
        canonical = " ".join(t) + " ."
        if canonical != line:
            q.problems.append(f"line {n}: not in the standard form (one space between terms, ' .' at the end)")
        if is_literal(t[2]):
            try:
                lex, lang, dt = literal_parts(t[2])
                standard = literal(lex, lang, dt)
            except FormError as e:
                q.problems.append(f"line {n}: {e}")
                continue
            if standard != t[2]:
                q.problems.append(f"line {n}: value not in its standard form ({t[2][:80]} should be {standard[:80]})")
        if canonical in seen:
            q.problems.append(f"line {n}: duplicate statement")
            continue
        if previous is not None and canonical < previous:
            q.problems.append(f"line {n}: not sorted")
        previous = canonical
        seen.add(canonical)
        g = t[3][1:-1] if len(t) == 4 else ""
        q.by_graph.setdefault(g, []).append(tuple(t[:3]))
    return q


def sorted_nquads(quads):
    """Text of the given (s, p, o, g) term tuples: distinct lines, sorted, LF, final LF."""
    lines = sorted({nq_line(*q) for q in quads})
    return "".join(line + "\n" for line in lines)
