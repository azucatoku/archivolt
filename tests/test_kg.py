"""The commands as somebody has them who installed the package: a library of one's own from nothing to a noted use, and the same through MCP.

  uv run --with mcp python -m unittest discover tests        the programs of this folder
  KG_COMMAND=/path/to/kg python -m unittest discover tests    an installed `kg`

Every text is made up. Nothing here needs Java or a model; without the package `mcp` the tests of the server are skipped."""

import asyncio
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

START = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "archivolt", "package", "start.py")
KG = [os.environ["KG_COMMAND"]] if "KG_COMMAND" in os.environ else [sys.executable, "-I", START]
NOTE = ("A Trial of Two Hinges\n\nMade-up text for a test. We opened both hinges every minute for a week in a dry room and counted how often each of them "
        "had to be oiled. Nobody else looked at the counting.\n\nResults\n\nThe brass hinge was oiled 4 times and the steel hinge 9 times in the week. Both held until the end of "
        "the trial, and neither of them squeaked on the last day, which the makers of the steel hinge had not promised.\n\nLimitations\n\nWe tried one hinge of each sort, "
        "and only in a dry room. What a wet room does to them was not looked at, and nothing here says anything about it.\n")


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def held(path):
    with open(path, "rb") as f:
        return f.read()


EXAMPLE = tempfile.mkdtemp(prefix="kg_example_")
unittest.addModuleCleanup(shutil.rmtree, EXAMPLE, ignore_errors=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="kg_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)

    def env(self, home):
        return {**{k: v for k, v in os.environ.items() if not k.startswith(("KG_", "OKG_", "BOX_"))}, "KG_HOME": home}

    def run_kg(self, home, *args, given=""):
        r = subprocess.run([*KG, *args], input=given, capture_output=True, text=True, encoding="utf-8", env=self.env(home), cwd=self.tmp)
        return r.returncode, r.stdout, r.stderr

    def fine(self, home, *args, given=""):
        code, out, err = self.run_kg(home, *args, given=given)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def refused(self, why, home, *args, given=""):
        code, out, err = self.run_kg(home, *args, given=given)
        self.assertNotEqual(code, 0, out)
        self.assertIn(why, out + err)
        self.assertNotIn("Traceback", err)

    def home(self, name, *more):
        """a new library; that of the example is made once and then copied"""
        home = os.path.join(self.tmp, name)
        if not more:
            self.fine(home, "new")
        else:
            whole = os.path.join(EXAMPLE, "whole")
            if not os.path.exists(whole):
                self.fine(whole, "new", *more)
            shutil.copytree(whole, home)
        return home


class OnesOwn(Base):
    def test_from_nothing_to_a_noted_use(self):
        home = os.path.join(self.tmp, "a b")                            # a blank in the path
        self.refused("kg new", home, "find", "hinge")
        self.assertIn("kg new", self.fine(home))                        # alone it says how to begin
        self.fine(home, "new")
        self.refused("is not empty", home, "new")
        self.refused("kg make", home, "find", "hinge")
        said = self.fine(home, "add", write(os.path.join(self.tmp, "hinges.txt"), NOTE), "--title", "A Trial of Two Hinges", "--from", "https://example.org/hinges", "--kind", "tool_doc",
                         "--label", "first draft")
        work = re.search(r"W[0-9a-f]{12}", said)[0]
        self.fine(home, "make")
        out = self.fine(home, "find", "brass", "oiled")
        self.assertIn(f"no card ({work})", out)
        at = re.search(r"E[0-9a-f]{12}#\d+", out)[0]
        out = self.fine(home, "read", at)
        self.assertIn("The brass hinge was oiled 4 times", out)
        self.assertIn("https://example.org/hinges", out)
        original = re.search(r"^original of \S+: ([^;,\n]+)", out, re.M)[1]
        with open(os.path.join(home, "records", original), encoding="utf-8") as f:
            self.assertEqual(f.read(), NOTE)
        # the card: written by the user's model, held against the rule
        rule = self.fine(home, "card")
        self.assertIn("Keep together what the source says together", rule)
        self.assertIn('"what_it_is"', rule)
        text = self.fine(home, "card", work)
        self.assertIn(f"== {at}", text)
        says = lambda words, kind, quote=None: {"text": words, "kind": kind, "whose": "own", "party": None, "evidence": [{"passage": at, "mode": "quote" if quote else "paraphrase", "quote": quote}]}
        card = {"work": work, "edition": at.split("#")[0], "read": "whole", "what_it_is": [says("A made-up trial of two hinges.", "what_it_is")],
                "points": [says("The brass hinge was oiled 5 times in the week.", "finding")], "limits": [], "about_others": [], "limits_none_stated": True}
        path = os.path.join(self.tmp, "card.json")
        write(path, json.dumps(card))
        self.refused("5", home, "card", path)                           # a number that no passage has
        write(path, json.dumps(dict(card, points=[says("Oiled.", "finding", "  Nobody else looked")])))
        self.refused("quote", home, "card", path)                       # the blanks before it count for the ledger
        again = says("Nobody else looked at the counting.", "limit")
        write(path, json.dumps(dict(card, points=[], limits=[again, again], limits_none_stated=False)))
        self.refused("the same words", home, "card", path)              # the ledger has each statement once: refused here, not when the library is made
        again["evidence"] *= 2
        write(path, json.dumps(dict(card, points=[], limits=[again], limits_none_stated=False)))
        self.refused("twice", home, "card", path)
        self.assertEqual(os.listdir(os.path.join(home, "store", "cards")), [])
        card["points"] = [says("The brass hinge was oiled 4 times in the week.", "finding", "The brass hinge was oiled 4 times")]
        write(path, json.dumps(card))
        self.fine(home, "card", path)
        self.refused("kg make", home, "make", "--check")                # the card waits
        self.fine(home, "make")
        self.assertIn("all is in use", self.fine(home, "make", "--check"))
        sid = work + "/points/0"
        self.assertIn(sid, self.fine(home, "find", "brass", "hinge"))
        self.assertIn("The brass hinge was oiled 4 times", self.fine(home, "read", sid))
        # the graph: nothing was judged, and that is said
        self.assertIn("no graph", self.fine(home, "ask"))
        self.refused("no graph", home, "ask", "N1", sid)
        # a use, and a fault
        form = json.loads(self.fine(home, "note"))
        form.update(project=None, rests_on=[sid, at], against=[], faults=[], missing="", graph={"asked": [], "only_there": "", "changed": "no", "how": ""})
        self.fine(home, "note", "-", given=json.dumps(form))
        self.refused("nothing has the id", home, "note", "-", given=json.dumps(dict(form, rests_on=["E000000000000#1"])))
        self.fine(home, "report", "-", "--at", sid, given="경첩이 아니라 돌쩌귀\n")
        with open(os.path.join(home, "store", "used", "reports.jsonl"), encoding="utf-8") as f:
            x = json.loads(f.read())
        self.assertEqual((x["what"], x["stood"][sid]["text"]), ("경첩이 아니라 돌쩌귀", "The brass hinge was oiled 4 times in the week."))

    def test_the_example(self):
        home = self.home("example", "--example")
        out = self.fine(home, "find", "reading", "lamp")
        self.assertRegex(out, r"CARD STATEMENTS holding all the words, the shortest first: [1-9]")
        self.assertIn("made-up", self.fine(home))                # its ABOUT.md, before the guide
        self.assertIn("kg find WORDS", self.fine(home))

    def test_adding(self):
        """the same file twice, a new version, a likeness that is not decided, one that is broken off"""
        home, add = self.home("adding"), lambda name, text, *more: ("add", write(os.path.join(self.tmp, name), text), *more)
        first = self.fine(home, *add("v1.txt", NOTE, "--title", "A Trial of Two Hinges"))
        work, edition = re.search(r"W[0-9a-f]{12}", first)[0], re.search(r"E[0-9a-f]{12}", first)[0]
        self.assertIn("already", self.fine(home, *add("again.txt", NOTE, "--title=-x")))
        self.refused("here already", home, *add("again.txt", NOTE, "--title", "Another", "--new"))
        with open(os.path.join(self.tmp, "from_windows.txt"), "wb") as f:                                                # the same words from another file: nobody can tell whose title it is
            f.write(NOTE.replace("\n", "\r\n").encode())
        self.refused("here already", home, "add", os.path.join(self.tmp, "from_windows.txt"), "--title", "Another")
        self.assertIn(f"{work} A Trial of Two Hinges", self.fine(home, *add("again.txt", NOTE, "--title", "A Trial of Two Hinges")))         # said again, and so corrected
        self.refused(work, home, *add("v2.txt", NOTE.replace("4 times", "6 times"), "--title", "A Trial of Two Hinges"))      # it may be a new version: to be said
        held = lambda: sorted(x for at, _, names in os.walk(os.path.join(home, "records")) for x in names)
        self.assertEqual(len(held()), 1)                                # nothing of it stays
        second = self.fine(home, *add("v2.txt", NOTE.replace("4 times", "6 times"), "--version-of", work))
        self.assertIn(work, second)
        self.assertIn(f"takes the place of {edition}", second)
        self.fine(home, *add("other.txt", NOTE.replace("4 times", "7 times"), "--title", "Another Trial", "--new"))
        self.fine(home, "make")
        out = self.fine(home, "find", "brass", "hinge", "oiled")
        self.assertIn("6 times", self.fine(home, "read", re.search(r"E[0-9a-f]{12}#\d+(?=  A Trial)", out)[0]))
        self.assertIn("Another Trial", out)
        other = re.search(r"(W[0-9a-f]{12}) Another Trial", self.fine(home, *add("other.txt", NOTE.replace("4 times", "7 times"))))[1]
        self.refused("an earlier version", home, *add("v1.txt", NOTE, "--title", "x"))                                   # neither of these changes anything
        self.refused("is here already", home, *add("v2.txt", NOTE.replace("4 times", "6 times"), "--version-of", other))
        self.refused("is a paper", home, *add("v3.txt", NOTE.replace("4 times", "8 times"), "--version-of", work, "--kind", "tool_doc"))
        self.assertIn(f"{work} A Trial of Two Hinges", self.fine(home, *add("v2.txt", NOTE.replace("4 times", "6 times"))))
        self.refused("no text", home, *add("empty.txt", "\n", "--title", "x"))
        self.refused("no text", home, *add("marks.txt", "  [page 1]  \n", "--title", "x"))
        with open(os.path.join(self.tmp, "wide.txt"), "wb") as f:
            f.write(NOTE.encode("utf-16-le"))
        self.refused("UTF-8", home, "add", os.path.join(self.tmp, "wide.txt"), "--title", "x")
        self.refused("no such", home, "add", os.path.join(self.tmp, "none.txt"), "--title", "x")
        write(os.path.join(self.tmp, "page.html"), "<p>x</p>")
        self.refused(".txt", home, "add", os.path.join(self.tmp, "page.html"), "--title", "x")

    def test_korean(self):
        """a word goes on in the next line without a hyphen, endings cling to the word, and a file keeps its name"""
        home = self.home("korean")
        said = "지어낸 글이다. 처마를 길게 내민 벽은 비에 깎이지 않\n은 채로 남았고, 짧게 내민 벽은 깎였다. We did not\nable a lamp. 그 벽은 인상\n\n적용 금지.\n" + "벽은 모두 같은 흙으로 쌓았다. " * 12
        work = re.match(r"W\w+", self.fine(home, "add", write(os.path.join(self.tmp, "처마와 비.txt"), said), "--title", "처마"))[0]
        self.fine(home, "make")
        self.assertEqual([x[:5] for x in os.listdir(os.path.join(home, "records"))], ["처마와_비"])
        for words, there in (("처마", False), ("처마*", True), ("않은", True), ("notable", False), ("인상적", False)):
            with self.subTest(words=words):
                self.assertEqual("\nE" in self.fine(home, "find", words), there)
        at = "E" + work[1:] + "#1"
        self.assertIn("original of " + at + ": 처마와_비_", self.fine(home, "read", at))
        says = lambda words, kind, quote: {"text": words, "kind": kind, "whose": "own", "party": None, "evidence": [{"passage": at, "mode": "quote", "quote": quote}]}
        card = {"work": work, "edition": at[:-2], "read": "whole", "what_it_is": [says("A made-up text on eaves.", "what_it_is", "지어낸 글이다.")],
                "points": [says("Walls under long eaves stayed whole.", "finding", "비에 깎이지 않은 채로 남았고")], "limits": [], "about_others": [], "limits_none_stated": True}
        path = write(os.path.join(self.tmp, "korean.json"), json.dumps(card))
        self.fine(home, "card", path)
        with open(os.path.join(home, "store", "cards", work + ".json"), encoding="utf-8") as f:
            self.assertIn("않\n은", json.load(f)["points"][0]["evidence"][0]["quote"])      # as its passage has it
        self.fine(home, "make")
        self.assertIn(work + "/points/0", self.fine(home, "read", work + "/points/0"))
        # a Korean letter says more than an English one: a card of four statements is no longer than a quarter of such a text
        card["points"] += [says(f"All the {x} walls were piled of the same earth.", "finding", "벽은 모두 같은 흙으로 쌓았다.") for x in ("long", "short")]
        self.fine(home, "card", write(path, json.dumps(card)))
        card["points"] += [says("The same earth was used for every one of the walls, " * n + "it says.", "finding", "벽은 모두 같은 흙으로 쌓았다.") for n in (2, 3)]
        self.refused("limit is a quarter", home, "card", write(path, json.dumps(card)))
        del card["points"][1:]
        for quotes in (["We did notable a lamp"], ["그 벽은 인상적"], ["깎이지 않은", "깎이지 않\n은"]):       # other words, two paragraphs, the same words twice
            with self.subTest(quotes=quotes):
                card["points"][0]["evidence"] = [{"passage": at, "mode": "quote", "quote": q} for q in quotes]
                self.refused("twice" if len(quotes) > 1 else "quote not in", home, "card", write(path, json.dumps(card)))

    def test_cut_off_while_adding(self):
        """what was begun is ended by the next command, wherever it was cut, and without the file that was given"""
        home = self.home("cut")
        add = lambda home, text, *more: self.fine(home, "add", write(os.path.join(self.tmp, "cut.txt"), text), *more)
        work = re.search(r"W[0-9a-f]{12}", add(home, NOTE, "--title", "A Trial of Two Hinges", "--kind", "tool_doc", "--from", "https://example.org/1"))[0]
        self.fine(home, "make")
        done = shutil.copytree(home, home + "_done")
        said = add(done, NOTE.replace("4 times", "6 times"), "--version-of", work, "--from", "https://example.org/2", "--label", "second")
        edition, old = re.search(r"edition (E[0-9a-f]{12})", said)[1], re.search(r"the place of (E[0-9a-f]{12})", said)[1]
        with open(os.path.join(done, "store", "originals.tsv"), encoding="utf-8") as f:
            head, *rows = [x.split("\t") for x in f.read().splitlines()]
        row = {k: v for k, v in zip(head, next(x for x in rows if edition in x)) if v}
        self.assertEqual((row["kind"], row["source_url"]), ("tool_doc", "https://example.org/2"))                       # the kind of its work
        text = next(x for x in os.listdir(os.path.join(done, "store", "out", "texts", "tools")) if row["sha256"][:12] in x)
        begun = {"work": work, "edition": edition, "text": "out/texts/tools/" + text, "replaces": [old], "said": {"title": "", "authors": "", "label": "second"},
                 "original": {k: v for k, v in row.items() if k not in ("work", "edition")}}
        ledger = os.path.join(os.path.dirname(os.path.dirname(START)), "ledger", "ledger.py")
        for where in ("before the ledger", "after the ledger", "before its line", "at the end"):
            with self.subTest(where):
                at = shutil.copytree(done if where in ("before its line", "at the end") else home, os.path.join(self.tmp, where))
                shutil.copyfile(os.path.join(done, "records", row["original"]), os.path.join(at, "records", row["original"]))
                shutil.copyfile(os.path.join(done, "store", begun["text"]), os.path.join(at, "store", begun["text"]))
                if where == "after the ledger":                         # two editions in force: no library can be made of that
                    subprocess.run([sys.executable, ledger, "ingest", os.path.join(at, "store", begun["text"]), "--work", work, "--out", os.path.join(at, "store", "out")], check=True, capture_output=True)
                if where == "before its line":
                    shutil.copyfile(os.path.join(home, "store", "originals.tsv"), os.path.join(at, "store", "originals.tsv"))
                write(os.path.join(at, "store", "begun.json"), json.dumps(begun))
                self.refused("begun.json", at, "make", "--check")
                self.assertIn("4 times", self.fine(at, "read", old + "#1", old + "#2"))                                 # what was made before is in use still
                self.fine(at, "make")
                self.assertFalse(os.path.exists(os.path.join(at, "store", "begun.json")))
                out = self.fine(at, "find", "brass", "oiled", "times")
                self.assertIn(edition + "#", out)
                self.assertNotIn(old + "#", out)
                self.assertIn("version: second", self.fine(at, "read", edition + "#1"))
                with open(os.path.join(at, "store", "originals.tsv"), encoding="utf-8") as f, open(os.path.join(done, "store", "originals.tsv"), encoding="utf-8") as g:
                    self.assertEqual(f.read(), g.read())

    def test_the_ledger_cut_off(self):
        """killed while it writes: the next command puts it back to its last whole state"""
        home = self.home("killed")
        self.refused("no text in it yet", home, "make")
        self.fine(home, "add", write(os.path.join(self.tmp, "one.txt"), NOTE), "--title", "A Trial of Two Hinges")
        path = os.path.join(home, "store", "out", "ledger", "ledger.sqlite")
        subprocess.run([sys.executable, "-c", "import os, sqlite3, sys\nc = sqlite3.connect(sys.argv[1], isolation_level=None)\nc.execute('PRAGMA cache_size=1')\nc.execute('BEGIN')\n"
                        "c.execute('CREATE TABLE half(x)')\nc.executemany('INSERT INTO half VALUES (?)', [('x' * 3000,)] * 500)\nos._exit(1)", path])
        self.assertTrue(os.path.exists(path + "-journal"))
        self.fine(home, "make")
        self.assertIn("oiled 4 times", self.fine(home, "find", "brass"))

    def test_making(self):
        """each time a new folder; the one before stays for who still reads in it, and nothing else of the person's is touched"""
        home = self.home("making", "--example")
        os.makedirs(os.path.join(home, "library.old"))
        mine = write(os.path.join(home, "library.old", "mine.txt"), "mine\n")
        sets, first = os.path.join(home, "sets"), os.listdir(os.path.join(home, "sets"))
        os.makedirs(os.path.join(sets, "2026-01-01_000000", "library"))                                                  # cut off
        self.fine(home, "make")
        self.assertEqual(len(os.listdir(sets)), 2)
        self.assertTrue(set(first) < set(os.listdir(sets)))
        self.fine(home, "make")
        self.assertEqual(len(os.listdir(sets)), 2)
        self.assertFalse(set(first) & set(os.listdir(sets)))
        self.assertTrue(os.path.exists(mine))
        write(os.path.join(home, "store", "cards", "W000000000000.json"), "{")
        before = held(os.path.join(home, "made.json"))
        self.refused("stays as it is", home, "make")
        self.assertEqual(held(os.path.join(home, "made.json")), before)
        self.fine(home, "find", "lamp")

    def test_a_library_of_another_version_is_made_anew(self):
        home = self.home("older", "--example")
        path = os.path.join(home, "made.json")
        with open(path, encoding="utf-8") as f:
            made = json.load(f)
        write(path, json.dumps(dict(made, version="0.0.1")))
        self.refused("kg make", home, "find", "lamp")
        self.fine(home, "report", "it is old", "--at", "W08d23c675d40")                                                  # written down all the same, without looking into it
        with open(os.path.join(home, "store", "used", "reports.jsonl"), encoding="utf-8") as f:
            self.assertIn("could not be looked up", json.loads(f.read())["stood"]["W08d23c675d40"]["text"])
        self.fine(home, "make")
        self.fine(home, "find", "lamp")
        os.remove(path)                                                 # as if the making had been cut off at its end
        self.refused("kg make", home, "read", "W000000000000")
        self.fine(home, "make")
        self.fine(home, "find", "lamp")

    def test_judgments_without_java(self):
        """they need the graph, and that says what is missing; what was in use stays"""
        home = self.home("judged", "--example")
        write(os.path.join(home, "store", "judged", "reads.jsonl"), '{"work": "W000000000000", "theme": "x", "read": []}\n')
        self.refused("graph", home, "make")
        self.fine(home, "find", "lamp")

    def test_the_box(self):
        project = os.path.join(self.tmp, "project")
        os.makedirs(project)
        home = os.path.join(self.tmp, "none")                           # it needs no library
        self.fine(home, "box", "new", project)
        box = os.path.join(project, "자료함", "box.py")
        r = subprocess.run([sys.executable, box, "copy"], capture_output=True, text=True, encoding="utf-8", env=self.env(home))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no second place", r.stderr)

    def test_other_words(self):
        home = os.path.join(self.tmp, "none")
        for args in (("--help",), ("--version",)):
            with self.subTest(args=args):
                self.assertTrue(self.fine(home, *args))
        self.assertIn("kg add", self.fine(home, "--help"))


@unittest.skipUnless(importlib.util.find_spec("mcp"), "needs the package mcp")
class OverMCP(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.at = cls("test_the_tools").home("served", "--example")

    def asked(self, *calls, home=None):
        """(what the server says of itself, its tools, the answers) through a client that starts it as a program"""
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def go():
            how = StdioServerParameters(command=KG[0], args=[*KG[1:], "mcp"], env=self.env(home or self.at))
            async with stdio_client(how) as (r, w), ClientSession(r, w) as s:
                said, tools = await s.initialize(), (await s.list_tools()).tools
                return said, {t.name: t for t in tools}, [await s.call_tool(name, args) for name, args in calls]
        return asyncio.run(go())

    def text(self, answer):
        return "".join(x.text for x in answer.content)

    def failed(self, answer):
        return getattr(answer, "is_error", getattr(answer, "isError", None))

    def test_the_tools(self):
        said, tools, (guide, found, none, dashed, wrong, form, option) = self.asked(
            ("guide", {}), ("find", {"words": ["reading", "lamp"], "limit": 2}), ("read", {"ids": ["W000000000000"]}), ("find", {"words": ["--all", "lamp"]}),
            ("ask", {"question": "N9", "id": "x"}), ("note", {}), ("find", {"words": ["lamp"], "work": ["W08d23c675d40", "--all"]}))
        self.assertEqual(set(tools), {"guide", "find", "read", "ask", "note", "report"})
        self.assertIn("guide", said.instructions)
        self.assertIn("kg find WORDS", self.text(guide))
        self.assertIn("CARD STATEMENTS", self.text(found))
        self.assertTrue(self.failed(none))
        self.assertIn("nothing here has the id W000000000000", self.text(none))
        self.assertFalse(self.failed(dashed), self.text(dashed))         # a word, no option
        self.assertTrue(self.failed(option))
        self.assertTrue(self.failed(wrong))
        self.assertIn("N1 to N8", self.text(wrong))
        self.assertIn("rests_on", self.text(form))
        sid = re.search(r"W[0-9a-f]{12}/points/\d+", self.text(found))[0]
        whole = {"question": "Which lamp?", "project": None, "by": "a model", "answer": "Perhaps.", "rests_on": [sid], "against": [],
                 "graph": {"asked": [], "only_there": "", "changed": "no", "how": ""}, "faults": [], "missing": ""}
        _, _, (read, one, two, fault, asked) = self.asked(("read", {"ids": [sid]}), ("note", {"note": whole}), ("note", {"note": dict(whole, by="")}),
                                                          ("report", {"what": "--한글: it's odd", "at": [sid], "wish": True}), ("ask", {}))
        self.assertIn("rests on", self.text(read))
        self.assertIn("noted as K", self.text(one))
        self.assertTrue(self.failed(two))
        self.assertIn("by is empty", self.text(two))
        self.assertIn("noted as R", self.text(fault))
        self.assertIn("no graph", self.text(asked))
        with open(os.path.join(self.at, "store", "used", "reports.jsonl"), encoding="utf-8") as f:
            x = json.loads(f.readlines()[-1])
        self.assertEqual((x["what"], x["at"], x["wish"]), ("--한글: it's odd", [sid], True))

    def test_without_a_library(self):
        """it starts, and says what to do"""
        _, tools, (guide, found) = self.asked(("guide", {}), ("find", {"words": ["lamp"]}), home=os.path.join(self.tmp, "nowhere"))
        self.assertEqual(len(tools), 6)
        self.assertIn("kg new", self.text(guide) + self.text(found))
        self.assertTrue(self.failed(found))


if __name__ == "__main__":
    unittest.main()
