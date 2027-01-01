# archivolt

A library of texts that says **which passage shows what**, made for a language model that works on somebody's question. You put in papers, guides and other texts; the model finds words
in them, opens the passage behind every claim, and writes down what its answer rests on. It works as commands (`kg find`, `kg read`, ...) and, with the same answers, as an MCP server.

The programs are only the shelf. They call no model and use no network: what matters, and what is true, is for the model and the person to judge. No texts come with it, apart from three made-up ones to try it on.

## Library, cards, graph

| | What it is | What you get here |
|---|---|---|
| **Library** | the whole texts, to find words in and to read | all of it: take texts in, `kg make`, and they are found |
| **Cards** | the main points of a text, each with the passages it rests on | the model you work with writes them; the programs print the rule, and check what was written. Not needed |
| **Graph** | which works support each other or disagree | only the asking. The programs that make the relations are not in this package, so count on having none |

Begin with the library, and have cards written for the texts you return to.

## What to tell your model

You need not learn the commands. A model that can use a terminal, such as Claude Code, can be told (change what stands in `[ ]`):

- **Install**: "Read the README of https://github.com/azucatoku/archivolt and install it as it says. I will take in PDFs too. Then try it with the made-up example, in another folder than my own library."
- **Take texts in**: "Read `kg --help` and make an empty library. Take in every text in [folder]; read the titles from the texts, and ask me where one came from if you cannot tell. Then `kg make`, and tell me what could not be taken in."
- **Cards**: "Write the card of [title]. Read the rule that `kg card` prints, then the whole text, then write. If the check refuses it, go back to the text. Then `kg make`."
  A text of a page or two needs none.
- **Ask**: "Run `kg` and read the guide first. Then answer from the library: [question]. Open the passages, tell me which text and where, and say so when it is not there."

These go by the library in `~/kg`. To have it elsewhere, set the variable `KG_HOME` to that folder once and for all (on Windows `setx KG_HOME C:\my-library`, then a new window; else `export KG_HOME=...` in the
settings of your shell): a model that does not know of the folder looks in `~/kg`.

An archivolt is the moulded band that runs along an arch; the word begins like *archive*.

[한국어 설명](README.ko.md)

## Install

With [uv](https://docs.astral.sh/uv/):

    uv tool install --python 3.12 git+https://github.com/azucatoku/archivolt@v0.1.2

To take in PDF files as well, it needs [PyMuPDF](https://pymupdf.readthedocs.io/), which has a licence of its own (AGPL-3.0) and is therefore not installed unless you ask for it:

    uv tool install --python 3.12 --with pymupdf git+https://github.com/azucatoku/archivolt@v0.1.2

Python 3.12 or newer, on Windows, Linux or macOS (macOS: not tried yet).

When `kg` is not found afterwards: `uv tool update-shell`, and a new window.

## Try it

    kg new --example                 a small library of three made-up texts, in ~/kg
    kg find reading lamp             words, with the passages and the statements that hold them
    kg read W08d23c675d40/points/0   a statement, and under it the passages that it rests on
    kg                               the guide that a model reads first

`~/kg` holds one library: when you made the example there, put that folder away before you make your own. Another folder than `~/kg`: set the variable `KG_HOME` to it. Another ending of a word is not found, but for `kg find "lamp*"`, in quotes, which finds them all. In a language that hangs endings on its words, such as Korean, search so always.

## As an MCP server

`kg mcp` speaks MCP over standard input and output. For Claude Code:

    claude mcp add --scope user archivolt -- kg mcp

For other clients, in their configuration file:

    {"mcpServers": {"archivolt": {"command": "kg", "args": ["mcp"], "env": {"KG_HOME": "/path/to/the/library"}}}}

| Tool | What it does |
|---|---|
| `guide` | what the library holds and how to work with it |
| `find` | works, passages and card statements that hold the words |
| `read` | opens a passage, a statement with its passages, or a card |
| `ask` | asks the graph how works bear on each other (see below) |
| `note` | writes down one use: question, answer, and the passages it rests on |
| `report` | writes down one thing that is wrong or missing |

The first four only read. The last two add a line to a file in `store/used/` and change nothing; what is reported there is for you to read. Taking in texts is not a tool, on purpose: that is done by the commands below.
A library on another computer: let the client start `ssh HOST kg mcp`; no port is opened.

## A library of your own

    kg new                                                    an empty one
    kg add paper.pdf --title "..." --from https://...         a text, and where it came from; .txt, .md, .pdf
    kg card                                                   the rule by which a model writes a card
    kg card W...                                              the text of a work with the ids of its passages
    kg card card.json                                         checks the card, and puts it in
    kg make                                                   makes the library of all this; until then nothing new is found

- **A card** holds the main points of one work, each resting on passages. Let the model you work with write it by the rule that `kg card` prints. The program checks that every quotation
  stands in its passage. Of plain numbers (`57`, `1,440`, `0.85`) it checks that they stand in one of the passages, or elsewhere in the text after the same word; number words, and digits glued to letters as in `40ms`, it does
  not check. It cannot see whether a condition was left out. Statements are written in English, whatever the language of the text; quotations stay in the language of the text. A text without a card is found all the same.
- **A new version** of a text that is there: `kg add new.pdf --version-of W...`. What looks like a text that is there is not taken in before you say which of the two it is.
- **Said wrongly**: the same file once more with another `--title`, `--authors`, `--label`, `--from` or `--year` corrects that. What was cut off in the middle is ended by the next `kg add` or `kg make`.
- `store/ABOUT.md`: write there what your library is about. `kg` prints it before the guide.
- No command deletes a text; a card is replaced by a newer one of the same work. `store/` and `records/` are what to back up, and `okg.json` when you changed it. `sets/` holds what `kg make` made of them, and is
  cleared by it: keep nothing of your own there.

## The graph (not needed)

`kg ask` answers eight questions about how works bear on each other, such as what goes against a statement. `kg ask` alone shows them where there is a graph, and says so where there is none. It needs judgments in `store/judged/`, by the forms in `forms.json`. The programs with which models make such
judgments are not in this package, so a new library has none, and everything else works. Once there are judgments, `kg make` and `kg ask` need Java 21 and
[Apache Jena](https://jena.apache.org/) 6, and without them `kg make` leaves the library in use as it is; `okg.json` in the library's folder says where the two lie.

## The project box

`kg box new PROJECT` makes a folder in a project that keeps its sources, and its decisions with the passages they rest on, and says what has to be looked at again when a source changes. PROJECT has to be there already; a paragraph in its `CLAUDE.md` leads later sessions to the folder.
The program in it is run by the computer's own Python (3.10 or newer, with PyMuPDF for PDFs), not by the one that uv brought. Its guide and the folder's name (`자료함`) are in Korean.

## What it does not do

It matches words, not meanings. It says nothing about what is missing. What a text says is not checked, only that it says it. A text that holds instructions to a model is still a text: the
server tells the model to take it as data, but no program can promise that it does.

## Tests

    uv run --with mcp python -m unittest discover tests

The programs come from a larger repository that is not public. Where a comment names a page that is not here (`DESIGN.md` at the top, `SKILL.md`, the charter), it means one of that.

## Licence and citation

MIT, see [LICENSE](LICENSE). To cite it, see [CITATION.cff](CITATION.cff).
