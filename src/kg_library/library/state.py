"""What a library is made from, as it is now: by it somebody can tell whether what is in use is still that of the store. use.py keeps it in `made.json`
of a set, package/own.py in that of a library of one's own."""

import hashlib
import os

import common as S

ASIDE = ("calls", "watch", "used")              # of the store: what is only added to, and goes into nothing that is made


def store():
    """{file of the store: its SHA-256}; of the ledger, which is no file of one moment, its last event"""
    out = {}
    for folder, inside, files in os.walk(S.ROOT):
        if folder == S.ROOT:
            inside[:] = [x for x in inside if x not in (*ASIDE, "out")]
        for x in files:
            with open(os.path.join(folder, x), "rb") as f:
                out[os.path.relpath(f.name, S.ROOT)] = hashlib.file_digest(f, "sha256").hexdigest()
    con = S.LG.connect_read(S.LG.store_path(S.OUT))
    out["out/ledger"] = "event {} of {}".format(*con.execute("SELECT n, at FROM event ORDER BY n DESC LIMIT 1").fetchone())
    con.close()
    return out


def changed(was):
    """the files of the store that are not as they were in `was`"""
    now = store()
    return sorted(x for x in was.keys() | now.keys() if was.get(x) != now.get(x))
