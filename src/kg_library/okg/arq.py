"""One SPARQL query over one graph file, run by Jena's ``arq`` (Java and Jena from config/okg.json)."""

import json
import os
import shutil
import stat
import tempfile
import time

from okg import java, rdf

TIMEOUT = 120                    # seconds


def _onexc(func, path, exc):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass
    func(path)


class WorkDir:
    """A temporary folder with a short path (Windows path limit), removed on exit."""

    def __init__(self, prefix):
        self.prefix = prefix
        self.path = None

    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix=self.prefix)
        return self.path

    def __exit__(self, *exc):
        for i in range(6):
            try:
                shutil.rmtree(self.path, onexc=_onexc)
                return False
            except FileNotFoundError:
                return False
            except OSError:
                if i == 5:
                    raise
                time.sleep(0.25 * (i + 1))
        return False


def term_value(binding):
    """A value of arq's JSON output as an RDF term in its standard form (``okg.rdf``)."""
    if binding["type"] == "uri":
        return f"<{binding['value']}>"
    if binding.get("xml:lang"):
        return rdf.literal(binding["value"], lang=binding["xml:lang"])
    dt = binding.get("datatype")
    return rdf.literal(binding["value"], datatype=dt) if dt else rdf.literal(binding["value"])


def run_arq(cfg, graph_path, text):
    """[{var: term}] of a query, or raises RuntimeError saying why it did not run to its end."""
    with WorkDir("okgq") as work:
        qfile = os.path.join(work, "q.rq")
        with open(qfile, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        r = java.jena(cfg, "arq.arq", ["--data", java.fwd(os.path.abspath(graph_path)), "--query", java.fwd(qfile),
                                       "--results=JSON"], os.path.join(work, "tmp"), timeout=TIMEOUT)
    if not r.ok:
        raise RuntimeError(r.failure() or f"arq ended with status {r.returncode}: {r.stderr.strip()[:300]}")
    try:
        data = json.loads(r.text())
        return [{k: term_value(v) for k, v in b.items()} for b in data["results"]["bindings"]]
    except (ValueError, KeyError, TypeError) as e:
        raise RuntimeError(f"the output of arq cannot be read: {e}") from None


def value(term):
    """An RDF term as Python has it: the IRI, a whole number, or the text."""
    if rdf.is_iri(term):
        return term[1:-1]
    lex, _, dt = rdf.literal_parts(term)
    if dt == rdf.XSD + "integer":
        return int(lex)
    return lex
