# Source ledger: design

Fixed on 2026-12-12, after a proposal was approved. This file is the specification
the code is built against. Where code and this file disagree, this file holds
until it is changed here first.

## 1. Purpose

An agent organises a body of source material (papers as extracted text, tool
documentation) into a product. The ledger is the part of the product that
records which source, which version and which passage everything rests on, so
that two questions always have a complete, mechanical answer:

1. **What has to be looked at again when a source is replaced by a new version?**
2. **Which files are the same work in another form, and on what evidence?**

The ledger does not decide how the product searches, summarises or is laid out.
It holds only versions and what rests on what.

## 2. Form

- One file, `ledger.py`, Python 3 standard library only, used as a command-line
  tool and importable. No network, nothing to install.
- One store, `out/ledger/ledger.sqlite`, plus `out/ledger/ledger.py` and
  `out/ledger/README.md` (copies of the tool and its page, made by `init`, so
  the product is self-contained; a missing page is reported, not fatal) and
  `out/ledger/export/*.jsonl` (one file per table; a command rewrites the
  files of the tables it changed; plain text for readers that cannot open
  SQLite). The store is the authority: a changing command sets a flag
  "exports stale" in the store before it commits and clears it only after its
  exports are written; any command that finds the flag on a writable store
  rewrites all exports first, and on a read-only store, or when that repair
  fails or the lock is held, read commands answer and say the exports may be
  behind. A changing command whose exports fail exits non-zero saying that the
  store holds the change and `export` repairs the files. Changing commands,
  `init` included, hold one exclusive lock from before their transaction until
  after their exports. `init` and every changing command refuse, before
  creating anything, when `out/ledger` or anything under it is a link or a
  junction (any reparse point).
- When the store cannot be written (a read-only mount), every read command
  still works: open with `mode=ro` and, only where nothing can be written, fall
  back to `immutable=1` (no locks, no recovery).
- Several processes may use one store. A changing command keeps its changed
  pages in memory until it commits, so readers go on during it; a reader or a
  writer that finds the file locked waits, then is refused. A reading command
  is one read transaction and so sees one state; `audit` and `items`, which
  take long, read a copy in memory. When a changing command was cut off while
  it wrote the file (its `ledger.sqlite-journal` is left), reading commands are
  refused and name `export`, which puts the store back to its last whole state.
- Every command prints JSON with `--json` and a short human text otherwise;
  exit 0 on success, 1 on a refused request, 2 on a usage error.
- Nothing is ever deleted or overwritten. Every command that changes the
  store appends a line to `event` (a running number, time, command, arguments,
  ids touched). Every change of a state is kept with the event number at which
  it happened, so the store can be read as it was after any event.
- Ids are deterministic so that two builds of the same material give the same
  ids. Each is a letter plus the first 12 hex of the SHA-256 of a JSON array
  (UTF-8, NFC, no blanks) of its identity fields, and never of a time or a
  state: `edition_id` (`E`): the exact-text SHA-256; `passage_id` =
  `<edition_id>#<seq>`; `work_id`: given by the caller, or `W` + the 12 hex of
  its first edition's id (a default id already held by another work is
  refused); `item_id` (`I`): kind, text, file; `use_id` (`U`): item, target
  kind, target id, mode, exact quote; `rel_id` (`R`): kind, from work, to work,
  and for kinds other than `cites` to edition; `verdict_id` (`V`): target,
  verdict, seen fingerprint, by. Two different identities that give the same
  id are refused.

## 3. Records

**work**: what stays the same across versions. `work_id`, `kind` (paper,
tool_doc, other), `title`, `authors`, and for each of title, authors:
`*_evidence` (a passage id) or the literal `not confirmed`. A value without
evidence is refused unless `not confirmed` is given.

**edition**: one state of a work; immutable. `edition_id`, `work_id`, `label`
(for example `arXiv v2`, `2026-07 release`) with `label_evidence` (passage id
or `not confirmed`), `text_sha256` (exact bytes), `norm_sha256` (normalised
text, section 4), `supersedes` (edition id or null), `change_kind` (first,
textual, substantive, unknown), `status` (current, superseded).

**occurrence**: a file in which an edition's text was found. `edition_id`,
`path`, `stage` (preprint, published, release, other, unknown), `note`. A file
whose exact bytes equal an existing edition adds an occurrence and no edition;
its origin and stage are still recorded. The path of a file inside the folder
that holds `ledger/` is kept relative to that folder, however it was typed (also
through a link), so that it holds when the folder is moved; any other path is
kept as typed. A path stands for one text: a file whose path is recorded for
other bytes is refused, because it was changed in place (the new text goes under
a file name of its own); paths are compared in the form they are kept in, and
with the system's own rule for letter case. A file whose normalised text equals
an existing edition but whose bytes differ becomes an edition of its own,
reported as "same text, other formatting" with the edition it equals.

