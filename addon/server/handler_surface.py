"""Surface and sheet metal: ``patch_surface``, ``stitch_surfaces``,
``thicken_surface``, ``ruled_surface``, ``trim_surface``, ``create_flange``,
``create_bend``, ``flat_pattern``, ``unfold``.

The commands and the helpers only they call.  A helper a second domain needs lives
in ``handler_base``; this module imports nothing from another domain and nothing
from ``command_handler``.  Mixed into ``command_handler.CommandHandler``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import fusion_api as adsk
from . import hints as _hints
from . import rules as _rules

if TYPE_CHECKING:  # pragma: no cover - the mixin's contract, for type checkers only
    # This module is one of the mixins ``CommandHandler`` composes over
    # ``HandlerBase``, so ``self._root`` and friends exist at call time and not by
    # inheritance.  Naming the base under ``TYPE_CHECKING`` is what lets a checker
    # see that contract without the runtime hierarchy changing at all.
    from .handler_base import HandlerBase as _Contract
else:  # pragma: no cover - unchanged runtime hierarchy: ``object``
    _Contract = object


class SurfaceCommands(_Contract):
    def patch_surface(
        self, sketch_name: str, profile_index: int = 0, continuity: str = "connected"
    ):
        root = self._root()
        sketch = self._sketch_by_name(sketch_name)

        if sketch.profiles.count == 0:
            raise RuntimeError("No profiles in sketch")
        profile = sketch.profiles.item(profile_index)

        patches = root.features.patchFeatures
        inp = patches.createInput(
            profile, adsk.fusion.FeatureOperations.NewBodyFeatureOperation
        )

        sct = adsk.fusion.SurfaceContinuityTypes
        cont_map = {
            "connected": sct.ConnectedSurfaceContinuityType,
            "tangent": sct.TangentSurfaceContinuityType,
            "curvature": sct.CurvatureSurfaceContinuityType,
        }
        # The shipped member is groupContinuity; the retired name is continuity.
        # Fusion accepts an unknown attribute name and ignores it, so a
        # misspelling here would be a silent no-op.
        inp.groupContinuity = cont_map.get(continuity, cont_map["connected"])

        feat = patches.add(inp)
        return {"feature_name": feat.name, "continuity": continuity}

    def stitch_surfaces(self, body_names: list, tolerance: float = 0.01):
        root = self._root()
        bodies = adsk.core.ObjectCollection.create()
        for name in body_names:
            bodies.add(self._body_by_name(name))

        stitches = root.features.stitchFeatures
        inp = stitches.createInput(
            bodies,
            adsk.core.ValueInput.createByReal(tolerance),
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        )
        feat = stitches.add(inp)
        return {"feature_name": feat.name, "body_count": len(body_names)}

    def thicken_surface(
        self, body_name: str, thickness: float, direction: str = "symmetric"
    ):
        """``ThickenFeatures.createInput``: four of its five arguments, and a quarter.

        The signature is declared at ``Features/ThickenFeatures.h:65``, documented from
        ``:54``: ``createInput(inputFaces, thickness, isSymmetric, operation,
        isChainSelection)``.  The fifth - every tangentially connected face included -
        defaults to true, so this call site passes four.  ``ThickenFeatureInput``
        (``Features/ThickenFeatureInput.h``) has no member that picks a side:
        ``thickenType`` chooses a ``Sharp`` or a ``Rounded`` wall, so ``positive`` and
        ``negative`` reach the same one-sided thicken - measured identical on
        2707.1.23, both ``volume 1.800`` in a box from ``z 5.000`` to ``5.200``.

        ``isSymmetric=True`` builds **four** times the thickness it is handed, two on
        each side of the sheet: measured on 2707.1.23 on a planar patch (0.2 -> 0.80,
        0.33 -> 1.32, 0.05 -> 0.20, linear in the argument) and on a ruled cylinder
        sheet (0.2 -> 0.80 by the volume over its area); ``isSymmetric=False`` builds
        exactly the argument, on one side.  The quarter below is what makes
        ``thickness`` the solid's thickness in both directions - centred on the sheet in
        symmetric mode.  docs/VERIFYING.md carries the measurement and the test pins the
        value.
        """
        root = self._root()
        body = self._body_by_name(body_name)
        if refusal := _rules.thicken_direction_refusal(direction):
            raise refusal

        faces = adsk.core.ObjectCollection.create()
        for face in body.faces:
            faces.add(face)

        thickens = root.features.thickenFeatures
        symmetric = direction == "symmetric"
        applied = thickness / 4.0 if symmetric else thickness
        inp = thickens.createInput(
            faces,
            adsk.core.ValueInput.createByReal(applied),
            symmetric,
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        )
        feat = thickens.add(inp)
        return {
            "feature_name": feat.name,
            "thickness": thickness,
            "direction": direction,
        }

    def ruled_surface(
        self,
        body_name: str,
        edge_index: int,
        distance: float = 1.0,
        rule_type: str = "normal",
    ):
        root = self._root()
        body = self._body_by_name(body_name)
        edge = body.edges.item(edge_index)

        ruled = root.features.ruledSurfaceFeatures
        # The shipped signature is createInput(profile, distance, angle, type) and
        # it takes a Profile, not an edge: the two-argument edge form raises "Wrong
        # number or type of arguments" on every invocation.  Measured on 2706: a
        # sketch profile does NOT work here - a closed rectangle answers
        # "3 : face profiles not supported" and a bare sketch line "3 : invalid
        # profile for Ruled Surface Feature", despite the SDK's wording ("defines the
        # sketch geometry or edges").  A sheet body's free edge is the only source.
        profile = root.createBRepEdgeProfile(edge, True)
        # The schema's enum is advisory: a socket caller is not the schema, and mock
        # mode applies the same check, so both sides refuse the same value.
        refusal = _rules.rule_type_refusal(rule_type)
        if refusal is not None:
            raise refusal
        # ``rule_type_refusal`` accepts these keys, so anything else is already refused.
        ruled_type = {
            "tangent": adsk.fusion.RuledSurfaceTypes.TangentRuledSurfaceType,
            "normal": adsk.fusion.RuledSurfaceTypes.NormalRuledSurfaceType,
        }[rule_type]
        inp = ruled.createInput(
            profile,
            adsk.core.ValueInput.createByReal(distance),
            adsk.core.ValueInput.createByReal(0.0),
            ruled_type,
        )
        feat = ruled.add(inp)
        return {
            "feature_name": feat.name,
            "distance": distance,
            "rule_type": rule_type,
        }

    def trim_surface(
        self,
        body_name: str,
        keep_cells: list,
        tool_name: str | None = None,
        tool_plane: str | None = None,
    ):
        """Trim a surface with a body or a base plane, keeping the named cells.

        ``TrimFeatures.createInput(trimTool)`` takes the tool alone
        (``Features/TrimFeatures.h:63``); the cells it computed are in
        ``bRepCells``, and for a trim a **selected** cell is *removed*
        (``Features/BRepCell.h:40-45``).  So ``keep_cells`` names the cells that
        survive and every other one is selected for removal.

        Why indices rather than a side: measured on 2706.1.17, both cells of a
        trimmed patch report ``cellBody.physicalProperties.centerOfMass`` as
        ``(0, 0, 0)``, so there is no geometry to test a side with, and a solid
        tool - the only kind with an interior - is refused for a surface target
        (``!body->isSolid_raw()``).  Fusion's own interface asks the user to tick
        cells, and ``isSelected`` is that tick.

        ``createInput`` opens a transaction that ``add`` closes; the header says
        leaving it open leaves Fusion in a bad state and can crash it, so every
        failure path cancels first.
        """
        root = self._root()
        target = self._body_by_name(body_name)
        if tool_refusal := _rules.surface_tool_refusal(
            {"tool_name": tool_name, "tool_plane": tool_plane}
        ):
            raise tool_refusal
        if cells_refusal := _rules.keep_cells_refusal({"keep_cells": keep_cells}):
            raise cells_refusal
        kept = {int(index) for index in keep_cells}

        trims = root.features.trimFeatures
        tool = self._body_by_name(tool_name) if tool_name else None
        if tool is None:
            tool = self._construction_plane(tool_plane)

        inp = trims.createInput(tool)
        try:
            cells = inp.bRepCells
            if kept and (min(kept) < 0 or max(kept) >= cells.count):
                raise _hints.Refusal(
                    "INVALID_INPUT",
                    f"keep_cells {sorted(kept)} is out of range - this trim "
                    f"produced {cells.count} cell(s), indexed from 0",
                    hints=(
                        f"keep_cells counts from 0; {cells.count} cells were "
                        "produced.",
                    ),
                )
            for index in range(cells.count):
                cells.item(index).isSelected = index not in kept
            feat = trims.add(inp)
        except Exception:
            inp.cancel()
            raise
        return {
            "feature_name": feat.name,
            "body_name": target.name,
            "kept_cells": sorted(kept),
            "cells": cells.count,
        }

    def create_flange(
        self,
        body_name: str,
        edge_index: int,
        distance: float = 1.0,
        angle: float = 90,
        bend_radius_override: float | None = None,
    ):
        """Edge flange: ``createEdgeFlangeInput(edges, distance)``, then the overrides.

        ``FlangeFeatures`` ships no ``createInput`` - the three builders are
        ``createBaseFlangeInput``, ``createContourFlangeInput`` and
        ``createEdgeFlangeInput`` (``SheetMetal/FlangeFeatures.h``) - and the
        input's length is ``distance``, written by ``createEdgeFlangeInput``
        itself.  ``bendRadiusOverride`` is a ``BendRadiusOverride`` object, so the
        radius goes through ``setOverride``; assigning to it raises, measured on
        2706.
        """
        root = self._root()
        body = self._body_by_name(body_name)
        edge = body.edges.item(edge_index)

        flanges = root.features.flangeFeatures
        inp = flanges.createEdgeFlangeInput(
            [edge], adsk.core.ValueInput.createByReal(distance)
        )
        inp.angle = adsk.core.ValueInput.createByString(f"{angle} deg")
        if bend_radius_override:
            inp.bendRadiusOverride.setOverride(
                adsk.core.ValueInput.createByReal(bend_radius_override)
            )

        feat = flanges.add(inp)
        return {
            "feature_name": feat.name,
            "distance": distance,
            "angle": angle,
        }

    def create_bend(
        self,
        body_name: str,
        stationary_face_index: int,
        bend_line_sketch: str,
        angle: float = 90,
        bend_radius: float | None = None,
        line_position: str = "center",
        allow_bend_relief: bool = True,
    ):
        """Fold along a sketch line: the shipped API is ``FoldFeatures``.

        ``root.features.bendFeatures`` does not exist on 2706 - the sketch-line
        bend is ``FoldFeatures.createInput(stationaryFace)`` followed by
        ``inp.bendLines.add(line, angle, position, relief)``
        (``SheetMetal/FoldFeatures.h:64``, ``FoldBendLineDefinitions.h:60``).
        The stationary face is a caller decision here rather than a guess: a fold
        about the wrong face bends the part the wrong way.  ``line_position``'s
        three values are a schema enum, so the gate refuses a fourth before this
        runs; the mapping is indexed rather than defaulted, so a caller that reaches
        the add-in around the gate cannot fold at a silently chosen position.
        """
        root = self._root()
        body = self._body_by_name(body_name)
        sketch = self._sketch_by_name(bend_line_sketch)
        if sketch.sketchCurves.sketchLines.count == 0:
            raise _hints.Refusal(
                "GEOMETRY_UNSUPPORTED",
                f"{bend_line_sketch} has no line to bend along",
                hints=("Bend along a sketch line that crosses the face.",),
            )
        bend_line = sketch.sketchCurves.sketchLines.item(0)

        positions = {
            "start": adsk.fusion.FoldBendLinePositionTypes
            .StartFoldBendLinePositionType,
            "center": adsk.fusion.FoldBendLinePositionTypes
            .CenterFoldBendLinePositionType,
            "end": adsk.fusion.FoldBendLinePositionTypes
            .EndFoldBendLinePositionType,
        }
        position = positions[line_position]

        folds = root.features.foldFeatures
        inp = folds.createInput(body.faces.item(stationary_face_index))
        inp.bendLines.add(
            bend_line,
            adsk.core.ValueInput.createByString(f"{angle} deg"),
            position,
            allow_bend_relief,
        )
        if bend_radius:
            inp.bendRadiusOverride.setOverride(
                adsk.core.ValueInput.createByReal(bend_radius)
            )

        feat = folds.add(inp)
        return {
            "feature_name": feat.name,
            "angle": angle,
            "line_position": line_position,
        }

    def _stationary_face(self, body):
        """The face a flat pattern or an unfold stays fixed to: the largest planar one.

        Both commands need it and Fusion's rules are the same for both - a flat
        pattern wants "a planar face in the sheet metal body that is on the top or
        bottom of the part" (``Component.h:351-352``), and the unfold's stationary
        face is what ``createInput`` takes (``UnfoldFeatures.h:63``).  A body with
        no planar face has nothing to fix, so the refusal is shared too.

        The *first* planar face is not that face: measured on 2706.1.17, a
        10x10x0.25 cm base flange's first planar face is a 0.37 cm2 side wall, and
        ``createFlatPattern`` refused it with "stationaryFace is not valid, a side
        face may have been selected".  The top and bottom of a sheet metal part are
        its largest planar faces - here 100 cm2 - so area is the rule, and a tie
        keeps the first (a flat sheet whose two faces are equal).
        """
        best = None
        for face in body.faces:
            if face.geometry.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType:
                continue
            if best is None or face.area > best.area:
                best = face
        if best is not None:
            return best
        raise _hints.Refusal(
            "GEOMETRY_UNSUPPORTED",
            "No planar face found for stationary face",
            hints=("Pick a body with a planar face to use as the stationary face.",),
        )

    def flat_pattern(self, body_name: str):
        root = self._root()
        body = self._body_by_name(body_name)

        # There is no flat-pattern feature collection: a component creates one.
        flat_pattern = root.createFlatPattern(self._stationary_face(body))
        return {"feature_name": flat_pattern.name}

    def unfold(self, body_name: str, bend_indices: list | None = None):
        root = self._root()
        body = self._body_by_name(body_name)

        unfolds = root.features.unfoldFeatures

        # createInput takes the stationary face alone; the bends go on the input.
        inp = unfolds.createInput(self._stationary_face(body))
        if bend_indices:
            inp.bendFaces = [body.faces.item(idx) for idx in bend_indices]
        else:
            inp.isUnfoldAllBends = True

        feat = unfolds.add(inp)
        return {"feature_name": feat.name}
