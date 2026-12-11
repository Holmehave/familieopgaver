# Transparency in Familieopgaver artwork

The 45 bundled WebP art files (12 avatars, 17 task illustrations and 16 reward illustrations) already contain alpha transparency. The shared coin image and the two approved troll action illustrations also contain transparent pixels. No color-key or white-pixel removal should be applied; that would damage light-colored details in the artwork.

Home Assistant renders these transparent images directly over its Fluvy theme background:
- Avatar artwork uses `object-fit: contain` with transparent background and no opaque outline.
- Task and reward artwork uses transparent backgrounds, without an extra filled tile.
- An initial-letter fallback avatar retains its theme-colored circular plate.
- Action **buttons** retain their own interactive Fluvy background for visibility, but the PNG illustrations themselves remain transparent.

App artwork continues to be sourced through the Familieopgaver API and embedded by HA. No changes to the Docker app or its API are required for this styling improvement.

Versions: Familieopgaver app `16.3-beta.2`, Home Assistant integration `1.5.3-beta.1`.
