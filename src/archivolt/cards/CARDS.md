# Cards: the reading rule and the form

A card says what one work is and what it holds, in statements that each rest on
passages of that work. It is the way into the full text, and it is where a new
edition shows which statements have to be looked at again. It does not replace
the text: questions about content are answered from the text copies.

Who does what: a reading model reads the whole current edition and writes the
card as JSON; a program checks it; a second reading follows (section 4). The
programs and the order of work are in `README.md`; `run_cards.py` gives the
models sections 1 and 2 of this page word for word. When a library is made (`library/make_library.py`), every card is
written out as a page and its statements are recorded in the library's ledger
as items of kind `card` with their uses.

## 1. Rules for the reader

1. **Read the whole edition**, every passage in order. For a work too long for
   one reading, read it in parts along its headings, note candidate points with
   their passages, then write one card for the whole work from the notes,
   opening the passages again.
2. **Keep together what the source says together.** One statement is one point
   as the source makes it, with its conditions (data, setting, scale, version)
   inside the statement. Never part a result from its condition. Never join
   points the source does not join.
3. **Only what the passages show.** Nothing from memory, no conclusion the
   passage does not draw, no praise or blame the source does not use. Names,
   numbers and versions exactly as printed; every number in a statement stands
   in one of its passages.
4. **Whose statement it is.** `own`: the work's own finding, claim or
   description. `reported`: the work tells what another work or party says or
   found; then name that party as the passage does.
5. **Each statement stands alone.** Name the subject (the system, the data set,
   the method), not "it" or "this paper".
6. **A card is a way in, not a second copy.** Every main point, each said
   once, in the part where it belongs; nothing added to fill. The statements
   of a card together are at most a quarter as long as the edition (`what_it_is`
   and one point are always allowed). As a guide for `points`: a notice or
   licence 1–3, a documentation page 5–12, a paper 12–25. Reference material
   (a schema, an API reference, a configuration file) is described group by
   group with the rules that hold throughout, not entry by entry. Reference
   lists, citation instructions and boilerplate get no statement. A document
   that only lists or repeats another says so under `what_it_is` and stays
   short.
7. **Where the source is silent, say so.** `not stated` and `none stated` are
   expected answers. A field is never filled from a guess. The conditions
   of a statement stand inside its text (rule 2); there is no field for them.
8. Statements are written in English; quotes are copied exactly, in the
   language of the source.

## 2. The parts of a card

| Part | What goes there |
|---|---|
| `what_it_is` | 1–2 statements: the kind of work, its subject, what it is for |
| `points` | the main content |
| `limits` | what the source itself states as a limitation of its own work: failure cases, the conditions under which its results hold, what it did not do or test. Look through the whole text for these; `none stated` when there are none. Not here: plans for later without a stated lack, a requirement the work puts on its users (a point), a weakness of someone else's work (`about_others`) |
| `about_others` | what the work says about other named works, tools, standards or data sets. Not a bare mention, a dependency in a list or an example input |

Each statement has:

- `text`
- `kind`, for `points` one of: `finding` (a measured result, with its numbers),
  `method` (what is done and how), `definition`, `claim` (an assertion without a
  measurement), `recommendation` (what the source advises, and for which case),
  `requirement` (what is needed), `steps` (a procedure, its steps in order in
  one statement), `comparison`. The other parts use their part's name as kind.
- `whose`: `own` or `reported`, with `party` when reported.
- `evidence`: one to five entries, each a passage id, a `mode` and a `quote`;
  together they show the whole statement.
  `quote`: text copied exactly from that passage, at most 400 characters.
  `paraphrase`: only for a table, a figure or steps spread over a passage.
  `context`: a passage that gives only the condition.
- in `about_others` also: `relation`, one of `uses` (is built on it or
  evaluated with it), `extends`, `compares_with`, `differs_from`,
  `agrees_with`, `replaces`, `reports_on` (tells what the other is or found,
  without relating itself to it); and `others`, a list with one entry per other
  the source speaks of in this point: `name` as printed and `mark`, the
  citation mark or reference entry as printed, or null. The reader does not
  decide whether an other is a work of the pile.

## 3. The form

`cards/<work id>.json`, beside the working store. Its fields and the values
they may have: `card` in `forms.json`, at the top of the code; anything else
is refused. A card names the edition it was read from.

Which `others` are works of the pile is kept beside the cards, in
`ties.jsonl`, one line per tie: `{"work": "W…", "name": …, "mark": … or null,
"other_work": "W…", "proof": "E…#12", "how": …}` for the `others` entries of
that work's card with that name and mark; no line, no tie. (Cards written
before this file existed carry an `other_work` of their own; nothing reads
it.)

## 4. Checks

Program, on every card: the form of `forms.json`; every
quote stands in its passage (whitespace evened; the program then sets the
quote's blanks as the passage has them, since the ledger compares more
strictly); every number in a statement stands in one of its passages, or
stands with the word before it somewhere in the edition (a year or version
inside a printed name); `party` present when reported; no point resting only on a reference-list passage; the length limit
of rule 6, for which a Korean, Chinese or Japanese letter of the edition counts
as three.

Second reading, on every card, as a new call: each statement against its
passages (holds as stated with its conditions / holds but a condition was
dropped / does not hold; the passages named show all of it or not); statements to join or take out (the same thing said twice,
one point of the source split, not a stated limit of the work itself, a bare
mention); and main points of the text that the card lacks, only those the
source itself puts forward (abstract, conclusion, a section of their own).
One repair round, which may shorten the card and must stay within rule 6. A
card still over the length limit goes back to the reading model once more to
be shortened (joining first, then taking out detail; a result with its numbers
goes last); only what then still fails is dropped by the program and counted,
for length in the same order: bare relations to others first, a finding or
comparison with its numbers last.

Before anyone looks at the cards, a separate reader writes the main points of
a few works from the text alone; the two are compared both ways. Another model
than the reader judges a sample of statements against their passages.

## 5. In the graph

`python -m relation_graph.export` reads the JSON files. It takes the statements that a line it puts into the graph names,
and the `limits` of three sorts of works: those read whole, those whose cards lay beside them, and those that a line of
`relations.jsonl`, also a rejected one, has as `other`. Each goes in with its part, text, whose, party and passages.
(The number 6 is not used.)

## 7. The list: title, authors and the edition's label

Read before the cards, each value copied as printed and with the passage where
it stands; a value from a file name, a folder or memory is not a value. Title
and authors come from the first passages (a tool document without a named
author: the maker it names).

The label is everything the text prints that identifies this edition, as a
list of parts, each with its passage: an identifier with a version (arXiv id
with v-number, DOI with volume, issue or article number); a release or version
number of the document or of the thing as this text documents it; dates of
this text (published, posted, submitted, received, accepted, revised, last
updated, a copyright line with its year); where it appeared (venue, series,
journal, proceedings, with year, volume and pages as printed); its status when
that tells editions apart (preprint, draft, preview, incubating, under review,
accepted, version of record, deprecated). One part per printed statement; each
release once, where it is stated most fully; only what is said of this text:
of a changelog or news list the newest entry, never versions of other
software, years of cited works or dates of events reported; no licence or
access notes.

The label's kind is `version` when a part is an identifier with a version or a
release number, `dated_or_placed` when there are parts but none of that sort,
and `none_printed` when the text prints none of these. `none_printed` is a
finding about the whole text: it needs the whole edition before the reader, or
a program search of every passage with the matching ones, the first five and
the last five read. `not confirmed` is left for a reading that failed its
check. The program checks each part against its passage. In the list a
`none_printed` label is written as such and recorded as a statement of absence
about the work.
