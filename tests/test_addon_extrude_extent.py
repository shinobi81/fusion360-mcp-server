"""Which side of the sketch plane an ``extrude`` was asked for.

``ExtrudeFeatureInput.setDistanceExtent`` is retired on Fusion 2707.1.23 and its first
argument is ``isSymmetric``, not a sign: the handler passed ``direction == "negative"``
into that slot, so ``negative`` built a symmetric extent and measured twice the height,
centred (volume 18.0 for ``height: 1.0``, ``z`` -1.0 -> 1.0).  ``setOneSideExtent`` with
an ``ExtentDirections`` member is the call that means a side; measured on the same
build, ``NegativeExtentDirection`` -> ``z`` -1.0 -> 0.0 and
``PositiveExtentDirection`` -> ``z`` 0.0 -> 1.0, both volume 9.0.
"""

from __future__ import annotations

import pytest

from tests.fakes.bodies import FakeBody
from tests.fakes.design import FakeDesign
from tests.fakes.sketch import FakeSketch


@pytest.fixture
def extrudable(bound_handler):
    """A handler whose design holds one sketch with one profile."""
    return bound_handler(
        FakeDesign(sketches=[FakeSketch(name="Sketch1", profile_count=1)])
    )


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        ("positive", "PositiveExtentDirection"),
        ("negative", "NegativeExtentDirection"),
    ],
)
def test_extrude_asks_for_the_side_it_was_given(extrudable, direction, expected):
    extrudable.extrude(height=1.0, direction=direction)

    extent = extrudable._root().features.extrudeFeatures.added[0]
    assert extent.one_side is not None, "the one-sided extent was never asked for"
    # The enum member, not the string the handler compared: Fusion refuses a bare
    # string here, and a fake whose members spell the direction would not notice.
    assert extent.one_side[0] == expected
    assert extent.one_side[1].distance.value == 1.0


def test_extrude_without_a_direction_still_builds_positive(extrudable):
    """The parameter's default is the handler's, and it has to survive the rewrite."""
    extrudable.extrude(height=1.0)

    extent = extrudable._root().features.extrudeFeatures.added[0]
    assert extent.one_side[0] == "PositiveExtentDirection"


def test_symmetric_still_uses_the_symmetric_extent(extrudable):
    """Full length, one call: the boolean ``setSymmetricExtent`` takes means it."""
    extrudable.extrude(height=1.0, direction="symmetric")

    extent = extrudable._root().features.extrudeFeatures.added[0]
    assert extent.one_side is None
    assert extent.symmetric is not None
    assert extent.symmetric[1] is True
    assert extent.symmetric[0].value == 1.0


def test_a_negative_cut_removes_one_side_and_keeps_its_target(bound_handler):
    """``negative`` under ``cut`` is the case a symmetric extent doubles.

    The operation and the participant body must travel exactly as they do for any
    other direction.
    """
    handler = bound_handler(
        FakeDesign(
            sketches=[FakeSketch(name="Sketch1", profile_count=1)],
            bodies=[FakeBody("Block")],
        )
    )

    handler.extrude(
        height=1.0, operation="cut", target_body="Block", direction="negative"
    )

    extent = handler._root().features.extrudeFeatures.added[0]
    assert extent.one_side[0] == "NegativeExtentDirection"
    assert extent.operation == "cut"
    assert [body.name for body in extent.participantBodies] == ["Block"]
