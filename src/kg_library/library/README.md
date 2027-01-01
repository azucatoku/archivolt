# A library of papers and tool documents, for use while working on a project

{WORKS} works, as text, with a record of which passage says what. {CARDS} have a card with their main points; {NO_CARD} have none.
A work without a card is found by the search like the others. What they are about, and what has to be known of just this library: `ABOUT.md`, where there is one.

Made {MADE} from the working store ({STATE}).

**Where there is the command `kg`, go by the page that it prints**, also to write down a use or to take in a text. This page is for a copy that is used by itself.

Needs only Python 3.9 or newer with SQLite's full-text search FTS5, as usual builds have. On Linux and macOS the
command is `python3`. Run the commands from this folder.

| What | Where |
|---|---|
| Every work: title, version, authors, file, card or not, what it is | `LIST.tsv` (large: search it, do not read it whole) |
| How many works each tool has | `GROUPS.tsv` |
| Cards | `cards/W….md` |
| The original of every text (PDF, captured page, source file), with its URL | `ledger/originals.tsv`; `original` in `LIST.tsv` |
| Pages with tables and formulas, rows and columns in order, as they read from their pictures; not of every paper | `tables/W….md` |
| The texts, unchanged; the file name starts with the work id | `texts/papers/`, `texts/tools/<tool>/` |
| The ledger: passages, what rests on what | `ledger/` (its full page: `ledger/README.md`) |

Ids: work `W…`, edition (one version of a work) `E…`, passage `E…#n`, recorded statement `I…`, the place of a card's statement `W…/points/3`, use (one statement
resting on one passage or statement) `U…`, relation between two works `R…`. Put ids with `#` in quotes.

## Whose copy this is

This folder is replaced whole when a newer library is made; new sources for good are added where it is made (the
working store), not here. A project takes **its own copy** of the folder and keeps what it states in its own
`notes/used.jsonl` (below). When a newer library comes, the project takes a new copy, puts its `notes/` and
`texts/added/` into it, takes in the added texts again and adds the whole `notes/used.jsonl` in one call: ids are made
from content, so the same statements get the same ids. A line that rests on an edition replaced meanwhile is still
recorded, and the command says so. A card statement that was corrected meanwhile has a new item id, so a line that
names the old one (`item:I…`) is refused: put in the new id from the card's page, or rest the line on the passage.

## Find

    python lib.py find entity resolution evaluation        works by their title, passages, pages with tables and card statements that hold the words
    python lib.py find "blank node*" SHACL --work W…       within one work; * = any ending; quotes = a phrase
    python lib.py find competency "question*" --phrase     all as one phrase (a phrase alone needs this)
    python lib.py read "E…#12" --around 1                  the passage with its neighbours, its source and version
    python lib.py read W… W…/points/3 "E…#12"              any number of ids: a card in short, a statement with its passages, a passage
    python lib.py about W…                                 what the cards of other works say about this work

Each part of what `find` shows says how many there are and how many of them are shown; `--limit N` shows more. Try other words and spellings: the search matches words, not meanings, in the language of the texts.
Words that a hyphen parts at the end of a line are found too; the passages where that is so come after the others. Then
open the work's card for its main points: `read W…` shows it without the quotations, which `cards/W….md` has. No card: read the file, or its first passages
(`python ledger/ledger.py passages E… --first 5`).
`about` knows only the names that somebody confirmed to be this work: nothing found does not mean that nobody speaks of it.
Look for the work's name with `find` as well.

## What these commands do not do

They find and show words, no more. They do not say what matters for your question, what is missing, or whether a passage was copied without fault. That is for you, who read it, to notice: nothing
found does not mean that there is nothing, and what looks odd is checked against the original.

## The original

The texts were taken out of PDFs and web pages; tables, figures and formulas were partly lost on the way. Where pages with tables
and formulas were read again from their pictures, by two models apart, `read` prints the page beside its passage, `find` has a section for the lines that hold the words, and
`tables/W….md` has all such pages of a paper. A line with [?] could not be read, and the page is called not confirmed.
Such a page is no passage: a use rests on the passage that has its words. **Without one, open the
original for a table, a figure, a formula, a number out of a table, or a spot that reads oddly or doubtful.** `read`
prints where it is: for a paper `original of E…#n: <PDF>, page N`, the page of the passage in the PDF; for a tool document the
captured page or file, its URL, and the day it was captured (the web may have changed since). Of a captured page, the
`.html` beside the `.txt` shows tables and figures.

