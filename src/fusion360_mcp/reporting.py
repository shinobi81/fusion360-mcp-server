"""The client half of ``report_issue``: a journal, a scrubber, and a draft.

Nothing here touches Fusion. This module runs in the MCP server's process, imports
only the standard library, and never dials the add-in.

The journal is memory-only — a deque of the last ``JOURNAL_LIMIT`` routed calls,
arguments and failure envelope, never a tool's answer, which can be an entire design
tree. It is never written to disk and it dies with the process.

``scrub`` is the one place personal data is removed, and it runs before anything is
shown to a human or leaves the process. Nothing leaves the process at all until the
user confirms a draft (``confirmed=true`` with a live draft id), which the filing
chain built on top of this module enforces.

``build_draft`` turns the journal into the title and body a human approves: one scrub
pass over the assembled text, so the agent's own prose is covered like the envelope.

``file_issue`` files an approved draft through ``gh``, then a token, then nothing — the
prefilled form link — so every outcome leaves the human a usable issue.
"""

from __future__ import annotations

import getpass
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable, Mapping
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


# --- the draft ---------------------------------------------------------------

# How many calls the body lists, and how much of one call's arguments it shows. A step
# reads as the call it was (`draw_rectangle(width=5, height=3)`), because that is what
# the human retypes; `STEP_PARAM_LIMIT` caps the arguments of one step, applied once in
# `_render_params`.
STEPS_LIMIT: int = 10
STEP_PARAM_LIMIT: int = 2000

_TRUNCATED = "… (truncated)"
_FAILED_HERE = "   ← failed here"
_CLAUSE_LIMIT = 72
_SUMMARY_LIMIT = 80
_TRACEBACK_LIMIT = 4000
_MARKER = "<!-- filed from fusion360-mcp-server, with the user's approval -->"
_NO_STEPS = "(no tool calls recorded in this session)"
_NO_FAILURE_ENVELOPE = (
    "No failure was recorded: this report describes something the envelope "
    "does not show."
)
# The form's own first component option, which is the half this module files from.
_COMPONENT = "MCP server (Python side)"
TEMPLATE_FIELDS: frozenset[str] = frozenset(
    {
        "fusion-build",
        "component",
        "tool",
        "version",
        "steps",
        "expected",
        "actual",
        "log",
    }
)
# Everything but the log is prefilled on the link: a log is a file the human attaches
# if they choose, and the form says so.
PREFILLED_FIELDS: frozenset[str] = TEMPLATE_FIELDS - {"log"}


def _package_version() -> str:
    """The installed server's version, read rather than typed."""
    try:
        return importlib.metadata.version("fusion360-mcp-server")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _render_params(params: dict[str, Any]) -> str:
    """A call's arguments as call syntax: ``key=<json value>``, comma-joined, capped.

    A rendered view is up to 2 MB of the user's design and never belongs in a draft, so
    the one key ``record`` already drops from the journal is dropped here too: a draft
    is built from the list of entries it is handed, whoever handed it over.
    """
    rendered = ", ".join(
        f"{key}={json.dumps(value, sort_keys=True, default=str)}"
        for key, value in sorted(params.items())
        if key != "image_base64"
    )
    return (
        rendered
        if len(rendered) <= STEP_PARAM_LIMIT
        else rendered[:STEP_PARAM_LIMIT] + _TRUNCATED
    )


def _title(failure: dict[str, Any] | None, summary: str) -> str:
    """What the issue is called: the failure, or the human's own summary.

    The message is cut at its first sentence, and the whole `` — clause`` part is
    dropped when there is nothing to put there: `fillet: REGEN_FAILED — ` reads as a
    broken title, not as a truncated one.
    """
    if failure is None:
        return summary[:_SUMMARY_LIMIT] or "Problem report"
    head = f"{failure.get('tool', '')}: {failure.get('error_kind', '')}"
    clause = re.split(r"[.\n]", str(failure.get("error_message") or ""), maxsplit=1)[
        0
    ].strip()
    return f"{head} — {clause[:_CLAUSE_LIMIT]}" if clause else head


def _traceback_tail(text: str) -> str:
    """The last 4000 characters of a traceback, from a line boundary.

    The last frames are the ones nearest the failure, so the head is what goes first —
    and the body says so, since a traceback that starts on a `File` line otherwise
    reads as a complete one.
    """
    if len(text) <= _TRACEBACK_LIMIT:
        return text
    head, newline, tail = text[-_TRACEBACK_LIMIT:].partition("\n")
    return "(earlier frames dropped)\n" + (tail if newline else head)


