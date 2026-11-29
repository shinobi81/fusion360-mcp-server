"""The catalogue's data model: what the JSON may say, and what it may not.

The renderer that prints the data as ``docs/TOOLS.md``'s tables is here too, because
what a table cell may say is the same question one step further on: the model refuses a
label that would break a row, and these tests pin the row it becomes.
"""

import json
import re
from pathlib import Path

import pytest

import scripts.check_proven as checker
import scripts.sync_tool_tables as tables
from scripts.tool_catalogue import GROUPS, build_of, load, passing_cases, validate

# `tested_of` is aliased because pytest collects any module-level function whose name
# starts with `test`, and a name imported here is module-level here.
from scripts.tool_catalogue import tested_of as is_tested

#: The files this repository ships, for the rules a fixture cannot prove: the suite
#: runs from the checkout, so a test may read what it ships.  ``tables``/``checker``
#: find them from their own constants; these tests name one directly.
ROOT = Path(__file__).resolve().parents[1]
TOOLS_MD = ROOT / "docs" / "TOOLS.md"
EVIDENCE_JSON = ROOT / "docs" / "tool-evidence.json"


def _catalog(**overrides):
    entry = {
        "tool": "fillet",
        "group": "Features",
        "order": 5,
        "description": "Round the edges of a body",
        "cases": [
            {
                "case": "four top edges at r=0.3",
                "tested": True,
                "date": "2026-11-26",
                "build": "2706.1.17",
                "pr": 158,
                "measured": "mass 625.49 -> 623.14 g",
            }
        ],
    }
    entry.update(overrides)
    return {
        "groups": [{"name": name, "order": order} for name, order in GROUPS.items()],
        "tools": [entry],
    }


