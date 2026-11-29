#!/usr/bin/env python3
"""Check which tools have been answered by a real Fusion, and optionally re-probe.

``docs/tool-evidence.json`` records, per tool, every attempt made against a real Fusion:
when it was made, against which build, in which PR, and what it measured.  The tables of
``docs/TOOLS.md`` are rendered from that file, so a cell cannot drift from the record it
sits beside; what can drift is the record and the tools.  Three invented ``adsk`` names
in this repo's history were all found by hand, and ``scripts/check_fusion_api.py``
proves *names* - neither says a tool was ever called, or that the answer it gave was the
answer its entry claims.  This script is that record's guard.

    uv run python scripts/check_proven.py         # validate the catalogue
    uv run python scripts/check_proven.py --live  # also probe the read-only tools
    uv run python scripts/check_proven.py --live --host 127.0.0.1 --port 9876

The default run needs no Fusion and no network: it checks that every tool in
``src/fusion360_mcp/tools.py`` has exactly one entry, that no entry names a tool that
does not exist, and that every passing case cites a date, an ``app.version`` and a PR.
``scripts/tool_catalogue.validate`` is what judges that shape; this script adds the one
rule the data model leaves out, an untested case whose note says nothing.

``--live`` sends the read-only tools in ``LIVE_CALLS``/``LIVE_BODY_CALLS`` to the
running add-in and reports a mismatch **in either direction**: a tool the catalogue says
was tested that answers a refusal, and a tool it says untested that answers ``ok`` (the
catalogue is then out of date, not wrong). It is a subset on purpose: most mutations
cannot be smoke-called without arguments, and a mutation's evidence is a measured
envelope in a PR body, not something this script can reproduce. A *tested* tool it sends
no call to is reported as not probed, never as passing.

Two of those probes touch the session: ``cam_list_setups`` activates the Manufacture
workspace, and ``render_view`` repositions the camera for its capture and restores it
before returning.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

from fusion360_mcp.tools import _READ_ONLY, TOOLS

ROOT = Path(__file__).resolve().parents[1]
JSON_PATH = ROOT / "docs" / "tool-evidence.json"

#: Words that fill the "why" slot without saying anything.  ``validate`` refuses a note
#: that is empty; ``not yet`` passes that rule and answers nothing, which is the shape
#: the old four-cell table refused outright.
_PLACEHOLDER_RE = re.compile(
    r"^(not yet|todo|tbd|n/?a|unknown|none|nothing|-+)\.?$", re.IGNORECASE
)

#: The read-only calls that need no name from the document, keyed by tool name.  A
#: *tested* tool absent from both dicts is reported by ``not_probed``.
LIVE_CALLS: dict[str, dict] = {
    "ping": {},
    "get_scene_info": {},
    "get_design_type": {},
    "list_components": {},
    "get_parameters": {},
    "cam_list_setups": {},
    "render_view": {"view": "iso"},
}

#: Tools whose call needs a name from the open document, and the parameter each spells
#: it with; `--live` fills it in from `get_scene_info`'s first body.  Five tools, two
#: spellings - passing both is refused as an unexpected argument.
LIVE_BODY_CALLS: dict[str, str] = {
    "list_faces": "body_name",
    "list_edges": "body_name",
    "get_physical_properties": "body_name",
    "get_object_info": "name",
    "get_bounding_box": "name",
}


#: The catalogue's honesty depends on `--live` never mutating the caller's document, so
#: the subset is checked against the tool annotation that says which tools are
#: read-only - a mutating tool added here would otherwise be executed silently.
_LIVE_TOOLS = frozenset(LIVE_CALLS) | frozenset(LIVE_BODY_CALLS)
assert _LIVE_TOOLS <= _READ_ONLY, f"not read-only: {sorted(_LIVE_TOOLS - _READ_ONLY)}"


def _model():
    """``scripts/tool_catalogue.py`` by path - one data model for the two readers.

    ``scripts/`` is on ``sys.path`` only when this file is *run*, and the repo root only
    when it is *imported*: a plain ``from scripts.tool_catalogue import …`` resolves in
    exactly one of the two ways this script is used.  So the data model is loaded from
    its own path with ``importlib``, as ``tests/test_sync_mirrors.py`` loads
    ``scripts/sync_mirrors.py``.
    """
    path = ROOT / "scripts" / "tool_catalogue.py"
    spec = importlib.util.spec_from_file_location("tool_catalogue", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: ``load``, ``validate``, ``tested_of`` and ``build_of``: the file's rules live there,
#: so the document and this check can never be judged by two different readings of it.
_MODEL = _model()


def _placeholder_notes(catalog: dict) -> list[str]:
    """Untested cases whose note is a placeholder rather than a reason.

    A case that has not been exercised owes the reader what is missing; ``not yet`` is
    the sentence that says nothing, and it is the one rule ``validate`` does not carry.
    """
    problems: list[str] = []
    for entry in catalog.get("tools", []):
        name = entry.get("tool", "?")
        for case in entry.get("cases") or []:
            if case.get("tested") is not False:
                continue
            note = case.get("note")
            if isinstance(note, str) and _PLACEHOLDER_RE.fullmatch(note.strip()):
                problems.append(
                    f"{name} / {case.get('case', '?')!r}: {note.strip()!r} is a "
                    "placeholder, not a reason: say what is missing"
                )
    return problems


def check(catalog: dict) -> list[str]:
    """Every problem with the catalogue, as messages a caller can act on."""
    names = {tool["name"] for tool in TOOLS}
    return _MODEL.validate(catalog, names) + _placeholder_notes(catalog)


def _by_tool(catalog: dict) -> dict[str, dict]:
    """The catalogue's entries keyed by tool name.

    A duplicate collapses here; ``validate`` is what reports one, and the live check
    only reads a tool's derived state.
    """
    return {
        entry["tool"]: entry
        for entry in catalog.get("tools", [])
        if isinstance(entry.get("tool"), str)
    }


def _send(connection, tool: str, params: dict) -> dict:
    """One reply, with a bridge failure turned into a reply rather than a traceback.

    Three exceptions, because the client raises all three: ``FusionError`` for a
    structured refusal, ``ConnectionError`` when a *read-only* command's retries are
    exhausted - a wedged main thread, which is a failed probe rather than a reason to
    traceback out of one - and ``ValueError`` when the reply line is not JSON.
    """
    from fusion360_mcp.connection import FusionError

    try:
        return connection.send_command(tool, params)
    except (FusionError, ConnectionError, ValueError) as exc:
        return {
            "ok": False,
            # `CONNECTION_LOST` is this script's own tag for a client-side failure; the
            # wire's kinds are the ones `_hints` documents.
            "error_kind": getattr(exc, "error_kind", "CONNECTION_LOST"),
            "error_message": str(exc),
        }


def probe(host: str | None, port: int | None) -> dict[str, dict] | None:
    """Send the read-only calls to Fusion; return tool -> its reply, or None if there is
    no add-in to ask.  ``main`` probes only a catalogue ``check`` found no problems in,
    because every verdict below is read off the state those problems would spoil."""
    from fusion360_mcp.connection import Fusion360Connection

    if host is not None and port is not None:
        connection = Fusion360Connection(host=host, port=port)
    elif host is not None:
        connection = Fusion360Connection(host=host)
    elif port is not None:
        connection = Fusion360Connection(port=port)
    else:
        connection = Fusion360Connection()
    if not connection.connect():
        print("not connected: is the Fusion360MCP add-in running?", file=sys.stderr)
        return None

    replies: dict[str, dict] = {}
    try:
        replies["get_scene_info"] = _send(connection, "get_scene_info", {})
        bodies = replies["get_scene_info"].get("bodies") or []
        body_name = bodies[0].get("name") if bodies else None

        for tool, params in LIVE_CALLS.items():
            if tool == "get_scene_info":
                continue  # already answered above, for the body name
            replies[tool] = _send(connection, tool, params)
        if body_name is not None:
            for tool, parameter in LIVE_BODY_CALLS.items():
                replies[tool] = _send(connection, tool, {parameter: body_name})
    finally:
        connection.disconnect()
    return replies


def live_mismatches(replies: dict[str, dict], catalog: dict) -> list[str]:
    """Calls whose reply contradicts the entry, in either direction."""
    by_tool = _by_tool(catalog)
    problems: list[str] = []
    for tool, reply in sorted(replies.items()):
        entry = by_tool.get(tool)
        if entry is None:
            continue
        tested = _MODEL.tested_of(entry)
        answered = reply.get("ok") is True
        if tested and not answered:
            problems.append(
                f"{tool}: the catalogue says tested, the call answered "
                f"{reply.get('error_kind')}: {reply.get('error_message')}"
            )
        elif not tested and answered:
            problems.append(
                f"{tool}: the catalogue says untested, the call answered ok - record it"
            )
    return problems


def not_probed(replies: dict[str, dict], catalog: dict) -> list[str]:
    """Tested tools `--live` could not call.  Information, not a failure.

    Most of the catalogue is mutations, which cannot be smoke-called without arguments,
    so a non-zero exit for "not probed" would make ``--live`` useless as a check.
    """
    by_tool = _by_tool(catalog)
    return [
        f"{tool}: tested, but --live sent it no call here (no root body to name, "
        "or no LIVE_CALLS entry)"
        for tool in sorted(set(by_tool) - set(replies))
        if _MODEL.tested_of(by_tool[tool])
    ]


def _report_problems(problems: list[str]) -> None:
    """The problem sentences and their count, on stderr."""
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"{len(problems)} problem(s)", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate docs/tool-evidence.json against the tools."
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="also probe the read-only tools against a running Fusion",
    )
    parser.add_argument(
        "--host", default=None, help="default: the package's (FUSION_MCP_HOST)"
    )
    parser.add_argument(
        "--port",
        default=None,
        type=int,
        help="default: the package's (FUSION_MCP_PORT)",
    )
    args = parser.parse_args(argv)

    catalog = _MODEL.load(JSON_PATH)
    problems = check(catalog)
    if problems:
        # Reported before anything is derived from the catalogue: `tested_of` indexes a
        # pass's `date`, which is what a malformed pass lacks, so a summary derived
        # first would raise over the sentences that name the problem.  `--live` waits
        # for a valid catalogue too - a probe's verdicts are read off the same state.
        _report_problems(problems)
        return 1

    entries = catalog.get("tools", [])
    tested = sum(1 for entry in entries if _MODEL.tested_of(entry))
    print(
        f"{JSON_PATH.name}: {len(entries)} entries, {tested} tested, "
        f"{len(entries) - tested} untested"
    )

    if args.live:
        replies = probe(args.host, args.port)
        if replies is not None:
            problems.extend(live_mismatches(replies, catalog))
            print(f"probed {len(replies)} read-only tool(s) live")
            for note in not_probed(replies, catalog):
                print(note)
        else:
            problems.append(
                "--live could not reach Fusion; the catalogue was checked alone"
            )

    if problems:
        _report_problems(problems)
        return 1
    print(json.dumps({"entries": len(entries), "tested": tested, "ok": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
