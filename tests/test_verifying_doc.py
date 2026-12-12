"""The parser behind the mutation-verification guard.

`docs/VERIFYING.md` claims a check for every mutating command.  Nothing reads that
claim unless something parses the page, so this module's helpers are the guard's
only reason to exist — and they are tested here, on small pages, before the five
assertions point them at the real one.  A parser that quietly returns nothing would
leave the guard green forever; each helper's failure mode is a test below.
"""

from __future__ import annotations

import re
from pathlib import Path

FAMILY_HEADING = "## Family: "
"""Where a family section opens; the next `## ` closes it."""

EXAMPLE_HEADING = "### Worked example"
"""The sub-heading that carries a family's live envelope."""

TABLE_HEADER = (
    "| Command | Deltas can judge? | Check to run | Correct looks like "
    "| Reply to read |"
)
"""The exact header a command table must open with.  Pinned, not matched loosely:
a reshaped table would otherwise scope nothing and the guard would read zero rows."""

_FAMILY = re.compile(r"^## Family: (.+)$", re.MULTILINE)
_IDENTIFIER = re.compile(r"`([a-z][a-z0-9_]*)`")
_HEADER_CELLS = [cell.strip() for cell in TABLE_HEADER.strip("|").split("|")]
"""``TABLE_HEADER`` as cells, because a row read back from the page is unpadded."""


