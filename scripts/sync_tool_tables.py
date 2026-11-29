#!/usr/bin/env python3
"""Render the tool tables of ``docs/TOOLS.md`` from ``docs/tool-evidence.json``.

The document carried each row's measurement twice: a ``Proven`` cell that a writer
generated from an ``Evidence`` cell typed by hand, before the catalogue became data.
Two cells described the same facts, so the facts are data now -
``docs/tool-evidence.json``, read through ``scripts/tool_catalogue.py`` - and every
cell is derived from it.  The ``Tested`` tick, the ``Build`` and the list of use cases
come from the same case list the record beneath each table prints, so no cell can
disagree with the record beside it.

An entry carries the short ``Description`` a reader scans.  ``tools.py``'s own text is
the prompt an MCP caller reads - hundreds of characters for ``report_issue`` - so it
stands in only for an entry that states no description of its own.

Each section is fenced by a marker pair::

    <!-- catalogue:start Features -->
    ...
    <!-- catalogue:end Features -->

and ``sync`` replaces what lies between a pair with that group's rendered block.
Everything outside a pair is returned byte for byte: the sections are generated, the
prose around them is the document.  A pair that is absent is an error rather than
something to append - this script rewrites a file a person reads, and a section it
invented would be a section nobody chose to have.

    uv run python scripts/sync_tool_tables.py           # rewrite every marked section
    uv run python scripts/sync_tool_tables.py --check   # print a diff, exit 1

The catalogue is validated first and nothing is written while it has a problem: a
rendered table is only as trustworthy as the record it was rendered from.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import unicodedata
from pathlib import Path

from fusion360_mcp.tools import TOOLS

try:  # imported as ``scripts.sync_tool_tables`` - the root is on ``sys.path``
    from scripts.tool_catalogue import (
        GROUPS,
        build_of,
        load,
        passing_cases,
        tested_of,
        validate,
    )
except ModuleNotFoundError:  # run as ``python scripts/sync_tool_tables.py``
    from tool_catalogue import (
        GROUPS,
        build_of,
        load,
        passing_cases,
        tested_of,
        validate,
    )

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / "docs" / "TOOLS.md"
JSON_PATH = ROOT / "docs" / "tool-evidence.json"

#: How a message names the document - ``docs/TOOLS.md``, read off the constant above
#: once, so a test that points ``CATALOGUE`` at a temporary file still gets the message
#: it asserts on.
DOCUMENT = CATALOGUE.relative_to(ROOT).as_posix()

#: Every tool the server lists: the names ``validate`` insists the catalogue covers.  A
#: constant rather than a call inside ``main``, so a test can point it at a one-tool
#: catalogue instead of carrying all 101 entries to prove a sync.
TOOL_NAMES: set[str] = {tool["name"] for tool in TOOLS}

#: The rendered table's columns, in order.  The tool, whether Fusion ever answered it,
#: the build that did, which calls those were, and what the tool does.
COLUMNS = ("Tool", "Tested", "Build", "Use cases", "Description")

#: What a cell says: a tick where a real Fusion answered, a cross where nothing has.
#: Same glyphs as the document's prose, and ``build_of`` answers ``—`` on its own.
PASS = "✅"
FAIL = "❌"

#: Past this many cases a cell lists the first eight and says how many it left out: a
#: hundred cases in one cell is no longer a table.
CASE_LIMIT = 8

#: Where a clipped cell sends the reader.  The cell is capped, the record is not.
DATA_FILE = "docs/tool-evidence.json"

#: The document's prose limit, from ``.markdownlint-cli2.jsonc``.  A table row is exempt
#: from it; the record beneath one is prose, and this document's prose is hard-wrapped
#: at the limit, so the record is wrapped there too.
LINE_LENGTH = 88

#: A rendered line that names its own tool: a row's first cell, or a record line's bold
#: name.  Anchored, so a description that mentions another tool in backticks is not read
#: as the row's own name.
_NAMED_LINE = re.compile(r"^\| `([a-z][a-z0-9_]*)`|^\*\*`([a-z][a-z0-9_]*)`\*\*")


def _markers(group: str) -> tuple[str, str]:
    """The pair that fences *group*'s generated block."""
    return f"<!-- catalogue:start {group} -->", f"<!-- catalogue:end {group} -->"


def _descriptions(descriptions: dict[str, str] | None) -> dict[str, str]:
    """What each row's ``Description`` cell falls back to when its entry has none.

    ``tools.py``'s description is the prompt an MCP caller reads, so it is not what a
    catalogue row should carry; the entry's own ``description`` is, and ``_row`` prefers
    it.  This mapping is the default for an entry that has none, and a caller that
    passes one has the last word, which is how a test pins the cell without pinning the
    schema.
    """
    if descriptions is not None:
        return descriptions
    return {tool["name"]: tool["description"] for tool in TOOLS}