class TestValidate:
    def test_a_complete_catalogue_is_clean_for_its_tools(self):
        assert validate(_catalog(), {"fillet"}) == []

    def test_a_tool_with_no_entry_is_named(self):
        errors = validate(_catalog(), {"fillet", "chamfer"})

        assert any("chamfer" in error and "no entry" in error for error in errors), (
            errors
        )

    def test_an_entry_for_an_unknown_tool_is_named(self):
        errors = validate(_catalog(), set())

        assert any("fillet" in error and "not a tool" in error for error in errors), (
            errors
        )

    def test_an_unexplained_miss_is_an_error(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"].append({"case": "tapered face", "tested": False})

        errors = validate(catalog, {"fillet"})

        assert any("tapered face" in error and "note" in error for error in errors), (
            errors
        )

    def test_a_pass_without_its_triple_is_an_error(self):
        catalog = _catalog()
        del catalog["tools"][0]["cases"][0]["pr"]

        errors = validate(catalog, {"fillet"})

        assert any("pr" in error for error in errors), errors

    def test_an_empty_case_list_is_an_error(self):
        errors = validate(_catalog(cases=[]), {"fillet"})

        assert any("no cases" in error for error in errors), errors

    def test_a_duplicate_entry_is_an_error(self):
        catalog = _catalog()
        catalog["tools"].append(catalog["tools"][0])

        errors = validate(catalog, {"fillet"})

        assert any("duplicate" in error for error in errors), errors

    def test_a_group_that_is_not_a_name_is_an_error_not_a_crash(self):
        errors = validate(_catalog(group=["Features"]), {"fillet"})

        assert any("group ['Features'] is not declared" in error for error in errors), (
            errors
        )

    def test_an_order_that_is_not_a_whole_number_is_an_error(self):
        errors = validate(_catalog(order="5"), {"fillet"})

        assert any(
            "order is '5'" in error and "whole number" in error for error in errors
        ), errors

    def test_two_entries_sharing_an_order_in_a_group_are_an_error(self):
        catalog = _catalog()
        catalog["tools"].append(
            {
                "tool": "chamfer",
                "group": "Features",
                "order": 5,
                "description": "Chamfer the edges of a body",
                "cases": [{"case": "one edge", "tested": False, "note": "not run"}],
            }
        )

        errors = validate(catalog, {"fillet", "chamfer"})

        assert any(
            "order 5 in 'Features' is already fillet's" in error for error in errors
        ), errors

    def test_an_undeclared_group_is_an_error(self):
        errors = validate(_catalog(group="Nonsense"), {"fillet"})

        assert any("Nonsense" in error for error in errors), errors

    def test_a_case_with_no_label_is_named_by_its_position(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"].append({"tested": False, "note": "not run"})

        errors = validate(catalog, {"fillet"})

        assert "fillet / case 2: a case needs a label" in errors, errors

    def test_a_control_character_in_a_label_names_the_cases_position(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["case"] = "a\nb"

        errors = validate(catalog, {"fillet"})

        assert any(
            "fillet / case 1: its label carries a control character" in error
            for error in errors
        ), errors

    def test_a_control_character_in_a_measurement_is_refused(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["measured"] = "mass 625.49	-> 623.14 g"

        errors = validate(catalog, {"fillet"})

        assert any("control" in error for error in errors), errors

    def test_a_missing_description_is_an_error(self):
        catalog = _catalog()
        del catalog["tools"][0]["description"]

        errors = validate(catalog, {"fillet"})

        assert any("fillet: no description" in error for error in errors), errors

    def test_a_blank_description_is_an_error(self):
        errors = validate(_catalog(description="   "), {"fillet"})

        assert any("fillet: no description" in error for error in errors), errors

    def test_a_control_character_in_a_description_is_refused(self):
        errors = validate(_catalog(description="Round the\nedges"), {"fillet"})

        assert any(
            "description carries a control character" in error for error in errors
        ), errors

    def test_a_tested_flag_that_is_not_a_bool_is_an_error(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["tested"] = "true"

        errors = validate(catalog, {"fillet"})

        assert any(
            "tested is 'true'" in error and "true or false" in error for error in errors
        ), errors

    def test_a_date_that_is_not_iso_shaped_is_an_error(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["date"] = "2026-11-2"

        errors = validate(catalog, {"fillet"})

        assert any("needs a date as YYYY-MM-DD" in error for error in errors), errors

    def test_a_build_with_no_point_release_is_an_error(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["build"] = "2706"

        errors = validate(catalog, {"fillet"})

        assert any(
            "needs the Fusion build as 2706.1.17" in error for error in errors
        ), errors

    def test_a_group_the_document_does_not_have_is_named(self):
        catalog = _catalog()
        catalog["groups"].append({"name": "Nonsense", "order": 19})

        errors = validate(catalog, {"fillet"})

        assert any(
            "Nonsense" in error and "not a section" in error for error in errors
        ), errors

    def test_a_group_the_catalogue_leaves_out_is_named(self):
        catalog = _catalog()
        del catalog["groups"][-1]

        errors = validate(catalog, {"fillet"})

        assert any("Diagnostics" in error and "missing" in error for error in errors), (
            errors
        )

    def test_a_repeated_group_is_named(self):
        catalog = _catalog()
        catalog["groups"].append({"name": "Features", "order": 19})

        errors = validate(catalog, {"fillet"})

        assert any(
            "Features" in error and "declared 2 times" in error for error in errors
        ), errors

    def test_a_reordered_group_is_named(self):
        catalog = _catalog()
        groups = catalog["groups"]
        groups[3], groups[4] = groups[4], groups[3]

        errors = validate(catalog, {"fillet"})

        assert any(
            "declared at position 4" in error and "Features" in error
            for error in errors
        ), errors

    def test_a_renumbered_group_is_named(self):
        catalog = _catalog()
        catalog["groups"][3]["order"] = 99

        errors = validate(catalog, {"fillet"})

        assert any("Features" in error and "99" in error for error in errors), errors


class TestDerive:
    def test_one_pass_makes_a_tool_tested_and_names_its_build(self):
        entry = _catalog()["tools"][0]

        assert is_tested(entry) is True
        assert build_of(entry) == "2706.1.17"

    def test_every_case_failing_is_untested_with_no_build(self):
        entry = _catalog(
            cases=[{"case": "all", "tested": False, "note": "not exercised"}]
        )["tools"][0]

        assert is_tested(entry) is False
        assert build_of(entry) == "—"

    def test_the_newest_passing_case_names_the_build(self):
        entry = _catalog()["tools"][0]
        entry["cases"].append(
            {
                "case": "a second case",
                "tested": True,
                "date": "2026-11-29",
                "build": "2706.2.0",
                "pr": 191,
                "measured": "answered",
            }
        )

        assert build_of(entry) == "2706.2.0"

    def test_a_same_day_remeasurement_breaks_the_tie_by_pr(self):
        entry = _catalog()["tools"][0]
        entry["cases"].append(
            {
                "case": "measured again the same day",
                "tested": True,
                "date": "2026-11-26",
                "build": "2706.2.0",
                "pr": 191,
                "measured": "answered",
            }
        )

        assert [case["pr"] for case in passing_cases(entry)] == [191, 158]
        assert build_of(entry) == "2706.2.0"


def test_load_reads_the_file(tmp_path):
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(_catalog()), encoding="utf-8")

    assert load(path)["tools"][0]["tool"] == "fillet"


def _row(text, tool):
    """The table row that names *tool*."""
    return next(line for line in text.splitlines() if line.startswith(f"| `{tool}`"))


def _cells(line):
    """A row's cells, stripped.  Only for a row with no escaped pipe in it."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _pipe_columns(line):
    """Where each pipe of *line* sits, in the columns a reader sees."""
    columns = []
    width = 0
    for char in line:
        if char == "|":
            columns.append(width)
        width += tables._width(char)
    return columns


class TestRender:
    def test_the_table_carries_the_five_columns_and_one_line_per_case(self):
        catalog = _catalog()
        # The entry states no description, so the cell is `tools.py`'s text for that
        # tool rather than a second copy in the data.
        del catalog["tools"][0]["description"]
        text = tables.render_group(catalog, "Features")

        assert _cells(text.splitlines()[0]) == [
            "Tool",
            "Tested",
            "Build",
            "Use cases",
            "Description",
        ]
        cells = _cells(_row(text, "fillet"))
        assert cells[1] == "✅"
        assert cells[2] == "2706.1.17"
        assert cells[3] == "✅ four top edges at r=0.3"
        assert cells[4].startswith("Round edges of a body")

    def test_an_all_failed_tool_renders_untested_and_dash(self):
        catalog = _catalog(
            cases=[{"case": "all", "tested": False, "note": "not exercised"}]
        )

        cells = _cells(_row(tables.render_group(catalog, "Features"), "fillet"))

        assert cells[1] == "❌"
        assert cells[2] == "—"
        assert cells[3] == "❌ all — not exercised"

    def test_a_pipe_in_a_label_does_not_split_the_row(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["case"] = "a | b"

        row = _row(tables.render_group(catalog, "Features"), "fillet")

        assert "a \\| b" in row
        # Five cells however the label is spelled: six unescaped pipes fence them.
        assert row.count("|") - row.count("\\|") == 6

    def test_the_record_block_carries_the_measurement_verbatim(self):
        text = tables.render_group(_catalog(), "Features")

        assert "<details>" in text
        assert (
            "**`fillet`** — 2026-11-26, `2706.1.17`, #158: mass 625.49 -> 623.14 g"
            in text
        )

    def test_a_passing_case_with_no_measured_text_does_not_end_in_a_colon(self):
        catalog = _catalog()
        del catalog["tools"][0]["cases"][0]["measured"]

        text = tables.render_group(catalog, "Features")

        assert "**`fillet`** — 2026-11-26, `2706.1.17`, #158\n" in text

    def test_cases_past_the_limit_clip_with_a_count(self):
        cases = [
            {"case": f"case {index}", "tested": False, "note": "not run"}
            for index in range(10)
        ]

        cell = _cells(
            _row(tables.render_group(_catalog(cases=cases), "Features"), "fillet")
        )[3]

        assert cell.count("<br>") == 8  # eight cases and the note that says how many
        assert cell.endswith("… and 2 more (see `docs/tool-evidence.json`)")

    def test_descriptions_may_be_injected(self):
        catalog = _catalog()
        del catalog["tools"][0]["description"]

        text = tables.render_group(
            catalog, "Features", descriptions={"fillet": "A test description"}
        )

        assert _cells(_row(text, "fillet"))[4] == "A test description"

    def test_an_entry_carries_its_own_description_over_the_tool_prompt(self):
        """`tools.py`'s text is a prompt for a caller; the row prints the summary."""
        catalog = _catalog(description="File an issue in two calls")

        text = tables.render_group(catalog, "Features")

        assert _cells(_row(text, "fillet"))[4] == "File an issue in two calls"
        assert "Round edges of a body" not in text

    def test_a_blank_description_falls_back_to_the_tool_prompt(self):
        catalog = _catalog(description="  ")

        text = tables.render_group(catalog, "Features")

        assert _cells(_row(text, "fillet"))[4].startswith("Round edges of a body")

    def test_rendering_the_same_catalog_twice_is_byte_identical(self):
        assert tables.render_group(_catalog(), "Features") == tables.render_group(
            _catalog(), "Features"
        )

    def test_every_row_aligns_its_pipes_with_the_header(self):
        """A tick is two columns wide, so a cell padded by ``len`` shifts the row.

        ``markdownlint``'s table-column rule compares the pipes as a reader sees them,
        which is the check this pins without needing the tool installed.
        """
        catalog = _catalog(
            cases=[{"case": "all", "tested": False, "note": "not exercised"}]
        )

        rows = [
            line
            for line in tables.render_group(catalog, "Features").splitlines()
            if line.startswith("|")
        ]

        assert len({tuple(_pipe_columns(line)) for line in rows}) == 1, rows

    def test_a_long_measurement_wraps_to_the_documents_prose_limit(self):
        """The record is prose: unwrapped, it fails the markdown gate on MD013."""
        catalog = _catalog()
        measured = " ".join(["mass 625.49 -> 623.14 g"] * 8)
        catalog["tools"][0]["cases"][0]["measured"] = measured

        record = tables.render_group(catalog, "Features").split("</summary>\n\n", 1)[1]
        record = record.split("\n\n</details>", 1)[0]
        lines = record.splitlines()

        assert max(len(line) for line in lines) <= 88
        # Wrapped or not, it says what the case recorded, word for word.
        assert " ".join(lines).endswith(f"#158: {measured}")


class TestSync:
    #: The smallest document the renderer can be pointed at: one prose line each side of
    #: the pair `sync` replaces.
    DOCUMENT = (
        "# Tools\n\nHand-written prose.\n\n"
        "<!-- catalogue:start Features -->\nstale\n<!-- catalogue:end Features -->\n\n"
        "Trailing prose.\n"
    )

    def test_text_between_the_markers_is_replaced_and_the_rest_is_kept(self):
        out = tables.sync(self.DOCUMENT, _catalog())

        assert "Hand-written prose." in out and "Trailing prose." in out
        assert "stale" not in out
        assert "| Tool" in out

    def test_syncing_twice_changes_nothing_the_second_time(self):
        once = tables.sync(self.DOCUMENT, _catalog())

        assert tables.sync(once, _catalog()) == once

    def test_a_missing_marker_pair_is_reported_not_invented(self):
        with pytest.raises(SystemExit, match="Features"):
            tables.sync("# Tools\n\nno markers here\n", _catalog())

    def test_a_repeated_marker_pair_is_refused(self):
        document = self.DOCUMENT + self.DOCUMENT.split("\n\n", 1)[1]

        with pytest.raises(SystemExit, match="found 2"):
            tables.sync(document, _catalog())


def _written(tmp_path, monkeypatch, catalog, document_text):
    """A ``(catalogue, document)`` pair on disk, pointed at by the module's constants.

    ``TOOL_NAMES`` is pointed at the fixture's one tool too: the real 101 names would
    make ``validate`` report a hundred missing entries for a catalogue that exists to
    test the sync, not the population.
    """
    data = tmp_path / "tool-evidence.json"
    data.write_text(json.dumps(catalog), encoding="utf-8")
    document = tmp_path / "TOOLS.md"
    document.write_text(document_text, encoding="utf-8")
    monkeypatch.setattr(tables, "JSON_PATH", data)
    monkeypatch.setattr(tables, "CATALOGUE", document)
    monkeypatch.setattr(tables, "TOOL_NAMES", {"fillet"})
    return data, document


class TestMain:
    def test_check_exits_1_on_a_stale_row_and_0_when_current(
        self, tmp_path, monkeypatch, capsys
    ):
        catalog = _catalog()
        _data, document = _written(
            tmp_path,
            monkeypatch,
            catalog,
            "# Tools\n\n<!-- catalogue:start Features -->\n"
            "<!-- catalogue:end Features -->\n",
        )

        assert tables.main([]) == 0
        current = document.read_text(encoding="utf-8")
        assert "| `fillet`" in current
        assert tables.main(["--check"]) == 0

        catalog["tools"][0]["cases"][0]["case"] = "renamed case"
        _data.write_text(json.dumps(catalog), encoding="utf-8")

        assert tables.main(["--check"]) == 1
        reported = capsys.readouterr()
        assert "fillet: docs/TOOLS.md is stale" in reported.err
        assert "renamed case" in reported.out  # the diff, so a reader can see the row
        assert document.read_text(encoding="utf-8") == current  # --check wrote nothing

    def test_a_catalogue_with_errors_is_refused_and_writes_nothing(
        self, tmp_path, monkeypatch, capsys
    ):
        catalog = _catalog()
        del catalog["tools"][0]["cases"][0]["pr"]
        _data, document = _written(tmp_path, monkeypatch, catalog, "# Tools\n")

        assert tables.main([]) == 1
        assert "pr" in capsys.readouterr().err
        assert document.read_text(encoding="utf-8") == "# Tools\n"

    def test_a_missing_marker_pair_is_printed_rather_than_raised(
        self, tmp_path, monkeypatch, capsys
    ):
        _written(tmp_path, monkeypatch, _catalog(), "# Tools\n\nno markers here\n")

        assert tables.main([]) == 1
        assert "Features" in capsys.readouterr().err


def test_the_committed_document_matches_the_committed_data(capsys):
    """The real pair, not a fixture: a green suite means docs/ is not stale.

    Every other ``--check`` test above points the writer at ``tmp_path``, so the file
    this repository ships could fall behind its data with the suite still green.
    """
    assert tables.main(["--check"]) == 0
    assert "the tables match the catalogue" in capsys.readouterr().out


def test_the_real_catalogue_leaves_exactly_one_tool_untested():
    """`AGENTS.md` says one tool is a backlog; a second would be drift."""
    catalog = load(EVIDENCE_JSON)

    untested = [entry["tool"] for entry in catalog["tools"] if not is_tested(entry)]

    assert untested == ["auto_constrain"]


#: A rendered block's first marker: the whole line, as ``sync`` matches it.
_START_MARKER = re.compile(r"^<!-- catalogue:start (.+) -->$", re.MULTILINE)


def test_the_documents_sections_are_the_declared_groups_in_order():
    """``GROUPS`` claims to be the document's sections in file order.

    Nothing else checks the document itself: a section moved, renamed or dropped while
    ``GROUPS`` kept the old order would render every table into a pair the reader no
    longer expects, and the sync would still exit 0.  Only a marker at the start of a
    line counts - a prose mention of the pair sits mid-line.
    """
    document = TOOLS_MD.read_text(encoding="utf-8")

    assert _START_MARKER.findall(document) == list(GROUPS)


def _checked(tmp_path, monkeypatch, catalog):
    """A catalogue on disk, pointed at by the checker's own constant."""
    path = tmp_path / "tool-evidence.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(checker, "JSON_PATH", path)
    return path


class TestCheckProven:
    def test_a_catalog_missing_a_tool_exits_non_zero(
        self, tmp_path, monkeypatch, capsys
    ):
        _checked(tmp_path, monkeypatch, _catalog())

        assert checker.main([]) == 1
        # The fixture's one entry is a real tool; the other hundred are missing.
        assert "chamfer: no entry" in capsys.readouterr().err

    def test_an_untested_case_whose_note_is_not_yet_is_refused(self):
        catalog = _catalog(
            cases=[{"case": "tapered face", "tested": False, "note": "not yet"}]
        )

        problems = checker.check(catalog)

        assert any("'not yet' is a placeholder" in problem for problem in problems), (
            problems
        )

    def test_a_malformed_pass_is_reported_rather_than_raised(
        self, tmp_path, monkeypatch, capsys
    ):
        # A pass with no date: `tested_of` indexes the field the case is missing, so a
        # summary derived before the problems are printed raises over the sentence that
        # names the problem instead of printing it.
        _checked(tmp_path, monkeypatch, _catalog(cases=[{"case": "x", "tested": True}]))

        assert checker.main([]) == 1
        assert "needs a date" in capsys.readouterr().err

    def test_live_mismatch_when_the_catalog_says_untested_and_the_call_answers(self):
        catalog = _catalog(
            cases=[{"case": "all", "tested": False, "note": "not exercised"}]
        )

        problems = checker.live_mismatches({"fillet": {"ok": True}}, catalog)

        assert problems == [
            "fillet: the catalogue says untested, the call answered ok - record it"
        ]

    def test_live_mismatch_when_the_catalog_says_tested_and_the_call_refuses(self):
        reply = {
            "ok": False,
            "error_kind": "BODY_NOT_FOUND",
            "error_message": "no body named Box",
        }

        problems = checker.live_mismatches({"fillet": reply}, _catalog())

        assert problems == [
            "fillet: the catalogue says tested, the call answered BODY_NOT_FOUND: "
            "no body named Box"
        ]

    def test_not_probed_names_a_tested_tool_the_live_run_could_not_reach(self):
        notes = checker.not_probed({}, _catalog())

        assert notes == [
            "fillet: tested, but --live sent it no call here (no root body to name, "
            "or no LIVE_CALLS entry)"
        ]

    def test_not_probed_leaves_an_untested_tool_out(self):
        catalog = _catalog(
            cases=[{"case": "all", "tested": False, "note": "not exercised"}]
        )

        assert checker.not_probed({}, catalog) == []

    def test_the_real_catalogue_has_no_placeholder_note(self):
        """The placeholder rule is this script's own, so the shipped file is its gate.

        ``validate`` refuses an untested case with no note; the one rule it leaves out
        is a note that is there and says nothing, which is what a real file can carry.
        """
        assert checker.main([]) == 0
