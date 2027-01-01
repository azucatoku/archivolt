"""store/watch/: which tools are looked at and where (`tools.jsonl`, a line a tool, written by hand but for what was taken in), and `log.jsonl`, to
which every look, every decision and every taking in adds lines and nothing is ever changed. look.py, decide.py and take.py write it, entry/kg.py reads it.

  {"on": time, "did": "looked", "tool": "T99", "at": "github", "of": "NVIDIA/auto-ontology", "ok": true, "since": [held, day], "found": [ITEM, ...]}
      `found`: all after that version or day; a `why` beside "ok": true says what was not seen
  {"on": time, "did": "looked", "at": "arXiv, versions" | "arXiv, new" | "OpenAlex" | "Semantic Scholar", "ok": true, "found": [ITEM, ...]}      only those not found before
  {"on": time, "did": "decided", "tool": "T99" or null, "item": its id, "answer": ..., "why": ..., "said": {who: what}, and what it bears on}      (decide.py)
      of a tool also `since`, as above: it was said of the pages that were held then, and counts as an answer about the item only while we hold them
      `statements`: [{"statement": "W.../points/3", "text_sha": of its words}], and what was said of them counts as long as the card has these words
  {"on": time, "did": "took", "tool": "T99", "held": "1.5.0", "day": ..., "list": name}

ITEM: `id` (the version; of a paper the arXiv number, else the DOI or the title), `day`, `url`, `title`, and its `text` in the first line that has it only. A look
that failed has "ok": false and `why`."""

import datetime
import json
import os
import re

from cards.pointer import sha

WITHDRAWN = " withdrawn"                        # at the end of the id of a paper that was: news of its own, whichever version we hold
OLD = 30                                        # days after which kg says that nobody looked


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def bare(version):
    """a version without the letters before its first digit: v1.3.0 and release-1.3.0 are 1.3.0"""
    return re.sub(r"^\D+", "", version or "")


def since(items, held, day):
    """the items (the newest first) that came after the held version, or where none of them is that, after the day"""
    at = next((n for n, x in enumerate(items) if held and bare(x["id"]) == bare(held)), None)
    return items[:at] if at is not None else [x for x in items if not day or x["day"] > day]


class Watch:
    def __init__(self, store):
        self.folder = os.path.join(store, "watch")

    def read(self, name):
        path = os.path.join(self.folder, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def tools(self):
        return {x["tool"]: x for x in self.read("tools.jsonl")}

    def log(self):
        return self.read("log.jsonl")

    def texts(self):
        """{(tool or None, item): the text that came with it}"""
        return {(y.get("tool"), i["id"]): i["text"] for y in self.log() for i in y.get("found", ()) if "text" in i}

    def open_items(self, tool):
        """({id: what came out of a tool since the held version}, the day, what was not seen), by the last good look at each of its places"""
        x, last = self.tools()[tool], {}
        for y in self.log():
            if y["did"] == "looked" and y.get("tool") == tool and y["ok"]:
                last[y["at"], y["of"]] = y
        part = sorted({y["why"] for y in last.values() if y.get("why")})             # what these looks did not see
        cut = lambda y: y["found"] if y.get("since") == [x["held"], x["day"]] else since(y["found"], x["held"], x["day"])      # not twice by the same
        return {i["id"]: i for y in last.values() for i in cut(y)}, min((y["on"] for y in last.values()), default=None), part

    def decided(self, tool=None):
        """{item: the last decision about it}; of a tool only what was said of the pages that we hold: `since`, as with a look"""
        x = self.tools()[tool] if tool else None
        return {y["item"]: y for y in self.log() if y["did"] == "decided" and y.get("tool") == tool and (not x or y.get("since") == [x["held"], x["day"]])}

    def outdated(self, tool, said):
        """{statement: the decision that it no longer holds}; `said`: {statement: its words}, as the cards at hand have them"""
        return {s: y for y in self.log() if y["did"] == "decided" and y.get("tool") == tool and y["answer"] == "no longer holds" and y["confirmed"]
                for s in self.meant(y, said)}

    def meant(self, decision, said):
        """the statements that a decision is about. They are known by their words, wherever these stand on the card (DESIGN.md, rule 1): what was
        said of other words, of an earlier page say, is not about them"""
        at = {(s.split("/")[0], sha(words)): s for s, words in said.items()}
        return [at[key] for s in decision.get("statements", ()) if (key := (s["statement"].split("/")[0], s["text_sha"])) in at]

    def put(self, *lines):
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, "log.jsonl"), "a", encoding="utf-8") as f:
            f.write("".join(json.dumps({"on": now(), **x}, ensure_ascii=False) + "\n" for x in lines))

    def holds(self, tool, **what):
        """a tool was taken in: its line of tools.jsonl says so"""
        lines = [dict(x, **what) if x["tool"] == tool else x for x in self.read("tools.jsonl")]
        path = os.path.join(self.folder, "tools.jsonl")
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in lines)
        os.replace(path + ".tmp", path)

    def line(self, tool):
        """what is known of how old our pages of a tool are, in one line; None for a tool that nobody looks at"""
        x = self.tools().get(tool)
        if not x:
            return None
        held = f"we hold {x['held']}" if x["held"] else f"we hold the pages of {x['day']}, their version is not known"
        items, on, part = self.open_items(tool)
        if not on:
            return f"{tool} {x['name']}: {held}; nobody has seen yet what came out since"
        said, some = self.decided(tool), {}
        for i in items:
            some.setdefault(said[i]["answer"] if i in said else "not decided yet", []).append(i)
        came = "; ".join(f"{answer}: {', '.join(ids[:3])}" + f" and {len(ids) - 3} more" * (len(ids) > 3) for answer, ids in some.items())
        why = next((f" ({said[i]['why']})" for i in items if i in said and said[i]["answer"] != "neither"), "")
        old = (datetime.date.today() - datetime.date.fromisoformat(on[:10])).days > OLD
        return f"{tool} {x['name']}: {held}; last look {on[:10]}" + f", more than {OLD} days ago" * old + (f"; came out since, {came}{why}" if items
            else "; nothing came out since") + f" ({'; '.join(part)})" * bool(part)
