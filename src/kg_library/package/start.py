"""kg: a library of texts that says which passage shows what, for a language model that works on somebody's question.

  kg                          what the library holds, and how to go about it
  kg find WORDS...            kg read ID...            kg ask [N1..N8 ID]            kg note [FILE]            kg report WORDS...
  kg mcp                      the same as an MCP server, over standard input and output

  kg new [FOLDER] [--example] an empty library, or one of three made-up texts to try
  kg add FILE --title T       takes in a text (.txt, .md, .pdf); kg add --help has the rest
  kg card [W... | FILE.json]  the rule for a card; the text of a work with its passages; or checks a card and puts it in
  kg make [--check]           makes the library of what was taken in; --check says whether something waits for that

  kg box new PROJECT          a folder for the sources and decisions of one project (its guide is in Korean)

The library lies in the folder that the variable KG_HOME names, else in ~/kg."""

import importlib.metadata
import json
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # the folder of all the programs
OWN = ("new", "add", "card", "make")


def version():
    try:
        return importlib.metadata.version("kg-library")
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def made(home):
    """what made.json says of the library in use, or None"""
    try:
        with open(os.path.join(home, "made.json"), encoding="utf-8") as f:
            x = json.load(f)
        return x if os.path.isdir(os.path.join(home, "sets", x["set"])) and x["version"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def wanting(home, x):
    """why nothing can be found in this library, or None; `x`: what made(home) says"""
    if not os.path.isfile(os.path.join(home, "settings.json")):
        return f"there is no library in {home}. `kg new` makes one there, `kg new --example` one to try; the variable KG_HOME names another folder"
    if not x:
        return f"the library in {home} was not made yet, or its making was cut off: `kg make`"
    if x["version"] != version():
        return f"the library in {home} was made by version {x['version']} of these programs, and this is {version()}: `kg make` makes it anew"


def main():
    args = sys.argv[1:]
    name, home = args[0] if args else "", os.path.abspath(os.path.expanduser(os.environ.get("KG_HOME") or "~/kg"))
    for f in (sys.stdin, sys.stdout, sys.stderr):
        f.reconfigure(encoding="utf-8")
    sys.dont_write_bytecode = True
    sys.path.insert(0, ROOT)
    os.environ.update(KG_HOME=home, KG_PLACE=home, KG_MADE=os.path.join(home, "none"), KG_SETTINGS=os.path.join(home, "settings.json"), OKG_CONFIG=os.path.join(home, "okg.json"))
    if name in ("-h", "--help"):
        return print(__doc__)
    if name == "--version":
        return print(version())
    if name in OWN:
        from package import own
        return own.main(args)
    if name == "mcp":
        from entry import serve
        return serve.main([sys.executable, "-I", os.path.abspath(__file__)])
    x = made(home)
    if name != "box" and (why := wanting(home, x)):
        if not args:
            return print(f"{why}\n\n{__doc__}")
        if name != "report" or not os.path.isdir(home):                     # a library that does not work is what most needs a report
            sys.exit(why)
    elif name != "box":
        os.environ["KG_MADE"] = os.path.join(home, "sets", x["set"])           # this one until the end of this command, whatever `kg make` does meanwhile
    program = ("box", "box.py") if name == "box" else ("entry", "kg.py")
    sys.argv = [os.path.join(ROOT, *program), *args[name == "box":]]
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    sys.exit(main())
