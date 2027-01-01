# The source ledger

The ledger is the part of the product that records which source, which version and which passage everything
you write rests on. When a source is replaced by a new version, it lists exactly what has to be looked at again.
It also records which files are the same work in another form, and on what evidence.

It is one file, `ledger.py` (Python 3, standard library only). The store is `out/ledger/ledger.sqlite`; `init`
copies the tool to `out/ledger/ledger.py` and this page to `out/ledger/README.md`, and every change rewrites the
files of the tables it changed in `out/ledger/export/*.jsonl`, for readers without SQLite. The store is the
authority: if the exports of a change could not be written, that command exits 1 saying the store holds the change,
the store is flagged, and the next command (or `export`) rewrites every export first; on a read-only copy, read
commands warn that the exports may be behind the store. Several processes may read while one writes; a command waits
up to a minute for a busy store before it is refused. If a command was killed while it wrote, reading commands say
that the store is half written: `export` puts it back to its last whole state. Every command takes `--json` (print
JSON) and `--out DIR` (the folder that holds `ledger/`; default `out`, or the folder above the tool when you run the
copy in `out/ledger/`). Exit status: 0 done, 1 refused (the message says what to do instead), 2 a malformed command
line. `--help` on any command shows its options and one example. The full rules are in `DESIGN.md`.

## Order of work

