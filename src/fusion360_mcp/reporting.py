"""The client half of ``report_issue``: a journal of recent calls, and a scrubber.

Nothing here touches Fusion. This module runs in the MCP server's process, imports
only the standard library, and never dials the add-in.

The journal is memory-only — a deque of the last ``JOURNAL_LIMIT`` routed calls,
arguments and failure envelope, never a tool's answer, which can be an entire design
tree. It is never written to disk and it dies with the process.

``scrub`` is the one place personal data is removed, and it runs before anything is
shown to a human or leaves the process. Nothing leaves the process at all until the
user confirms a draft (``confirmed=true`` with a live draft id), which the filing
chain built on top of this module enforces.
"""

from __future__ import annotations

import getpass
import re
import socket
import time
from collections import deque
from pathlib import Path
from typing import Any

# How many calls the journal remembers. Enough to describe "what did you do before
# this failed", short enough that the draft built from it stays a readable issue.
JOURNAL_LIMIT = 20

_journal: deque[dict[str, Any]] = deque(maxlen=JOURNAL_LIMIT)

# What each rule is called on the human's screen, and the order the draft lists them
# in. A count the draft cannot label would vanish from that screen, so this is the
# single source of labels: `scrub` returns its keys and nothing else.
REDACTION_LABELS: dict[str, str] = {
    "home": "home directory → ~",
    "host": "machine name → <host>",
    "user": "user name → <user>",
    "path": "absolute path → its file name",
    "design": "design file path → <path>",
}

# A design file's path carries the customer's project names, so the whole path becomes
# a placeholder. These run before the path rule, which would otherwise leave the
# design's name behind as a file name. The home pass has already run, so the second
# form — a path under `~` — has to be matched too, and a name with a space or an
# apostrophe in it ("Bracket v3.f3d", "Bob's Bracket.f3d") is the normal case, not the
# exception, so the body stops only at a double quote or a newline. A design on a
# network share arrives as a UNC root, which has neither drive letter nor tilde, and
# it is the server or share name that would otherwise escape. A `file:` URI, RFC 8089's
# relative and absolute forms alike, is named as a design path even when the path behind
# it is a POSIX one. IGNORECASE because the extension of a `.F3D` on a case-insensitive
# filesystem is the same design. The lookbehind keeps a root from being the tail of
# something else: the drive form excludes `/` as well as `:`, since `X:/` after a slash
# is still a path and `file:///D:/proj/Bob's Bracket.f3d` is one that must be scrubbed,
# while the POSIX form excludes both, since its root is a bare `/` and the `//` of a URL
# is not a path root. Only the POSIX form needs `:` to keep `https://x.test/a.f3d` a
# URL: the drive form's `\w` already refuses the `s:/` of `https://`, and a `:` in front
# of a drive root is a scheme's colon (`file:C:/proj/Bracket v3.f3d`), not the root's.
_DESIGN_PATTERNS = (
    re.compile(
        r"(?<![\w.~-])(?:[A-Za-z]:[\\/]|~[\\/]|\\\\[A-Za-z0-9.$_-]+[\\/]|file:(?://)?)"
        r'[^"\n]*?\.(?:f3d|f3z|f3dhub)\b',
        re.IGNORECASE,
    ),
    re.compile(r'(?<![\w.~:/-])(?:~/|/)[^"\n]*?\.(?:f3d|f3z|f3dhub)\b', re.IGNORECASE),
)

# Any other absolute path keeps only its last component: the file name is what makes a
# traceback readable, the directories above it are what name a person or a project.
# `~` is excluded because the home pass already left it there on purpose — the tilde
# says "under home" without saying whose. A UNC root is absolute too, and the server and
# the share above the file name are network identity, so it is reduced the same way.
_PATH_PATTERNS = (
    re.compile(
        r'(?<![~\w])(?:[A-Za-z]:[\\/]|\\\\[A-Za-z0-9.$_-]+[\\/])[^\s"\']*[^\s"\'\\/]'
    ),
    re.compile(r'(?<![\w.~:/-])/(?:[^/\s"\']+/)+[^\s"\'/\]]*'),
)


