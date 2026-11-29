"""Validation the add-in and mock mode share.

The add-in's ``addon/server/rules.py`` is the one copy; this module is the package's
name for it, imported rather than generated (see ``_canonical``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ._canonical import adopt

if TYPE_CHECKING:
    # For the checker only: these names arrive at runtime through ``adopt`` below.
    # ``import *`` skips ``_hints``, the sibling ``rules.py`` builds its refusals with.
    from addon.server.rules import *  # noqa: F403
    from addon.server.rules import _hints  # noqa: F401

adopt(globals(), "rules")
