# ZBrush Refacet Implementation Plan

## Goal

Add Plasticity refacet controls to the ZBrush plugin without changing the stable `Import From Plasticity` replacement path.

## Behavior

- `Refacet Current SubTool`: refacet only the active `PZB_<stable_id>_...` SubTool.
- `Refacet All Plasticity SubTools`: scan current ZBrush SubTools, collect all `PZB_` stable IDs, and refacet those IDs.
- Refacet is not a normal import diff. It must force replacement even when Plasticity `version_id` is unchanged, because only tessellation parameters may change.

## Reused Replacement Path

Refacet reuses the existing GoZ replacement mechanism:

1. Rust DLL calls Plasticity `REFACET_SOME_1` for explicit stable IDs.
2. Rust writes new `PZB_<stable_id>_*.GoZ` and `.ztn` files.
3. Rust writes `GoZ_ObjectList.txt` with only the refacet targets.
4. Rust writes `results/import_subtool_actions.txt` as `delete_stable_ids` for the same target IDs.
5. ZScript loads `PlasticityZBrushBridge_Import.txt`.
6. Import script deletes old matching `PZB_<stable_id>_` SubTools and imports the new GoZ meshes.

## Parameters

Expose the Plasticity mesh parameters in ZBrush:

- Facet Type: `Tri / Quad / Ngon`
- Tolerance
- Angle
- Edge Chord Tolerance
- Edge Angle Tolerance
- Face Plane Tolerance
- Face Angle Tolerance
- Plane Angle
- Min Width enable/value
- Max Width enable/value
- Relative to BBox
- Match Topology
- Convex Ngons Only
- Curve Max Length enable/value

Implementation maps these to Plasticity protocol fields:

```text
relative_to_bbox
curve_chord_tolerance
curve_chord_angle
surface_plane_tolerance
surface_plane_angle
match_topology
max_sides
plane_angle
min_width
max_width
curve_chord_max
shape
```

## Rust DLL Work

- Add export: `pzb_refacet_from_plasticity`.
- Input format:

```text
bridge_dir|server|stable_ids_csv|max_sides|relative_to_bbox|curve_chord_tolerance|curve_chord_angle|surface_plane_tolerance|surface_plane_angle|match_topology|plane_angle|min_width|max_width|curve_chord_max|shape
```

- Use `LIST_ALL_1`, filter mesh objects by requested stable IDs, then call `REFACET_SOME_1`.
- Write result JSON: `results/refacet_from_plasticity_native.json`.
- Preserve existing metadata entries for non-refaceted objects; update entries for refacet targets.
- Let missing target IDs fail with a clear error.

## ZScript Work

- Add stable ID collection for active SubTool.
- Add compact UI controls with `[PD]` after each top-level control.
- Add the two Refacet buttons.
- On success, load the existing import script when returned count is positive.

## Verification

Run:

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual ZBrush check:

1. Reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`.
2. Import Plasticity meshes.
3. Change refacet settings and click `Refacet Current SubTool`.
4. Confirm one matching SubTool is replaced.
5. Click `Refacet All Plasticity SubTools` and confirm all current `PZB_` SubTools are replaced.