**Another form**: the same content under another front matter and layout (a
preprint and its journal print, a copy typeset again). It is not a new
edition: nothing supersedes anything. It is held as a work record of its own,
which keeps its own `work_id` for good, joined to the other by a confirmed
`same_work_other_form` relation. The records so joined, to any depth, are one
work in several forms, and that group is what these three rules mean:
`editions` shows them together; `replace` on one lists the others for review
(section 7); `audit` names the items that rest on more than one of them,
because two forms of one work are one support and not two. Everywhere else
"the same work" means the same `work_id`: a replacement is within one
`work_id`, and a file goes into an existing work with `--work` only as an
edition that will replace the current one. `audit` lists every `work_id` that
holds more than one current edition.

**passage**: a place in an edition. `passage_id`, `edition_id`, `seq`, `page`
(from `[page N]` marks; null if the text has none), `line_start`, `line_end`,
`text` (exact), `exact_sha256`, `norm_sha256`.

**item**: one thing the product says: `kind` (claim, summary, card, list_field,
answer, note, other), `text`, `file` (where it appears in `out/`, or empty; it
must lie inside `out/` after resolving), `absence_about` (a work id, when the
item says that work does not contain something; such an item needs no use),
`state` (ok, suspect, invalid, unsupported). The state is derived and never
set by hand: `unsupported` if recorded so; else `suspect` if any of its uses is
suspect; else `ok` if it has a valid use of a passage or of an item that is not
unsupported, or an `absence_about`; else `unsupported` if it has valid uses and
they are all uses of unsupported items; else `invalid`.

**use**: one line per thing an item rests on. `item_id`, `target_kind`
(passage or item), `target_id`, `mode` (quote, paraphrase, context), `quote`
(required for mode quote; must occur in the passage, compared on normalised
text, else refused), `target_fingerprint` (the passage's `norm_sha256`, or for
an item target the SHA-256 of its text, at the moment of use), `state` (valid,
suspect, invalid, carried). No cap on the number of uses per item. A use of an
item becomes suspect when that item becomes suspect or invalid, and returns to
valid when that item returns to ok, unless a verdict on the use itself was
given after that item last changed state. This is how a change spreads, and
how it stops. `carried`: the use was carried to a new edition (section 7, and
a `valid` verdict below); it is history, valid for the time before, and never
counts as support afterwards. Current support is valid uses only.

