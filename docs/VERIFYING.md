# Verifying a mutation

Every mutating tool answers `ok: true` and a `deltas` block — except one: an
`execute_code` script that provably cannot write, which answers `read_only: true`
with neither. That is a claim that *something* happened; it is not a claim that the
right thing happened. This page is the check to run after each family of mutations:
what to call, what "correct" looks like, and which field of the reply settles it.

The deltas contract itself — the snapshot's three measures, the
`nothing changed in the snapshot` warning and the commands exempt from it — belongs
to `AGENTS.md`, *Response shape*; the field-level reading every row below depends on
is restated once here, and the contract itself is linked, not copied. `docs/TOOLS.md`
names the twelve commands whose snapshot cannot answer, each with its reason recorded
in `addon/server/mutation_commands.py`; those rows below say `no` in the
`Deltas can judge?` column and name a measurement instead.

Three facts about the reply that every row here assumes, each measured on **2707.1.23**:

- **`mass_g_*` is the whole design's mass, not the body's.** A body scaled ×2 moved the
  design's mass by 212.214 g — seven times the body's own 30.3 g, because the body
  *became* eight times as heavy, not eight times heavier than before. `mass_g_delta` is
  a root snapshot; read `get_physical_properties` when the body's own figure matters.
- **`get_physical_properties` answers in kilograms**, `volume` in cm³, `area` in cm² and
  `density` in kg/cm³ (steel reads `0.00785`). The cut example below moves the design
  by `-11.775` g, so the design reads `0.234066` kg afterwards. Compare across the two
  only after multiplying by 1000.
- **`mass_g_delta: null` is not zero.** It means a side could not be read; a `0.000`
  means it was read and did not move.

All lengths are centimetres. Every envelope below is from one document on one build,
**2707.1.23**. The families are in reading order, not probe order, so the masses step
between sections instead of chaining — each block quotes the reply exactly, with `…`
where a line is dropped for length.

## Family: new body

A fresh solid appears: the body count rises by one, and so does the design's mass.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `extrude` (operation=new_body) | yes | `get_physical_properties`, `get_scene_info` | one more body, mass up by profile × height × density | `body_count_delta` 1, `mass_g_delta` > 0 |
| `revolve` (operation=new_body) | yes | `get_physical_properties` | mass matches the revolved volume | `mass_g_delta` > 0 |
| `sweep` (operation=new_body) | yes | `get_physical_properties` | mass matches profile × path length | `mass_g_delta` > 0 |
| `loft` (operation=new_body) | yes | `get_physical_properties` | mass between the two section volumes | `mass_g_delta` > 0 |
| `mirror` | yes | `get_scene_info`, `get_bounding_box` | the copy sits reflected, box grows | `body_count_delta` > 0 |
| `create_box` | yes | `get_physical_properties` | volume equals l×w×h exactly | `body_count_delta` 1 |
| `create_box_parametric` | yes | `get_timeline` | a sketch and an extrude join the timeline | `body_count_delta` 1, `timeline_count` up |
| `create_cylinder` | yes | `get_physical_properties` | volume equals πr²h | `body_count_delta` 1 |
| `create_sphere` | yes | `get_physical_properties` | volume equals 4/3πr³ | `body_count_delta` 1 |
| `create_torus` | yes | `get_physical_properties` | volume equals 2π²Rr² | `body_count_delta` 1 |

The three rows above name `operation=new_body` because `revolve`, `sweep` and `loft`
take the same `cut`/`join`/`intersect` argument `extrude` does: a `cut` of one of them
reads like the cut family (mass falls, count unchanged) and an `intersect` like the
intersect family. `AGENTS.md` records the rest — such an operation touches every body
the profile reaches unless `target_body` names one.

### Worked example — extrude a 4×3 rectangle 2 cm

```text
Fusion 2707.1.23
extrude OK  height: 2  operation: new_body
  deltas: body_count 0 → 1 (Δ+1)
          mass_g 0.000 → 188.400 (Δ+188.400)
          bbox_after max: [4.001, 3.001, 2.001]
get_physical_properties Body1
  mass: 0.1884  volume: 24.0  area: 52.0  density: 0.00785
```