def _cell(text: str) -> str:
    """*text* as a table cell: a pipe ends a cell, so every one inside it is escaped."""
    return text.replace("|", "\\|")


def _width(text: str) -> int:
    """How many columns *text* occupies: a wide glyph - ``✅``, ``❌`` - is two.

    A table's pipes are aligned on the columns a reader sees, so a cell padded by
    ``len`` leaves every pipe after a tick one column short of the header's, which is
    exactly what ``markdownlint``'s table-column rule reports.
    """
    wide = ("W", "F")
    return sum(2 if unicodedata.east_asian_width(char) in wide else 1 for char in text)


def _padded(cell: str, width: int) -> str:
    """*cell* followed by the spaces that make it *width* columns wide."""
    return cell + " " * (width - _width(cell))


def _case_cell(case: dict) -> str:
    """One case as a reader sees it: the tick or the cross, the label, and why not."""
    if case.get("tested") is True:
        return f"{PASS} {case['case']}"
    return f"{FAIL} {case['case']} — {case['note']}"


def _cases_cell(entry: dict) -> str:
    """The entry's cases in one cell, clipped with a count of what it left out."""
    cells = [_case_cell(case) for case in entry.get("cases", [])]
    if len(cells) > CASE_LIMIT:
        more = len(cells) - CASE_LIMIT
        cells = [*cells[:CASE_LIMIT], f"… and {more} more (see `{DATA_FILE}`)"]
    return "<br>".join(cells)


def _description(entry: dict, descriptions: dict[str, str]) -> str:
    """The summary *entry*'s row carries: its own, or the fallback for that tool.

    The catalogue owns what a reader scans, so an entry that states its own
    ``description`` is printed as it stands; ``descriptions`` answers only for an entry
    that has none, or whose text is blank.
    """
    own = entry.get("description")
    if isinstance(own, str) and own.strip():
        return own
    return descriptions.get(entry["tool"], "")


def _row(entry: dict, descriptions: dict[str, str]) -> list[str]:
    """One tool's cells, in ``COLUMNS`` order."""
    name = entry["tool"]
    return [
        _cell(f"`{name}`"),
        _cell(PASS if tested_of(entry) else FAIL),
        _cell(build_of(entry)),
        _cell(_cases_cell(entry)),
        _cell(_description(entry, descriptions)),
    ]


def _table(rows: list[list[str]]) -> list[str]:
    """A padded markdown table: the header, the separator, then the rows.

    Each column is as wide as its widest cell, and the separator's dashes are that
    width, which is the shape the document's other tables have and what
    ``markdownlint``'s table-column rule asks for: the pipes line up.
    """
    widths = [
        max(_width(cell) for cell in [COLUMNS[index], *(row[index] for row in rows)])
        for index in range(len(COLUMNS))
    ]

    def line(cells: list[str]) -> str:
        padded = [
            _padded(cell, width) for cell, width in zip(cells, widths, strict=True)
        ]
        return "| " + " | ".join(padded) + " |"

    separator = "| " + " | ".join("-" * width for width in widths) + " |"
    return [line(list(COLUMNS)), separator, *(line(row) for row in rows)]


def _wrapped(line: str) -> list[str]:
    """*line* as prose lines of at most ``LINE_LENGTH`` columns, on word boundaries.

    The measurement is carried whole - only where the lines end changes, and markdown
    renders the wrapped paragraph as the one the case recorded.  A word longer than the
    limit sits on a line of its own rather than being split, because splitting it would
    be changing what was measured.
    """
    lines: list[str] = []
    current = ""
    for word in line.split():
        if current and _width(current) + 1 + _width(word) > LINE_LENGTH:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    return [*lines, current]


def _paragraph(line: str) -> str:
    """*line* as one prose paragraph, wrapped where it passes the limit."""
    return "\n".join(_wrapped(line))


def _record(entry: dict) -> list[str]:
    """The entry's record, one paragraph per passing case, or why nothing passed.

    The measured text is printed whole.  A table cell escapes a pipe because a pipe
    would end the cell; this block is prose, so it says what the case recorded, wrapped
    where the document's other prose is wrapped.
    """
    name = entry["tool"]
    passed = passing_cases(entry)
    if not passed:
        # The table above already carries every case's note, so this line answers the
        # one question left standing: why there is no build to name.
        notes = [
            case.get("note", "no note recorded")
            for case in entry.get("cases", [])
            if case.get("tested") is not True
        ]
        return [_paragraph(f"**`{name}`** — no passing case: {notes[0]}")]
    lines = []
    for case in passed:
        where = f"**`{name}`** — {case['date']}, `{case['build']}`, #{case['pr']}"
        measured = case.get("measured")
        # A pass must cite when, which build and which PR; what it measured is optional,
        # and a line that ends in a dangling colon reads as a missing measurement.
        lines.append(f"{where}: {measured}" if measured else where)
    return [_paragraph(line) for line in lines]


