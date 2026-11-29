"""The package holds no copy of the add-in's tables: it imports the add-in's files."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from fusion360_mcp import _canonical, _mutation_commands, _rules, hints

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_the_checkout_copy_is_found_two_levels_above_the_package(tmp_path):
    package = tmp_path / "src" / "fusion360_mcp"
    package.mkdir(parents=True)
    checkout = tmp_path / "addon" / "server"
    checkout.mkdir(parents=True)
    (checkout / "hints.py").touch()

    assert _canonical.server_dir(package) == checkout


def test_the_installed_copy_wins_when_both_exist(tmp_path):
    package = tmp_path / "site-packages" / "fusion360_mcp"
    installed = package / "addon" / "server"
    installed.mkdir(parents=True)
    (installed / "hints.py").touch()
    checkout = tmp_path / "addon" / "server"
    checkout.mkdir(parents=True)
    (checkout / "hints.py").touch()

    assert _canonical.server_dir(package) == installed


def test_a_layout_with_neither_copy_is_refused_naming_both_paths(tmp_path):
    package = tmp_path / "src" / "fusion360_mcp"
    package.mkdir(parents=True)

    with pytest.raises(ImportError) as refused:
        _canonical.server_dir(package)

    message = str(refused.value)
    assert str(package / "addon" / "server") in message
    assert str(tmp_path / "addon" / "server") in message


def test_the_installed_layout_is_this_checkout():
    assert _canonical.server_dir() == REPO_ROOT / "addon" / "server"


def test_load_registers_the_add_in_under_a_private_namespace():
    module = _canonical.load("hints")

    assert module.__name__ == "fusion360_mcp._addon_server.hints"
    assert module.__file__ is not None
    assert Path(module.__file__).resolve() == (
        REPO_ROOT / "addon" / "server" / "hints.py"
    )
    assert module is _canonical.load("hints"), "loaded twice"


def test_adopt_copies_the_namespace_and_keeps_the_shims_identity():
    namespace: dict[str, object] = {"__name__": "fusion360_mcp.synthetic"}

    _canonical.adopt(namespace, "hints")

    canonical = _canonical.load("hints")
    assert namespace["classify"] is canonical.classify
    assert namespace["_KIND_HINTS"] is canonical._KIND_HINTS
    assert namespace["__name__"] == "fusion360_mcp.synthetic"


def test_hints_is_the_canonicals_objects():
    canonical = _canonical.load("hints")

    assert hints.classify is canonical.classify
    assert hints.Refusal is canonical.Refusal
    assert hints._KIND_HINTS is canonical._KIND_HINTS


def test_one_hints_module_whichever_entry_point_is_imported_first():
    """`server` imports `hints` at module scope, a client may import it directly."""
    code = (
        "import sys, fusion360_mcp.server, fusion360_mcp.hints as shim;"
        "canonical = sys.modules['fusion360_mcp._addon_server.hints'];"
        "assert shim.classify is canonical.classify;"
        "assert shim.Refusal is canonical.Refusal"
    )

    done = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True
    )

    assert done.returncode == 0, done.stderr


def test_rules_and_the_mutation_set_are_the_canonicals_objects():
    assert _rules.EDGE_SELECTIONS is _canonical.load("rules").EDGE_SELECTIONS
    assert _rules.sketch_plane_z_note is _canonical.load("rules").sketch_plane_z_note

    mutations = _canonical.load("mutation_commands")
    assert _mutation_commands.MUTATION_COMMANDS is mutations.MUTATION_COMMANDS
    assert _mutation_commands.no_op_warning is mutations.no_op_warning


def test_a_refusal_rules_builds_is_the_class_hints_classifies():
    """Two `Refusal` classes would send every refusal through the regex table."""
    refusal = _rules._hints.Refusal("INVALID_INPUT", "why")

    assert type(refusal) is hints.Refusal
    assert hints.classify(refusal)[0] == "INVALID_INPUT"
