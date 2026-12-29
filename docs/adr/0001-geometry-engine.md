# ADR-0001: Manifold Geometry and Boolean Union

| Field | Value |
| :--- | :--- |
| **Status** | Accepted, implemented in `v0.1` |
| **Date** | 2026-12-29 |
| **Decision owner** | AtaCanYmc |

## Context

When many adjacent or overlapping building polygons are joined with a single base, classic mesh boolean operations can produce open edges, self-intersecting surfaces or inverted normals. These defects require manual repair in 3D printing slicers or cause failed prints.

## Decision

1. 2D footprint cleanup and overlap resolution are done with `shapely`.
2. The 3D solid union and export path prefers a workflow based on `manifold3d`. `cadquery` is considered as an alternative solid kernel.
3. An `is_watertight` and positive volume check with `trimesh` is mandatory before output.

## Consequences

- The share of watertight output that needs no repair in slicer software increases.
- `manifold3d` binary package installation and operating system compatibility must be tested in the CI matrix.
- Because 2D and 3D responsibilities are separate, polygon errors are caught before extrusion.