def _envelope(failure: dict[str, Any] | None) -> str:
    """The failure as data: the three fields, its hints and its traceback."""
    if failure is None:
        return f"### Envelope\n{_NO_FAILURE_ENVELOPE}"
    fields = ["ok: false", f"error_kind: {failure.get('error_kind', '')}"]
    message = str(failure.get("error_message") or "")
    if message:
        fields.append(f"error_message: {message}")
    lines = ["### Envelope", " · ".join(fields)]
    hints = [str(hint) for hint in failure.get("hints") or []]
    if hints:
        lines.append("hints:")
        lines.extend(f"  - {hint}" for hint in hints)
    traceback_text = str(failure.get("traceback") or "")
    if traceback_text:
        lines.extend(("traceback:", _traceback_tail(traceback_text)))
    return "\n".join(lines)


def _body(
    *,
    failure: dict[str, Any] | None,
    summary: str,
    expected: str,
    actual: str,
    steps: list[str],
    version: str,
    fusion_build: str,
) -> str:
    """The issue body, assembled from the blocks a maintainer reads in order."""
    blocks = [_MARKER]
    if failure is not None:
        tool_line = (
            f"**Tool:** {failure.get('tool', '')} — `{failure.get('error_kind', '')}`"
        )
        message = str(failure.get("error_message") or "")
        blocks.append(f"{tool_line}\n{message}" if message else tool_line)
    prose = [
        f"**{label}:** {value}"
        for label, value in (
            ("Summary", summary),
            ("Expected", expected),
            ("Actual", actual),
        )
        if value
    ]
    if prose:
        blocks.append("\n".join(prose))
    numbered = "\n".join(f"{number}. {step}" for number, step in enumerate(steps, 1))
    blocks.append(f"### Steps to reproduce\n{numbered or _NO_STEPS}")
    blocks.append(_envelope(failure))
    blocks.append(
        f"### Environment\nserver {version} · Python {platform.python_version()}"
        f" · {platform.system()} · Fusion {fusion_build}"
    )
    return "\n\n".join(blocks)


def build_draft(
    params: dict[str, Any],
    *,
    entries: list[dict[str, Any]],
    version: str,
    repo: str,
    home: str | None = None,
    user: str | None = None,
    host: str | None = None,
) -> dict[str, Any]:
    """Assemble the title and body that would be filed, from journalled ``entries``.

    ``params`` is the agent's side of the report: ``summary``, ``expected``, ``actual``
    and ``failure_index``. The last three keyword arguments are the scrubber's own, so a
    test can hand it paths that are not this machine's.

    The whole assembled body, the title and each returned step go through ``scrub`` once
    each — the agent's prose included, since a leak the tests cannot see is the failure
    this feature would be blamed for. ``**Redacted:**`` is appended afterwards, so its
    placeholders are never counted as their own redaction.

    A draft with no failure in ``entries`` carries ``fingerprint: None``: there is no
    failure to deduplicate, so every such report files.
    """
    positions = [
        index for index, entry in enumerate(entries) if entry.get("ok") is False
    ]
    position = None
    if positions:
        index = min(max(int(params.get("failure_index") or 0), 0), len(positions) - 1)
        position = positions[-1 - index]
    failure = entries[position] if position is not None else None

    # The calls that led to the reported failure, or every call when the problem is not
    # a failure at all — an agent can report wrong geometry.
    window = (entries if position is None else entries[: position + 1])[-STEPS_LIMIT:]
    steps = [
        f"{entry.get('tool', '')}({_render_params(entry.get('params') or {})})"
        + (_FAILED_HERE if position is not None and offset == len(window) - 1 else "")
        for offset, entry in enumerate(window)
    ]

    summary = str(params.get("summary") or "").strip()
    expected = str(params.get("expected") or "").strip()
    actual = str(params.get("actual") or "").strip()
    # The build is what `health` answered in this session, and unknown when it did not:
    # a guessed Fusion version sends a maintainer after the wrong build.
    fusion_build = next(
        (
            str(entry["app_version"])
            for entry in reversed(entries)
            if entry.get("app_version")
        ),
        "unknown",
    )

    body = _body(
        failure=failure,
        summary=summary,
        expected=expected,
        actual=actual,
        steps=steps,
        version=version,
        fusion_build=fusion_build,
    )
    title = _title(failure, summary)
    body, body_counts = scrub(body, home=home, user=user, host=host)
    title, title_counts = scrub(title, home=home, user=user, host=host)
    # `steps` and `title` leave the draft as fields of their own, so each is scrubbed
    # here too: a raw home path in a step argument would otherwise reach whoever renders
    # it. A step is one line of the body scrubbed above, so its counts are already in
    # `body_counts`; counting them again would report the same redaction twice.
    steps = [scrub(step, home=home, user=user, host=host)[0] for step in steps]
    counts = {
        key: body_counts.get(key, 0) + title_counts.get(key, 0)
        for key in REDACTION_LABELS
        if body_counts.get(key) or title_counts.get(key)
    }
    redactions = [f"{REDACTION_LABELS[key]} ({count})" for key, count in counts.items()]
    if redactions:
        body = f"{body}\n\n**Redacted:** {', '.join(redactions)}"

    # Raw values, before the scrub: dedupe answers "this session already filed this
    # one", which must not move when the redaction table does. A draft with no failure
    # carries no fingerprint at all: every such report would otherwise share one key,
    # and the second "the geometry came out wrong" of a session would be answered as
    # already filed instead of filing.
    fingerprint: str | None = None
    if failure is not None:
        tool = str(failure.get("tool") or "")
        error_kind = str(failure.get("error_kind") or "")
        error_message = str(failure.get("error_message") or "")[:200]
        fingerprint = hashlib.sha256(
            f"{tool}\x00{error_kind}\x00{error_message}".encode()
        ).hexdigest()[:16]

    return {
        "ok": True,
        "draft": True,
        "draft_id": secrets.token_hex(4),
        "title": title,
        "body": body,
        "redactions": redactions,
        "steps": steps,
        "would_run": (
            f"gh issue create --repo {repo} --title {title!r} --body <the body above>"
        ),
        "fingerprint": fingerprint,
        "already_filed": None,
    }


