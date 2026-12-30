---
name: change-geometry
description: Change or debug the mesh pipeline of skyline-3d, meaning anything in normalize, mesh_blocks, mesh_horizon, plate, terrain, tiles, inlays or export. Use this in this repository for geometry features, models that are not watertight, open or pinched edges, wrong heights or outlines, and when test_reference_models fails.
---

# Change the Geometry

A small change here can break one city in a hundred, and unit tests on a square will not show it. Read the entries on the touched module in the Architecture section of `CLAUDE.md` first. Most of them describe a failure that already happened.

## Before the change

- Work out which stage owns the behavior. Everything in 2D belongs in `normalize.py`, not in a repair of the finished mesh.
- For a bug, write the failing test first, with the smallest footprint that shows it. Use `tests/fixtures/`, never the live Overpass API.
- Build one flat and one layered model with the old code and keep them for the comparison.

## Rules that are easy to break

- Coordinates after `normalize.py` are print millimeters, with the origin at the corner of the base.
- Validate after merging vertices. A mesh that is closed in memory can pinch when a file reader merges its points. `validate_mesh` does this.
- Sort by `osm_id` where order matters. The same data must give the same model.
- Without `--terrain`, the flat path must stay as it is.
- The outline can be concave because of `--area`, so do not use convex hulls on it.

## Proof

1. Add a test that asserts `is_watertight` and a positive volume.
2. Run the reference cities:

```bash
pytest tests/test_reference_models.py
```

If they fail and the change is intended, record the new measurements and explain each difference in the pull request. If you cannot explain a difference, it is a bug.

```bash
python tests/reference_models.py
```

3. Try many shapes, not only the one you fixed. Build the reference cities with random radius, width, rotation, shape and layers from their saved data, and check every result. Pinched edges appear at rare angles, so a few dozen builds are the minimum. Keep that script out of the repository.
4. Compare with the old models. Without the new behavior, the `STL` files should be identical. If they are not, measure the difference in volume and say so.
5. Look at a picture of the result:

```bash
skyline-3d build --lat 38.4237 --lon 27.1428 --radius 200 --layers \
  --input-osm tests/fixtures/sample_overpass.json \
  --preview out/check.png --out out/check.3mf
skyline-3d inspect out/check.3mf
```

6. Run `make ci`.

The pull request needs the `inspect` output and a slicer screenshot. If no slicer was available, write that instead of leaving it out. If models on the website change, `python scripts/build_site_models.py` rebuilds them and needs the network.
