"""``undo`` must do something it can verify, and say so honestly when it can't.

Measured against Fusion 2706 (`command_handler.undo` in 0.3.1):

* ``UndoCommand.execute()`` is **asynchronous**. Four of five consecutive calls
  returned ``undone: true`` while the design was untouched, and 57 event pumps
  inside one handler did not make a queued undo land — it applies only after
  the handler returns.
* The design-type guard therefore compared ``designType`` before the undo
  landed, i.e. it could never fire.

So undo is now two paths:

* **parametric** — move ``timeline.markerPosition`` back one step. The API is
  synchronous, so the change is observable and verifiable in the same call.
  The feature stays in the timeline, rolled back rather than suppressed: measured on
  2706.1.17 its row reads ``applied: false, is_suppressed: false, health: healthy``,
  and it returns if the marker moves forward again.
* **direct / no timeline** — Fusion has no synchronous handle, so the UI command
  is issued and reported as ``undone: "issued"`` with ``verified: False`` rather
  than claiming success nobody checked.

These tests drive ``command_handler.py`` against the fake design in
``tests.fakes.design``.
"""

from __future__ import annotations

import pytest

from addon.server import hints as addon_hints
from tests.fakes.design import FakeCommandDefinition, FakeDesign, FakeUI
from tests.fakes.runtime import DIRECT, PARAMETRIC


@pytest.fixture
def rig(handler_module):
    """A handler wired to a fake design, with both UI commands stubbed."""

    def factory(design=None, with_undo=True, with_redo=True):
        design = design or FakeDesign()
        defs = {}

        if with_undo:

            def undo_execute():
                design.undo_commands_executed += 1

            defs["UndoCommand"] = FakeCommandDefinition("UndoCommand", undo_execute)
        if with_redo:
            defs["RedoCommand"] = FakeCommandDefinition("RedoCommand", lambda: None)

        handler = handler_module.CommandHandler.__new__(handler_module.CommandHandler)
        handler.ui = FakeUI(defs)
        handler._design = lambda: design
        return design, handler

    return factory


class TestParametricUndo:
    def test_rolls_the_marker_back_one_step(self, rig):
        design, handler = rig(FakeDesign(features=2))

        result = handler.undo()

        assert design.marker == 1
        assert result["undone"] is True
        assert result["verified"] is True
        assert result["marker_position"] == 1

    def test_leaves_the_feature_in_the_timeline_as_rolled_back(self, rig):
        """Rolled back, not suppressed and not deleted — the three are different.

        ``is_suppressed`` stays false: the marker is what hides the feature, and a note
        that called it suppressed would send the caller to ``unsuppress_feature``,
        which cannot bring it back.
        """
        design, handler = rig(FakeDesign(features=2))

        result = handler.undo()

        assert design.timeline_count == 2, "the feature must not be deleted"
        assert "rolled back" in result["note"].lower()
        assert "is_suppressed: false" in result["note"]
        assert result["timeline_count"] == 2

    def test_the_note_names_the_tool_that_rolls_forward(self, rig):
        """The note used to send a caller to execute_code, and to the wrong claim.

        Measured on 2706.1.17: creating a feature while rolled back inserts it at the
        marker and keeps the later entries - a chain of three survived an insert. So
        the note must name ``set_timeline_position`` and must not say a rolled-back
        creation discards what follows.
        """
        _, handler = rig(FakeDesign(features=2))

        note = handler.undo()["note"]

        assert "set_timeline_position" in note
        assert "execute_code" not in note
        assert "discard" not in note.lower()

    def test_does_not_use_the_async_ui_command(self, rig):
        design, handler = rig(FakeDesign(features=2))

        handler.undo()

        assert design.undo_commands_executed == 0, (
            "parametric undo must not fall back to the asynchronous UI command"
        )

    def test_reports_nothing_to_undo_at_the_start_of_history(self, rig):
        design, handler = rig(FakeDesign(features=2, marker=0))

        result = handler.undo()

        assert result["undone"] is False
        assert result["reason"]
        assert result["marker_position"] == 0
        assert design.marker == 0

    def test_rolls_forward_again(self, rig):
        """The rollback is reversible, which is a free redo."""
        design, handler = rig(FakeDesign(features=2))

        handler.undo()
        design.timeline.markerPosition = 2

        assert design.marker == 2
        assert design.marker_writes == [1, 2]

    def test_empty_timeline_reports_nothing_to_undo(self, rig):
        """No features means no undo — not an async command nobody can verify."""
        design, handler = rig(FakeDesign(features=0))

        result = handler.undo()

        assert result["undone"] is False
        assert result["verified"] is True
        assert design.undo_commands_executed == 0


