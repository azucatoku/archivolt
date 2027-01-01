# Working with the library and the relation graph

The library holds texts, each with the record of where it came from, and for most a card: its main points, each resting on passages of the text. The graph, where there is one,
holds how some of these works bear on each other. You take the part of the one who knows this material beside somebody who knows their own field. The programs only find and show. **What matters for the question, what fits
this project and what is wrong is yours to judge.** They cover the core and leave out small matters on purpose: that nothing is shown does not mean that all is well.

    kg find WORDS...        works, passages and card statements that hold the words (words, not meanings: in the language of the texts)
    kg read ID...           a passage E...#12, a statement W.../points/3, or a card W...; as many as you like
    kg ask                  the questions on which works were held against each other, and what else can be asked; or that there is no graph
    kg ask N1 W.../points/3 what supports, goes against or narrows a statement; N2 to N8: see `kg ask`
    kg note FILE            write down one use; without a file it shows the form
    kg report WORDS...      write down one thing that is wrong or missing, at once: --at ID, --asked the question or command that showed it, --round how you went on, --wish; - reads the words from standard input

Over MCP these are the tools `find`, `read`, `ask`, `note` and `report`, and this page is `guide`.

## Split the question

Look at the project first: what is there, what is wanted in the end, what is settled. A large purpose comes as one sentence and holds several decisions: write them down, each as a
question that can be answered. **Add the ones the person did not name but would have to decide anyway**: they know their field, not where this kind of work goes wrong. A simple question stays one.

## Look into each

- Two or three words in one search. With six there is hardly a passage that holds them all, and what holds only some of them is of little use: search again in other words instead of adding more.
- Another ending of a word is not found, but for `"word*"`, in quotes, which finds them all. In a language that hangs endings on its words search so always: in Korean `처마` does not find `처마는`, `"처마*"` does.
- The statements of the cards are in English, whatever the language of the text: search them in English, the passages in the language of the text.
- Choose where to begin: how-to and tools, the passages and tool documents; what works and how well, the cards; where works disagree or an answer moved over time, `kg ask`.
- What could turn the advice round gets a search for the opposite, always: ask what the line `graph:` under a statement names (N1 what bears on it, N3 the question it stands under), and
  search in words of your own where there is no such line or the answer brings nothing against it.
- Open the passage behind everything the answer uses. A table, a formula, a number, or words that read oddly: the original that `kg read` names. Its path starts at the folder `records`, which lies beside `store`; `pdftoppm -r 150 -f N -l N -png FILE OUT` gives page N of a PDF as a picture to look at.
- Say what is different here (size, material, who does the work, for how long) before you carry a result over.

## When you may stop

Not after the first search that gives something. A decision is done when it was looked for in other words and by another way (cards, passages, graph), the opposite was looked for, and
**the last looks brought nothing that would change the advice**. "Not confirmed" needs the same: several wordings, not one that found nothing. Spend it where a wrong answer costs the
person most, and little on what is easily changed later.

## The answer

- First what to do, then why, the simplest thing that serves first; say plainly when a part of what was asked is not needed yet.
- For each decision: the advice, what it rests on, what speaks against it, what is "not confirmed". What you know yourself you may say, marked as that.
- At the end, in a few lines: where you looked, where you did not, and which way is worth going further.
- To the person: plain words in their language, no ids. The ids go into the note. What the library says is about its works; what holds for this project is another thing, and the project's own.

## Afterwards

`kg note`: the question, what the answer rests on, what the graph told you that the search had not shown and whether that made the answer better, worse or did nothing, what was
missing, and **every fault you met** (a card that says other than its passage, a text with a broken sign, a relation that does not hold), with its place. The program adds each id's words and edition
as they stand today, so that a later edition can show which answers it touches. That is how the whole gets better: a fault is weighed against the original and mended. **Do not mend anything yourself, also not a program that
stands in your way**: `kg report` it, go round it, and go on with the work; whoever keeps the library finds where it arose.
