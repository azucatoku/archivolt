# archivolt

A library of texts that says **which passage shows what**, made for a language model that works on somebody's question. You put in papers, guides and other texts; the model finds words
in them, opens the passage behind every claim, and writes down what its answer rests on. It works as commands (`kg find`, `kg read`, ...) and, with the same answers, as an MCP server.

The programs are only the shelf. They call no model and use no network: what matters, and what is true, is for the model and the person to judge. No texts come with it, apart from three made-up ones to try it on.

An archivolt is the moulded band that runs along an arch; the word begins like *archive*.

[한국어 설명](README.ko.md)

## Install

With [uv](https://docs.astral.sh/uv/):

    uv tool install --python 3.12 git+https://github.com/azucatoku/archivolt@v0.1.1

To take in PDF files as well, it needs [PyMuPDF](https://pymupdf.readthedocs.io/), which has a licence of its own (AGPL-3.0) and is therefore not installed unless you ask for it:

    uv tool install --python 3.12 --with pymupdf git+https://github.com/azucatoku/archivolt@v0.1.1

Python 3.12 or newer, on Windows, Linux or macOS (macOS: not tried yet).

## Try it

    kg new --example                 a small library of three made-up texts, in ~/kg
    kg find reading lamp             words, with the passages and the statements that hold them
    kg read W08d23c675d40/points/0   a statement, and under it the passages that it rests on
    kg                               the guide that a model reads first

Another folder than `~/kg`: set the variable `KG_HOME` to it.

## As an MCP server

`kg mcp` speaks MCP over standard input and output. For Claude Code:

    claude mcp add archivolt -- kg mcp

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
  not check. It cannot see whether a condition was left out. A text without a card is found all the same.
- **A new version** of a text that is there: `kg add new.pdf --version-of W...`. What looks like a text that is there is not taken in before you say which of the two it is.
- **Said wrongly**: the same file once more with another `--title`, `--authors`, `--label`, `--from` or `--year` corrects that. What was cut off in the middle is ended by the next `kg add` or `kg make`.
- `store/ABOUT.md`: write there what your library is about. `kg` prints it before the guide.
- No command deletes a text; a card is replaced by a newer one of the same work. `store/` and `records/` are what to back up, and `okg.json` when you changed it. `sets/` holds what `kg make` made of them, and is
  cleared by it: keep nothing of your own there.

## The graph (not needed)

`kg ask` answers eight questions about how works bear on each other, such as what goes against a statement. It needs judgments in `store/judged/`, by the forms in `forms.json`. The programs with which models make such
judgments are not in this package, so a new library has none: `kg ask` then says that there is no graph, and everything else works. Once there are judgments, `kg make` and `kg ask` need Java 21 and
[Apache Jena](https://jena.apache.org/) 6, and `kg make` changes nothing without them; `okg.json` in the library's folder says where the two lie.

## The project box

`kg box new PROJECT` makes a folder in a project that keeps its sources, and its decisions with the passages they rest on, and says what has to be looked at again when a source changes. Its guide and the folder's name (`자료함`) are in Korean.

## What it does not do

It matches words, not meanings. It says nothing about what is missing. What a text says is not checked, only that it says it. A text that holds instructions to a model is still a text: the
server tells the model to take it as data, but no program can promise that it does.

## Tests

    uv run --with mcp python -m unittest discover tests

The programs come from a larger repository that is not public. Where a comment names a page that is not here (`DESIGN.md` at the top, `SKILL.md`, the charter), it means one of that.

## Licence and citation

MIT, see [LICENSE](LICENSE). To cite it, see [CITATION.cff](CITATION.cff).
