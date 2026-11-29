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
from tests.fakes.bodies import FakeBody
from tests.fakes.design import FakeDesign
from tests.fakes.runtime import DIRECT, FakeMatrix3D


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
        "state,word",
        [
            (0, "healthy"),
            (1, "warning"),
            (2, "error"),
            (3, "suppressed"),
            (4, "rolled_back"),
            (5, "unknown"),
        ],
    )
    def test_the_health_word_names_the_state(self, bound_handler, state, word):
        """All six of Fusion's ``FeatureHealthStates``, measured on 2706.1.17.

        4 is what an entry behind the marker reports; a three-entry map called every
        rolled-back entry "unknown", which the live pass caught.
        """
        design = FakeDesign(features=1)
        design.timeline_entries[0].entity.healthState = state

        assert bound_handler(design).get_timeline()["items"][0]["health"] == word

    def test_a_direct_design_is_refused(self, bound_handler):
        """Direct mode has no timeline; an empty list would read as an empty history."""
        with pytest.raises(RuntimeError, match="no timeline") as raised:
            bound_handler(FakeDesign(design_type=DIRECT)).get_timeline()

        assert addon_hints.classify(raised.value)[0] == "DESIGN_TYPE_MISMATCH"


class TestSetTimelinePosition:
    def test_moves_the_marker_by_position_and_verifies_it(self, bound_handler):
        design = FakeDesign(features=5)

        out = bound_handler(design).set_timeline_position(position=2)

        assert (
            out["moved"],
            out["previous_marker_position"],
            out["marker_position"],
        ) == (True, 5, 2)
        assert out["direction"] == "back"
        assert out["feature_at_cursor"] == "Feature2"
        assert out["timeline_count"] == 5
        assert design.marker_writes == [2]

    def test_a_feature_name_places_the_marker_after_it(self, bound_handler):
        out = bound_handler(FakeDesign(features=5)).set_timeline_position(
            feature_name="Feature3"
        )

        # After, not before: the named feature stays applied, which is what a caller
        # asking for "roll to Feature3" means ("before" is position = its index).
        assert out["marker_position"] == 3
        assert out["direction"] == "back"
        assert out["feature_at_cursor"] == "Feature3"

    def test_rolling_forward_reports_forward(self, bound_handler):
        out = bound_handler(FakeDesign(features=3, marker=1)).set_timeline_position(
            position=3
        )

        assert out["direction"] == "forward"

    def test_moving_to_where_it_already_is_writes_nothing(self, bound_handler):
        design = FakeDesign(features=3)

        out = bound_handler(design).set_timeline_position(position=3)

        assert out["moved"] is False
        assert out["direction"] == "none"
        assert design.marker_writes == []

    def test_a_write_that_does_not_take_is_refused(self, bound_handler):
        design = FakeDesign(features=3)
        design.marker_ignores_write = True

        with pytest.raises(RuntimeError, match="did not move") as raised:
            bound_handler(design).set_timeline_position(position=1)

        assert addon_hints.classify(raised.value)[0] == "FUSION_REFUSED"

    def test_a_move_that_switches_design_type_is_rolled_back(self, bound_handler):
        design = FakeDesign(features=3, marker_switches_type=True)

        with pytest.raises(RuntimeError, match="changed the design type"):
            bound_handler(design).set_timeline_position(position=1)

        # The write, then the restore: a rollback that leaves direct mode is worse
        # than the failure it reported.
        assert design.marker_writes == [1, 3]
        assert design.marker == 3

    def test_an_out_of_range_position_is_refused_and_nothing_is_written(
        self, bound_handler
    ):
        design = FakeDesign(features=3)

        with pytest.raises(RuntimeError, match=r"0\.\.3") as raised:
            bound_handler(design).set_timeline_position(position=4)

        assert addon_hints.classify(raised.value)[0] == "INVALID_INPUT"
        assert design.marker_writes == []

    def test_an_unknown_feature_name_is_not_found(self, bound_handler):
        with pytest.raises(RuntimeError, match="not found") as raised:
            bound_handler(FakeDesign(features=2)).set_timeline_position(
                feature_name="Nope"
            )

        assert addon_hints.classify(raised.value)[0] == "NAME_NOT_FOUND"

    def test_a_direct_design_is_refused(self, bound_handler):
        with pytest.raises(RuntimeError, match="no timeline") as raised:
            bound_handler(FakeDesign(design_type=DIRECT)).set_timeline_position(
                position=1
            )

        assert addon_hints.classify(raised.value)[0] == "DESIGN_TYPE_MISMATCH"

    def test_an_entry_with_no_entity_is_skipped_by_name(self, bound_handler):
        design = FakeDesign(features=2)
        vars(design.timeline_entries[0]).pop("entity")

        out = bound_handler(design).set_timeline_position(feature_name="Feature2")

        assert out["marker_position"] == 2


