"""Error classification for Fusion API failures.

The add-in's ``addon/server/hints.py`` is the one copy of the table; this module is the
package's name for it, imported rather than generated (see ``_canonical``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ._canonical import adopt

if TYPE_CHECKING:
    # For the checker only: these names arrive at runtime through ``adopt`` below.
    # ``import *`` skips ``_KIND_HINTS``, which ``server.py`` reads.
    from addon.server.hints import *  # noqa: F403
    from addon.server.hints import _KIND_HINTS  # noqa: F401

adopt(globals(), "hints")