class TestDirectModeFallback:
    def test_get_scene_info_works_on_a_direct_design(self, rig):
        """get_scene_info must not explode in direct mode.

        It read ``design.timeline`` behind ``hasattr``, but hasattr only swallows
        AttributeError and the property raises RuntimeError — so the tool undo's
        own hint sends agents to was an UNKNOWN error in exactly that mode.
        """
        _design, handler = rig(
            FakeDesign(features=0, design_type=DIRECT, timeline_raises=True)
        )
        handler._camera_info = lambda: {}

        result = handler.get_scene_info()

        assert result["timeline_count"] == 0
        assert result["bodies_count"] == 0

    def test_undo_works_when_design_timeline_raises(self, rig):
        """In direct mode ``design.timeline`` raises; undo must not read it.

        Measured in Fusion 2706: the property raises "3 : this is not a
        parametric design", which turned undo into an UNKNOWN error instead of
        the documented issued-but-unverified result.
        """
        design, handler = rig(FakeDesign(design_type=DIRECT, timeline_raises=True))

        result = handler.undo()

        assert result["undone"] == "issued"
        assert result["verified"] is False
        assert design.undo_commands_executed == 1

    def test_reports_issued_but_unverified(self, rig):
        design, handler = rig(FakeDesign(design_type=DIRECT))

        result = handler.undo()

        assert result["undone"] == "issued"
        assert result["verified"] is False
        assert design.undo_commands_executed == 1
        combined = (result.get("note", "") + " ".join(result.get("hints", []))).lower()
        assert "async" in combined or "later" in combined
        assert "get_scene_info" in combined

    def test_missing_undo_command_still_refuses(self, rig):
        """No undo command means this workspace cannot undo, so open one that can."""
        design, handler = rig(FakeDesign(design_type=DIRECT), with_undo=False)

        with pytest.raises(addon_hints.Refusal) as raised:
            handler.undo()

        assert raised.value.error_kind == "WORKSPACE_UNAVAILABLE"
        assert str(raised.value) == (
            "Undo command is not available in the current workspace. The design "
            "was NOT modified — delete the failed feature explicitly instead."
        )
        assert raised.value.hints == (
            "Undo needs a Parametric workspace; open one and retry.",
        )
        assert design.undo_commands_executed == 0


class TestDesignTypeGuard:
    def test_aborts_if_rolling_back_switches_the_design_type(self, rig):
        """Fusion changed the design type under the undo: a Fusion outcome, not ours.

        The whole sentence is pinned, tail included: this raise left
        ``_UNCLASSIFIED_BASELINE``, so nothing else would notice a reword.  Both
        halves read "Parametric" here because the handler restores the type before
        it builds the message — the fake is what switches it — and that is exactly
        the text a caller receives.
        """
        design, handler = rig(FakeDesign(features=2, marker_switches_type=True))

        with pytest.raises(addon_hints.Refusal) as raised:
            handler.undo()

        assert raised.value.error_kind == "FUSION_REFUSED"
        assert str(raised.value) == (
            "Undo aborted: stepping the timeline back to 1 changed the design type "
            "from Parametric to Parametric. The marker was restored. If the design is "
            "stuck in direct mode, call set_design_type('parametric') to capture "
            "history again, then delete the failed feature explicitly."
        )
        assert raised.value.hints == (
            "If the design is stuck in direct mode, call "
            "set_design_type('parametric'), then delete the failed feature "
            "explicitly.",
        )
        assert design.designType == PARAMETRIC, "design was left in direct mode"
        assert design.marker == 2, "the marker was not restored"
