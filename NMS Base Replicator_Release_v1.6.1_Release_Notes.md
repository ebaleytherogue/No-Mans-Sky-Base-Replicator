## No Man's Sky Base Replicator v1.6.1

This release improves the 3D Base Viewer's navigation and display preferences, bringing its zoom behavior into line with the companion NMS 3D Base Aligner.

### Mouse-Pointer-Centered Zoom

- Scroll the mouse wheel to zoom toward or away from the location beneath the pointer rather than the center of the viewport.
- Works in Points and Shapes, including the WebGL 2 and Canvas compatibility renderers. Existing orbit, pan, fit and camera limits are retained.

### Remember Your Display Mode

- A new **Remember** checkbox beside **Display** retains your choice of Points or Shapes between bases and across application restarts.
- Points remains the default and Remember starts unchecked. When checked, changing Display automatically saves the new choice.
- A base without usable matching models temporarily falls back to Points without discarding a remembered Shapes preference. Unchecking Remember leaves the current view intact and returns subsequent bases to Points.

The viewer remains read-only and operates offline. No new dependencies or changes to base and gamesave formats are required.

### Pre-release Verification (Development Status)

The Python suite completed 83 tests (82 passed, one skipped); both JavaScript renderer harnesses passed, including pointer anchoring, zoom limits, display preference changes, missing-model fallback, preference persistence and local viewer messaging. The real Qt WebEngine smoke test exited without reporting a rendering result in the development environment. Interactive desktop verification with the portable build remains required.
