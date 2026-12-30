# H2 Revision Evidence (GPTWeb: H1 accepted, H2 revision required)

Date: 24 Dec 2026. Scope at start: H2 visual correction only.
Owner then changed workflow to continuous H2->H3->H4->H5 with one
consolidated handoff (see H2_H5_HANDOFF.md). This file remains the
H2-specific evidence.

## Method (same-camera before/after)
`animation/h2_revision_proof.py` renders 18 frozen-camera cells
(640x640: face front/3-4/profile colour+clay, eye open/half/closed,
mouth rest/O/U colour+clay, mouth+nose profile, nose profile/3-4).
Before cells were rendered BEFORE editing `character/head3d.py`
into `output/preview/h2rev-before/`; after cells with identical
camera/framing/lighting/background into `output/preview/h2rev-after/`.
Sheets: `output/final/h2rev-before-after.png` (paired),
`h2rev-face-views.png`, `h2rev-eye-mouth-closeups.png`,
phone strip `output/preview/h2rev-phone390.png`.
Inspected full-size and 390px, clay before colour. No post
processing hides anatomy (clay cells are raw geometry shading).

## Four issues
1. Lips: swept tubes replaced by embedded vermilion surface
   patches riding `_face_front_z` (face curvature + mouth-bed
   sculpt) with a small roll profile: groove at mouth line, peak
   mid-vermilion, flush skin blend at outer border. Cupid peaks
   (thickness peaks at |t|~0.36, centre dip), lower-lobe fullness,
   thickness -> 0 at corners where both patches meet at one cheek
   point. No tube caps, no stacked rolls. Separation reads from
   darkened inner-edge groove rows + real aperture.
2. Viseme O: shared `_mouth_shape` aperture (O ~0.155 tall,
   elliptical separation profile, forward purse) + dark cavity
   disc sized from the same aperture; mouth bed now caves in
   when open instead of burying the cavity (root cause of the
   previous closed-blob O). Tongue/teeth discs suppressed for
   round visemes. U distinct: narrower (width factor -0.12 more),
   smaller aperture, more protrusion than O.
3. Blink: eye/lid centre seated 0.482 -> 0.460; shut upper-lid
   edge (-0.48r) overlaps below lower-lid edge (-0.30r) (previous
   -0.52r/-0.72r left an exposed eyeball strip = iris outline);
   iris rim ~1.00r inside lid shell 1.02r; lid patch sinks into
   socket toward boundary/corners (no dome silhouette); lash-line
   and fold geometry grooves visible in clay.
4. Nose profile: amplitude control points reshaped (concave
   radix, dorsum curvature concentrated upper third, wide tip
   plateau 0.152/0.150, two-stage infratip/columella return),
   dorsum widened toward tip, tip ball softened/widened,
   supratip/infratip breaks softened. Profile no longer rises
   linearly to a narrow triangular point.

Renderer (`rendering/mesh_renderer.py`, C rasterizer + NumPy
fallback) unchanged in H2. Character identity/preset unchanged.

## v7.1 checkpoint PNGs
Present in `output/final/` and included in both zips (they were
omitted from the previous H1/H2 evidence zip, not missing from
the workspace; nothing fabricated or overwritten):
detective-head3d-hero-v7-1.png (md5 d68a86cd247219284a0708021f6ab5f4),
head3d-mouth-closeup-v7-1.png (md5 4ff68dd53dedafc8c10667f288dcb3b9),
head3d-wireframe/clay/eye-closeup/nose-closeup/expressions/
visemes-v7-1.png. `../detective_v5.py` md5
3e5b2aeeacd0b06534fde787f2267ab8 (unchanged checkpoint).

## Tests (exact)
- `python3 -m unittest discover -s tests -v`
  -> Ran 15 tests in 13.951s, OK, exit 0. (Original 5 incl. H1
  bob proof + C-vs-NumPy renderer agreement, plus 10 new H3/H4/H5
  tests. H1 bob displacement still equals bob exactly.)
- `python3 -m compileall -q core character rendering physics animation presets rig scene story tests main.py`
  -> exit 0, no output (COMPILEALL_OK).

## Honest remaining weaknesses (H2)
- Closed lid still reads as a small smooth dome in clay (no iris
  outline, much smaller); true lid-over-ball with lash thickness
  needs local topology, not a spherical patch.
- Rest lips are thin/wide; vermilion border still slightly
  graphic. Mouth interior is a dark disc, not a modelled oral
  cavity; teeth are a disc for A/E only.
- Nose tip still protrudes as a knob in strict profile; alar/
  nostril detail is sculpt shading, not separate geometry.
- Hair cap, ear disc, smooth forehead unchanged (out of H2 scope).
Visual approval is GPTWeb/owner verdict, not claimed here.

## Git status
Not a git repository (`git status`: fatal, no repo in xsx_studio
or parents). No branch/HEAD/diff exists. Nothing committed,
deployed, published or merged. Part 1 untouched.