def _families(text: str) -> dict[str, str]:
    """Family name -> its section body, cut at the next `## `."""
    bodies: dict[str, str] = {}
    matches = list(_FAMILY.finditer(text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        section = text[match.end() : end]
        # A `## ` heading that is not a family ends the section too, or the last
        # family would swallow every later heading on the page.
        next_heading = re.search(r"^## ", section, re.MULTILINE)
        if next_heading:
            section = section[: next_heading.start()]
        bodies[match.group(1).strip()] = section
    return bodies


def _rows(section: str) -> list[list[str]]:
    """The cells of every row in this section's command table.

    Fail closed: a section whose first table opens with any other header yields no
    rows, so a reshaped table cannot pass for a documented one.
    """
    rows: list[list[str]] = []
    in_table = False
    for line in section.splitlines():
        if not line.startswith("|"):
            in_table = False
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not in_table:
            in_table = cells == _HEADER_CELLS
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue  # the separator row
        rows.append(cells)
    return rows


def _document_commands(text: str) -> set[str]:
    """Every command named in the first cell of a command row."""
    commands: set[str] = set()
    for section in _families(text).values():
        for cells in _rows(section):
            found = _IDENTIFIER.search(cells[0])
            if found:
                commands.add(found.group(1))
    return commands


def _judge_rows(text: str) -> list[tuple[str, str]]:
    """(command, its `Deltas can judge?` cell) for every row, in page order.

    Per row, not per command: `extrude` has four rows and `boolean_operation` three,
    so a dict keyed by command let the last row answer for all of them and a wrong
    `no` on the first was invisible.
    """
    rows: list[tuple[str, str]] = []
    for section in _families(text).values():
        for cells in _rows(section):
            found = _IDENTIFIER.search(cells[0])
            if found:
                rows.append((found.group(1), cells[1] if len(cells) > 1 else ""))
    return rows


def _judge_disagreements(
    rows: list[tuple[str, str]], exempt: set[str]
) -> list[tuple[str, str]]:
    """The rows the canonical table and the page read differently.

    `no` means exempt, `yes` means judged, so a row disagrees when exactly one of
    the two says so.  A cell that is neither is not compared here - the caller
    refuses it first, naming the command.
    """
    return [
        (command, cell)
        for command, cell in rows
        if cell in {"yes", "no"} and (cell == "no") != (command in exempt)
    ]


def _coverage_gaps(
    documented: set[str], mutations: frozenset[str]
) -> tuple[set[str], set[str]]:
    """(mutations with no row, rows naming a command that does not mutate)."""
    # The copy is for the annotation: set arithmetic on a frozenset yields a
    # frozenset, and the caller's halves are typed as sets.
    return set(mutations - documented), documented - mutations


def _check_tools(cell: str) -> set[str]:
    """The registered tool names this cell names."""
    from autodesk_fusion_mcp.tools import TOOLS

    return set(_IDENTIFIER.findall(cell)) & {tool["name"] for tool in TOOLS}


PAGE = (
    FAMILY_HEADING
    + "cut\n\n"
    + TABLE_HEADER
    + "\n| --- | --- | --- | --- | --- |\n"
    + "| `extrude` (operation=cut) | yes | `get_physical_properties` |"
    " mass down | `mass_g_delta` < 0 |\n"
    + "| `create_hole` | yes | `get_object_info` | a cavity, same count |"
    " `body_count_delta` 0 |\n"
    + "\n"
    + EXAMPLE_HEADING
    + "\n\n    deltas: body_count 1->1, mass 12.44->9.87 g\n"
)


def test_families_are_keyed_by_their_heading_and_scoped_to_it():
    page = PAGE + "\n## Family: shell\n\n" + TABLE_HEADER
    page += (
        "\n| `shell` | yes | `get_physical_properties` | mass down | `mass_g_delta` |\n"
    )
    assert set(_families(page)) == {"cut", "shell"}
    # Scoped, not just keyed: one family must not carry the other's rows.
    assert [cells[0] for cells in _rows(_families(page)["shell"])] == ["`shell`"]
    assert len(_rows(_families(page)["cut"])) == 2


def test_a_command_is_read_from_the_first_cell_only():
    """A description naming a tool in backticks is not a row."""
    assert _document_commands(PAGE) == {"extrude", "create_hole"}


def test_judge_rows_pair_each_command_with_its_own_cell():
    assert _judge_rows(PAGE) == [("extrude", "yes"), ("create_hole", "yes")]


def test_a_judge_cell_is_read_whole_not_split():
    """A cell that explains itself is not read as a bare `no`."""
    page = PAGE.replace("| `create_hole` | yes |", "| `create_hole` | no (exempt) |")
    assert ("create_hole", "no (exempt)") in _judge_rows(page)


def test_a_judge_cell_that_is_not_yes_or_no_is_a_finding():
    """The caller refuses it, naming the command, rather than reading a prefix."""
    page = PAGE.replace("| `create_hole` | yes |", "| `create_hole` | almost |")
    unreadable = [row for row in _judge_rows(page) if row[1] not in {"yes", "no"}]
    assert unreadable == [("create_hole", "almost")]


def test_a_wrong_no_cannot_hide_behind_a_later_row_for_the_same_command():
    """`extrude` has four rows on the real page. Judging per command let the last one
    answer for all of them, so a wrong `no` on the first row was invisible."""
    # Inside the table: a row appended after the worked example opens no table, so
    # `_rows` would drop it and the test would prove nothing.
    page = PAGE.replace(
        "| `create_hole` | yes | `get_object_info` | a cavity, same count |",
        "| `extrude` (operation=join) | yes | `get_physical_properties` |"
        " mass up | `mass_g_delta` > 0 |\n"
        "| `create_hole` | yes | `get_object_info` | a cavity, same count |",
    )
    assert _judge_rows(page) == [
        ("extrude", "yes"),
        ("extrude", "yes"),
        ("create_hole", "yes"),
    ], "a per-command dict could not report both extrude rows"
    # An exempt command marked `no` agrees with the table; the same row marked
    # `yes` disagrees, and the disagreement is reported for that row alone.
    assert _judge_disagreements([("extrude", "no")], exempt={"extrude"}) == []
    assert _judge_disagreements([("extrude", "yes")], exempt={"extrude"}) == [
        ("extrude", "yes")
    ]
    assert _judge_disagreements([("extrude", "no")], exempt=set()) == [
        ("extrude", "no")
    ]


def test_check_tools_are_the_registered_tool_names_in_the_cell():
    assert _check_tools("`get_physical_properties` or `measure_distance`") == {
        "get_physical_properties",
        "measure_distance",
    }
    assert _check_tools("`no_such_tool`") == set()


def test_coverage_reports_a_command_with_no_row():
    """The assertion's own test: without it, a guard that reads zero rows passes."""
    missing, ghost = _coverage_gaps({"extrude"}, frozenset({"extrude", "create_hole"}))
    assert missing == {"create_hole"}
    assert ghost == set()


def test_coverage_reports_a_row_for_a_ghost_command():
    missing, ghost = _coverage_gaps({"extrude", "draw_circle"}, frozenset({"extrude"}))
    assert missing == set()
    assert ghost == {"draw_circle"}


def test_deleting_a_row_from_the_page_is_a_coverage_gap():
    """End to end on the fixture: the row goes, and the reader notices."""
    dropped = PAGE.replace(
        "| `create_hole` | yes | `get_object_info` | a cavity, same count |"
        " `body_count_delta` 0 |\n",
        "",
    )
    missing, ghost = _coverage_gaps(
        _document_commands(dropped), frozenset(_document_commands(PAGE))
    )
    assert missing == {"create_hole"}
    assert ghost == set()


def test_a_second_worked_example_is_counted():
    """`section.count` is the measure the example assertion uses; prove it moves."""
    page = PAGE + "\n" + EXAMPLE_HEADING + "\n\n    2707.1.23 again\n"
    assert _families(page)["cut"].count(EXAMPLE_HEADING) == 2


def test_a_section_with_the_wrong_header_yields_no_rows():
    page = PAGE.replace(TABLE_HEADER, "| Tool | Desc |\n| --- | --- |")
    assert _rows(_families(page)["cut"]) == []


REPO_ROOT = Path(__file__).resolve().parent.parent
GUIDE = REPO_ROOT / "docs" / "VERIFYING.md"
"""The page under guard."""


def _guide() -> str:
    return GUIDE.read_text(encoding="utf-8")


def _canonical() -> tuple[frozenset[str], dict[str, str]]:
    from addon.server.mutation_commands import MUTATION_COMMANDS, NO_OP_EXEMPT

    return MUTATION_COMMANDS, NO_OP_EXEMPT


def test_the_guide_covers_exactly_the_mutating_commands():
    """Both directions: no mutating tool without a check, no check for a ghost."""
    mutations, _ = _canonical()
    documented = _document_commands(_guide())
    missing, ghost = _coverage_gaps(documented, mutations)

    assert not missing, (
        f"docs/VERIFYING.md has no row for {sorted(missing)}. "
        "Every command that changes the model needs a check, or a caller stops at "
        "ok: true."
    )
    assert not ghost, (
        f"docs/VERIFYING.md documents {sorted(ghost)}, which do not "
        "mutate anything. A renamed command leaves a ghost row that reads as a check."
    )


def test_the_judge_column_agrees_with_the_canonical_table():
    """Exempt in `mutation_commands.py` and exempt in the guide, both directions."""
    _, exempt = _canonical()
    rows = _judge_rows(_guide())

    unreadable = [row for row in rows if row[1] not in {"yes", "no"}]
    assert not unreadable, (
        f"the Deltas can judge? cell must be 'yes' or 'no': {unreadable}"
    )
    disagreed = sorted(_judge_disagreements(rows, set(exempt)))
    assert not disagreed, (
        f"the guide and NO_OP_EXEMPT disagree about {disagreed}: the guide says a "
        "delta can judge it, or the canonical table exempts it, and the other does not."
    )


def test_every_row_names_a_check_tool():
    """A row pointing at nothing is a sentence, not an instruction."""
    for family, section in _families(_guide()).items():
        for cells in _rows(section):
            assert len(cells) == 5, (family, cells)
            found = _IDENTIFIER.search(cells[0])
            assert found, (family, cells[0])
            assert _check_tools(cells[2]), (
                f"{family}: {found.group(1)} names no registered tool in its Check to "
                f"run cell: {cells[2]!r}"
            )


def test_every_family_has_one_worked_example():
    """One envelope per family: the measurement the rows are written from."""
    sections = _families(_guide())
    assert sections, "docs/VERIFYING.md has no '## Family:' sections"
    for family, section in sections.items():
        count = section.count(EXAMPLE_HEADING)
        assert count == 1, f"{family} has {count} worked examples, not 1"


def test_every_family_opens_a_command_table():
    """The header is pinned: a reshaped table would scope nothing."""
    for family, section in _families(_guide()).items():
        assert TABLE_HEADER in section, (
            f"{family} opens no table with the pinned header; the guard would read "
            "zero rows from it"
        )
        assert _rows(section), f"{family} has no command rows"