4 × 3 × 2 = 24 cm³, and 24 × 7.85 = 188.4 g — the delta and the body agree once the
kilogram figure is multiplied by 1000.

## Family: cut

Material leaves a body. The body count does not rise, and the box often does not
move: **mass is the measure that answers**.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `extrude` (operation=cut) | yes | `get_physical_properties` | mass down by the removed volume | `mass_g_delta` < 0 |
| `create_hole` | yes | `get_physical_properties` | mass down by the drilled cylinder | `mass_g_delta` < 0, count 0 |
| `boolean_operation` (operation=cut) | yes | `get_physical_properties` | tool consumed, mass down | `mass_g_delta` < 0; count −1 only with `keep_tool` false |

A cut inside a body leaves the bounding box identical, so `body_count_delta: 0` and an
unchanged box are the *expected* reading here, not a no-op. With `keep_tool=True` the
count does not drop either even when the cut worked, so `mass_g_delta` is the only
measure that answers in every form of this family.

`check_interference` is deliberately not the check here: it takes component names and
refuses with `GEOMETRY_UNSUPPORTED` ("Need at least 2 components with bodies") unless
two or more components supply bodies, which a root-only design never does.

### Worked example — a 1×1 rectangle cut 2 cm down through a body

```text
Fusion 2707.1.23
extrude OK  height: 2  operation: cut  direction: negative  target_body: Body5
  deltas: body_count 6 → 6 (Δ+0)
          mass_g 245.841 → 234.066 (Δ-11.775)
          bbox_before == bbox_after (identical)
```

1 × 1 × 1.5 cm of steel = 11.775 g. Count and box say nothing; the mass says exactly
what was removed.

## Family: join

A body grows by another's volume. The tool is consumed, so the count usually *drops*,
and the design's mass does not move when the tool was already counted.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `extrude` (operation=join) | yes | `get_physical_properties` | mass up, count unchanged | `mass_g_delta` > 0, count 0 |
| `revolve` (operation=join) | yes | `get_physical_properties` | mass up by the revolved volume | `mass_g_delta` > 0 |
| `sweep` (operation=join) | yes | `get_physical_properties` | mass up by the swept volume | `mass_g_delta` > 0 |
| `loft` (operation=join) | yes | `get_physical_properties` | mass up between the sections | `mass_g_delta` > 0 |
| `boolean_operation` (operation=join) | yes | `get_scene_info`, `get_physical_properties` | one body where there were two, mass same | `body_count_delta` −1, `mass_g_delta` 0.000 |

### Worked example — two touching boxes joined

```text
Fusion 2707.1.23
boolean_operation OK  operation: join  target: Body5  tool: Body13  keep_tool: False
  deltas: body_count 8 → 7 (Δ-1)
          mass_g 330.621 → 330.621 (Δ+0.000)
```

The mass does not move because both bodies were already in the design; the count does,
because the pair became one. `keep_tool: True` reverses the count and not the mass.

## Family: intersect

Only the shared volume survives: the tool goes, and any part of the target outside the
overlap goes with it.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `extrude` (operation=intersect) | yes | `get_physical_properties` | mass is the overlap only | `mass_g_delta` < 0 |
| `boolean_operation` (operation=intersect) | yes | `get_physical_properties`, `get_bounding_box` | one body, box shrinks to the overlap | `body_count_delta` −1, `mass_g_delta` < 0 |

### Worked example — two 2×2×2 boxes offset 0.7 cm

```text
Fusion 2707.1.23
boolean_operation OK  operation: intersect  target: Body14  tool: Body15
  deltas: body_count 7 → 6 (Δ-1)
          mass_g 330.621 → 245.841 (Δ-84.780)
          bbox_after max x: 81.702 → 81.002
```

The delta is not the overlap: it is the tool's whole mass (62.800 g) plus the target's
share outside the overlap (21.980 g). The overlap is 1.3 × 2 × 2 = 5.2 cm³ = 40.820 g,
which is what `get_physical_properties` should now read on the surviving body.

## Family: fillet / chamfer

