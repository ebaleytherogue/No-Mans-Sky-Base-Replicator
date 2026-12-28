# 3D Base Viewer licensing and model attribution

The No Man's Sky Base Replicator remains under its existing MIT License (see [LICENSE](LICENSE)).
On December 26, 2026, the project owner authorized reusing the author's Aligner viewer source under
the Replicator's MIT license. The read-only projection, orientation, mesh rendering, model loader,
and display conventions were adapted from the author's No Man's Sky 3D Base Aligner. The Aligner
repository's separate license has not been changed. The Replicator does not incorporate the Aligner's
alignment editor, socket-offset dataset, or any model assets.

## Optional model library

Use an existing, locally installed Aligner-compatible model folder with a schema-1 `manifest.json`
and JSON meshes. The application never installs, copies, modifies, publishes, or redistributes those
assets. The model library retains its own applicable licenses and notices.

The Aligner's model activation guide identifies DjMonkey's No Man's Sky Base Builder
(https://github.com/djmonkeyuk/nms-base-builder, copyright 2019 Charlie Banks, MIT notice)
as an upstream source for converted meshes. Preserve the original Base Builder license and all
other notices supplied with a model pack. Redistribution rights for the converted catalog and
upstream meshes were not verified by that guide; a downloadable pack is not proof of redistribution
permission. The separate model pack is not included in the Replicator distribution.

## Desktop viewer runtime

The embedded viewer uses PySide6 and Qt WebEngine in a separate process. Those dependencies and
their third-party components retain their respective licenses; they are not relicensed by the
Replicator's MIT license. Distributors must retain applicable notices and meet the distribution
requirements for the particular Qt/PySide6 packages they bundle.

The v1.5.0 Shapes renderer uses native WebGL 2 shaders and JavaScript written for this project under the repository MIT license. It does not bundle Three.js or any additional third-party rendering library, and it does not access a CDN.
