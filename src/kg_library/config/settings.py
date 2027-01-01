"""The settings of the stages: `config/settings.json`, or the file that the variable KG_SETTINGS names.

  root, texts, records   the working store, the source texts (papers/, tools/<tool>/), the records with the originals
  door                   the place of the researchers (door/README.md), where there is one
  models                 who plays each part (writer, reader, finder): `via`, the file of models/ that asks it; `model` and
                         `company`, for the record; `jobs`, how many calls at once; `piece`, the characters of a text that
                         go into one call; with a model asked a few questions at a time, `at_once`; the rest is for `via`
  steps                  what holds otherwise for all who are asked in a step, such as their `effort`
  codex, local           what models/codex.py and local.py need; they say what. `local` has an entry for every local
                         model; the `model` of the part says which one is asked, and `jobs` may not be more than it answers at once
  refine                 `sample`: of how many works in 100 the reader also weighs what the finder let pass
  relate                 `readers`: the parts that read a text whole; `beside`: how many cards of its theme lie beside it, with
                         those of all works it cites; `per_call`: how many
                         pairs or descriptions go into one call; the addresses of the two indexes that relate/sources.py asks,
                         and `pause`, the seconds it waits before each question by title
  intake                 only where the addresses of intake/net.py are others, as in the tests

A relative path starts at the file. No other file holds a place, a model name or a limit of these programs (the graph's
base IRI and Java tools stand in okg.json)."""

import json
import os

FILE = os.path.abspath(os.environ.get("KG_SETTINGS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json"))
with open(FILE, encoding="utf-8") as _f:
    SETTINGS = json.load(_f)


def full(path, start=os.path.dirname(FILE)):
    """a path that may be relative to the folder `start`, whole and with forward slashes"""
    return os.path.normpath(os.path.join(start, os.path.expanduser(path))).replace("\\", "/")


ROOT, TEXTS, RECORDS = (full(SETTINGS[x]) for x in ("root", "texts", "records"))
TEXTS += "/"
CALLS = os.path.join(ROOT, "calls")