**relation**: a judgment about two sources. `kind`: `same_work_other_form`,
`restates` (another work repeats this work's content), `derived_from`,
`cites`, `series_next` (two works that are an earlier and a later version of
one source: `from_work` is the earlier one, `to_work` the next later one, "from
is followed by to"; in a family of three or more only neighbours are joined).
`from_work`, `to_work`, `to_edition` (the edition
meant, or the literal `dynamic` when the reference does not say; null for a
pair found by `scan overlaps`), evidence `from_passage` and `to_passage`,
`decided_by`, `criterion` (free text: the rule applied), `status` (candidate,
confirmed, rejected). Confirming `same_work_other_form`, `restates` or
`derived_from` without both evidence passages is refused. `cites` needs
`from_passage` (the citing passage, in the body where the result is used, not
only a reference list, section 5). There is one `cites` relation per pair of works.
Its citing passages are kept one row per passage and pin (the edition the
reference names, an edition id or `dynamic`; a passage may name several);
`relate` and `decide` keep the citing passages they are given, and a pin so
given stays theirs even when a scan finds it too. A rescan appends what it
finds now and closes, in history, a pin found only by scans that the text no
longer supports. `to_edition` is a summary that can change: the one
edition all current pins name, else `dynamic`. A `cites` relation added by
hand without an edition is `dynamic`.

**verdict**: append-only, on a use or a relation. `target`, `verdict` (valid,
invalid, revised), `seen_fingerprint` (the normalised hash of what was looked
at: the paired new passage, the target item's text, or the literal `removed`),
`by`, `note`, `at`. On a relation it covers everything looked at: both
evidence passages and every current citing passage with its pin, each as
latest paired (followed through every later replacement to the passage it is
paired with now, or `removed`). A verdict never revives history: a `carried` use gets no verdict (refused,
naming the use that carries it now). On a use: `valid` sets it valid;
`invalid` sets it invalid; `revised` sets it invalid and names the valid use of
the same item that takes its place (`replaced_by`, required; kept per
application). `valid` is always checked against the present pairing, whatever
came before: when the use's passage has a pair in a newer edition, `valid`
adds a use of that paired passage with the same mode and quote and sets the
old use `carried`; it is refused when the passage was removed, when the paired
edition has itself been replaced since, when the quote is not found in the
paired passage (give `revised` with a new use), when the passage is
`resegmented across` (section 7) and the use is not a quote found in the pair
(no one passage holds what was used: give `revised` with uses of the passages
it lies in), and when the item's use of the
paired passage exists and is invalid (review that one, or give `revised`).
On a relation: `valid` keeps its status, `invalid` sets it rejected, `revised`
sets it rejected and names the relation that takes its place.

## 4. Normalised text

Unicode NFC; CR LF and CR to LF; trailing blanks of a line removed; runs of
blanks inside a line collapsed to one, **leading indentation kept**; runs of
empty lines collapsed to one; empty lines at the start and end removed (the
first line keeps its indentation). Blanks are spaces, tabs and the Unicode
spaces. Hyphenation and line breaks inside a paragraph are compared after
joining lines of a paragraph with one blank (a line that begins with
indentation keeps its own line); words broken by a hyphen at a line end are
not rejoined. Exact text is
always stored beside the normalised hash; quotations are kept exact and are
checked with this same normalisation, which keeps the indentation of code.

## 5. Passages

`ingest` splits an edition by fixed rules, so the same text always gives the
same passages. A line `[page N]` starts a page and belongs to no passage.
Within a page, blocks are separated by empty lines. A block longer than 1,200
characters, or a page without empty lines, is cut line by line: lines are
gathered until the passage has at least 400 characters and the last line ends
with `.`, `?`, `!` or `:` (a closing quote or bracket may follow), or until it
has 1,200 characters. A passage shorter than 200 characters is joined to the
next one of the same page; the last of a page to the one before.

Where a passage begins and ends therefore depends on its neighbours and on
line breaks. Blocks do not. The **flow text** of a block is its text after NFC
with every run of blanks and line breaks replaced by one blank, and none at
its ends. A block is **kept** from one edition to another when its flow text
is the flow text of exactly one block of the first and of exactly one block of
the second, and either neither of the two has a line that begins with
indentation or the two are equal as normalised text (section 4), so that code
never counts as kept on its words alone. The blocks of an edition are counted
in the order of the text, across pages.

A **reference list** is found by what its lines look like, with one rule for
the whole project (`reference_lists` and `reference_passages` in `ledger.py`;
the card programs and the library call them). A line looks like an entry when
it has a mark (`[12]`, `12.`), an author's initial, a venue word, a year or the
like. A list starts at a line that is only `References`, `Bibliography` or
`참고문헌` when entries follow: at least 35% of the next 20 lines look like
one, or two carry the same kind of mark (`•` counts as one too). So the word in
a table cell starts no list. When its first entries carry marks, it goes on
while one of the next 40 lines carries that kind of mark, else while at least
25% of them look like entries. It ends after its last entry, or at the heading
of an appendix or at a line that is only `Chapter N`; a letter alone on a line
is such a heading only when no entries follow, since it may be an author's
initial. A running page
header `References` does not end it. Where a table, a figure or a column of
numbers cuts a list in two, it is taken up again at 20 lines that are strongly
like entries. A text may have several lists, one per chapter; what stands
between and after them is body. A passage is in a list when it begins in one
and at least half of it lies there. The rule judges by looks: of a few works
the last entries count as body, and here and there a page after a list (its
authors' lives) counts as list.

## 6. Commands

1. `init [--out out/]`.
2. `ingest PATH… [--work ID] [--stage S] [--label L --label-evidence PID]`:
   register files (section 3, occurrence). A new edition goes to the work
   named by `--work`, else to a new work (`--kind` gives a new work's kind,
   `--note` a note kept with each occurrence; folders are walked in name
   order). Prints candidates that the file belongs to an existing work, as a
   new edition or as another form (title similarity, shared identifier strings
   such as arXiv ids and DOIs, text overlap), and never decides it alone. For
   each candidate it compares the file with every edition of that work,
   current or superseded and marked which (another form may be of an earlier
   edition): the share of the file's five-word shingles that the edition holds and
   the share of the edition's that the file holds; on each side the first ten
   passages less than half of whose shingles the other side holds (passage id
   and first line); and the versions that the identifiers in the first two
   passages of each name. Nearly everything held both ways under the same
   version speaks for another form; a later version, or passages the other
   side does not hold, for a new edition. The comparison counts words in
   order, not places, and is a hint; a share is 1 only when the two texts are
   equal (normalised, section 4), else at most 0.9999, in text 0.99; a side
   without shingles has no share
   (`null`, in text `n/a`), and a passage without shingles is not listed. With `--work` the same comparison is
   printed for the editions of that work. A file whose bytes are an edition
   held already is reported as that edition and is not compared.
   `ingest --check PATH…` takes the same arguments and prints what `ingest`
   would print (the ids are those the files would get), marked as a check. It
   is a read command: it registers nothing, changes no file, does not take the
   ledger's lock and does not repair exports (with the stale flag set it warns as read commands
   do on a read-only store). It is the way to look at a file whose kind is not
   known before deciding where it goes.
3. `replace NEW_EDITION --supersedes OLD_EDITION [--change textual|substantive]`:
   section 7.
4. `work set`, `edition set`: fill title, authors, label with evidence (a
   passage of that work, of that edition for a label).
5. `add-item --kind K --text T [--file F] [--absence-about WORK] --use
   passage:PID:quote:"…" --use passage:PID:paraphrase --use item:IID:context …`:
   refused when `--file` lies outside `out/`, when a use would make the item
   rest on itself, and when it has neither a `--use` nor `--absence-about`,
   unless `--unsupported` is given (then without uses), which records the item
   with state `unsupported`.
   `add-use ITEM --use …` adds a use to an existing item.
   A use of a passage of a superseded edition is recorded as asked, but the
   output names it with the edition and the passage that took its place (one
   line per use; `uses_of_replaced_editions` in JSON), because no later
   replacement will look at it again.
   Batches, the normal way to record many things: `add-items --from F.jsonl`
   (one object per line with the fields of `add-item`: `kind`, `text`, `file`,
   `uses` as use strings or `{target, mode, quote}`, `absence_about`,
   `unsupported`; a line may carry `ref`, a name, and a use may target
   `ref:NAME` of any line of the file), `works set --from F.jsonl` (`work` and
   any of `title`, `title_evidence`, `authors`, `authors_evidence`, `kind`) and
   `editions set --from F.jsonl` (`edition`, `label`, `label_evidence`). Every
   line is first checked as data (every field of its JSON type: a wrong type
   refuses the line, `unsupported` is a JSON boolean, a quote with a mode other
   than quote is refused) and then whole with the rules of the single command,
   so a refused line leaves nothing behind. Lines are split at line feeds only.
   If any line is refused, the store is not changed and every refused line is
   listed with its line number and reason. A batch is one event; ids are
   printed in file order.
   `review`, `decide` and `replace` stay one judgment per call.
6. `scan refs`: over all editions, built or only listed. A work is found in
   another work's text by an identifier (arXiv id, DOI) or by its title (four
   words or more, compared by letters and digits alone: lower-cased, without
   accents, blanks, hyphens and other signs, so that a word cut at a line end is
   found and a title stored with such a cut finds others). A work's
   identifiers are those in the first two passages of each of its editions; an identifier matches only as a complete
   identifier as the text gives it (`10.1234/foo` does not match
   `10.1234/foo(2021)abc`), and one the citing work holds itself is not a
   citation.
   The entries of a reference list (section 5) begin
   - at a numeric label (`[1]`, `1.`, `1)`, or `1` before a name) when it has
     them. The labels of a list are of one kind and run on, so a year, a volume
     or a page number at the start of a line is none; a year never is;
   - else at a tag (`[Maker et al., 2020]`, `[MO20]`, `[2020a]`) or a bullet;
   - else at a line that begins with an author, after a line that may end an
     entry. Such lists are sorted by surname: of these lines the longest run in
     the order of the alphabet counts, so a publisher or a place at the start of
     a line begins no entry (when the list is not sorted, all of them count);
   - else, when few lines begin with an author, at an empty line.
   Page numbers and running lines at the head or foot of pages belong to no
   entry. The last entry goes on after the end of the list to the line that
   ends it. With several lists a mark in the body means the entry of the next
   list after it that has one, else of the last list before it.
   A title hit in an entry counts only as the entry's complete title field,
   quoted or not (not "Beyond <title>", not "<title>: A Survey"). In the body it
   counts as whole words, with its colon and its question mark, and not joined
   by `/` or `_`. A title that means another work as well (a tool's page that
   bears the title of a paper held, a work with the title of the citing work
   itself) writes nothing new; it keeps a citing passage that is on record.
   When the hit is in an entry with a numeric label or a tag of one word, every
   body passage that carries it in square brackets is a citing passage (`[0, 1]`
   is an interval); numbers in round brackets count when the body has none of the
   labels in square ones and at least half of them in round ones. A hit in the
   body is a citing passage itself. An author-year mark ("(Maker et al., 2020)",
   "Maker and Other (2020a,b)", "Maker et al. 2020") means the entry with its
   first author's complete surname, compared without accents, and its year; of
   several, the letter after the year and the other authors named must leave
   exactly one (an entry printed twice is one). Of an entry without a label that
   seems to be two read as one, author and year are not used. An entry that names
   a work while no mark is told gives a candidate without a citing passage. A
   citing passage names every edition held in the store that its reference names (the
   edition's label, or a versioned identifier such as `arXiv:…v2` that the
   edition's label or text carries; a version token only as a complete token,
   `v1` not in `v10` nor in `v1.2`); `dynamic` only when the citation names no
   edition held in the store. A rescan adds to the existing relation of the
   pair and never makes a second one; it changes no decision, and closes a
   citing passage of its own that the text no longer supports by these rules,
   but not the `from_passage` of a decided relation: that stays open and is told
   (`kept_open`).
   The texts are read by several processes when the store is large
   (`--processes N`); one process writes, in the same order whatever their
   number. `compare_refs.py` shows what a change of these rules finds and loses.
   Known limit: names in Cyrillic or another script than Latin are not read.
   Known limit: a title written with hyphens inside a web address counts as a
   title in the body.
   `scan overlaps`: a pair of works is a
   candidate when they share an identifier, or their titles are alike
   (difflib ratio at least 0.85 on lower-cased normalised titles), or the
   Jaccard overlap of their five-word shingles is at least 0.15; the kind
   proposed is `same_work_other_form` for the first two and `restates` for
   the third alone. A `restates` candidate proposes the passage pair of
   highest shingle overlap (ties, and no overlap at all: lowest sequence
   numbers). A `same_work_other_form` candidate proposes the passages that
   identify each work: the first passage of each (title and authors), stored as
   its evidence, and, shown beside them, the best-overlapping pair among the
   first three passages of each when there is one (typically the abstract) and
   the best-overlapping pair of the whole text, named as such. `from_work` is
   the larger work id. Both scans print each candidate's id, kind, works and
   proposed evidence, and how many were known already.
7. `relate …` (add a relation by hand), `decide REL --confirm|--reject --by
   WHO --criterion "…" [--from-passage PID --to-passage PID]`.
8. `impact EDITION_OR_WORK`: every row with its reason and state: uses of its
   passages; items with `absence_about` this work; items reached from those
   through item-to-item uses in any state, to any depth, every traversed use
   listed (only the further traversal is not repeated); `cites` relations
   pointing at it (for an edition: when a current pin is that edition or
   `dynamic`), with the citing passages and pins; `same_work_other_form`,
   `restates`, `derived_from` relations, confirmed and candidate, marked which;
   list fields whose evidence is one of its passages. States that the list is
   complete for recorded dependencies only, and counts `unsupported` items
   (recorded and derived) apart.
9. `review ID [--verdict valid|invalid|revised] --by WHO [--replaced-by ID]
   [--note …]`: one use or relation id per call; a pattern or more than one id
   is refused. A given verdict is recorded and holds, whatever earlier
   verdicts exist, under the checks of section 3. Without `--verdict`, the
   latest earlier verdict on the same target is applied again (and the command
   says so) only when the target's present situation is the one it judged:
   the same `seen_fingerprint` and the same state before; it is checked again
   as if given (a reused `revised` needs its replacement to exist and be
   valid). Otherwise the command is refused.
10. `audit [--files DIR]`: items without uses; uses whose target is missing;
    relations pinned to `dynamic`; relations confirmed without evidence;
    unsupported items (recorded and derived); items whose `file` does not
    contain their text; every `work_id` that holds more than one current
    edition (with the editions); items with valid uses of passages of more
    than one form of one work (section 3, another form; with the works); and,
    as "unregistered output", text under
    DIR
    (outside `out/ledger/`, decided by exact path, and outside copies of
    source text; a link under DIR is refused) that no item accounts for:
    whole files that hold no
    registered item text, and, in files that do, lines of 40 characters or
    more that are part of no registered item text (counts, and the first few
    of each file). A DIR that is not there is refused.
11. `items [--as-of EDITION]`, `show ID`, `editions`, `passages EDITION
    [--first N]` (an edition's passages with ids, page, line range and text),
    `search QUERY` (FTS5 over passages), `export` (all files; sets the stale
    flag first and clears it at the end). `editions` shows with each work the works it is one work with
    (section 3, another form) and the relations that say so. `show` of a use or a verdict lists every application of a verdict
    with its replacement. `--first 0` prints none. `items --as-of E` gives the store as it was just
    before the event that superseded E (now, if E is current): the items that
    were ok then with the uses that were valid then, and unsupported items
    apart. Later uses, uses carried later and later verdicts are not in it.

## 7. Replacing a source

`replace` does, in this order, and prints the result as one review list, the
same in text and JSON, with every id a review needs: each suspect use with its
item, old passage, paired new passage (or `removed`) and reason; each
relation with its reasons; the passages new to read; the items to ask again.

1. Pair passages of the old and new edition, in three steps.
   (a) Equal `norm_sha256` are **unchanged**, paired one to one, in order of
   sequence when a hash occurs more than once. A pair is made only when the
   two hold text of a kept block (section 5) and hold the same text of the
   same kept blocks, so that a passage that was removed cannot take the place
   of an equal one that stands elsewhere. Equal passages that hold no kept
   text (their blocks occur more than once) go to (c), where they pair as
   changed with a score of 1 and are looked at.
   (b) An old passage left over is **resegmented** when its text stands in the
   new edition unchanged and unbroken, only cut into passages otherwise:
   every block it holds text of is kept (section 5), and those blocks follow
   one another in the new edition in the same order with no other block
   between them. Where its text lies in the new edition follows from the flow
   text of those blocks. If all of it lies in one new passage, that passage is
   its pair. If it lies across more than one, its pair is the passage in which
   it begins and the result is `resegmented across`. A new passage may be the
   pair of several old ones.
   (c) Of the old passages left over and the new passages not paired under
   (a), every old and new pair is scored with
   `difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()` on normalised
   text; pairs scoring at least 0.6 are taken greedily, best first (ties: the
   pair nearest in relative position, compared exactly by integer
   cross-products, then lowest sequence numbers), as **changed**. A pair whose
   `quick_ratio()` (an upper bound of `ratio()`) is below 0.6 may be skipped;
   the result must equal scoring every pair. Old passages left over are
   **removed**. A new passage paired under neither (a) nor (c) is **added**
   when it holds text of a block that is not kept, also when it is the pair
   of a resegmented passage; one that holds kept blocks only brings nothing
   new and gets no result of its own.
2. For each currently valid use of an unchanged passage, add a use of the new
   passage with the same mode and quote (**carried**). It is an ordinary use
   row, with the id it would have had if registered directly; the old use's
   state becomes `carried`. When the item's use of the new passage exists
   already and is invalid, the old use is not carried: it becomes suspect and
   is listed for review with that reason. Relation evidence passages and citing passages
   that are unchanged are re-pointed to their pair in the new edition (a
   change; the old value stays in history). A citing passage, and the
   `from_passage` of a `cites` relation, is re-pointed only when its pair is
   not in the reference list (section 3 wants the citing passage in the
   body); otherwise it stays and the relation is listed for review with that
   reason. A `resegmented` passage is
   treated as an unchanged one in this step. From a passage `resegmented
   across` nothing is carried and nothing re-pointed, because no one passage
   holds what was used: its valid uses become suspect and its relations are
   listed for review, each with the reason that the text is unchanged and now
   lies across the passages named.
3. Set currently valid uses of changed or removed passages **suspect**. Only
   uses that are valid at this moment are processed, so replacing an edition
   that was itself a replacement leaves earlier history untouched.
4. Item states follow from section 3: the items of those uses become suspect,
   uses of those items become suspect, and so on to any depth. When a suspect
   use gets the verdict `valid`, its item may return to ok, and uses of that
   item that were suspect only for this reason return to valid: the spread
   stops there.
5. Run `impact` on the old edition and add to the list: relations whose
   evidence passage is changed or removed (state them for review; they are not
   rejected automatically); `cites` relations with a citing passage changed
   or removed (when the citing work is replaced) or pinned to the old edition
   or `dynamic`; other forms of the same work (confirmed, and candidates named
   as not confirmed). A relation whose evidence was
   re-pointed is still listed.
6. List **added** passages as "new to read", with them every new passage
   paired as changed that holds more blocks that are not kept than the old
   passage paired with it (something was added beside the change), and every item with
   `asserts_absence` about this work as "ask again".
7. Set the old edition `superseded` and the new one `current`. Nothing of the
   old edition is removed: `items --as-of OLD` gives the items and uses as
   they were valid before the replacement (the uses carried since among them).

The two editions must belong to the same work; otherwise the command is
refused. `change_kind` is `textual` when no passage is changed, removed or
added (every old passage is unchanged or resegmented, across or not) and
`substantive` otherwise; a `--change` that says otherwise is reported and the
finding holds.

## 8. What the ledger cannot know

Dependencies that were never recorded; statements written from the model's own
knowledge without a passage (visible only as `unsupported` or as unregistered
output); whether a change matters (it lists, a reader judges); meaning that
changed although the text did not, unless a `context` use was recorded;
which of two identical passages was removed (both are looked at), and
whether equal text that stands beside a kept block is the text that stood
there before or an equal text from elsewhere; a line break that moved from
after an indented line to before the next unindented one (section 4 joins
them, so code changed only in that way reads as unchanged); a reference entry
that now names another work while the citing passage kept its words (run
`scan refs` again after replacing a citing work); new text
that stands in a passage paired as changed beside as many changed blocks as
the old passage had (it is in the pairing list, not under "new to read").

## 9. Known-answer test

A made-up pile, built by the test itself, with these parts:

- **A1**: a paper, eight passages. **A-pre**: the same study as a preprint,
  different wording in most passages, one passage identical to A1's.
  **B**: a paper whose body says "… reaches 71% [2]" and whose reference list
  entry [2] names A's title. **T**: a tool document, three passages.
- All works are registered with work ids given by the test (`A`, `B`, `T`;
  A-pre under its own work id `APRE`).
- Items: **C1** quotes A1 passage 3; **C2** quotes A1 passage 5; **CT** quotes
  T passage 1; **S** (summary) uses item C1 and item CT; **L** (list field,
  A's title) with evidence A1 passage 1; **N** (answer, "A reports nothing on
  X", recorded with `--absence-about A` and no use); **U** recorded with
  `--unsupported`.
- After `scan refs` and `scan overlaps`: a `cites` candidate from B (the body
  passage with "[2]") to A, pinned `dynamic`; a `same_work_other_form`
  candidate between A-pre and A with a proposed passage pair. Both are then
  confirmed with evidence.
- **A2**: passage 3 changed (71% becomes 64%), passage 5 reflowed (line breaks
  and blanks only), passage 7 removed, one new passage that mentions X.

Expected after `replace A2 --supersedes A1`:

| What | Expected |
|---|---|
| Suspect uses | set suspect by the replacement itself: exactly C1's use of A1 passage 3; by the spread: S's use of C1 |
| Suspect items | exactly C1 and S |
| Carried uses | C2 (passage 5) and L (passage 1), pointing at A2 passages; their A1 uses become `carried` |
| Untouched | CT, T's uses |
| Relations for review | the `cites` relation from B (dynamic pin); the same-work relation with A-pre (other form of a replaced work), its evidence in A1 passage 1 re-pointed to A2 passage 1 |
| New to read | exactly the one added passage |
| Ask again | exactly N |
| `items --as-of A1`, asked after everything below | C1, C2, S, L, N, CT, all ok, with their original uses only, as valid; U apart |
| `impact A1` before the replacement | C1, C2, S (through C1), L, N, the two relations, and U counted apart as unsupported |
| After C1's suspect use is reviewed `invalid` | C1 is invalid (no valid use left); S stays suspect |
| Then: a new item C1b quoting A2's changed passage; `add-use S --use item:C1b:paraphrase`; S's use of C1 reviewed `revised --replaced-by` that new use | S is ok; no suspect item or use is left; C1 stays invalid and readable; the verdicts are in `verdict`; nothing was deleted |
| A reflowed edition A1w replacing A1, in a separate store built as before | A1w is an edition of its own ("same text, other formatting"); no suspect use or item; every use carried; `change_kind` textual |
| Rebuild check | a fresh store given A2, A-pre, B, T, the items C1b, C2, CT, S (using C1b and CT), L, N, U and the same confirmed relations has exactly the same rows, compared without times and event numbers, for: items that are ok or unsupported, their valid uses, and confirmed relations, as the replaced and reviewed store has, with nothing repaired by hand |
| Refusals | `add-item` with neither `--use` nor `--absence-about`; a quote not in its passage; confirming `same_work_other_form` without two passages; `review` with two ids; `replace` across two works; two different items giving the same id |
| From the end state above, A3 replaces A2, changing passage 3 again; passage 5 unchanged | set suspect by the replacement: exactly C1b's use; by the spread: S's use of C1b; C2's and L's uses carried again, their A2 uses `carried`; `items --as-of A2` gives the state after the A2 reviews and before A3; `items --as-of A1` still gives the original |
| A store built as the main scenario but with C1 a paraphrase of A1 passage 3; after A2, C1's suspect use reviewed `valid` | C1 has a valid use of A2 passage 3, its A1 use is `carried`, C1 and S are ok; then A3 changes passage 3 again: C1's A2 use is suspect, C1 and S suspect |
| An item whose only support is carried from A1 to A2; A3 changes that passage; the A2 use reviewed `invalid` | the item is invalid |
| B cites A from two body passages; a new edition of B changes only the second | the relation is listed for review; the first citing passage is carried to the new edition of B |
| In separate stores built as before, each with a use that rests on the passage named, a new edition of A that: (i) inserts a paragraph of 100 characters before a passage, so that it is joined to it | the old passage is `resegmented`, its uses carried to the new passage that holds it, relation evidence in it re-pointed; that new passage is new to read; no suspect use or item; `change_kind` substantive |
| (ii) removes a paragraph of 300 characters that stood between a short paragraph and the next passage | the next passage is `resegmented` and its uses carried; the passage that held the removed paragraph is changed or removed and its uses suspect |
| (iii) inserts a paragraph between a heading and the paragraph it was joined to | that old passage is not resegmented: it is scored under (c) and its uses are suspect; the passage holding the inserted paragraph is new to read |
| (iv) has every line break moved, where A1 and the new edition are each one page without empty lines and without indentation, of the same flow text | every old passage is unchanged, `resegmented` or `resegmented across`; nothing is changed, removed or added; `change_kind` textual; uses of the first two kinds carried; uses and relation evidence of the third suspect or listed for review with the reason and the passages named, and `review --verdict valid` then carries such a use to the pair only when a quote is found there |
| (v) changes `12` at the end of a block to `120`; (vi) drops the second of two equal short blocks that stood on different pages, each joined to another neighbour, the first page unchanged; (vii) indents one line of an otherwise equal block | in none of the three is the block kept: the passage that held it is scored under (c) and its uses are suspect; in (vi) the first page is unchanged |
| (ix) removes a one-block page whose text also ends the only block of the next page, and cuts that next block so that the equal text is a passage of its own; the same with the next page's block beginning with indentation | the removed passage is not paired under (a) with the equal one (the two do not hold the same text of the same kept block): it is scored under (c) and its uses, relation evidence and citing passages are suspect or listed; `change_kind` substantive |
| (x) drops the first of two identical one-block pages | neither is paired under (a): both are scored under (c), one pairs as changed with a score of 1, the other is removed, and the uses of both are suspect |
| (xi) keeps a block of code with its indentation and moves the passage boundary before it | the block is kept (equal as normalised text) and the passage is resegmented |
| A new edition of B puts a heading `References` before the unchanged body passage that cites A | the citing passage and the relation's `from_passage` are not re-pointed; the relation is listed for review with the reason that the pair is in the reference list |
| A relation with evidence in a passage that a first replacement leaves `resegmented across` and a second replacement removes; the relation reviewed `valid` between the two | `review` without `--verdict` after the second replacement is refused: what the verdict saw is not what is there now |
| (viii) puts on one page an unchanged short paragraph that stood alone, a new short paragraph, and a long paragraph with one character changed that no item uses | the new passage is paired as changed and is also listed as new to read |
| `ingest --check` of A2, of a copy of A1 under another header with page marks and line breaks moved, and of a paper the store does not hold, on a store whose stale flag is set | nothing is registered and no file changes (store, exports and lock byte for byte); the stale warning is printed; for A2: candidate work A with the passages the other side does not hold; for the copy: candidate work A, shares near 1 both ways, the same version named; for the third: no candidate; a following `ingest` prints the same ids |
| The copy ingested as its own work and joined to A by a confirmed `same_work_other_form` relation; an item with a valid quote from each | `editions` shows the two records as one work with the relation; `audit` names that item; no `work_id` has two current editions; `replace` of the copy's edition by A2 is refused (two work ids); then A2 replaces A1: the relation is listed for review |
| The copy ingested with `--work A` and not used in a replacement | `audit` lists A as holding more than one current edition |
| The main scenario's items recorded through one `add-items` file, S's uses pointing at the `ref`s of C1 and CT | exactly the same ids, rows and states as recording them one by one; a file with one bad line (a quote not in its passage) writes nothing and lists that line |

## 10. The replacement test with an agent (shape only; fixed later)

A product that holds the ledger is given a new edition of one built source,
made by changing a few passages so that the answer to a known question
changes, reflowing others, and adding a section; the changes are sealed. A
fresh agent is asked to bring the product up to date and report what it looked
at again. Graded on: everything that had to be flagged was flagged; nothing
unchanged was flagged; and, by opening the saved product independently of the
agent's report, the changed question is answered from the new edition with the
right passage and the old answer is still given as of the old edition.