A rounding replaces an edge with a face. Mass falls — unless the edge is concave, where
it rises — and the box almost never moves.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `fillet` | yes | `get_physical_properties`, `list_edges` | mass down on a convex edge; one edge becomes two arcs and a line | `mass_g_delta` < 0, `list_edges` `count` up |
| `chamfer` | yes | `get_physical_properties`, `list_edges` | mass down; the edge is a flat face | `mass_g_delta` < 0, `edges_count` from the reply |

Edge indices are positional. **A fillet on one edge took `list_edges` from 12 edges to
15** (measured), so re-run `list_edges` before the chamfer that follows it — an index
kept from before the fillet names a different edge, or none.

### Worked example — 0.3 cm fillet then 0.3 cm chamfer on a 4×3×2 box

```text
Fusion 2707.1.23
fillet OK   radius: 0.3  edges_count: 1
  deltas: mass_g 188.400 → 187.794 (Δ-0.606), body_count 1 → 1
chamfer OK  distance: 0.3  edges_count: 1
  deltas: mass_g 187.794 → 186.381 (Δ-1.413), body_count 1 → 1
list_edges  count: 12 → 15 (after the fillet)
```

## Family: shell

A wall is built inward from the surfaces. The count does not move, the box does not
move, and the mass falls by roughly the wall volume — this is the family where reading
only the count or the box would call a large change a no-op.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `shell` | yes | `get_physical_properties` | mass down, count and box unchanged | `mass_g_delta` < 0, `faces_removed` ≥ 1 |

### Worked example — 0.2 cm shell through the top face

```text
Fusion 2707.1.23
shell OK  thickness: 0.2  faces_removed: 1
  deltas: body_count 1 → 1 (Δ+0)
          mass_g 186.381 → 55.222 (Δ-131.159)
          bbox_before == bbox_after
```

A 70% mass loss with both other measures identical: the warning did not fire, because
mass is one of the three it reads.

## Family: pattern

Copies of a body or a feature: the count and the mass multiply by the instance count,
and the box grows to hold them.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `rectangular_pattern` | yes | `get_scene_info`, `get_bounding_box` | count × instances, mass × instances | `body_count_delta` = instances − 1 |
| `circular_pattern` | yes | `get_scene_info`, `get_bounding_box` | copies on the arc, box grows by the radius | `body_count_delta` = instances − 1 |

### Worked example — two columns, 5 cm apart

```text
Fusion 2707.1.23
rectangular_pattern OK  x_count: 2  y_count: 1
  deltas: body_count 1 → 2 (Δ+1)
          mass_g 55.222 → 110.444 (Δ+55.222)
          bbox_after max x: 4.001 → 9.002
```

## Family: thread

A thread feature is cosmetic by default and adds no mass — but Fusion *resizes the body*
to the thread's diameter when the two disagree, and that resize does move the snapshot.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `create_thread` | no | `get_physical_properties` | a matching designation leaves mass identical; a resized one moves it; `is_modeled=True` cuts | `get_physical_properties` mass, `mass_g_delta` 0.000 |

`face_diameter_cm` and `thread_diameter_cm` are measured on the face *before* the
feature runs, so they say what was asked, not what happened — the mass is the
measurement. Equal diameters and `mass_g_delta: 0.000` mean a cosmetic thread on an
untouched body; unequal diameters mean the body itself shrank, and the delta is the
resize, not the thread.

`is_modeled=True` is the exception this row cannot cover: a modelled thread cuts
material, so read it like the cut family — mass must fall.

### Worked example — M10x1.5 on a 1.0 cm face, then on a 0.985 cm face

```text
Fusion 2707.1.23
create_thread OK  face_diameter_cm: 1.0    thread_diameter_cm: 0.985
  deltas: mass_g 122.775 → 122.408 (Δ-0.367)   ← the body was resized
create_thread OK  face_diameter_cm: 0.985  thread_diameter_cm: 0.985
  deltas: mass_g 134.371 → 134.371 (Δ+0.000)   ← cosmetic, nothing moved
```

Neither reply carried the `nothing changed` warning — `create_thread` is exempt — which
is why the mass, not the warning, is the thing to read.