def render_group(
    catalog: dict, group: str, *, descriptions: dict[str, str] | None = None
) -> str:
    """One group's block: its table, then the record beneath it.

    The rows are the catalogue's entries for *group*, in the ``order`` the catalogue
    gives them, which is the order a reader works through the section.  No blank line
    trails the block: ``sync`` is what decides how it sits against the markers.
    """
    text = _descriptions(descriptions)
    entries = sorted(
        (entry for entry in catalog.get("tools", []) if entry.get("group") == group),
        key=lambda entry: entry["order"],
    )
    lines = _table([_row(entry, text) for entry in entries])
    if not entries:
        return "\n".join(lines)
    record = "\n\n".join(line for entry in entries for line in _record(entry))
    return "\n".join(
        [*lines, "", "<details><summary>Record</summary>", "", record, "", "</details>"]
    )


def _groups_in(catalog: dict) -> list[str]:
    """The groups the catalogue has entries for, in the document's own order.

    A declared group with no entry gets no block and no pair is looked for.  That is
    what lets a catalogue be migrated one group at a time: a pair with nothing to render
    and a section with no pair yet are both states the migration passes through, and
    neither is an error here - the pairs are added by hand, one group per edit.
    """
    present = {entry.get("group") for entry in catalog.get("tools", [])}
    return [group for group in GROUPS if group in present]


def sync(
    text: str, catalog: dict, *, descriptions: dict[str, str] | None = None
) -> str:
    """*text* with every marked group's block rendered from *catalog*.

    Idempotent: the marker lines are kept, so rendering a rendered document returns it
    unchanged.  A group the catalogue has entries for but the document does not fence -
    or fences twice - is refused, because the alternative is writing a block nowhere
    and exiting zero, or replacing the wrong section.
    """
    rendered = text
    for group in _groups_in(catalog):
        start, end = _markers(group)
        block = start + "\n\n" + render_group(catalog, group, descriptions=descriptions)
        block += "\n\n" + end
        pattern = re.compile(
            rf"^{re.escape(start)}$.*?^{re.escape(end)}$",
            re.MULTILINE | re.DOTALL,
        )
        # A callable, not the block as a replacement string: the block carries ``\|``,
        # and ``re`` would read that backslash as an escape of its own.  Binding the
        # block as a default is what keeps it out of the enclosing loop's scope.
        rendered, replaced = pattern.subn(
            lambda _match, replacement=block: replacement, rendered
        )
        if replaced != 1:
            raise SystemExit(
                f"{group}: {DOCUMENT} needs one {start} … {end} pair, found {replaced}"
            )
    return rendered


def _changed_tools(diff: list[str]) -> set[str]:
    """The tools the changed lines of a unified diff are about.

    A row and its record line each name their tool first, so one edited case names that
    tool and an edited group names every tool in it.
    """
    names: set[str] = set()
    for line in diff:
        if line[:1] not in ("-", "+"):
            continue  # a context line, or the ---/+++ file headers
        match = _NAMED_LINE.match(line[1:].lstrip())
        if match is not None:
            names.add(match.group(1) or match.group(2))
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render docs/TOOLS.md's tool tables from the catalogue."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report a stale table and exit 1 instead of writing it",
    )
    args = parser.parse_args(argv)

    if not JSON_PATH.exists():
        print(
            f"{JSON_PATH.name}: no catalogue; nothing to render the tables from",
            file=sys.stderr,
        )
        return 1
    catalog = load(JSON_PATH)
    problems = validate(catalog, TOOL_NAMES)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(
            f"{len(problems)} problem(s) in {JSON_PATH.name}; {DOCUMENT} not touched",
            file=sys.stderr,
        )
        return 1

    on_disk = CATALOGUE.read_text(encoding="utf-8")
    try:
        expected = sync(on_disk, catalog)
    except SystemExit as exc:
        # `sync` refuses a section it cannot find; the message is what a caller can act
        # on, and an exit code is the answer - not a traceback.
        print(exc, file=sys.stderr)
        return 1
    if on_disk == expected:
        print(f"{DOCUMENT}: the tables match the catalogue")
        return 0
    if not args.check:
        CATALOGUE.write_text(expected, encoding="utf-8", newline="\n")
        print(f"{DOCUMENT}: tables rewritten")
        return 0

    diff = list(
        difflib.unified_diff(
            on_disk.splitlines(keepends=True),
            expected.splitlines(keepends=True),
            fromfile=f"{DOCUMENT} (on disk)",
            tofile=f"{DOCUMENT} (rendered from {JSON_PATH.name})",
        )
    )
    sys.stdout.writelines(diff)
    names = sorted(_changed_tools(diff))
    if len(names) == 1:
        print(f"{names[0]}: {DOCUMENT} is stale", file=sys.stderr)
    else:
        print(f"{DOCUMENT}: stale ({len(names)} rows)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
