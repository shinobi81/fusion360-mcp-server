# Tools

All 101 tools this server exposes, grouped by what they do. Every tool returns the same
envelope — `ok`, plus tool-specific fields, plus `deltas` for mutations — and failures come
back as data (`error_kind`, `hints`, `traceback`) rather than exceptions.

A mutation whose snapshot did not move — body count, mass and bounding box all
identical — also carries `warning: "nothing changed in the snapshot: …"`, because
`ok: true` alone reads as success to a caller that stops there. It is information, never
a refusal: clipping nothing can be exactly what was asked. Commands whose success the
snapshot cannot judge (`set_parameter`, `suppress_feature`, `unsuppress_feature`, `undo`,
`move_body`, `delete_all`, `set_color`, `create_ucs`, `auto_constrain`, `split_face`,
`create_thread`) never carry it, each for a reason recorded beside it in
`addon/server/mutation_commands.py`. A command that sets a `warning` of its own keeps it
— the CAM handlers use one for a partial failure — because that sentence describes the
call that was just made, and this key never replaces it. A `mass_g_before`,
`mass_g_after` or `mass_g_delta` of `null` means the mass could not be read, and the
warning is never raised on one.

Units are **centimetres** throughout: Fusion's internal unit, not millimetres. Tools
marked **(2026+)** use APIs that need a Fusion build from 2026 or later; the rest were
checked against **Fusion 2706.1.17**'s API.

## Reading the tables

Each row is one tool, across five columns:

- **Tool** — the name an MCP client calls, and the string the add-in dispatches on.
- **Tested** — `✅` when the tool has at least one passing case, `❌` otherwise. Derived
  from the cases, never typed.
- **Build** — the `app.version` the newest passing case answered on, or `—` when there
  is no passing case to name.
- **Use cases** — one line per case, `✅` or `❌`, with `— <why>` on every `❌`; a case
  without one fails `scripts/check_proven.py`, and a `✅` prints only its label. Past
  eight cases the cell clips, and the count points at `docs/tool-evidence.json`.
- **Description** — what the tool does, in the short form a caller scans.

`✅` means a passing envelope exists for that case, and the data file says when, against
which build and where the envelope is. `❌` means **no passing evidence**: either the
case was attempted and refused, or it has never been exercised — the note after the
label separates the two. A `❌` never means "this is broken"; it means nobody has a
passing answer on record. "We tried and it failed" and "we have not tried" are different
facts, and the column earns its place by keeping them apart.

The `<details><summary>Record</summary>` block under each table is where the
measurements live: one paragraph per passing case, carrying the date, the `app.version`
and the PR whose body holds the envelope, then what that call answered, verbatim. The
table is the index; the record is the evidence behind it. A tool with no passing case
gets the one line that says why there is no build to name.

All of it is generated from `docs/tool-evidence.json`, which is what a contributor
edits. Each tool has one entry naming its group, its order and its cases; each case is
a short label plus either a pass — `tested: true` with its `date`, `build`, `pr` and
`measured` text — or a miss, `tested: false` with the note that explains it.
`uv run python scripts/sync_tool_tables.py` rewrites the tables and the record blocks
from that file, and `--check` prints the diff and exits 1 instead of writing. Nothing
between a marker pair (`<!-- catalogue:start Features -->` …
`<!-- catalogue:end Features -->`) is typed by hand; the prose around the pairs is.
`uv run python scripts/check_proven.py` reads the same file against
`src/fusion360_mcp/tools.py`, and `--live` re-probes the twelve read-only tools it can
call. `tests/test_tool_catalogue.py` fails while the committed document disagrees with
the committed data.

## Scene & Query

<!-- catalogue:start Scene & Query -->