Batches are the normal way to record many statements: write one JSON object per line into a file and record
them all with `add-items --from FILE.jsonl` (and titles with `works set --from`, labels with `editions set --from`),
one call instead of one per statement. A batch is all or nothing for the store: every line is checked first
(each field's JSON type, then the rules of the single command), and if any line is refused the store is not
changed and every refused line is listed with its line number and reason. Exports follow the store as above.

1. `init`.
2. `ingest` every source file. A file inside the `--out` folder is recorded with its path in that folder. Never write
   a new version over a file that was ingested (it is refused): save it under a name of its own. Give `--work ID`
   when you know which work a file belongs to (another version of a work you have already ingested goes to that
   work's id). Read the candidates it prints; it never decides them for you. When files arrive whose kind you do not
   know, see "Files of unknown kind" below first.
3. Read the first passages of each source with `passages EDITION --first 3` (the first 3 passages), then set titles and authors with one
   `works set --from` file, each with the passage that shows it (or `"not confirmed"`), and labels with
   `editions set --from`.
4. As you write the product, record its statements with their uses in `add-items --from` files (or one at a
   time with `add-item`): a quote, a paraphrase or the context each rests on, a passage or another item. Record a statement that rests on nothing
   with `--unsupported`, and an answer that says a work does not contain something with `--absence-about`.
5. `scan refs` and `scan overlaps`: each prints every new candidate's id with its kind, the two works and the
   proposed evidence passages (and how many were known already). Confirm or reject each with `decide ID`,
   giving the evidence passages and the rule you applied. For "same work in another form", give the passages
   that show the same title, authors or abstract (the scan proposes the identifying first passages and shows the
   best early and overall overlaps beside them), not merely overlapping text such as a shared reference list. Two
   works that are an earlier and a later version of one source: `relate --kind series_next --from-work EARLIER
   --to-work LATER` (neighbours only), then `decide`.
6. `audit --files out/` before you finish: it lists items without uses, dynamic pins, relations without
   evidence, items missing from their file, every work that holds more than one current edition (a file put into
   a work with `--work` but never used in `replace`), items that rest on more than one form of one work (two forms
   are one support, not two), and text in `out/` that no item accounts for.

### Files of unknown kind

Run `ingest --check FILE...` first. It prints what `ingest` would print, with the ids the files would get, and
registers nothing (a read command: it also works on a read-only copy). For each candidate work it compares the
file with every edition of that work, current or superseded and marked which (another form may be of an earlier
edition). A file whose bytes are an edition held already is reported as that edition and work and not compared.

- two shares of five-word shingles (runs of five words in order): how much of the file the edition holds, and how
  much of the edition the file holds (`n/a` when a side has fewer than five words; `1.00` only when the texts are
  equal, so `0.99` both ways still means that something differs);
- on each side the first ten passages less than half of whose shingles the other side holds (id and
  first line);
- the versions that the identifiers (arXiv ids, DOIs) in the first two passages of each name.

Nearly everything held both ways under the same version means **another form** of the same work (a preprint and
its print, a copy set again). A later version, or passages the other side does not hold, means a **new edition**.
The numbers are a hint about words, not about places; open the passages named before you decide. Then:

- a new edition: `ingest FILE --work ID` (the comparison is printed again), then `replace NEW --supersedes OLD`.
  Put a file into an existing work only as an edition that will replace its current one;
- another form: `ingest FILE` as a work of its own, then `scan overlaps` and `decide` the `same_work_other_form`
  candidate with the identifying passages. Records so joined are one work: `editions` shows them together with the
  relations that join them, and `replace` on one lists the others for review (a candidate not yet confirmed is
  named so). Another form never replaces: `replace` across two work ids is refused;
- a new source: `ingest FILE` plainly.

### When a new version of a source arrives

`ingest` it with `--work` of that work, then `replace NEW --supersedes OLD`. Read the review list it prints (the
same with `--json`): each suspect use with its use id, item id, old passage and paired new passage (or `removed`)
and the reason; each relation with its id and reasons; the passage ids new to read; the item ids to ask again.

A passage is `unchanged` (the same text as one new passage, holding the same text of blocks that occur once on
each side; identical passages whose blocks occur more than once are paired as `changed` with score 1 and looked
at), `resegmented` (its text stands unchanged in the new edition,
only cut into passages otherwise, for example because a paragraph was inserted beside it: its uses are carried to
the new passage that holds it, like those of an unchanged one), `resegmented across` (its unchanged text now lies
across several new passages, named in the reason: nothing is carried, its uses are suspect and its relations
listed), `changed`, `removed` or `added`. "New to read" lists every `added` passage (a new passage paired with no
old one that holds text of a block that is not kept, that is one that does not stand unchanged exactly once on
each side, also when it holds a resegmented one) and every new
passage paired as `changed` that holds more such blocks than its old pair. New text beside as many changed blocks
as the old passage had is not listed there; every changed pair, with its score, is in the pairing list of
`replace --json` (the text output gives only the counts and the review list), so read the changed passages too. A
citing passage whose pair now lies in the reference list is not re-pointed; its relation is listed for review.
Take each suspect use id to `review` (one id per call):

- `--verdict valid` when the item still holds. It is always checked against the new edition: the item then rests
  on the paired passage (the tool adds that use and the old use becomes `carried`). It is refused when the passage
  was removed, when the paired edition has been replaced again since, when a quote is not found in the paired
  passage, when the passage is `resegmented across` and the use is not a quote found in the pair (give `revised`
  with uses of the passages it lies in), and when the item's use of the paired passage exists and is invalid
  (review that one instead).
- `--verdict invalid` when it no longer holds, or `--verdict revised --replaced-by USE` after you have added the
  valid use (with `add-use`) that takes its place; the replacement is recorded with each verdict given.
- A `carried` use is history and gets no verdict; the refusal names the use that carries it now.
- Without `--verdict`, the latest earlier verdict is applied again only when nothing changed since it was given
  (the same thing seen and the same state), and it is checked again; otherwise the command is refused. A verdict
  you give always holds (under the checks above), so you can correct an earlier one.

Uses of unchanged passages are carried to the new edition by the replacement itself; the old uses' state becomes
`carried`, which is history and never counts as support. Add new items or uses where the new version says
something else, and run `audit` again. A new use of a passage of a replaced edition is recorded, but the output says
so and names the passage that took its place. The old version stays readable: `items --as-of OLD`. After replacing a work
that cites others, run `scan refs` again: a reference entry may now name another work while the citing passage
kept its words, and the replacement cannot see that.

## Commands

| Command | What it does | Example |
|---|---|---|
| `init` | make the store and copy the tool | `python3 ledger.py init --out out/` |
| `ingest PATH...` | register files: editions, occurrences, passages; candidates with the comparison | `python3 ledger.py ingest pile/papers/a.txt --work A --kind paper --stage published` |
| `ingest --check PATH...` | what `ingest` would print, nothing registered | `python3 ledger.py ingest --check new/a_v2.txt` |
| `work set WORK` | title, authors (each with evidence), kind | `python3 ledger.py work set A --title "A Study" --title-evidence "E1a2b3c4d5e6f#1"` |
| `edition set EDITION` | an edition's label with evidence | `python3 ledger.py edition set E1a2b3c4d5e6f --label "arXiv v2" --label-evidence "not confirmed"` |
| `add-item` | one statement of the product and what it rests on | `python3 ledger.py add-item --kind claim --text "A reaches 71%" --file notes/a.md --use 'passage:E1a2b3c4d5e6f#3:quote:"reaches 71%"'` |
| `add-use ITEM` | more uses for an existing item | `python3 ledger.py add-use I3c4d5e6f7a8b --use item:I9e8f7a6b5c4d:paraphrase` |
| `add-items --from F` | many items in one call; a line may carry `ref`, and a use may target `ref:NAME` of another line | `python3 ledger.py add-items --from items.jsonl` with lines such as `{"ref": "c1", "kind": "claim", "text": "A reaches 71%", "file": "notes/a.md", "uses": ["passage:E1a2b3c4d5e6f#3:quote:reaches 71%"]}` and `{"kind": "summary", "text": "...", "uses": ["ref:c1:paraphrase"]}` |
| `works set --from F` | titles, authors, kinds of many works | `python3 ledger.py works set --from works.jsonl` with lines such as `{"work": "A", "title": "A Study", "title_evidence": "E1a2b3c4d5e6f#1"}` |
| `editions set --from F` | labels of many editions | `python3 ledger.py editions set --from editions.jsonl` with lines such as `{"edition": "E1a2b3c4d5e6f", "label": "arXiv v2", "label_evidence": "not confirmed"}` |
| `passages EDITION` | an edition's passages with ids, page, lines and text (`--first N`: the first N passages) | `python3 ledger.py passages E1a2b3c4d5e6f --first 3` |
| `scan refs` | candidates: a work cited in another work's text (`--processes N`: how many processes read the texts) | `python3 ledger.py scan refs` |
| `scan overlaps` | candidates: same work in another form, or a restatement | `python3 ledger.py scan overlaps` |
| `relate` | a relation by hand (as a candidate) | `python3 ledger.py relate --kind derived_from --from-work B --to-work A` |
| `decide REL` | confirm or reject a relation | `python3 ledger.py decide R0a1b2c3d4e5f --confirm --by me --criterion "same DOI"` |
| `replace NEW --supersedes OLD` | a new version replaces an old one; prints the review list | `python3 ledger.py replace E5f0c1d2e3a4b --supersedes E1a2b3c4d5e6f` |
| `review ID` | a verdict on one use or relation (without `--verdict`: the earlier one again) | `python3 ledger.py review U7d6c5b4a3f2e --verdict valid --by me` |
| `impact EDITION_OR_WORK` | everything recorded as resting on it, with reasons | `python3 ledger.py impact A` |
| `audit` | gaps, works with two current editions, items on two forms, unregistered output | `python3 ledger.py audit --files out/` |
| `items` | items with their uses; `--as-of EDITION` as before it was replaced | `python3 ledger.py items --as-of E1a2b3c4d5e6f` |
| `show ID` | one record with its history | `python3 ledger.py show "E1a2b3c4d5e6f#3"` |
| `editions` | works and their editions; forms of one work together | `python3 ledger.py editions` |
| `search QUERY` | full-text search over passages | `python3 ledger.py search reliability` |
| `export` | rewrite the JSONL exports | `python3 ledger.py export` |

A use is written `passage:PID:quote:"the exact words"`, `passage:PID:paraphrase`, `passage:PID:context`, or the
same with `item:IID`. Passage ids are `EDITION#N`; find them with `search` or `show EDITION`. A use is `valid`,
`suspect` (look at it again), `invalid`, or `carried` (moved to a newer edition: history). An item is `suspect`
when any of its uses is suspect, even if others are valid; else `ok` when it has a valid use (of a passage or of an
item that is not unsupported) or says a work lacks something; else `unsupported` when it rests on nothing or only
on unsupported items; else `invalid`.

## What it refuses, and why

- **An item with no `--use` and no `--absence-about`**, unless `--unsupported`: a statement that rests on nothing
  must say so, or a later replacement could not find what depends on it.
- **A quote that is not in its passage** (compared after normalising blanks and line breaks; indentation and
  letter case count): a quote must be checkable.
- **A title, author list or label without evidence**: give a passage, or say `"not confirmed"`.
- **Confirming `same_work_other_form`, `restates` or `derived_from` without both evidence passages**, and
  `cites` without the citing body passage (a reference-list passage is not enough).
- **`review` of more than one id, or a pattern**: each verdict is a judgment of one thing you looked at.
- **`--verdict valid` without a valid place in the new edition** (passage removed, paired edition replaced
  again, quote not found, a passage resegmented across without a quote found in its pair, the item's use of the
  paired passage invalid), and **any verdict on a `carried` use**.
- **An item that would rest on itself**, evidence passages of the wrong work, `--file` outside `out/`, and any
  link under `out/ledger/` (exports) or under the folder `audit --files` reads.
- **A file changed in place**: its path is recorded for other bytes; save the new text under a file name of its own.
- **`audit --files` with a folder that is not there.**
- **`replace` across two works**: ingest the new file with `--work` of the old one first.
- **Two different records that would get the same id**, and an item or use that exists already.
- **Any change to a read-only store**: read commands still work there.

Nothing is ever deleted. A replaced edition, an invalid item and every verdict stay in the store and can be read.
