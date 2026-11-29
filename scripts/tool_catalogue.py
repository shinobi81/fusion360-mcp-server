"""The catalogue's data model: one JSON file behind the tool tables.

``docs/TOOLS.md`` records, per tool, which Fusion answered it and what it answered, and
that record is the table's evidence — the reason ``scripts/check_proven.py`` exists.  It
lives here as data (``docs/tool-evidence.json``) rather than as four hand-typed cells in
a markdown row, because two of the columns are *derived* from the same facts, and so is
the tool's state:

* ``Tested`` — does the tool have a case a real Fusion answered?
* ``Build`` — the ``app.version`` of the newest such case.
* the tool's state — ``proven`` or ``unproven``, which follows from the first two.

``passing_cases`` sorts once and ``tested_of``/``build_of`` read it, so the two
columns and the state cannot disagree with each other or with the case list a reader
can see.  Nothing in the rendered table is stored twice.

This module is the data model: load, validate and derive.  Nothing here writes a file,
so what the table says is decided before anything is rendered.

``validate`` separates the two things a catalogue can be wrong about.  Its *shape*: a
tool with no entry, an entry for a name the server does not list, a duplicate, a case
claiming a pass without saying when, on which build or in which PR.  Its *labels*: a
case with no label, which renders a row nobody can read, or a case label or a measured
string carrying a newline, which would break the markdown row it is rendered into.  A
validated catalogue is one a renderer can print without inventing anything.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

#: The eighteen tool sections of ``docs/TOOLS.md``, in file order, with the order the
#: tables are rendered in.  The document's order is a fact about the document, so it is
#: stated here once rather than read back out of the catalogue being checked.
GROUPS: dict[str, int] = {
    "Scene & Query": 1,
    "Document": 2,
    "Sketching": 3,
    "Features": 4,
    "Body Operations": 5,
    "Direct Primitives": 6,
    "Surface Operations": 7,
    "Sheet Metal": 8,
    "Construction Geometry": 9,
    "Assembly": 10,
    "Inspection & Analysis": 11,
    "Appearance": 12,
    "Parameters": 13,
    "Import / Export": 14,
    "CAM / Manufacturing": 15,
    "Code Execution": 16,
    "Perception": 17,
    "Diagnostics": 18,
}

#: ``2026-11-26``, the day a case was measured.  Lexicographic order is date order for
#: this shape, which is what ``passing_cases`` sorts on.
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

#: ``2706.1.17``, the ``app.version`` that answered.  Two components minimum: a bare
#: ``2706`` names no build anybody can point at.
_BUILD_RE = re.compile(r"\d+(?:\.\d+)+")

#: A label or a description reaches a markdown row, so a newline or tab in one breaks
#: the table it is in.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def load(path: Path) -> dict:
    """The catalogue file, parsed.  ``validate`` is what judges it."""
    return json.loads(path.read_text(encoding="utf-8"))


def passing_cases(entry: dict) -> list[dict]:
    """The entry's cases a real Fusion answered, newest ``date`` first.

    Ties on ``date`` break by ``pr`` descending, so a re-measurement on the same day is
    the one that names the build; a tie on both keeps the entry's own order, since
    ``sorted`` is stable, so the case listed first is the one that names it.  A case
    that does not say ``tested: true`` is not a pass, and an entry with no cases at all
    has none.  A pass carries ``date`` and ``pr`` — ``validate`` is what makes that true
    — so the sort indexes them rather than inventing a default that would place an
    unrecorded case somewhere.
    """
    passed = [case for case in entry.get("cases", []) if case.get("tested") is True]
    return sorted(passed, key=lambda case: (case["date"], case["pr"]), reverse=True)


def tested_of(entry: dict) -> bool:
    """Whether the tool has been answered by a real Fusion at least once."""
    return bool(passing_cases(entry))


def build_of(entry: dict) -> str:
    """The ``app.version`` of the newest passing case, or ``—`` when nothing passed."""
    passed = passing_cases(entry)
    return passed[0]["build"] if passed else "—"


def _matches(pattern: re.Pattern[str], value: object) -> bool:
    """Whether ``value`` is a string the pattern matches whole."""
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _text(mapping: dict, key: str) -> str:
    """``mapping[key]`` when it is a string, ``?`` when it is not.

    A problem message has to name the thing it is about even when that name is itself
    what is broken, so this never returns the non-string it found.
    """
    value = mapping.get(key)
    return value if isinstance(value, str) else "?"


def validate(catalog: dict, tool_names: set[str]) -> list[str]:
    """Every problem the catalogue has, one sentence each, in a stable order.

    The order is the order a reader fixes them in: the entries that should not exist or
    do not, then each entry's description, group and order, then each case, then the
    declaration of the groups themselves.  An empty list means the catalogue can be
    rendered as it stands.

    The declaration is checked, not the population: a group with no entry is legal —
    a fixture with one tool declares all eighteen — while a JSON that disagrees with
    ``GROUPS`` about which sections exist, or in what order, is not.
    """
    entries: list[dict] = list(catalog.get("tools", []))
    declared: dict[str, object] = {
        _text(group, "name"): group.get("order") for group in catalog.get("groups", [])
    }
    names = [_text(entry, "tool") for entry in entries]
    problems: list[str] = []

    problems += [
        f"{name}: no entry — every tool the server lists has one"
        for name in sorted(tool_names - set(names))
    ]
    seen: set[str] = set()
    for name in names:
        if name not in tool_names:
            problems.append(
                f"{name}: not a tool — it describes only what the server lists"
            )
        elif name in seen:
            problems.append(f"{name}: duplicate entry — one entry per tool")
        seen.add(name)

    rows: dict[tuple[object, object], str] = {}
    for name, entry in zip(names, entries, strict=True):
        description = entry.get("description")
        if not isinstance(description, str) or not description.strip():
            problems.append(
                f"{name}: no description — a row shows the short text a caller scans"
            )
        elif _CONTROL_RE.search(description):
            problems.append(
                f"{name}: its description carries a control character — a row is one "
                "line"
            )
        group = entry.get("group")
        # ``declared`` is keyed by name, so a hand-typed list or object would raise
        # ``TypeError: unhashable type`` there instead of being reported.
        if not isinstance(group, str) or group not in declared:
            problems.append(
                f"{name}: group {group!r} is not declared in the catalogue's groups"
            )
            continue
        order = entry.get("order")
        if not isinstance(order, int) or isinstance(order, bool):
            problems.append(
                f"{name}: order is {order!r} — a row's place in its group is a whole "
                "number"
            )
            continue
        if (group, order) in rows:
            problems.append(
                f"{name}: order {order} in {group!r} is already {rows[group, order]}'s "
                "— two rows cannot share a line"
            )
        rows[group, order] = name

    for name, entry in zip(names, entries, strict=True):
        cases = entry.get("cases") or []
        if not cases:
            problems.append(f"{name}: no cases — an entry records at least one attempt")
            continue
        problems += _case_problems(name, cases)

    problems += _group_problems(list(catalog.get("groups", [])))
    return problems


def _group_problems(groups: list[dict]) -> list[str]:
    """What is wrong with the catalogue's declaration of its own sections.

    ``GROUPS`` is what ``docs/TOOLS.md`` has, and the JSON owns placement, so the
    declaration has to say the same thing: an unknown section, a missing one, a repeated
    one, or a section out of position would render a document that disagrees with the
    order a reader navigates by.
    """
    sections = list(GROUPS)
    declared = [_text(group, "name") for group in groups]
    problems = [
        f"group {name!r}: not a section of docs/TOOLS.md"
        for name in declared
        if name not in GROUPS
    ]
    problems += [
        f"group {name!r}: in docs/TOOLS.md but missing from the catalogue's groups"
        for name in sections
        if name not in declared
    ]
    problems += [
        f"group {name!r}: declared {declared.count(name)} times — once per section"
        for name in sections
        if declared.count(name) > 1
    ]
    for index, (group, name) in enumerate(zip(groups, declared, strict=True)):
        # Every name past the eighteenth is a repeat or unknown, so it was reported
        # above and its position is not the thing to fix next.
        if index >= len(sections) or name not in GROUPS or declared.count(name) > 1:
            continue
        if name != sections[index]:
            problems.append(
                f"group {name!r}: declared at position {index + 1}, where "
                f"{sections[index]!r} belongs"
            )
        if group.get("order") != index + 1:
            problems.append(
                f"group {name!r}: order {group.get('order')!r} is not {index + 1}, its "
                "position in docs/TOOLS.md"
            )
    return problems


def _case_problems(tool: str, cases: list[dict]) -> list[str]:
    """What is wrong with each of one entry's cases, in the order they are listed.

    A case is named by its position when its label is what is wrong: a row prints the
    label, so a case without one renders a line nobody can read, and it has no name to
    be reported under.
    """
    problems: list[str] = []
    for position, case in enumerate(cases, start=1):
        label = _text(case, "case")
        measured = case.get("measured")
        if not isinstance(case.get("case"), str) or not label.strip():
            problems.append(f"{tool} / case {position}: a case needs a label")
        elif _CONTROL_RE.search(label):
            problems.append(
                f"{tool} / case {position}: its label carries a control character — a "
                "row is one line"
            )
        if isinstance(measured, str) and _CONTROL_RE.search(measured):
            problems.append(
                f"{tool} / {label!r}: its measured text carries a control character — "
                "a row is one line"
            )
        tested = case.get("tested")
        if not isinstance(tested, bool):
            problems.append(
                f"{tool} / {label!r}: tested is {tested!r} — it is true or false"
            )
        elif tested:
            problems += _pass_problems(tool, label, case)
        elif not isinstance(case.get("note"), str) or not case["note"].strip():
            problems.append(
                f"{tool} / {label!r}: an untested case needs a note saying what is "
                "missing"
            )
    return problems


def _pass_problems(tool: str, label: str, case: dict) -> list[str]:
    """What a case claiming a pass must say: when, on which build, and where.

    The three are mandatory together, so the table cannot report a probe without the PR
    that carries its envelope — the wrapper ``docs/WORK-LOOP.md`` asks for.
    """
    problems: list[str] = []
    if not _matches(_DATE_RE, case.get("date")):
        problems.append(
            f"{tool} / {label!r}: a passing case needs a date as YYYY-MM-DD"
        )
    if not _matches(_BUILD_RE, case.get("build")):
        problems.append(
            f"{tool} / {label!r}: a passing case needs the Fusion build as 2706.1.17"
        )
    pr = case.get("pr")
    if not isinstance(pr, int) or isinstance(pr, bool):
        problems.append(
            f"{tool} / {label!r}: a passing case needs the pr number that carries its "
            "envelope"
        )
    return problems
