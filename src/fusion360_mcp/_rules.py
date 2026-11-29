"""Validation the add-in and mock mode share.

The add-in's ``addon/server/rules.py`` is the one copy; this module is the package's
name for it, imported rather than generated (see ``_canonical``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ._canonical import adopt

if TYPE_CHECKING:
    # For the checker only: these names arrive at runtime through ``adopt`` below.
    # ``import *`` skips ``_hints``, the sibling module ``rules.py`` builds its refusals
    # with, so it is bound by name here; `tests/test_shared_tables.py` reads it.
    from addon.server import rules as _canonical_rules
    from addon.server.rules import *  # noqa: F403

    _hints = _canonical_rules._hints

adopt(globals(), "rules")