class TestDeleteFeature:
    def test_the_last_entry_deletes_without_the_flag(self, bound_handler):
        design = FakeDesign(features=3)

        out = bound_handler(design).delete_feature(feature_name="Feature3")

        assert out["deleted"] is True
        assert out["feature"] == "Feature3"
        assert (out["timeline_count_before"], out["timeline_count_after"]) == (3, 2)
        assert out["also_deleted"] == []
        assert "warning" not in out
        assert design.timeline_count == 2

    def test_a_mid_history_delete_is_refused_by_default(self, bound_handler):
        """The whole point of policy 3: a delete that can cascade needs saying so."""
        design = FakeDesign(features=3)

        with pytest.raises(RuntimeError, match="followed by 2") as raised:
            bound_handler(design).delete_feature(feature_name="Feature1")

        assert addon_hints.classify(raised.value)[0] == "INVALID_INPUT"
        assert design.timeline_count == 3, "a refusal deletes nothing"
        assert design.marker_writes == []

    def test_allow_cascade_deletes_a_mid_history_entry(self, bound_handler):
        design = FakeDesign(features=3)

        out = bound_handler(design).delete_feature(
            feature_name="Feature1", allow_cascade=True
        )

        assert out["timeline_count_after"] == 2
        assert design.timeline_count == 2

    def test_a_cascade_is_named_and_warned(self, bound_handler):
        """Fusion deletes the dependents silently; the reply must not."""
        design = FakeDesign(features=3)
        doomed = design.timeline_entries[0]
        follower = design.timeline_entries[1]

        def remove():  # what Fusion does to a dependent, measured on 2706.1.17
            design.timeline_entries.remove(doomed)
            design.timeline_entries.remove(follower)

        doomed.entity._remove = remove

        out = bound_handler(design).delete_feature(
            feature_name="Feature1", allow_cascade=True
        )

        assert out["also_deleted"] == ["Feature2"]
        assert out["timeline_count_after"] == 1
        assert "Feature2" in out["warning"]

    def test_deleting_by_index_works(self, bound_handler):
        design = FakeDesign(features=3)

        out = bound_handler(design).delete_feature(index=2)

        assert out["feature"] == "Feature3"
        assert out["timeline_count_after"] == 2

    def test_an_unknown_name_is_not_found(self, bound_handler):
        with pytest.raises(RuntimeError, match="not found") as raised:
            bound_handler(FakeDesign(features=2)).delete_feature(feature_name="Nope")

        assert addon_hints.classify(raised.value)[0] == "NAME_NOT_FOUND"

    def test_an_out_of_range_index_is_refused(self, bound_handler):
        design = FakeDesign(features=3)

        with pytest.raises(RuntimeError, match=r"0\.\.2") as raised:
            bound_handler(design).delete_feature(index=9)

        assert addon_hints.classify(raised.value)[0] == "INVALID_INPUT"
        assert design.timeline_count == 3

    def test_a_direct_design_is_refused(self, bound_handler):
        with pytest.raises(RuntimeError, match="no timeline") as raised:
            bound_handler(FakeDesign(design_type=DIRECT)).delete_feature(index=0)

        assert addon_hints.classify(raised.value)[0] == "DESIGN_TYPE_MISMATCH"

    def test_the_first_of_two_identical_names_is_the_one_deleted(self, bound_handler):
        """Two features named alike: the first match is the target, never both."""
        design = FakeDesign(features=3)
        follower = design.timeline_entries[1]
        follower.entity.name = "Feature1"

        out = bound_handler(design).delete_feature(
            feature_name="Feature1", allow_cascade=True
        )

        assert out["feature"] == "Feature1"
        assert out["timeline_count_after"] == 2
        # Identity, not name: the survivor is the entry that carried the name second,
        # which is how a caller can tell the first match was the one deleted.
        assert design.timeline_entries[0] is follower

    def test_deleting_the_only_entry_leaves_an_empty_timeline(self, bound_handler):
        design = FakeDesign(features=1)

        out = bound_handler(design).delete_feature(index=0)

        assert out["timeline_count_after"] == 0
        assert design.timeline.markerPosition == 0


class TestBodiesVisible:
    """A design's bodies can live in components, which the root does not count.

    Measured on 2706.1.17, on a 62-entry design whose five bodies all sit inside
    occurrences: the first version of ``set_timeline_position`` reported
    ``bodies_visible: 0`` while the same reply's deltas said five bodies came back —
    the same trap ``get_scene_info`` has, and the number a caller uses to decide
    whether the rollback hid everything.
    """

    def _design_with_a_nested_body(self):
        design = FakeDesign(features=2)
        occurrence = design.rootComponent.occurrences.addNewComponent(FakeMatrix3D())
        occurrence.component.bRepBodies.add(FakeBody("NestedBody"))
        for body in design.rootComponent.bRepBodies:
            design.rootComponent.bRepBodies.remove(body)
        return design

    def test_counts_bodies_inside_occurrences(self, bound_handler):
        design = self._design_with_a_nested_body()
        assert design.rootComponent.bRepBodies.count == 0

        out = bound_handler(design).set_timeline_position(position=1)

        assert out["bodies_visible"] == 1

    def test_reports_the_root_count_when_that_is_all_there_is(self, bound_handler):
        out = bound_handler(FakeDesign(features=2)).set_timeline_position(position=1)

        assert out["bodies_visible"] == 1