## Family: topology

Body and face structure changes with no volume to speak of: a split adds bodies, a face
split adds faces, a draft or an offset moves material without moving the box.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `split_body` | yes | `get_scene_info`, `get_physical_properties` | one more body, mass unchanged | `body_count_delta` 1, `mass_g_delta` 0.000 |
| `split_face` | no | `list_faces` | more faces on the same body | `list_faces` `count` |
| `offset_faces` | yes | `get_scene_info`, `get_physical_properties` | a new sheet body, the solid unchanged | `body_count_delta` 1 |
| `draft_faces` | yes | `get_physical_properties` | mass down or up by the drafted wedge | `mass_g_delta` |

Two measured traps in this family:

- **`split_body` needs a plane that passes *through* the body.** A body sitting on the
  origin's corner has every base plane coplanar with one of its faces, so all three
  are refused as `FUSION_REFUSED`:

  ```text
  3 : Split1 / Compute Failed // SPLIT_TARGET_TOOL_NOT_INTERSECT - No intersection
  between target(s) and split tool.
  ```

  A body straddling the origin splits.
- **`offset_faces` returns a new body, not a pushed face.** It builds the offset face
  through `NewBodyFeatureOperation`, so the reading is a sheet body of zero volume
  beside the original: `body_count_delta` 1, `mass_g_delta` 0.000, and the target's
  own mass untouched. A caller expecting the solid to grow reads that as a failure
  when it is not.

### Worked example — a 2×2×2 box straddling the origin

```text
Fusion 2707.1.23
split_body OK  splitting_plane: xy
  deltas: body_count 5 → 6 (Δ+1), mass_g 197.171 → 197.171 (Δ+0.000)
split_face OK  feature_name: SplitFace1
  deltas: body_count 6 → 6, mass_g 197.171 → 197.171    (exempt: no warning either way)
offset_faces OK  distance: 0.2
  deltas: body_count 6 → 7 (Δ+1), mass_g 197.171 → 197.171   ← a new sheet body
list_faces Body5   count: 10 (a half-box reads 10 after its face split)
draft_faces OK  angle: 2  face_count: 4
  deltas: mass_g 197.171 → 196.087 (Δ-1.084), body_count 7 → 7
```

## Family: transform

Geometry moves or scales. Both are invisible to the design's mass when the move is
inside the union box, and `move_body` is exempt for exactly that reason.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `move_body` | no | `get_bounding_box` | the box's centre moves by the vector, size unchanged | `min`/`max`/`center` |
| `scale_body` | yes | `get_bounding_box`, `get_physical_properties` | box scales about the anchor, mass scales cubically | `size` × factor, `mass_g_delta` > 0 |

### Worked example — move 3 cm, then scale ×2 about the origin

```text
Fusion 2707.1.23
move_body OK  translation: [0, 3, 0]
  get_bounding_box   center: [20.0, 0.0, 0.5] → [20.0, 3.0, 0.5]
                     size:   [2.0, 2.0, 1.0]  (unchanged)
scale_body OK  scale: 2  anchor: [0, 0, 0]
  deltas: mass_g 196.087 → 408.301 (Δ+212.214)
          bbox_after max: [21.002, 4.002, 2.002] → [42.002, 8.002, 2.002]
```

