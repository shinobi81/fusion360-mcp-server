"""The catalogue's data model: what the JSON may say, and what it may not."""

import json

from scripts.tool_catalogue import GROUPS, build_of, load, passing_cases, validate

# `tested_of` is aliased because pytest collects any module-level function whose name
# starts with `test`, and a name imported here is module-level here.
from scripts.tool_catalogue import tested_of as is_tested


def _catalog(**overrides):
    entry = {
        "tool": "fillet",
        "group": "Features",
        "order": 5,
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

    def test_a_control_character_in_a_label_is_refused(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["case"] = "a\nb"

        errors = validate(catalog, {"fillet"})

        assert any("control" in error for error in errors), errors

    def test_a_control_character_in_a_measurement_is_refused(self):
        catalog = _catalog()
        catalog["tools"][0]["cases"][0]["measured"] = "mass 625.49	-> 623.14 g"

        errors = validate(catalog, {"fillet"})

        assert any("control" in error for error in errors), errors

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