def template_url(
    repo: str,
    *,
    title: str,
    steps: list[str],
    expected: str,
    actual: str,
    fusion_build: str,
    tool: str,
    version: str,
) -> str:
    """The prefilled ``bug_report.yml`` link, for when nothing can file the issue.

    ``blank_issues_enabled: false`` means a bare ``issues/new?title=…`` lands on the
    chooser, so the fallback still saves the typing: every field but the log is filled
    from the draft. ``PREFILLED_FIELDS`` says which, and a test holds it against the
    shipped form.

    Every field goes through ``scrub`` first. A URL is not a private channel — it lands
    in browser history, a screenshot and the clipboard — so raw input must not reach it,
    whoever built the link. Text already scrubbed comes out unchanged: the placeholders
    these rules leave behind are not shapes they match again.
    """
    title = scrub(title)[0]
    expected = scrub(expected)[0]
    actual = scrub(actual)[0]
    steps = [scrub(step)[0] for step in steps]
    query = urllib.parse.urlencode(
        {
            "title": title,
            "fusion-build": fusion_build,
            "component": _COMPONENT,
            "tool": tool,
            "version": version,
            "steps": "\n".join(steps),
            "expected": expected,
            "actual": actual,
        }
    )
    return f"https://github.com/{repo}/issues/new?template=bug_report.yml&{query}"


# --- filing ------------------------------------------------------------------


# Where a report goes unless `FUSION_MCP_ISSUE_REPO` names somewhere else: the
# repository this server was published from. A fork reports to itself by setting it.
DEFAULT_REPO: str = "shinobi81/fusion360-mcp-server"
REPO_ENV: str = "FUSION_MCP_ISSUE_REPO"
# Both attempts are bounded here. A human is waiting on the answer, and a credential
# helper waiting on a prompt must not hold the tool call open.
FILE_TIMEOUT: float = 20.0
_REASON_LIMIT = 500
_ISSUE_URL = re.compile(r"https://\S+/issues/(\d+)")
_NO_CREDENTIALS = "no gh on PATH and no GH_TOKEN or GITHUB_TOKEN"

RunResult = subprocess.CompletedProcess[str]
PostResult = tuple[int, dict[str, Any]]


def _repo() -> str:
    """The repository a report is filed against."""
    return os.environ.get(REPO_ENV) or DEFAULT_REPO


def _run(args: list[str]) -> RunResult:
    """Run one ``gh`` command, bounded, reporting a timeout as a failed attempt.

    A ``TimeoutExpired`` leaving this module would be an exception on a tool that
    promises data, so it becomes a return code of ``-1`` with its cause in stderr —
    the same shape a failed command takes, which the caller already answers.
    """
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=FILE_TIMEOUT, check=False
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            args=args, returncode=-1, stdout="", stderr="timed out after 20 s"
        )