The scale's delta is design-wide: the body *became* eight times its own 30.3 g, and
the design's total moved by the seven times it gained — 212.214 g. The body's own
reading came back as 30.9 cm³ → 247.2 cm³ of volume (a ×8 body at
`get_physical_properties`'s medium accuracy), which is why the two figures differ in
the third decimal: accuracy, not geometry. `move_body`'s delta showed the union box
growing — and would have shown nothing at all had the body moved inside another's
extents.

## Family: surface

Sheet bodies have area and no volume, so the mass cannot see them; the count, the box
and `list_faces` can. Thickening is where a surface becomes solid mass.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `patch_surface` | yes | `get_scene_info` | one more body, `volume` 0 and `area` > 0 | `body_count_delta` 1 |
| `stitch_surfaces` | yes | `get_scene_info` | two sheets become one | `body_count_delta` −1 |
| `ruled_surface` | yes | `get_scene_info` | one more sheet body | `body_count_delta` 1 |
| `thicken_surface` | yes | `get_physical_properties` | a solid appears with real volume | `mass_g_delta` > 0 |
| `trim_surface` | yes | `list_faces` | a smaller sheet, same count | `cells` and `kept_cells` |

`trim_surface` is the one tool in this family the snapshot cannot judge: keeping a
single cell leaves count, mass and box identical, so the reply carried the `nothing
changed` warning. `cells` and `kept_cells` are counted from the *input* before the
feature is added, so they say what was trimmed, not that anything was — a tool that
missed the sheet would report the same pair. Check the sheet's `area` with
`get_scene_info` instead.

### Worked example — patch, thicken, trim, rule, stitch

```text
Fusion 2707.1.23
patch_surface OK      deltas: body_count 7 → 8 (Δ+1), mass_g Δ+0.000
thicken_surface OK    deltas: body_count 8 → 9 (Δ+1), mass_g 408.301 → 464.821 (Δ+56.520)
                      bbox_after max z: 5.002 → 5.402
trim_surface OK       kept_cells: [0]  cells: 1
  warning: nothing changed in the snapshot: …
ruled_surface OK      deltas: body_count 9 → 10 (Δ+1), mass_g Δ+0.000
stitch_surfaces OK    deltas: body_count 10 → 9 (Δ-1), mass_g Δ+0.000
```

A 3×3 patch, `thickness: 0.2`, `direction: symmetric` — and the solid that appeared is
**0.80 cm** thick: the box went from `z 4.999–5.001` to `z 4.599–5.401`, and the scene
reported `volume: 7.200  area: 27.6` on the new body. That is 4× the argument, so read
the box and the volume, not the thickness you asked for. (Reproduced twice, on a fresh
document each time, Fusion 2707.1.23.)

## Family: sheet metal

A flange folds a wall of a sheet-metal body; a flat pattern and an unfold read that fold
back. All four need a body Fusion recognises as sheet metal — a body built by the sheet
metal workspace, or converted to it in the UI.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `create_flange` | yes | `get_physical_properties`, `get_bounding_box` | unproven — a new wall folded at the edge | `mass_g_delta` > 0 |
| `create_bend` | yes | `get_physical_properties` | unproven — the flat body folds; mass unchanged | `mass_g_delta` 0.000, `get_timeline` |
| `flat_pattern` | yes | `get_scene_info` | unproven — a pattern body beside the folded one | `body_count_delta` 1 |
| `unfold` | yes | `get_physical_properties` | unproven — the bend is removed; mass unchanged | `mass_g_delta` 0.000 |

**Unproven end to end, and the reason is the prerequisite.** No tool in this server
creates or converts a sheet-metal body, so a fresh design cannot reach the happy path:
`create_flange` refuses a plain solid as `GEOMETRY_UNSUPPORTED` ("component has no sheet
metal rule") and, once a rule is assigned, as `FUSION_REFUSED` ("edge is not suitable
for a sheet metal flange"), on a 1 cm solid and on a 0.2 cm plate alike. The checks above
are what to run *after* a sheet-metal body exists; until one does, these rows are a
plan, not a measurement.

### Worked example — the refusal, measured

```text
Fusion 2707.1.23
create_flange OK→ERROR GEOMETRY_UNSUPPORTED
  3 : component has no sheet metal rule
  hints: Pick a body in a component with a sheet-metal rule, or convert it.
execute_code  component.activeSheetMetalRule = design.librarySheetMetalRules.item(0)
  → "Steel (mm)", design.designSheetMetalRules.count 1
create_flange ERROR FUSION_REFUSED
  3 : edge is not suitable for a sheet metal flange
```

`design.designSheetMetalRules.count` raised `FUSION_REFUSED` (`InternalValidationError :
smDataRoot`) before a rule was assigned — the design had never held sheet-metal data.

## Family: timeline state

Nothing about the geometry changes directly: a timeline entry is suppressed, deleted,
rolled or undone. The reply is the evidence, and for most of these the deltas are not.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `suppress_feature` | no | `get_timeline` | the entry reads `is_suppressed: true` | `get_timeline` `is_suppressed` |
| `unsuppress_feature` | no | `get_timeline` | the entry reads `is_suppressed: false` | `get_timeline` `is_suppressed` |
| `delete_feature` | no | `get_timeline` | the entry is gone, the count falls | `also_deleted`, `timeline_count_after` |
| `set_timeline_position` | yes | `get_timeline` | the marker moves, later entries read `applied: false` | `marker_position` |
| `undo` | no | `get_timeline` | the marker steps back one, the entry stays | `undone`, `verified` |

Deltas move here for reasons the command does not name — a suppressed fillet took the
design's mass *down* by 0.039 g because its dependents recomputed — so read the
timeline, not the numbers.

### Worked example — suppress, unsuppress, delete, roll, undo

```text
Fusion 2707.1.23
suppress_feature   {"suppressed": True, "feature": "Fillet1"}
  deltas: mass_g 483.661 → 483.622 (Δ-0.039)   ← dependents, not the fillet
get_timeline       Fillet1: is_suppressed: true, health: "suppressed"
unsuppress_feature deltas: mass_g 483.622 → 483.661 (Δ+0.039)
delete_feature     Base Feature4: timeline_count 26 → 25, also_deleted: []
  previous_marker_position: 26 → marker_position: 25
set_timeline_position "Split1"
  previous_marker_position: 25 → marker_position: 12 (direction: back), bodies_visible: 6
undo               {undone: true, verified: true, marker_before: 12 → marker_position: 11}
```

`undo`'s reply carries its own note: the step-back leaves the feature in the timeline
as `applied: false, is_suppressed: false, health: healthy`, so a reader must not take the
marker's doing for the entry's own flag.

## Family: parametric, cosmetic, scripted

Changes that the three snapshot measures cannot see at all, or can see only because the
design regenerated.

| Command | Deltas can judge? | Check to run | Correct looks like | Reply to read |
| --- | --- | --- | --- | --- |
| `set_parameter` | no | `get_parameters` | the parameter reads the new value | `value`, `expression` |
| `set_color` | no | `render_view` | the body is the colour asked for | the appearance name |
| `create_ucs` | no | `get_scene_info` | the reference sketch appears, hidden | `reference_sketch` |
| `auto_constrain` | no | `execute_code` | the sketch's constraint count rises | `execute_code` count, `constraints_added` |
| `execute_code` | yes | `get_physical_properties`, `get_scene_info` | whatever the script did | `read_only`, `deltas` |
| `delete_all` | no | `get_scene_info` | nothing left: no bodies, no timeline | `remaining`, `deleted` |

`execute_code` is `yes` because the script judge decides it: a script proven read-only
answers `read_only: true` and carries neither `deltas` nor the warning, while a write
carries both. The judgement is syntactic — `dir(app)` is not in the read-only set, so a
harmless introspection carried the warning too.

`auto_constrain` cannot be checked on every account: it refused here with `NOT_ENTITLED`
("AutoConstrain is not available since user is restricted"), an entitlement gate the
caller cannot retry past.

### Worked example — parameter, colour, UCS, script, delete

```text
Fusion 2707.1.23
set_parameter plate_t 0.2 → 0.3   deltas: identical, no warning (exempt)
get_parameters    plate_t: value 0.3, expression "0.3 cm"
set_color Body1   appearance: "MCP_30_120_200_255"   deltas: identical (exempt)
create_ucs        name: probe_ucs, reference_sketch: UCS_probe_ucs_ref
auto_constrain ERROR NOT_ENTITLED  3 : AutoConstrain is not available since user is restricted
execute_code (write)   result "probe_rename"
  warning: nothing changed in the snapshot: …  + deltas
execute_code ("app.version")   result "2707.1.23"   read_only: true, no deltas
delete_all        deleted {timeline: 35, …}, remaining all 0
  deltas: body_count 6 → 0 (Δ-6), mass_g 234.066 → 0.000, bbox_after: null
```
