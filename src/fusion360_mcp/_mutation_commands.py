"""Which commands change the model.

The add-in's ``addon/server/mutation_commands.py`` is the one copy; this module is the
package's name for it, imported rather than generated (see ``_canonical``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ._canonical import adopt

if TYPE_CHECKING:
    # For the checker only: these names arrive at runtime through ``adopt`` below.
    from addon.server.mutation_commands import *  # noqa: F403

adopt(globals(), "mutation_commands")