def _json_object(raw: bytes) -> dict[str, Any]:
    """An API answer's body as an object; anything else is not data we can read."""
    try:
        payload = json.loads(raw)
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _post(url: str, payload: dict[str, Any], token: str) -> PostResult:
    """POST one issue to the API and answer its status with the decoded body.

    GitHub refuses with a 4xx and a JSON ``message``, so an ``HTTPError`` is an answer
    rather than a failure: it is decoded like any other and its status is what tells
    the caller the issue was not filed.
    """
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=FILE_TIMEOUT) as response:
            return response.status, _json_object(response.read())
    except urllib.error.HTTPError as error:
        return error.code, _json_object(error.read())


def _reason(text: str) -> str:
    """A command's or an API's own words, as one line a human can read."""
    line = " ".join(text.split())
    return line if len(line) <= _REASON_LIMIT else line[:_REASON_LIMIT] + "…"


def _not_filed(
    reason: str, via: str, url: str, *, status: int | None = None
) -> dict[str, Any]:
    """The one shape every attempt that filed nothing answers with.

    The reason is scrubbed here rather than at each call site: it is a command's stderr
    or an API's message, which names a config directory or a remote as readily as the
    rest of this module's text does.
    """
    result: dict[str, Any] = {
        "ok": True,
        "filed": False,
        "reason": scrub(reason)[0],
        "via": via,
        "url": url,
    }
    if status is not None:
        result["status"] = status
    return result


def _authenticated(run: Callable[[list[str]], RunResult], gh_path: str) -> bool:
    """Whether ``gh auth status`` answers clean. A binary that cannot run is not."""
    try:
        return run([gh_path, "auth", "status"]).returncode == 0
    except OSError, subprocess.SubprocessError:
        return False


def file_issue(
    repo: str,
    *,
    title: str,
    body: str,
    url: str,
    run: Callable[[list[str]], RunResult] | None = None,
    post: Callable[[str, dict[str, Any], str], PostResult] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """File one issue: ``gh`` if it is installed and authenticated, then a token.

    ``url`` is the prefilled form link built by ``template_url``, and it is the answer
    to every attempt that filed nothing — a human can always finish the job by hand,
    so a missing credential or a refusal degrades instead of failing.

    Each credential gets one attempt and only one: a ``gh create`` that failed must not
    be retried through the token, since a network error is not a reason to file the same
    issue twice. ``run`` and ``post`` are the seams — no test shells out or opens a
    socket — and ``env`` defaults to this process's environment.
    """
    run = _run if run is None else run
    post = _post if post is None else post
    environment = os.environ if env is None else env

    gh_path = shutil.which("gh")
    if gh_path and _authenticated(run, gh_path):
        try:
            completed = run(
                [
                    gh_path,
                    "issue",
                    "create",
                    "--repo",
                    repo,
                    "--title",
                    title,
                    "--body",
                    body,
                ]
            )
        except (OSError, subprocess.SubprocessError) as error:
            return _not_filed(f"gh could not run: {error}", "gh", url)
        match = _ISSUE_URL.search(completed.stdout)
        if completed.returncode == 0 and match:
            return {
                "ok": True,
                "filed": True,
                "url": match.group(0),
                "issue_number": int(match.group(1)),
                "via": "gh",
            }
        # A zero exit with no URL in it names no issue to show the human, so it is not
        # a filing either.
        said = _reason(completed.stderr or completed.stdout) or "gh said nothing"
        return _not_filed(f"gh could not file the issue: {said}", "gh", url)

    token = environment.get("GH_TOKEN") or environment.get("GITHUB_TOKEN")
    if not token:
        return _not_filed(_NO_CREDENTIALS, "none", url)

    try:
        status, answer = post(
            f"https://api.github.com/repos/{repo}/issues",
            {"title": title, "body": body},
            token,
        )
    except (OSError, ValueError) as error:
        return _not_filed(f"the GitHub API could not be reached: {error}", "token", url)
    if status == 201:
        return {
            "ok": True,
            "filed": True,
            "url": str(answer.get("html_url") or ""),
            "issue_number": int(answer.get("number") or 0),
            "via": "token",
        }
    said = _reason(str(answer.get("message") or "no message")) or "no message"
    return _not_filed(
        f"the GitHub API answered {status}: {said}", "token", url, status=status
    )
