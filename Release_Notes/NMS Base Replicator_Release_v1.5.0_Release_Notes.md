## No Man's Sky Base Replicator v1.5.0

This release focuses on making the new 3D Base Viewer more responsive when displaying complex bases in Shapes mode. Previously, the viewer projected, shaded, sorted and drew each triangle using the CPU on every redraw. Even systems with dedicated graphics cards could struggle with larger bases.

### GPU-Accelerated Shapes Rendering

- A native WebGL 2 rendering engine uses the graphics processor, where available, for model transformations, rasterization, shading and depth testing.
- Repeated construction pieces share a single cached mesh and are drawn using GPU instancing. Spatial batching skips groups outside the camera's view, and camera movement no longer rebuilds or uploads the models every frame.
- Removes the previous 65,000-triangle and 150,000-vertex per-frame drawing limits when using WebGL 2. Existing unique-mesh loading safeguards remain; parts with missing or unusable meshes still appear as points.
- Existing camera, orientation, scaling, part inspection, highlights, electrical/logic visibility and ground reference controls remain available. The GPU path uses opaque depth-tested surfaces rather than the older translucent painter-style shading.

### Rendering Options and Performance Diagnostics

- **Automatic (GPU preferred)** is the default Shapes renderer. Select **WebGL 2** to explicitly try the accelerated renderer or **Canvas (compatibility)** to use the original engine. Automatic mode falls back when WebGL 2 fails or a known software renderer is detected.
- **GPU resolution** offers Low, Balanced and High settings to balance rendering speed and sharpness without changing model geometry or the base itself.
- The viewer displays the active rendering backend, reported adapter name where available, GPU draw-call/triangle counts and CPU frame submission time.
- A three-second orbit benchmark measures animation-frame FPS and average CPU frame time so users can compare the two renderers on their own hardware. The original orbit angle is restored after the test. GPU usage and performance depend on graphics drivers, the adapter selected by Windows/Qt, and base complexity.

### Offline and Read-Only Operation

No new Python dependencies, browser downloads or cloud services are required. The native GPU renderer is packaged locally with the existing Qt viewer. The source and destination gamesaves, base files, model library, ownership information and workflow selections remain unchanged by viewing and benchmarking. The Aligner project is not modified by this release.

### Pre-release Verification (Development Status)

The existing 67 Python regression tests and the Canvas JavaScript renderer harness passed. A new WebGL call-level regression test verified shared geometry, instanced draws of 100,000 synthetic triangles, spatial culling, scaled instance transforms, and no geometry re-upload during camera movement. These tests do not measure hardware FPS. The real Qt WebEngine pixel verification exited before producing a result in the restricted development environment. The Windows x64 portable ZIP was built successfully; its archive opens, the GPU script and viewer HTML match their source, and both executable version fields report 1.5.0. Verify the packaged viewer on a normal Windows desktop, including actual GPU selection, visual parity and benchmark measurements, prior to publication. The target is smooth 30–60 FPS navigation on the RTX 4050-equipped HP Victus and usable performance on the Intel-equipped OptiPlex 3080; those targets have not yet been measured.
