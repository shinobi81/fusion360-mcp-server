"""Resolving a body when a name is not an identity.

Measured on Fusion 2706.1.17 with components ``Base``, ``Sopra`` and ``base piccola``
each holding a body called ``Body1`` — the default name in a multi-component design:

* ``get_object_info(name="Body1")`` answered for ``Base`` and said nothing about the
  other two, so every body command in an assembly design reached at most one part;
* ``list_faces(body_name="Sopra")`` raised ``BODY_NOT_FOUND``, though
  ``get_bounding_box`` accepted a component name;
* ``body_index`` was not an escape, because ``rootComponent.bRepBodies`` is empty in an
  assembly design and the index read from exactly that.

So a name is qualified as ``Component/Body``, a bare name that several components share
is refused with every candidate, and ``body_index`` indexes the order the resolver
walks.  Each test below pins one step of that order; deleting a step turns one red.
"""

from __future__ import annotations

import pytest

from addon.server import hints as addon_hints
from tests.fakes.bodies import FakeBody
from tests.fakes.design import FakeComponent, FakeDesign, FakeOccurrence
from tests.fakes.runtime import FakeMatrix3D


def _part(design, name: str, body_name: str, volume: float) -> FakeOccurrence:
    """A component called *name* holding one body, placed once in *design*."""
    occurrence = design.rootComponent.occurrences.addNewComponent(FakeMatrix3D())
    occurrence.component.name = name
    occurrence.name = name
    body = FakeBody(body_name)
    body.volume = volume
    occurrence.component.bRepBodies.add(body)
    return occurrence


def _two_parts() -> FakeDesign:
    """``Base`` and ``Sopra``, each holding a body of its own called ``Body1``."""
    design = FakeDesign(features=2, bodies=[])
    _part(design, "Base", "Body1", 61.92)
    _part(design, "Sopra", "Body1", 12.4)
    return design


def _one_body_component() -> FakeDesign:
    """``Housing``, holding a single body: the case a component name may answer."""
    design = FakeDesign(features=2, bodies=[])
    _part(design, "Housing", "Nested", 3.0)
    return design


def test_a_qualified_name_resolves_the_body_in_the_named_component(bound_handler):
    """The one call the issue could not make: reach ``Sopra``'s ``Body1``."""
    handler = bound_handler(_two_parts())

    sopra, component, _ = handler._resolve_body("Sopra/Body1")
    base, base_component, _ = handler._resolve_body("Base/Body1")

    assert (sopra.volume, component) == (12.4, "Sopra")
    assert (base.volume, base_component) == (61.92, "Base")
    assert handler.list_faces(body_name="Sopra/Body1")["body_name"] == "Body1"


def test_a_bare_name_held_by_two_components_is_refused_with_every_candidate(
    bound_handler,
):
    """Silent first-match is the defect; the refusal has to name the way out."""
    handler = bound_handler(_two_parts())

    with pytest.raises(addon_hints.Refusal) as raised:
        handler.list_faces(body_name="Body1")

    assert raised.value.error_kind == "BODY_AMBIGUOUS"
    # The sentence, not just the candidates: ``docs/TOOLS.md`` quotes it as evidence,
    # and a record that no longer matches the tool is the one thing that record exists
    # to prevent.
    assert "held by 2 bodies: Base/Body1, Sopra/Body1" in str(raised.value)


def test_a_component_name_holding_exactly_one_body_resolves_to_it(bound_handler):
    """``list_faces(body_name="Sopra")`` was ``BODY_NOT_FOUND`` in the issue."""
    handler = bound_handler(_one_body_component())

    assert handler.list_faces(body_name="Housing")["body_name"] == "Nested"


def test_a_component_name_holding_two_bodies_is_not_a_body_name(bound_handler):
    """A component is not a body: two bodies in it must not be guessed between."""
    design = _one_body_component()
    housing = design.rootComponent.allOccurrences.item(0).component
    housing.bRepBodies.add(FakeBody("Second"))

    with pytest.raises(addon_hints.Refusal) as raised:
        bound_handler(design)._body_by_name("Housing")

    assert raised.value.error_kind == "BODY_NOT_FOUND"


def test_a_qualified_name_for_a_body_the_component_lacks_names_what_it_holds(
    bound_handler,
):
    """Sending the caller back to the component they already named wastes a call."""
    with pytest.raises(addon_hints.Refusal) as raised:
        bound_handler(_one_body_component())._body_by_name("Housing/Ghost")

    assert raised.value.error_kind == "BODY_NOT_FOUND"
    assert "Nested" in str(raised.value)