def record(
    tool: str,
    params: dict[str, Any],
    *,
    result: dict[str, Any] | None = None,
    error_kind: str = "",
    error_message: str = "",
    hints: list[str] | None = None,
    traceback_text: str = "",
) -> None:
    """Journal one routed call: its name, its arguments and, on failure, the envelope.

    The arguments are copied and ``image_base64`` is dropped from them: a rendered view
    is megabytes of the user's design and never belongs in a journal. A success keeps
    nothing from what the tool answered — a ``get_scene_info`` reply is a whole design
    tree — with one exception, ``app_version``: one version string from ``health``,
    which the issue body needs to name the Fusion build.
    """
    stored = {key: value for key, value in params.items() if key != "image_base64"}
    app_version = str(result.get("app_version") or "") if result is not None else ""

    if result is not None:
        # A handler failure arrives as `ok: false` inside a successful reply, never as
        # an exception: its envelope is the only place the add-in's traceback exists.
        ok = result.get("ok") is not False
        if not ok:
            error_kind = str(result.get("error_kind") or "")
            error_message = str(result.get("error_message") or "")
            hints = list(result.get("hints") or [])
            traceback_text = str(result.get("traceback") or "")
    else:
        ok = error_kind == ""

    if ok:
        error_kind, error_message, hints, traceback_text = "", "", [], ""

    entry: dict[str, Any] = {
        "tool": tool,
        "params": stored,
        "ok": ok,
        "error_kind": error_kind,
        "error_message": error_message,
        "hints": list(hints or []),
        "traceback": traceback_text,
        "ts": time.time(),
    }
    if app_version:
        entry["app_version"] = app_version
    _journal.append(entry)


def journal() -> list[dict[str, Any]]:
    """The journalled calls, oldest first. A copy: clearing it does not forget them."""
    return list(_journal)


def reset_journal() -> None:
    """Forget every journalled call."""
    _journal.clear()


def _file_name(match: re.Match[str]) -> str:
    """The last component of an absolute path, or `<path>` when it has none."""
    name = re.split(r"[\\/]", match.group(0))[-1]
    return name or "<path>"


def scrub(
    text: str,
    *,
    home: str | None = None,
    user: str | None = None,
    host: str | None = None,
) -> tuple[str, dict[str, int]]:
    """Remove personal data from `text`, returning it with a count per rule that fired.

    The three identities default to this machine's, read here rather than at import so
    a test can name its own. The counts are keyed by ``REDACTION_LABELS`` and list only
    the rules that fired, in its order, so the draft can tell the human exactly what
    was taken out.
    """
    if home is None:
        home = str(Path.home())
    if user is None:
        user = getpass.getuser()
    if host is None:
        host = socket.gethostname()

    fired: dict[str, int] = {}

    # 1. The home directory keeps its shape but loses the name. Both spellings of the
    #    separator, since a path reaches a message either way.
    if home:
        for variant in dict.fromkeys((home, home.replace("\\", "/"))):
            fired["home"] = fired.get("home", 0) + text.count(variant)
            text = text.replace(variant, "~")

    # 2. A design file's whole path becomes a placeholder, before the path rule below
    #    can leave the design's name behind as a file name.
    for pattern in _DESIGN_PATTERNS:
        text, count = pattern.subn("<path>", text)
        fired["design"] = fired.get("design", 0) + count

    # 3. Any other absolute path keeps only its file name.
    for pattern in _PATH_PATTERNS:
        text, count = pattern.subn(_file_name, text)
        fired["path"] = fired.get("path", 0) + count

    # 4. The machine and the account, matched literally. Host first: a user name is
    #    very often a prefix of the host name, and rewriting the shorter one first
    #    would leave the host half-replaced. A one- or two-letter name is skipped — it
    #    would rewrite ordinary prose instead of an identity.
    for key, value in (("host", host), ("user", user)):
        if value and len(value) >= 3:
            fired[key] = fired.get(key, 0) + text.count(value)
            text = text.replace(value, f"<{key}>")

    counts = {key: fired[key] for key in REDACTION_LABELS if fired.get(key)}
    return text, counts
