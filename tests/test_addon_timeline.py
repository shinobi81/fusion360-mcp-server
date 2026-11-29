"""The timeline commands: read it, steer it, delete from it.

Measured on Fusion 2706.1.17, in a scratch document:

* ``timeline.markerPosition`` is writable and **synchronous**, valid on
  ``0..count`` inclusive; outside that range Fusion raises
  ``RuntimeError: 3 : Bad position argument``.
* ``deleteMe()`` on a mid-history feature **cascades silently** to the features that
  depend on it — deleting ``Extrude1`` also removed ``Move1``, with no exception and no
  unhealthy feature left behind.
* Fusion exposes no dependency list, so "would this cascade?" cannot be asked; the only
  knowable fact is whether anything *follows* the target.
* Deleting while the marker sits before the target is allowed.
* Creating while rolled back inserts at the marker and keeps the later entries.

These tests drive ``command_handler.py`` against the fake design in
``tests.fakes.design``.
"""

from __future__ import annotations

import pytest

from addon.server import hints as addon_hints
from tests.fakes.design import FakeDesign
from tests.fakes.runtime import DIRECT


class TestGetTimeline:
    def test_reports_every_entry_and_what_is_applied(self, bound_handler):
        design = FakeDesign(features=3, marker=2)

        out = bound_handler(design).get_timeline()

        assert out["timeline_count"] == 3
        assert out["marker_position"] == 2
        assert [i["name"] for i in out["items"]] == ["Feature1", "Feature2", "Feature3"]
        assert [i["applied"] for i in out["items"]] == [True, True, False]
        assert out["marker_feature"] == "Feature2"
        assert out["truncated"] is False
        assert out["design_type"] == "parametric"

    def test_a_rolled_back_design_still_reports_its_count(self, bound_handler):
        out = bound_handler(FakeDesign(features=3, marker=0)).get_timeline()

        assert out["timeline_count"] == 3
        assert out["marker_feature"] is None
        assert not any(i["applied"] for i in out["items"])

    def test_a_limit_clips_the_list_and_says_so(self, bound_handler):
        out = bound_handler(FakeDesign(features=5)).get_timeline(limit=2)

        assert len(out["items"]) == 2
        assert out["timeline_count"] == 5
        assert out["truncated"] is True

    def test_an_entry_with_no_entity_is_listed_not_raised(self, bound_handler):
        """A timeline group wraps no entity; the row says so instead of raising."""
        design = FakeDesign(features=2)
        # A group has no ``entity`` attribute at all, which is not the same shape as an
        # attribute set to None: drop it, so only ``getattr(..., None)`` can read it.
        vars(design.timeline_entries[1]).pop("entity")

        rows = bound_handler(design).get_timeline()["items"]

        assert rows[1]["name"] == ""
        assert rows[1]["type"] is None
        assert rows[1]["health"] == "unknown"

    @pytest.mark.parametrize(
        "state,word", [(0, "healthy"), (1, "warning"), (2, "error")]
    )
    def test_the_health_word_names_the_state(self, bound_handler, state, word):
        design = FakeDesign(features=1)
        design.timeline_entries[0].entity.healthState = state

        assert bound_handler(design).get_timeline()["items"][0]["health"] == word

    def test_a_direct_design_is_refused(self, bound_handler):
        """Direct mode has no timeline; an empty list would read as an empty history."""
        with pytest.raises(RuntimeError, match="no timeline") as raised:
            bound_handler(FakeDesign(design_type=DIRECT)).get_timeline()

        assert addon_hints.classify(raised.value)[0] == "DESIGN_TYPE_MISMATCH"