The path starts at the **records folder**, which is not in the library: `records`, beside the `store` from which
it was made. `ledger/originals.tsv` has also SHA-256, year, venue, DOI, and in `how` how sure the
original is; `not known` means that none is sure.

## Check before you rely on it

1. Open the passage and answer from the passage, not from the card. A card statement names the passages it rests on;
   `reported from: X` means that the work only tells what X says or found.
2. Say where it comes from: title, version as in `LIST.tsv` (if it says `not confirmed` or `none printed`, say so),
   and the passage id with its words. `read` says when a later version of the work is here as a work of its own
   (`later_version` in `LIST.tsv`).
3. If works disagree, give each with its source. Nothing here lists the disagreements for you; search for them.
4. If you do not find it, search the texts again with other words before you say the material does not hold it.

## Record what you relied on

Make the folder `notes/` first. Write one line per new statement of your work into `notes/new.jsonl`, add them in one
call, then move the lines to the end of `notes/used.jsonl`, which holds all you ever recorded (a line that is recorded
already is refused):

    {"kind": "claim", "text": "what you state", "file": "notes/report.md", "uses": ["passage:E…#12:quote:the exact words", "item:I…:paraphrase"]}

    python ledger/ledger.py add-items --from notes/new.jsonl

`file` is where your statement stands, as a path inside this folder. A use is a `quote`, a `paraphrase` or `context`.
Copy a quote from the passage or from the card; one that the card marks `(JSON)` keeps its `\n` and blanks as they
stand there. A quote that is not in the passage is refused, and then nothing of the call is recorded. Check the lines
first: a recorded statement cannot be taken out again.

`python lib.py used` lists what you recorded and whether it still stands (`suspect`: a source was replaced, look
again; `REPLACED EDITION`: it rests on an old version; `EARLIER COPY`: on the same source before our text of it was mended). `python ledger/ledger.py impact W…` lists all that rests on a
work (`item_kind=card` is a card's statement; `show I…` prints one).

## Add or replace material in a project's copy (UTF-8 text files)

Make the folder `texts/added/` and put the file there. **First look whether it is a new version of a work that is
here**: search its title in `LIST.tsv`, or run `python ledger/ledger.py ingest --check texts/added/new.txt`. A file
taken in as a new work cannot be made a version of another work later. Never write over a file that was taken in.

- New work: `python ledger/ledger.py ingest texts/added/new.txt --kind paper` (or `tool_doc`).
- New version: `python ledger/ledger.py ingest texts/added/new.txt --work W…`, then
  `python ledger/ledger.py replace E-new --supersedes E-old`. It prints every recorded statement to look at again;
  settle each with `python ledger/ledger.py review U… --verdict valid --by NAME`, or `invalid`, or `revised`, which also
  needs `--replaced-by U…`, a new use of the same statement (see `ledger/README.md`).
- Then title, authors and version, each with the passage that shows it (`works set`, `editions set` with `--from`; see
  `ledger/README.md`), and `python lib.py write-list` to write `LIST.tsv` again.

The card of a replaced work stays as it was, and `LIST.tsv` marks it `of a replaced edition`.

## What to know

- Cards hold main points only, and they were written by a reading model. A program checked their quotations and numbers; what it cannot see
  is a condition that was left out.
- Which works cite, repeat or are another form of each other was decided by a model from the passages. **Not every
  citation between the works here is recorded**: that a relation is missing says nothing.
- The ledger cannot delete or move anything, and one writing command runs at a time. `ledger/export/` (the store as
  plain lines) is not in a new library; the first writing command makes it, which takes longer once.
- Do not run `ledger.py items`: with this many statements it takes hours. Use `lib.py used` and `ledger.py show`.
  `ledger.py editions` prints all works; use `LIST.tsv`.
- `ledger.py audit` may count `items_not_in_their_file`: values of the list from the making. They are expected.
- "Half written" after a command was killed: `python ledger/ledger.py export` puts the store back to its last whole
  state.