| Tool               | Tested | Build     | Use cases                                                                                                                                                                                                                       | Description                                                                                                                                            |
| ------------------ | ------ | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `ping`             | ✅     | 2706.1.17 | ✅ answered `{status: pong}`                                                                                                                                                                                                    | Health check (instant, no Fusion API)                                                                                                                  |
| `health`           | ✅     | 2706.1.17 | ✅ answered `app_version` `2706.1.17`<br>❌ main thread wedged — no answer in the 3 s bound — `Lost connection to Fusion 360: timed out` — while the main thread ran a 12 s `execute_code` and `ping` answered in 0.00 s (#161) | Health check on Fusion's main thread: `app_version`, `active_document`, `queue_depth`; times out when the thread is wedged, where `ping` still answers |
| `get_scene_info`   | ✅     | 2706.1.17 | ✅ reported a one-body parametric design's bodies                                                                                                                                                                               | Design name, bodies, sketches, features, camera                                                                                                        |
| `get_object_info`  | ✅     | 2706.1.17 | ✅ answered a body's face/edge/vertex counts, volume and bbox                                                                                                                                                                   | Detailed info about a named body or sketch                                                                                                             |
| `list_edges`       | ✅     | 2706.1.17 | ✅ answered a box's twelve edges with index and midpoint                                                                                                                                                                        | A body's edges: index, endpoints, midpoint, length, curve type                                                                                         |
| `list_faces`       | ✅     | 2706.1.17 | ✅ answered a box's six faces with index                                                                                                                                                                                        | A body's faces: index, surface type, planarity, area, centroid, and normal when planar                                                                 |
| `get_bounding_box` | ✅     | 2706.1.17 | ✅ answered a box's min/max/size/center                                                                                                                                                                                         | Axis-aligned bbox (min/max/size/center) for body or component; unions all bodies when called on a component                                            |
| `list_components`  | ✅     | 2706.1.17 | ✅ answered `Component1` with `count`                                                                                                                                                                                           | List all components in the design                                                                                                                      |

<details><summary>Record</summary>

**`ping`** — 2026-11-26, `2706.1.17`, #158: answered `{status: pong}` — from the socket
fast path, never from the handler

**`health`** — 2026-11-28, `2706.1.17`, #164: answered `app_version` `2706.1.17`,
`active_document` and `queue_depth: 0` from the main thread after the add-in was
restarted, and failed at the 3 s `--timeout` while the thread was blocked (#161); the
hand-off and the depth it reads are pinned by `tests/test_addon_bridge.py`,
`tests/test_addon_importable.py` and `tests/test_addon_scene_reads.py`

**`get_scene_info`** — 2026-11-26, `2706.1.17`, #158: reported a one-body parametric
design's bodies, counts and camera

**`get_object_info`** — 2026-11-26, `2706.1.17`, #158: answered a body's
face/edge/vertex counts, volume and bbox

**`list_edges`** — 2026-11-26, `2706.1.17`, #158: answered a box's twelve edges with
index and midpoint

**`list_faces`** — 2026-11-26, `2706.1.17`, #158: answered a box's six faces with index,
surface_type and normal (#147)

**`get_bounding_box`** — 2026-11-26, `2706.1.17`, #158: answered a box's
min/max/size/center

**`list_components`** — 2026-11-26, `2706.1.17`, #158: answered `Component1` with
`count`

</details>

<!-- catalogue:end Scene & Query -->

## Document

<!-- catalogue:start Document -->

| Tool              | Tested | Build     | Use cases                                                      | Description                                                                                                                                                                                                                                                                                    |
| ----------------- | ------ | --------- | -------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `new_document`    | ✅     | 2706.1.17 | ✅ created an active parametric design document                | Create a design document and make it active — the way in from a cold start                                                                                                                                                                                                                     |
| `save_document`   | ✅     | 2706.1.17 | ✅ refused an untitled document with no name (nothing written) | Save the active document in place, or an untitled one by name into Fusion's active data folder (no local-file save exists in this API); answers `saved`, `name`, `folder`, `saved_as` and `is_modified`; a `name` passed for an already-saved document is ignored and echoed as `name_ignored` |
| `get_design_type` | ✅     | 2706.1.17 | ✅ answered `parametric` with `design_type_id`                 | Check if the design is parametric or direct                                                                                                                                                                                                                                                    |
| `set_design_type` | ✅     | 2706.1.17 | ✅ switched parametric -> direct -> parametric                 | Switch design type (parametric/direct recovery)                                                                                                                                                                                                                                                |

<details><summary>Record</summary>

**`new_document`** — 2026-11-26, `2706.1.17`, #158: created an active parametric design
document

**`save_document`** — 2026-11-27, `2706.1.17`, #162: refused an untitled document with
no name (nothing written), saved it by name into the active data folder (`saved_as:
true`, `is_modified: false`), then — after `create_box` modified it, `isSaved:
True`/`isModified: True` — saved in place (`saved_as: false`, `is_modified: false`, read
back as `True False`); `checkpoint=True` reported `saved_before: true` on `execute_code`
and `cam_create_operation`; saving an *unmodified* document twice answered `saved: true`
both times with no version added

**`get_design_type`** — 2026-11-26, `2706.1.17`, #158: answered `parametric` with
`design_type_id`

**`set_design_type`** — 2026-11-28, `2706.1.17`, #164: switched parametric -> direct ->
parametric: `changed: true` both ways

</details>

<!-- catalogue:end Document -->

## Sketching

<!-- catalogue:start Sketching -->

| Tool               | Tested | Build     | Use cases                                                                                                                                                                        | Description                                                                                                              |
| ------------------ | ------ | --------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `create_sketch`    | ✅     | 2706.1.17 | ✅ created `Sketch1` on xy with a z offset                                                                                                                                       | New sketch on xy/yz/xz plane, optional offset                                                                            |
| `draw_rectangle`   | ✅     | 2706.1.17 | ✅ reported `model_origin` for a 10x10 rectangle                                                                                                                                 | Rectangle in most recent sketch, or in `sketch_name`                                                                     |
| `draw_circle`      | ✅     | 2706.1.17 | ✅ drew a R1.5 cm circle at (5,3) and reported `model_center`                                                                                                                    | Circle in most recent sketch, or in `sketch_name`                                                                        |
| `draw_line`        | ✅     | 2706.1.17 | ✅ drew (-5,8)->(5,8.4) and reported `model_start`/`model_end`                                                                                                                   | Line in most recent sketch, or in `sketch_name`                                                                          |
| `draw_arc`         | ✅     | 2706.1.17 | ✅ drew a 90 deg arc of radius 2 centred (15,3)                                                                                                                                  | Arc (center + start + sweep angle)                                                                                       |
| `draw_spline`      | ✅     | 2706.1.17 | ✅ a four-point `fit_points` spline through (20,0)..(26,2)                                                                                                                       | Fit-point or control-point spline                                                                                        |
| `create_polygon`   | ✅     | 2706.1.17 | ✅ added a 6-sided R2 cm polygon at (-8,3)                                                                                                                                       | Regular polygon (3–64 sides)                                                                                             |
| `draw_circles`     | ✅     | 2706.1.17 | ✅ three R0.5 circles at 2 cm spacing in one deferred solve                                                                                                                      | Several equally spaced circles in one solve — far faster than one call per circle                                        |
| `add_constraint`   | ✅     | 2706.1.17 | ✅ applied `horizontal` to a sloped `SketchLine` by index                                                                                                                        | Geometric constraint (coincident, parallel, tangent, etc.)                                                               |
| `auto_constrain`   | ❌     | —         | ❌ every case — only a refusal is exercised: `NOT_ENTITLED`, `3 : AutoConstrain is not available since user is restricted` (2026-11-28, `2706.1.17`) — the account, not the call | **(2026+)** Auto-constrain a sketch via the AutoConstrain API — 3 result options (thorough / fast / tolerance-adjusting) |
| `add_dimension`    | ✅     | 2706.1.17 | ✅ applied a `distance` of 10 between two rectangle edges                                                                                                                        | Driving dimension (distance, angle, radial, diameter)                                                                    |
| `offset_curve`     | ✅     | 2706.1.17 | ✅ offset a spline by 1 cm                                                                                                                                                       | Offset connected sketch curves                                                                                           |
| `trim_curve`       | ✅     | 2706.1.17 | ✅ trimmed a 20 cm line at its crossing, keeping (0,0)-(10,0)                                                                                                                    | Trim at intersections                                                                                                    |
| `extend_curve`     | ✅     | 2706.1.17 | ✅ extended a line past its end                                                                                                                                                  | Extend to nearest intersection                                                                                           |
| `project_geometry` | ✅     | 2706.1.17 | ✅ projected a body's 30 edges into a new sketch                                                                                                                                 | Project edges/bodies onto sketch plane                                                                                   |

<details><summary>Record</summary>

**`create_sketch`** — 2026-11-26, `2706.1.17`, #158: created `Sketch1` on xy with a z
offset

**`draw_rectangle`** — 2026-11-26, `2706.1.17`, #158: reported `model_origin` for a
10x10 rectangle

**`draw_circle`** — 2026-11-28, `2706.1.17`, #164: drew a R1.5 cm circle at (5,3) and
reported `model_center`

**`draw_line`** — 2026-11-28, `2706.1.17`, #164: drew (-5,8)->(5,8.4) and reported
`model_start`/`model_end` in model space

**`draw_arc`** — 2026-11-28, `2706.1.17`, #164: drew a 90 deg arc of radius 2 centred
(15,3), reporting `model_center`

**`draw_spline`** — 2026-11-28, `2706.1.17`, #164: a four-point `fit_points` spline
through (20,0)..(26,2), with `model_points` reported

**`create_polygon`** — 2026-11-28, `2706.1.17`, #164: added a 6-sided R2 cm polygon at
(-8,3), as six `SketchLine`s

**`draw_circles`** — 2026-11-28, `2706.1.17`, #164: three R0.5 circles at 2 cm spacing
in one deferred solve: `added: 3`, `total_curves: 17`

**`add_constraint`** — 2026-11-28, `2706.1.17`, #164: applied `horizontal` to a sloped
`SketchLine` by index

**`auto_constrain`** — no passing case: only a refusal is exercised: `NOT_ENTITLED`, `3
: AutoConstrain is not available since user is restricted` (2026-11-28, `2706.1.17`) —
the account, not the call

**`add_dimension`** — 2026-11-28, `2706.1.17`, #164: applied a `distance` of 10 between
two rectangle edges and a `radial` of 2 to a circle, both by index

**`offset_curve`** — 2026-11-28, `2706.1.17`, #164: offset a spline by 1 cm

**`trim_curve`** — 2026-11-28, `2706.1.17`, #164: trimmed a 20 cm line at its crossing,
keeping (0,0)-(10,0)

**`extend_curve`** — 2026-11-28, `2706.1.17`, #164: extended a line past its end

**`project_geometry`** — 2026-11-28, `2706.1.17`, #164: projected a body's 30 edges into
a new sketch: `projected_curves: 30`, linked

</details>

<!-- catalogue:end Sketching -->

The `draw_*` tools and `create_polygon` take an optional `sketch_name`; without it
the geometry goes into the most recent sketch. Naming it lets you add to an older
sketch without relying on creation order.

The same applies to the profile side of the features: `extrude`, `revolve` and `sweep` take
`sketch_name` for the sketch that holds the profile, so a part whose profiles live in two
sketches need not be built in creation order. `sweep` also names its path sketch, separately.

### Choosing which body a cut touches

An `extrude`, `revolve`, `sweep` or `loft` with `operation` of `cut`, `join` or `intersect`
applies to **every body the profile reaches** unless `target_body` names one. A loft across
the seam between two touching blocks cuts both; on a part with several bodies that is rarely
what was meant. `target_body` sets Fusion's own `participantBodies`, so nothing is copied
or recreated. Left out, the choice stays Fusion's, which is the behaviour without the
parameter. With `join` that is more than a shape change: measured on 2706, a `join` whose
new material crossed the seam merged the *second* body into the target — two bodies became
one — while naming `target_body` left the other body intact.
Naming a body the profile never reaches is not an error: Fusion builds the feature and
changes nothing, so the call reports `ok: true` with `mass_g_delta: 0`. Read the delta,
not the status, when a cut looks like it did nothing. A profile that reaches **no** body
at all is refused instead — `INVALID_INPUT`, where Fusion's own message is
`NO_TARGET_SWEEP_BODY` — because Fusion then has no target to infer.

## Features

<!-- catalogue:start Features -->

| Tool                  | Tested | Build     | Use cases                                                                                                                                                                                                                                                                                                                                                | Description                                                                                                                                                                                                                                                                                                                      |
| --------------------- | ------ | --------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `extrude`             | ✅     | 2706.1.17 | ✅ cut a 15.7 g void from a box                                                                                                                                                                                                                                                                                                                          | Extrude a sketch profile; `target_body` limits a cut/join/intersect                                                                                                                                                                                                                                                              |
| `revolve`             | ✅     | 2706.1.17 | ✅ revolved a 2x4 cm rectangle 360 deg<br>❌ axis out of the sketch plane — refused as `AXIS_OUT_OF_PLANE`: the axis left the profile's sketch plane, so Fusion never saw the call (2706.1.17)                                                                                                                                                           | Revolve about a model-space axis (must be coplanar with the profile); `target_body` limits a cut/join/intersect                                                                                                                                                                                                                  |
| `sweep`               | ✅     | 2706.1.17 | ✅ swept a circle on xz along a line on xy                                                                                                                                                                                                                                                                                                               | Sweep a profile along a path; `target_body` limits a cut/join/intersect                                                                                                                                                                                                                                                          |
| `loft`                | ✅     | 2706.1.17 | ✅ lofted a square at z=0 to a circle at z=10                                                                                                                                                                                                                                                                                                            | Loft between two or more profiles; `target_body` limits a cut/join/intersect                                                                                                                                                                                                                                                     |
| `fillet`              | ✅     | 2706.1.17 | ✅ filleted the four top edges at r=0.3<br>❌ radius above half an edge — `3 : Fillet1 / Compute Failed // ASM_BL_SETBACK_TOO_LARGE -   The fillet/chamfer could not be created where edges meet at a corner.` — `radius=50` on a 10 cm box, 2706.1.17 (#191)<br>❌ tapered face — never exercised — named in the design's example, no envelope captured | Round edges: all/top/bottom/vertical, or `edge_indices` / `edge_points`                                                                                                                                                                                                                                                          |
| `chamfer`             | ✅     | 2706.1.17 | ✅ chamfered edge 0 at 0.4                                                                                                                                                                                                                                                                                                                               | Chamfer edges: same three selectors as `fillet`                                                                                                                                                                                                                                                                                  |
| `shell`               | ✅     | 2706.1.17 | ✅ removed the top face at a 0.25 cm wall                                                                                                                                                                                                                                                                                                                | Hollow out a body; `face_selection` (top/bottom) is the face left **open**                                                                                                                                                                                                                                                       |
| `mirror`              | ✅     | 2706.1.17 | ✅ mirrored a body across yz                                                                                                                                                                                                                                                                                                                             | Mirror a body across a plane                                                                                                                                                                                                                                                                                                     |
| `create_hole`         | ✅     | 2706.1.17 | ✅ cut a 1 cm hole 3 cm deep into a box's top face                                                                                                                                                                                                                                                                                                       | Hole feature on a body face                                                                                                                                                                                                                                                                                                      |
| `rectangular_pattern` | ✅     | 2706.1.17 | ✅ copied a body 2x1 at 8 cm X spacing                                                                                                                                                                                                                                                                                                                   | Pattern in rows and columns                                                                                                                                                                                                                                                                                                      |
| `circular_pattern`    | ✅     | 2706.1.17 | ✅ three copies about z                                                                                                                                                                                                                                                                                                                                  | Pattern around an axis                                                                                                                                                                                                                                                                                                           |
| `create_thread`       | ✅     | 2706.1.17 | ✅ cut an M10x1.5 6g thread on a Ø10 mm cylinder's lateral face                                                                                                                                                                                                                                                                                          | Add threads (cosmetic or modeled). **Refuses** a designation that does not match the face - Fusion would resize the body to it (an `M6x1` thread on a 20 mm shaft leaves a 5.88 mm one) - and names the thread that fits; `allow_resize=true` accepts the resize. `thread_class` defaults to 6H internal / 6g external (ISO 965) |
| `draft_faces`         | ✅     | 2706.1.17 | ✅ drafted a body's vertical faces by 2 deg                                                                                                                                                                                                                                                                                                              | Draft/taper faces for mold release                                                                                                                                                                                                                                                                                               |
| `split_body`          | ✅     | 2706.1.17 | ✅ split a body across xz                                                                                                                                                                                                                                                                                                                                | Split a body using a plane                                                                                                                                                                                                                                                                                                       |
| `split_face`          | ✅     | 2706.1.17 | ✅ split face 0 with the yz plane                                                                                                                                                                                                                                                                                                                        | Split faces of a body                                                                                                                                                                                                                                                                                                            |
| `offset_faces`        | ✅     | 2706.1.17 | ✅ ran with distance 0 and its `deltas` counted a surface body                                                                                                                                                                                                                                                                                           | Push/pull faces by a distance                                                                                                                                                                                                                                                                                                    |
| `scale_body`          | ✅     | 2706.1.17 | ✅ `Scale1` about (1,2,3) at 1.5x                                                                                                                                                                                                                                                                                                                        | Scale uniformly or non-uniformly about `anchor_*`. The anchor is a *reference*: it becomes a sketch point in a hidden reference sketch (named in the reply), because Fusion refuses a bare coordinate with `3 : invalid ref point`                                                                                               |
| `suppress_feature`    | ✅     | 2706.1.17 | ✅ suppressed `Hole1`                                                                                                                                                                                                                                                                                                                                    | Suppress a timeline feature                                                                                                                                                                                                                                                                                                      |
| `unsuppress_feature`  | ✅     | 2706.1.17 | ✅ restored `Hole1`                                                                                                                                                                                                                                                                                                                                      | Re-enable a suppressed feature                                                                                                                                                                                                                                                                                                   |

<details><summary>Record</summary>

**`extrude`** — 2026-11-26, `2706.1.17`, #158: cut a 15.7 g void from a box; a cut whose
profile reached nothing was refused by Fusion (`3 : No target body found to cut or
intersect!`)

**`revolve`** — 2026-11-28, `2706.1.17`, #164: revolved a 2x4 cm rectangle 360 deg about
the vertical model axis at x=10: `body_count` 1 -> 2, `axis_model_start` (10,0,0),
`axis_model_end` (10,10,0)

**`sweep`** — 2026-11-28, `2706.1.17`, #164: swept a circle on xz along a line on xy:
`body_count` 2 -> 3, `Sweep1`

**`loft`** — 2026-11-28, `2706.1.17`, #164: lofted a square at z=0 to a circle at z=10:
`body_count` 3 -> 4, `Loft1`

**`fillet`** — 2026-11-28, `2706.1.17`, #164: filleted the four top edges at r=0.3: mass
625.49 -> 623.14 g

**`chamfer`** — 2026-11-28, `2706.1.17`, #164: chamfered edge 0 at 0.4: mass 628.0 ->
625.49 g

**`shell`** — 2026-11-28, `2706.1.17`, #164: removed the top face at a 0.25 cm wall:
mass 623.14 -> 168.67 g, `faces_removed: 1`

**`mirror`** — 2026-11-28, `2706.1.17`, #164: mirrored a body across yz: `body_count` 5
-> 6

**`create_hole`** — 2026-11-28, `2706.1.17`, #164: cut a 1 cm hole 3 cm deep into a
box's top face: `actual_diameter: 1.0`

**`rectangular_pattern`** — 2026-11-28, `2706.1.17`, #164: copied a body 2x1 at 8 cm X
spacing: `body_count` 2 -> 3, `R-Pattern1`

**`circular_pattern`** — 2026-11-28, `2706.1.17`, #164: three copies about z:
`body_count` 3 -> 5, `C-Pattern1`

**`create_thread`** — 2026-11-28, `2706.1.17`, #164: cut an M10x1.5 6g thread on a Ø10
mm cylinder's lateral face: `face_diameter_cm` 1.0, `thread_diameter_cm` 0.9997,
`is_modeled` true

**`draft_faces`** — 2026-11-28, `2706.1.17`, #164: drafted a body's vertical faces by 2
deg, `face_count` reported

**`split_body`** — 2026-11-28, `2706.1.17`, #164: split a body across xz: `body_count` 7
-> 8, `Split1`

**`split_face`** — 2026-11-28, `2706.1.17`, #164: split face 0 with the yz plane:
`SplitFace1`

**`offset_faces`** — 2026-11-26, `2706.1.17`, #158: ran with distance 0 and its `deltas`
counted the surface body it created

**`scale_body`** — 2026-11-28, `2706.1.17`, #164: `Scale1` about (1,2,3) at 1.5x: mass
502.4 -> 1695.6 g with `reference_sketch` named; the anchor is a sketch point, because a
raw point answers `3 : invalid ref point`

**`suppress_feature`** — 2026-11-28, `2706.1.17`, #164: suppressed `Hole1`: `body_count`
7 -> 6

**`unsuppress_feature`** — 2026-11-28, `2706.1.17`, #164: restored `Hole1`: `body_count`
6 -> 7

</details>

<!-- catalogue:end Features -->

### Choosing edges

`fillet` and `chamfer` accept exactly one selector:

- `edge_selection` — the coarse filter (`all`, `top`, `bottom`, `vertical`). `top`
  and `bottom` take the edges lying in the highest / lowest plane that holds *any*
  edge, and the plane is measured from the edges, not from the body's bounding
  box: on a body whose top is a curved surface (a dome joined onto a plate) the
  extreme carries no edge, and the plate's own edges are what come back. An edge
  counts only when its whole extent lies in that plane — one that merely reaches
  the top does not — and `vertical` means an edge with no extent in x or y,
  which a closed circular edge is not merely because its two vertices are the
  same point.
- `edge_indices` — exact edges, numbered as `list_edges` reports them. Indices are positional
  and move when the body changes, so re-list before relying on them.
- `edge_points` + `edge_tolerance` (cm, default 0.1) — each point snaps to its nearest edge;
  a point too far away, or one equally close to two edges, is refused with the measurement.

Every selector skips **degenerate** edges — the ones Fusion flags with
`isDegenerate`, which have no geometry at all (a cone's apex produces them) and
which no fillet can round. `list_edges` still reports them, so a `count` can exceed
what a selection returns.

## Body Operations

<!-- catalogue:start Body Operations -->

| Tool                | Tested | Build     | Use cases                                                                                                                                                                                                                                                                             | Description                                               |
| ------------------- | ------ | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| `move_body`         | ✅     | 2706.1.17 | ✅ moved a body and the root bbox followed, measured (#157)                                                                                                                                                                                                                           | Translate a body by (x, y, z)                             |
| `rename_body`       | ✅     | 2706.1.17 | ✅ renamed a body, reporting `old_name` and `new_name` (#157)                                                                                                                                                                                                                         | Rename a body (searches root and all components)          |
| `boolean_operation` | ✅     | 2706.1.17 | ✅ joined `ParaBox` into `Body1`                                                                                                                                                                                                                                                      | Join/cut/intersect two bodies; `keep_tool` keeps the tool |
| `delete_all`        | ✅     | 2706.1.17 | ✅ swept a sketch-only design and reported what it removed                                                                                                                                                                                                                            | Clear the design                                          |
| `undo`              | ✅     | 2706.1.17 | ✅ stepped a parametric timeline back, `verified: true` (#157)<br>❌ parametric design — nothing left to undo: `{undone: false, verified: true}` (2706)<br>❌ direct design — no timeline to step back: `{undone: "issued", verified: false}`, confirmed with `get_scene_info` (2706) | Step back one timeline feature (verified; see note)       |

<details><summary>Record</summary>

**`move_body`** — 2026-11-26, `2706.1.17`, #158: moved a body and the root bbox
followed, measured (#157)

**`rename_body`** — 2026-11-26, `2706.1.17`, #158: renamed a body, reporting `old_name`
and `new_name` (#157)

**`boolean_operation`** — 2026-11-28, `2706.1.17`, #164: joined `ParaBox` into `Body1`:
`body_count` 4 -> 3, `Combine1`

**`delete_all`** — 2026-11-26, `2706.1.17`, #158: swept a sketch-only design and
reported what it removed (#157)

**`undo`** — 2026-11-26, `2706.1.17`, #158: stepped a parametric timeline back,
`verified: true` (#157)

</details>

<!-- catalogue:end Body Operations -->

## Direct Primitives

<!-- catalogue:start Direct Primitives -->

| Tool                    | Tested | Build     | Use cases                                                | Description                                                                                                                                                                                       |
| ----------------------- | ------ | --------- | -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `create_box`            | ✅     | 2706.1.17 | ✅ reported `deltas` body_count 0 -> 1 and 502.4 g       | Box (via TemporaryBRepManager, history-less), centred on `center_x`/`center_y`/`center_z`: it spans half its size either side of that point on every axis                                         |
| `create_box_parametric` | ✅     | 2706.1.17 | ✅ reported `deltas` body_count 0 -> 1 and 62.8 g (#157) | History-based box: sketch rectangle + dimensions + extrude. `length`/`width`/`height` accept numbers (cm) or string expressions referencing User Parameters (e.g. `"boxL"`, `"outer - 2*wall_t"`) |
| `create_cylinder`       | ✅     | 2706.1.17 | ✅ `body_count` 1 -> 2 for R0.5 x 3 cm at (10,0,0)       | Cylinder                                                                                                                                                                                          |
| `create_sphere`         | ✅     | 2706.1.17 | ✅ `body_count` 1 -> 2 for R3 at (30,0,0)                | Sphere                                                                                                                                                                                            |
| `create_torus`          | ✅     | 2706.1.17 | ✅ `body_count` 2 -> 3 for major 4 / minor 1 at (50,0,0) | Torus                                                                                                                                                                                             |

<details><summary>Record</summary>

**`create_box`** — 2026-11-26, `2706.1.17`, #158: reported `deltas` body_count 0 -> 1
and 502.4 g

**`create_box_parametric`** — 2026-11-26, `2706.1.17`, #158: reported `deltas`
body_count 0 -> 1 and 62.8 g (#157)

**`create_cylinder`** — 2026-11-28, `2706.1.17`, #164: `body_count` 1 -> 2 for R0.5 x 3
cm at (10,0,0)

**`create_sphere`** — 2026-11-28, `2706.1.17`, #164: `body_count` 1 -> 2 for R3 at
(30,0,0)

**`create_torus`** — 2026-11-28, `2706.1.17`, #164: `body_count` 2 -> 3 for major 4 /
minor 1 at (50,0,0)

</details>

<!-- catalogue:end Direct Primitives -->

## Surface Operations

<!-- catalogue:start Surface Operations -->

| Tool              | Tested | Build     | Use cases                                                    | Description                                                                                                                                                                                                                                                                                 |
| ----------------- | ------ | --------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `patch_surface`   | ✅     | 2706.1.17 | ✅ created a surface body, body_count +1 (#157)              | Create a patch surface from a sketch profile. `continuity` applies to B-Rep edge boundaries and is ignored for sketch curves, which is this tool's only accepted boundary                                                                                                                   |
| `stitch_surfaces` | ✅     | 2706.1.17 | ✅ stitched a patch with the surface ruled off its edge      | Stitch surface bodies into one                                                                                                                                                                                                                                                              |
| `thicken_surface` | ✅     | 2706.1.17 | ✅ thickened the stitched surface by 0.2 cm                  | Thicken a surface into a solid                                                                                                                                                                                                                                                              |
| `ruled_surface`   | ✅     | 2706.1.17 | ✅ ruled 1 cm off a patch's edge                             | Ruled surface from a **free** edge — a sheet body's boundary. A solid's edge is shared by two faces and Fusion refuses it (`invalid free edge`); patch or stitch to a surface body first                                                                                                    |
| `trim_surface`    | ✅     | 2706.1.17 | ✅ trimmed a surface with a plane and shrank the bbox (#157) | Trim a surface with a body or a base plane. `keep_cells` lists the cells that survive; every other cell is removed. Fusion offers no side to name - a trimmed patch's cells all report a zero centroid - so the indices are the caller's choice, and the refusal reports how many there are |

<details><summary>Record</summary>

**`patch_surface`** — 2026-11-26, `2706.1.17`, #158: created a surface body, body_count
+1 (#157)

**`stitch_surfaces`** — 2026-11-28, `2706.1.17`, #164: stitched a patch with the surface
ruled off its edge: `body_count` 2 -> 1

**`thicken_surface`** — 2026-11-28, `2706.1.17`, #164: thickened the stitched surface by
0.2 cm: `body_count` 1 -> 2

**`ruled_surface`** — 2026-11-28, `2706.1.17`, #164: ruled 1 cm off a patch's edge:
`body_count` 1 -> 2

**`trim_surface`** — 2026-11-26, `2706.1.17`, #158: trimmed a surface with a plane and
shrank the bbox (#157)

</details>

<!-- catalogue:end Surface Operations -->

## Sheet Metal

<!-- catalogue:start Sheet Metal -->

| Tool            | Tested | Build     | Use cases                                               | Description                                                                                                                                                                         |
| --------------- | ------ | --------- | ------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `create_flange` | ✅     | 2706.1.17 | ✅ a 2 cm, 90 deg edge flange on a sheet-metal body     | Create an edge flange. `distance` is the flange length; `bend_radius_override` applies to this flange only                                                                          |
| `create_bend`   | ✅     | 2706.1.17 | ✅ a 90 deg fold along a sketch line on the bottom face | Fold along a sketch line. `stationary_face_index` is the face that stays fixed - a wrong one bends the part the wrong way; `line_position` is where the line sits in the flat state |
| `flat_pattern`  | ✅     | 2706.1.17 | ✅ `FlatPattern1` from the largest planar face          | Create flat pattern, pinned on the body's largest planar face (its top or bottom)                                                                                                   |
| `unfold`        | ✅     | 2706.1.17 | ✅ `Unfold1` over every bend                            | Unfold specific bends, or every one; pinned on the same largest planar face                                                                                                         |

<details><summary>Record</summary>

**`create_flange`** — 2026-11-28, `2706.1.17`, #164: a 2 cm, 90 deg edge flange on a
sheet-metal body: `EdgeFlange2`

**`create_bend`** — 2026-11-28, `2706.1.17`, #164: a 90 deg fold along a sketch line on
the bottom face: `Fold1`, mass +0.46 g; faces 0 and 12 were refused
`FOLD_GENERIC_FEATURE_FAILURE`, so the stationary face has to be the one the line lies
on

**`flat_pattern`** — 2026-11-28, `2706.1.17`, #164: `FlatPattern1` from the largest
planar face; the first planar face of a 10x10x0.25 cm flange is a 0.37 cm2 side wall,
which Fusion refuses with `a side face may have been selected`

**`unfold`** — 2026-11-28, `2706.1.17`, #164: `Unfold1` over every bend: mass 196.71 ->
196.25 g, the flange unfolded

</details>

<!-- catalogue:end Sheet Metal -->

## Construction Geometry

<!-- catalogue:start Construction Geometry -->

| Tool                        | Tested | Build     | Use cases                                                      | Description                                                                                               |
| --------------------------- | ------ | --------- | -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `create_construction_plane` | ✅     | 2706.1.17 | ✅ built a plane (`Plane1`, then `Plane2` for `edge_name="Y"`) | Offset, angle, midplane, 3-point, tangent (`body_name` + `face_index`; `angle` + `plane`, or `point_one`) |
| `create_construction_axis`  | ✅     | 2706.1.17 | ✅ `perpendicular_at_point` on face 0 of a box                 | Two-point, intersection, edge, perpendicular (`face_index` + `point_one`)                                 |
| `create_ucs`                | ✅     | 2706.1.17 | ✅ built `UCS1` at (3,2,1) with 30 deg about z                 | **(2026+, preview API)** User Coordinate System at a point with optional rotation                         |

<details><summary>Record</summary>

**`create_construction_plane`** — 2026-11-27, `2706.1.17`, #160: built a plane
(`Plane1`, then `Plane2` for `edge_name="Y"`); refused `edge_name="w"` with the axis
sentence, and a missing angle with `3 : invalid expression` before this PR's rule (#160)

**`create_construction_axis`** — 2026-11-27, `2706.1.17`, #163: `perpendicular_at_point`
on face 0 of a box answered `created: true`, `name: "Axis1"`; `list_faces` reported that
face as `surface_type: "Plane"` before the call, and the axis was read back through
`execute_code` from `rootComponent.constructionAxes` — `get_scene_info` reports bodies,
sketches and counts, and no construction geometry

**`create_ucs`** — 2026-11-28, `2706.1.17`, #164: built `UCS1` at (3,2,1) with 30 deg
about z, reporting the hidden `UCS_UCS1_ref` sketch it anchors on

</details>

<!-- catalogue:end Construction Geometry -->

### What a `tangent` construction plane takes

Fusion ships two definitions behind the one value, and the arguments decide which runs:

- **`angle` + `plane`, with `body_name` + `face_index`** — `setByTangent(face, angle,
  referencePlane)`. The face must be **cylindrical**; `angle` is in degrees and defaults
  to 0, and `plane` is the reference it is measured from and is required, because an
  angle has no zero without one.

  Two measured constraints. The first is refused here, before Fusion sees the call; the
  second is refused here too, because Fusion's own answer names nothing:

  - a reference plane whose **normal is parallel to the face's axis** is refused —
    `xy` on a Z cylinder fails in Fusion, `yz` and `xz` build, at 0° and at 45°. The
    angle is measured *around* the axis. A face whose axis is oblique is not judged:
    the call goes to Fusion, which answers `FUSION_REFUSED` if it cannot build it.
  - the face must be a **cylinder**. The binding's docstring says "cylindrical or
    conical", and measured on 2706.1.17 a cone is refused whichever reference plane is
    used; the route that works for a cone is `point_one` below.
- **`point_one`, with `body_name` + `face_index`** — `setByTangentAtPoint(face, point)`.
  Any face, and the point need not lie on it.

Passing both is refused from the parameters alone, so real and mock mode answer alike.

## Assembly

<!-- catalogue:start Assembly -->

| Tool                    | Tested | Build     | Use cases                                             | Description                                                         |
| ----------------------- | ------ | --------- | ----------------------------------------------------- | ------------------------------------------------------------------- |
| `create_component`      | ✅     | 2706.1.17 | ✅ created `C1`                                       | Create a sub-assembly component                                     |
| `add_joint`             | ✅     | 2706.1.17 | ✅ a revolute joint from two Ø10 mm cylindrical faces | Joint between two components                                        |
| `set_joint_value`       | ✅     | 2706.1.17 | ✅ drove `Revolute 1` to 45 deg                       | Drive a joint and read the value back (angles in deg, slides in cm) |
| `create_as_built_joint` | ✅     | 2706.1.17 | ✅ a rigid as-built joint between two components      | Joint from current positions                                        |
| `create_rigid_group`    | ✅     | 2706.1.17 | ✅ grouped two components                             | Lock components together                                            |

<details><summary>Record</summary>

**`create_component`** — 2026-11-26, `2706.1.17`, #158: created `C1`; a body added to it
is counted in the snapshot

**`add_joint`** — 2026-11-28, `2706.1.17`, #164: a revolute joint from two Ø10 mm
cylindrical faces: `Revolute 1`, `RevoluteJointMotion`

**`set_joint_value`** — 2026-11-28, `2706.1.17`, #164: drove `Revolute 1` to 45 deg:
`read_back` 0.785398 rad, `applied: true`

**`create_as_built_joint`** — 2026-11-28, `2706.1.17`, #164: a rigid as-built joint
between two components: `Rigid 1`, `kept_current_positions`

**`create_rigid_group`** — 2026-11-28, `2706.1.17`, #164: grouped two components:
`created: true`, `component_count: 2`

</details>

<!-- catalogue:end Assembly -->

### What `add_joint` reports, and what `axis` means

`axis` (and `second_axis`) name a **model** axis — `x`, `y`, `z` in world terms.
Fusion's `JointDirections` enum names a **joint** axis, and the two frames are not the
same: the joint's axes come from the face's parametric frame, so they move with
`quadrant`. The handler resolves the request against the geometry's own axes and passes
whichever is closest.

For a cylinder whose bore is world Z with `quadrant="middle"` the joint frame is
X = −Y, Y = +Z, Z = −X, so:

| requested | slides along |
| --------- | ------------ |
| `x`       | −X           |
| `y`       | −Y           |
| `z`       | +Z (the bore)|

When the bore lies along a model axis, the chosen member matches the request exactly in
magnitude; the **sign** may not, because no member of that frame points along +X. When the
bore is off-axis (a 45° bore, say) the nearest member is 0.707 off at best — the closest
available, not an exact answer. Read `axis_world` rather than assuming either.

Measured, so worth not retrying: setting `JointInput.isFlipped` does **not** reverse a
slider, and a created joint's motion cannot be edited ("Cannot be edited before rolling
back"), so there is no flip and no probe-then-pick.

Every `add_joint` result carries the measurements behind that:

- `joint_origin` — where the origin landed. For cylinder/cone geometry Fusion puts it on
  the **surface** at the bore's radius (every valid quadrant/height combination was
  measured to), never on the axis, so a revolute joint rotates about a line offset from
  the bore by that radius. A hinge that must lock two halves together wants a joint built
  from the bore axis instead.
- `primary_axis` — the geometry's `primaryAxisVector`, as Fusion reports it. It is not
  always the bore: for the cylinder above the bore is `thirdAxisVector`, and `primary` is
  one of the two perpendicular directions.
- `axis_world` — the model-space vector the motion was given, i.e. what the resolution
  above chose.
- `directions` — every direction vector Fusion reports for the resulting joint,
  keyed by its own attribute names minus `Vector`:
  - `slideDirection` — slider, pin_slot
  - `rotationAxis` — revolute, cylindrical, pin_slot
  - `normalDirection`, `primarySlideDirection`, `secondarySlideDirection` — planar,
    which *does* slide: do not read a missing `slideDirection` as "no slide"
  - `pitchDirection`, `yawDirection`, `rollDirection` — ball

  This is Fusion's own account of the joint that came out. If the two faces' frames
  disagree it is the truth and `axis_world` is the inference.

## Inspection & Analysis

<!-- catalogue:start Inspection & Analysis -->

| Tool                      | Tested | Build     | Use cases                                                      | Description                                                                                                             |
| ------------------------- | ------ | --------- | -------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `measure_distance`        | ✅     | 2706.1.17 | ✅ measured 1.0 cm between two points given as `x,y,z` strings | Minimum distance between entities                                                                                       |
| `measure_angle`           | ✅     | 2706.1.17 | ✅ answered 90.0 deg between face 0 of two boxes               | Angle between entities                                                                                                  |
| `get_physical_properties` | ✅     | 2706.1.17 | ✅ answered mass, volume, area, density and center of mass     | Mass, volume, area, center of mass                                                                                      |
| `create_section_analysis` | ✅     | 2706.1.17 | ✅ `Section1` on xz at offset 2                                | Section plane through model                                                                                             |
| `check_interference`      | ✅     | 2706.1.17 | ✅ reported one interference of 32.0 cm3                       | Detect collisions between components                                                                                    |
| `compare_meshes`          | ✅     | 2706.1.17 | ✅ compared `block` with `block (1)`                           | **(2026+)** Deviation statistics between two mesh bodies (min/max/mean/RMS, cm) — e.g. validate against a reference STL |

<details><summary>Record</summary>

**`measure_distance`** — 2026-11-26, `2706.1.17`, #158: measured 1.0 cm between two
points given as `x,y,z` strings

**`measure_angle`** — 2026-11-28, `2706.1.17`, #164: answered 90.0 deg between face 0 of
two boxes; a box against a sphere is refused `3 : measurement failed`, so both faces
have to be planar

**`get_physical_properties`** — 2026-11-26, `2706.1.17`, #158: answered mass, volume,
area, density and center of mass

**`create_section_analysis`** — 2026-11-28, `2706.1.17`, #164: `Section1` on xz at
offset 2 through `design.analyses.sectionAnalyses`; a Component has no `analyses` live

**`check_interference`** — 2026-11-28, `2706.1.17`, #164: reported one interference of
32.0 cm3 between two components whose 4 cm boxes overlap by 2 cm

**`compare_meshes`** — 2026-11-28, `2706.1.17`, #164: compared `block` with `block (1)`,
the same STL imported twice: 20 nodes, every deviation 0.0

</details>

<!-- catalogue:end Inspection & Analysis -->

## Appearance

<!-- catalogue:start Appearance -->

| Tool             | Tested | Build     | Use cases                                                   | Description                                               |
| ---------------- | ------ | --------- | ----------------------------------------------------------- | --------------------------------------------------------- |
| `set_appearance` | ✅     | 2706.1.17 | ✅ applied `Steel - Satin` to a body                        | Assign material appearance from library                   |
| `set_color`      | ✅     | 2706.1.17 | ✅ answered `ok` with identical deltas and no no-op warning | **(2026+)** Assign a flat RGB color (+ opacity) to a body |

<details><summary>Record</summary>

**`set_appearance`** — 2026-11-28, `2706.1.17`, #164: applied `Steel - Satin` to a body:
`applied: true`

**`set_color`** — 2026-11-26, `2706.1.17`, #158: answered `ok` with identical deltas and
no no-op warning (#157)

</details>

<!-- catalogue:end Appearance -->

## Parameters

<!-- catalogue:start Parameters -->

| Tool               | Tested | Build     | Use cases                                          | Description              |
| ------------------ | ------ | --------- | -------------------------------------------------- | ------------------------ |
| `get_parameters`   | ✅     | 2706.1.17 | ✅ answered `count: 0` and an empty parameter list | List all user parameters |
| `create_parameter` | ✅     | 2706.1.17 | ✅ created `plate_width` at 42 mm                  | Create a new parameter   |
| `set_parameter`    | ✅     | 2706.1.17 | ✅ drove `plate_width` 42 -> 55                    | Update a parameter value |
| `delete_parameter` | ✅     | 2706.1.17 | ✅ deleted `plate_width`                           | Remove a parameter       |

<details><summary>Record</summary>

**`get_parameters`** — 2026-11-26, `2706.1.17`, #158: answered `count: 0` and an empty
parameter list

**`create_parameter`** — 2026-11-28, `2706.1.17`, #164: created `plate_width` at 42 mm:
`unit` `mm`, `expression` `42 mm`

**`set_parameter`** — 2026-11-28, `2706.1.17`, #164: drove `plate_width` 42 -> 55:
`expression` `55 mm`, and the body mass followed

**`delete_parameter`** — 2026-11-28, `2706.1.17`, #164: deleted `plate_width`;
`get_parameters` went 1 -> 0

</details>

<!-- catalogue:end Parameters -->

## Import / Export

<!-- catalogue:start Import / Export -->

| Tool                | Tested | Build     | Use cases                                                     | Description                                                                                                                                                                                                                                                                                                                         |
| ------------------- | ------ | --------- | ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `import_mesh`       | ✅     | 2706.1.17 | ✅ imported `block.stl` twice as mesh bodies                  | Import STL/OBJ/3MF as mesh body via `MeshBodies.add()`. Unit-aware (`mm`/`cm`/`m`/`in`/`ft`). Returns the mesh name and bounding box                                                                                                                                                                                                |
| `export_stl`        | ✅     | 2706.1.17 | ✅ wrote a 10x10x10 cm body to `block.stl`                    | Export body as STL (supports bodies inside components)                                                                                                                                                                                                                                                                              |
| `export_step`       | ✅     | 2706.1.17 | ✅ wrote `one.step` (8,941 bytes) for a single-body component | Export as STEP. Fusion's factory takes a **Component**, not a body (`3 : invlid argument geometry`), so this writes the component that owns the named body and the reply says `scope: component`, names it and counts `bodies_in_component`; a component holding more than one body carries a `note`. Use `export_stl` for one body |
| `export_f3d`        | ✅     | 2706.1.17 | ✅ wrote the design to `design.f3d`                           | Export design as Fusion archive                                                                                                                                                                                                                                                                                                     |
| `export_view_sheet` | ✅     | 2706.1.17 | ✅ wrote an HTML sheet and the `iso`+`front` PNGs             | Export multi-view PNG sheet (iso/front/top/right) for visual inspection, plus a shareable HTML sheet                                                                                                                                                                                                                                |
| `export`            | ✅     | 2706.1.17 | ✅ `format: stl` exported a body                              | Unified dispatcher — routes to `export_stl`/`export_step`/`export_f3d` based on explicit `format` or file-extension inference                                                                                                                                                                                                       |

<details><summary>Record</summary>

**`import_mesh`** — 2026-11-28, `2706.1.17`, #164: imported `block.stl` twice as mesh
bodies `block` and `block (1)`, each with a bounding box

**`export_stl`** — 2026-11-28, `2706.1.17`, #164: wrote a 10x10x10 cm body to
`block.stl`: `exported: true` with the path echoed

**`export_step`** — 2026-11-28, `2706.1.17`, #165: wrote `one.step` (8,941 bytes) for a
single-body component and said so — `scope: component`, `bodies_in_component: 1`; with a
second body it wrote both (14,479 bytes) and carried the note. Fusion's
`createSTEPExportOptions` takes a Component, so the unit is the component that owns the
body, never the body

**`export_f3d`** — 2026-11-28, `2706.1.17`, #164: wrote the design to `design.f3d`:
`exported: true`

**`export_view_sheet`** — 2026-11-28, `2706.1.17`, #164: wrote an HTML sheet and the
`iso`+`front` PNGs to the Desktop default: `html_path` returned

**`export`** — 2026-11-28, `2706.1.17`, #165: `format: stl` exported a body (`exported:
true`, body and path echoed) and `format: step` wrote the component that owns it
(`scope: component`, `bodies_in_component: 2`, 14,486 bytes), as `export_step` alone
does

</details>

<!-- catalogue:end Import / Export -->

## CAM / Manufacturing

<!-- catalogue:start CAM / Manufacturing -->

| Tool                     | Tested | Build     | Use cases                                                                                                                                                               | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------ | ------ | --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cam_create_setup`       | ✅     | 2706.1.17 | ✅ created `Setup1` over a body with relative-box stock offsets                                                                                                         | Create a manufacturing setup (milling/turning/cutting); applies stock mode/offsets                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `cam_create_operation`   | ✅     | 2706.1.17 | ✅ aimed a `face` operation through its `stockContours`<br>❌ no tool selected — `hasError` at `generateToolpath`: `Toolpath requires tool to be selected.` (2706.1.17) | Add a machining operation (Fusion's strategy names only); applies stepdown/feed/speed/coolant, `face_indices` selects geometry for the six strategies a selection can be applied to, and `tool_diameter` (cm) attaches a flat end mill so the operation can generate — `tool_json` takes a complete tool object instead, and `tool_number` alone reuses one the document library already holds; `checkpoint=True` saves the document first where it can and reports `saved_before` (`checkpoint_skipped` says why not) |
| `cam_generate_toolpath`  | ✅     | 2706.1.17 | ✅ answered `generated: true` for a `face` operation                                                                                                                    | Generate toolpaths for operations                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `cam_post_process`       | ✅     | 2706.1.17 | ✅ posted the `face` operation `Face1`                                                                                                                                  | Post-process to G-code — pass a full `.cps` path (cloud-post builds don't ship local posts). `program_number` (default 1001) is what the post reads as its program name: a post that sets `programNameIsInteger` parses it, and the setup's name parsed to `NaN`, failing every post of the setup                                                                                                                                                                                                                      |
| `cam_list_setups`        | ✅     | 2706.1.17 | ✅ answered `count: 0` on a design with no CAM setups                                                                                                                   | List all manufacturing setups                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `cam_list_operations`    | ✅     | 2706.1.17 | ✅ answered the one `Face1` operation                                                                                                                                   | List operations in a setup                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `cam_get_operation_info` | ✅     | 2706.1.17 | ✅ answered `is_valid: true` and `has_toolpath: true`                                                                                                                   | Get operation details (strategy, tool, parameters)                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |

<details><summary>Record</summary>

**`cam_create_setup`** — 2026-11-27, `2706.1.17`, #159: created `Setup1` over a body
with relative-box stock offsets

**`cam_create_operation`** — 2026-11-27, `2706.1.17`, #159: aimed a `face` operation
through its `stockContours` boundary (`useStockContours` measured `true`), then
generated it

**`cam_generate_toolpath`** — 2026-11-27, `2706.1.17`, #159: answered `generated: true`
for a `face` operation with no face selection

**`cam_post_process`** — 2026-11-28, `2706.1.17`, #165: posted the `face` operation
`Face1` through Fusion's own `fanuc.cps`, producing `1001.nc` whose first line is
`O1001`, and again at `program_number` 2048 (`2048.nc`, `O2048`). The setup's name used
to be passed as the program name, which a post that sets `programNameIsInteger` reads as
`NaN`

**`cam_list_setups`** — 2026-11-26, `2706.1.17`, #158: answered `count: 0` on a design
with no CAM setups

**`cam_list_operations`** — 2026-11-28, `2706.1.17`, #164: answered the one `Face1`
operation with `has_toolpath: true` and `is_valid: true`

**`cam_get_operation_info`** — 2026-11-27, `2706.1.17`, #159: answered `is_valid: true`
and `has_toolpath: true` after generating the aimed operation

</details>

<!-- catalogue:end CAM / Manufacturing -->

### Which strategies `face_indices` can aim

Six: `contour2d`, `pocket2d`, `adaptive2d`, `adaptive`, `pocket_clearing` and `face`,
each with the selection parameter `addon/server/rules.py` names for it. The other four
strategies the schema advertises take no selection this tool can write to, and
`face_indices` is refused for them before an operation is created — real and mock mode
answering one sentence that names the six. Which of those four exposes a parameter of
its own is unmeasured (one probe per strategy is its own item), so none is claimed.

`face` is measured (2706.1.17), and it has **no selection parameter of its own**: of its
327 parameters, 26 are `CadObjectParameterValue` (view and heights) and the only
`CadContours2dParameterValue` is `stockContours`. That boundary *is* how a face operation
is aimed — a `FaceContourSelection` written into it is accepted (`isValid: true`,
`hasError: false`), and the operation regenerates with `has_toolpath: true`. Fusion
honours it while `useStockContours` is true, which is its measured default; nothing in
this tool sets that flag, and nothing checks it afterwards, so a document that turned it
off would take the selection without acting on it. Without a selection the operation
still generates: it machines the stock's top.

### How `cam_create_operation` gets a tool

Three ways, one at a time:

- **`tool_diameter`** (cm) — the add-in builds a complete flat end mill, Fusion
  registers it in the document tool library itself, and the reply carries
  `diameter_cm`. `tool_length`, `tool_flutes` and `tool_number` shape that tool.
- **`tool_json`** — a complete tool object taken from a Fusion tool library, used
  verbatim. A *partial* object is not refused: measured on 2706.1.17 it **crashed
  Fusion**, taking the document's unsaved state with it, which is why the builder
  emits the whole shape.
- **`tool_number` on its own** — selects a tool the **document tool library already
  holds**, and the reply says `from_library: true` with no `diameter_cm` (the diameter
  is the library's). A number nothing holds is `NAME_NOT_FOUND`, naming the numbers
  that would work — or saying the library is empty, which is what a new document's is
  until an operation registers a tool.

Measured on 2706.1.17: `DocumentToolLibrary` has no by-number lookup, but `count` plus
`item(i)` and each tool's own `tool_number` parameter answer it (number 7 in, 7 out),
and `Operation.tool` takes the result without the library count changing.

## Code Execution

<!-- catalogue:start Code Execution -->

| Tool           | Tested | Build     | Use cases       | Description                                                                                                                                                         |
| -------------- | ------ | --------- | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `execute_code` | ✅     | 2706.1.17 | ✅ ran a script | Run arbitrary Python in Fusion (REPL-style); `checkpoint=True` saves the document first where it can and reports `saved_before` (`checkpoint_skipped` says why not) |

<details><summary>Record</summary>

**`execute_code`** — 2026-11-26, `2706.1.17`, #158: ran a script; a no-op script carries
the snapshot warning (#157)

</details>

<!-- catalogue:end Code Execution -->

## Perception

<!-- catalogue:start Perception -->

| Tool          | Tested | Build     | Use cases         | Description                                                                                                                    |
| ------------- | ------ | --------- | ----------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `render_view` | ✅     | 2706.1.17 | ✅ returned a PNG | Capture the active viewport as PNG (optional camera preset: iso/front/top/...). Returns an image block for visual verification |

<details><summary>Record</summary>

**`render_view`** — 2026-11-26, `2706.1.17`, #158: returned a PNG: `bytes`, `width`,
`height`, `image_format`

</details>

<!-- catalogue:end Perception -->

## Diagnostics

<!-- catalogue:start Diagnostics -->

| Tool           | Tested | Build  | Use cases                                                                                                                       | Description                                                                                                                                                                                                                                                                                                                             |
| -------------- | ------ | ------ | ------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `report_issue` | ✅     | 0.11.1 | ✅ filed via `gh` and `GITHUB_TOKEN`, and degraded to the form<br>✅ via `gh`<br>✅ via `GITHUB_TOKEN`<br>✅ neither credential | File a GitHub issue from a failure this session recorded: a draft call returns the exact title and body (journal steps, envelope, environment), and only a second call carrying that `draft_id` files it. Uses `gh` then `GH_TOKEN`/`GITHUB_TOKEN`, and degrades to a prefilled form link; personal paths are scrubbed from every field |

<details><summary>Record</summary>

**`report_issue`** — 2026-11-29, `0.11.1`, #191: filed
<https://github.com/shinobi81/fusion360-mcp-server/issues/192> via `gh` and
<https://github.com/shinobi81/fusion360-mcp-server/issues/193> via `GITHUB_TOKEN` from a
live session whose `fillet(radius=50)` on a 10 cm box was refused on 2706.1.17, and
degraded to the prefilled form with neither credential; `grep` found no home path, user
name or hostname in either body

**`report_issue`** — 2026-11-29, `2706.1.17`, #191: filed issues/192 via gh

**`report_issue`** — 2026-11-29, `2706.1.17`, #191: filed issues/193 through the token,
with gh made invisible

**`report_issue`** — 2026-11-29, `2706.1.17`, #191: answered filed: false with the
prefilled bug_report.yml link

</details>

<!-- catalogue:end Diagnostics -->
