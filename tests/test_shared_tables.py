"""The package holds no copy of the add-in's tables: it imports the add-in's files."""

from __future__ import annotations

from pathlib import Path

import pytest

from fusion360_mcp import _canonical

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