def test_an_unknown_component_is_name_not_found(bound_handler):
    """A typo'd component is a different mistake from a typo'd body."""
    with pytest.raises(addon_hints.Refusal) as raised:
        bound_handler(_one_body_component())._body_by_name("Houzing/Nested")

    assert raised.value.error_kind == "NAME_NOT_FOUND"
    assert "Houzing" in str(raised.value)


def test_the_root_component_is_nameable_too(bound_handler):
    """``Root/Body1`` is how a caller says "the root's own" in an assembly design."""
    design = FakeDesign(bodies=[FakeBody("Plate")])

    body, component, _ = bound_handler(design)._resolve_body("Component1/Plate")

    assert body.name == "Plate"
    assert component is None


def test_a_body_name_that_holds_a_slash_is_matched_before_the_qualifier(
    bound_handler,
):
    """Fusion does not forbid ``/`` in a body name: the whole string is tried first."""
    design = FakeDesign(bodies=[FakeBody("A/B")])

    body, component, _ = bound_handler(design)._resolve_body("A/B")

    assert body.name == "A/B"
    assert component is None


def test_two_instances_of_one_component_are_refused_and_occurrence_names_reach_them(
    bound_handler,
):
    """The same component placed twice holds two bodies: neither may be picked."""
    design = FakeDesign(features=2, bodies=[])
    component = FakeComponent("Housing", bodies=[FakeBody("Body1")])
    for occurrence_name in ("Housing:1", "Housing:2"):
        occurrence = FakeOccurrence(component)
        occurrence.name = occurrence_name
        design.rootComponent.occurrences.add(occurrence)
    handler = bound_handler(design)

    with pytest.raises(addon_hints.Refusal) as raised:
        handler._body_by_name("Housing/Body1")

    assert raised.value.error_kind == "BODY_AMBIGUOUS"
    assert "Housing:1/Body1" in str(raised.value)
    assert "Housing:2/Body1" in str(raised.value)
    assert handler._body_by_name("Housing:2/Body1").name == "Body1"


def test_a_nested_occurrence_is_addressed_by_its_path(bound_handler):
    """Fusion's ``name`` is the leaf; ``fullPathName`` is what is unique.

    Measured on 2707.1.23 with ``Child`` nested under ``Sopra``: ``name`` is
    ``Child:1`` and ``fullPathName`` is ``Sopra:1+Child:1``, so two parents can each
    place a ``Child`` and the leaf no longer addresses either.  The resolver stores the
    path and accepts both forms, so a reply prints a label that works.
    """
    design = FakeDesign(features=2, bodies=[])
    component = FakeComponent("Child", bodies=[FakeBody("Body1")])
    occurrence = FakeOccurrence(component)
    occurrence.name = "Child:1"
    occurrence.fullPathName = "Sopra:1+Child:1"
    design.rootComponent.occurrences.add(occurrence)
    handler = bound_handler(design)

    body, component_name, occurrence_name = handler._resolve_body(
        "Sopra:1+Child:1/Body1"
    )

    assert (body.name, component_name, occurrence_name) == (
        "Body1",
        "Child",
        "Sopra:1+Child:1",
    )
    # The short form a design shows still works while it is unique.
    assert handler._body_by_name("Child:1/Body1").name == "Body1"


def test_body_index_counts_across_components_in_walk_order(bound_handler):
    """A body index that read the root collection was unreachable in an assembly."""
    design = FakeDesign(features=2, bodies=[FakeBody("Plate")])
    _part(design, "Base", "Body1", 61.92)
    _part(design, "Sopra", "Body1", 12.4)
    handler = bound_handler(design)

    assert [entry[1] for entry in handler._body_area()] == [None, "Base", "Sopra"]
    assert handler._body_or_index(None, 2).volume == 12.4


@pytest.mark.parametrize("index", [1.9, True, "2"])
def test_a_body_index_that_is_not_a_whole_number_is_refused(bound_handler, index):
    """Truncation would pick a body nobody asked for; Fusion used to raise its own."""
    with pytest.raises(addon_hints.Refusal) as raised:
        bound_handler(_two_parts()).list_faces(body_index=index)

    assert raised.value.error_kind == "INVALID_INPUT"


def test_body_index_out_of_range_names_the_count(bound_handler):
    """An index past the end answers where the range is, not a bare IndexError."""
    with pytest.raises(addon_hints.Refusal) as raised:
        bound_handler(_two_parts()).list_faces(body_index=7)

    assert raised.value.error_kind == "INVALID_INPUT"
    assert "holds 2 bodies" in str(raised.value)
