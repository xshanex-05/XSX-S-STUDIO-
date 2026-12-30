"""XSX Lighting System -- heavy reusable lighting + visual background.

Owner order (30 Dec 2026): big things only, best only, techniques must
stay reusable forever. This is that system for light and background.
Every future handmade world gets, from presets alone:

  SkyRig          procedural world sky: 4-stop gradient, horizon glow
                  band, sun/moon disc + halo glow in the shader,
                  all keyframable (dawn -> golden -> dusk -> night).
  LightRig        5-point miniature-set rig: key / rim / fill /
                  ground-bounce area lights + practical registry
                  (lanterns, windows) scaled by the preset, plus
                  flicker and lightning helpers.
  Atmosphere      depth-haze volume cube behind the subject, colour
                  and density driven by the preset.
  BackgroundLayers
                  layered miniature backdrop with atmospheric
                  perspective: far/mid/near silhouette ridges with
                  pine forests, star field, moving sun/moon disc,
                  drifting felt cloud clusters, aurora ribbons,
                  god-ray cones, foreground framing silhouettes.
                  Layer colours re-tint automatically per preset.
  ParticleField   dust / fireflies / petals / embers / snow motes
                  with drift + twinkle, intensity per preset.
  grade()         compositor node group (bloom/saturation/vignette)
                  for GUI machines. WARNING: verified 30 Dec 2026,
                  assigning any compositing_node_group aborts headless
                  renders on this VM (exit 134, libEGL missing). The
                  production grade is grade_post.py (PIL/numpy,
                  same look) applied to frames after render.
  camera rig      tracked camera + keyframed dolly/pan path with
                  stop-motion handheld jitter.
  setup_cinematic render settings tuned for the miniature look.

Presets live in lighting_presets.py (pure data, unit-tested). A scene
declares a timeline [(t, preset_name), ...] and calls rig.apply(t,
frame) per held pose; everything interpolates and keyframes itself.

Importing imports leap_seedkeeper for helpers only -- import is
scene-safe; shared materials are created by
leap_seedkeeper.reset_scene()/init_materials() from build entries,
same convention as handmade_system.py.
"""
import math, random
import bpy
from mathutils import Vector
import leap_seedkeeper as L
import lighting_presets as LP

scene = L.scene
empty, ellipsoid, ico, box, cyl, tube = (L.empty, L.ellipsoid, L.ico,
                                         L.box, L.cyl, L.tube)
curve_tube, torus, mat, key = L.curve_tube, L.torus, L.mat, L.key
clamp01, smooth, lerp, lerp3 = LP.clamp01, LP.smooth, LP.lerp, LP.lerp3


def _rgb_node(nt, name, color, loc=(-600, 0)):
    n = nt.nodes.new("ShaderNodeRGB"); n.name = name; n.location = loc
    n.outputs[0].default_value = (*color, 1.0)
    return n

def _value_node(nt, name, val, loc=(-600, -200)):
    n = nt.nodes.new("ShaderNodeValue"); n.name = name; n.location = loc
    n.outputs[0].default_value = val
    return n

def _key_socket(sock, frame):
    sock.keyframe_insert("default_value", frame=frame)

def _mix_color(nt, a_sock, b_sock, fac_sock=None, fac=0.5,
               blend='MIX', loc=(0, 0)):
    n = nt.nodes.new("ShaderNodeMix"); n.data_type = 'RGBA'
    n.blend_type = blend; n.location = loc
    nt.links.new(a_sock, n.inputs[6])          # A (RGBA)
    nt.links.new(b_sock, n.inputs[7])          # B (RGBA)
    if fac_sock is not None:
        nt.links.new(fac_sock, n.inputs[0])    # Factor (float)
    else:
        n.inputs[0].default_value = fac
    return n.outputs[2]                        # Result (RGBA)

def _math(nt, op, a_sock=None, a_val=None, b_val=None, loc=(0, 0),
          clamp=False):
    n = nt.nodes.new("ShaderNodeMath"); n.operation = op
    n.location = loc; n.use_clamp = clamp
    if a_sock is not None:
        nt.links.new(a_sock, n.inputs[0])
    elif a_val is not None:
        n.inputs[0].default_value = a_val
    if b_val is not None:
        n.inputs[1].default_value = b_val
    return n

def emissive_mat(name, color, strength=1.0, alpha=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (*color, 1)
        bsdf.inputs["Emission Strength"].default_value = strength
    if alpha is not None:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = 'DITHERED'
    return m


# ------------------------------------------------------------------ sky rig
class SkyRig:
    """Procedural world sky, fully keyframable from presets."""

    def __init__(self, preset_name="dawn"):
        p = LP.PRESETS[preset_name]
        world = bpy.data.worlds.new("XSXSky"); scene.world = world
        world.use_nodes = True
        nt = world.node_tree
        bg = nt.nodes["Background"]; bg.location = (500, 0)
        out = nt.nodes["World Output"]; out.location = (720, 0)
        tex = nt.nodes.new("ShaderNodeTexCoord"); tex.location = (-900, 0)
        sep = nt.nodes.new("ShaderNodeSeparateXYZ"); sep.location = (-720, 0)
        nt.links.new(tex.outputs["Normal"], sep.inputs["Vector"])
        z = sep.outputs["Z"]
        # 4-stop gradient via chained mixes on view-direction Z
        self.sky_nodes = [_rgb_node(nt, f"Sky{i}", p["sky"][i],
                                    (-620, 320 - i * 170)) for i in range(4)]
        cur = self.sky_nodes[0].outputs[0]
        for i, (a, b) in enumerate(((0.00, 0.20), (0.20, 0.46),
                                    (0.46, 0.85))):
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.location = (-420, 200 - i * 170)
            mr.inputs["From Min"].default_value = a
            mr.inputs["From Max"].default_value = b
            mr.inputs["To Min"].default_value = 0.0
            mr.inputs["To Max"].default_value = 1.0
            nt.links.new(z, mr.inputs["Value"])
            cur = _mix_color(nt, cur, self.sky_nodes[i + 1].outputs[0],
                             fac_sock=mr.outputs["Result"],
                             loc=(-200, 200 - i * 170))
        # horizon glow band: (1 - |z - 0.03| * 3.2)^2 clamped
        sub = _math(nt, 'SUBTRACT', a_sock=z, b_val=0.03, loc=(-420, -420))
        ab = _math(nt, 'ABSOLUTE', a_sock=sub.outputs[0], loc=(-300, -420))
        mul = _math(nt, 'MULTIPLY', a_sock=ab.outputs[0], b_val=3.2,
                    loc=(-180, -420))
        band = _math(nt, 'SUBTRACT', a_val=1.0, loc=(-60, -420), clamp=True)
        nt.links.new(mul.outputs[0], band.inputs[1])
        band2 = _math(nt, 'POWER', a_sock=band.outputs[0], b_val=2.0,
                      loc=(60, -420))
        self.glow_node = _rgb_node(nt, "HorizonGlow", p["horizon_glow"],
                                   (-620, -560))
        glow_scaled = self._scale_color(nt, self.glow_node.outputs[0],
                                        band2.outputs[0], 0.55, (180, -420))
        cur = _mix_color(nt, cur, glow_scaled, fac=1.0, blend='ADD',
                         loc=(320, -160))
        # sun/moon disc + halo: dot(normal, sun_dir) powers
        self.sun_dir_node = nt.nodes.new("ShaderNodeCombineXYZ")
        self.sun_dir_node.name = "SunDir"; self.sun_dir_node.location = (-620, -760)
        for i in range(3):
            self.sun_dir_node.inputs[i].default_value = p["sun_dir"][i]
        dot = nt.nodes.new("ShaderNodeVectorMath")
        dot.operation = 'DOT_PRODUCT'; dot.location = (-420, -760)
        nt.links.new(tex.outputs["Normal"], dot.inputs[0])
        nt.links.new(self.sun_dir_node.outputs[0], dot.inputs[1])
        disc = _math(nt, 'POWER', a_sock=dot.outputs["Value"], b_val=420.0,
                     loc=(-220, -700), clamp=True)
        halo = _math(nt, 'POWER', a_sock=dot.outputs["Value"], b_val=10.0,
                     loc=(-220, -840), clamp=True)
        self.sun_strength_node = _value_node(nt, "SunStrength",
                                             p["sun_strength"], (-60, -920))
        halo_s = _math(nt, 'MULTIPLY', a_sock=halo.outputs[0], b_val=0.38,
                       loc=(-60, -840))
        sun_amt = _math(nt, 'ADD', a_sock=disc.outputs[0], loc=(60, -760))
        nt.links.new(halo_s.outputs[0], sun_amt.inputs[1])
        sun_amt2 = nt.nodes.new("ShaderNodeMath")
        sun_amt2.operation = 'MULTIPLY'; sun_amt2.location = (180, -760)
        nt.links.new(sun_amt.outputs[0], sun_amt2.inputs[0])
        nt.links.new(self.sun_strength_node.outputs[0], sun_amt2.inputs[1])
        self.sun_color_node = _rgb_node(nt, "SunColor", p["sun_color"],
                                        (-620, -960))
        sun_scaled = self._scale_color(nt, self.sun_color_node.outputs[0],
                                       sun_amt2.outputs[0], 1.0, (300, -700))
        cur = _mix_color(nt, cur, sun_scaled, fac=1.0, blend='ADD',
                         loc=(420, -300))
        nt.links.new(cur, bg.inputs["Color"])
        bg.inputs["Strength"].default_value = p["sky_strength"]
        self.bg = bg
        self.nt = nt

    @staticmethod
    def _scale_color(nt, color_sock, fac_sock, gain, loc):
        vm = nt.nodes.new("ShaderNodeVectorMath")
        vm.operation = 'SCALE'; vm.location = loc
        nt.links.new(color_sock, vm.inputs[0])
        if gain == 1.0:
            nt.links.new(fac_sock, vm.inputs["Scale"])
        else:
            m = _math(nt, 'MULTIPLY', a_sock=fac_sock, b_val=gain,
                      loc=(loc[0] - 140, loc[1] - 90))
            nt.links.new(m.outputs[0], vm.inputs["Scale"])
        return vm.outputs[0]

    def apply(self, p, frame):
        for i, n in enumerate(self.sky_nodes):
            n.outputs[0].default_value = (*p["sky"][i], 1.0)
            _key_socket(n.outputs[0], frame)
        self.glow_node.outputs[0].default_value = (*p["horizon_glow"], 1.0)
        _key_socket(self.glow_node.outputs[0], frame)
        self.sun_color_node.outputs[0].default_value = (*p["sun_color"], 1.0)
        _key_socket(self.sun_color_node.outputs[0], frame)
        self.sun_strength_node.outputs[0].default_value = p["sun_strength"]
        _key_socket(self.sun_strength_node.outputs[0], frame)
        for i in range(3):
            self.sun_dir_node.inputs[i].default_value = p["sun_dir"][i]
            _key_socket(self.sun_dir_node.inputs[i], frame)
        self.bg.inputs["Strength"].default_value = p["sky_strength"]
        _key_socket(self.bg.inputs["Strength"], frame)


# ---------------------------------------------------------------- light rig
class LightRig:
    """Key / rim / fill / bounce area rig + practicals, preset-driven."""

    def __init__(self, preset_name="dawn", target=(0, 0, 0.9)):
        p = LP.PRESETS[preset_name]
        self.target = target
        self.lights = {}
        sizes = {"key": 3.0, "rim": 2.6, "fill": 3.2, "bounce": 2.4}
        for name in ("key", "rim", "fill", "bounce"):
            spec = p[name]
            self.lights[name] = L.light_obj(
                f"Rig_{name}", spec["pos"], spec["color"],
                spec["energy"], size=sizes[name], target=target)
        self.practicals = []      # (light_obj, base_energy)
        self.practical_mats = []  # (material, base_emission_strength)
        self._flash = 0.0

    def add_practical(self, light, base_energy=None):
        self.practicals.append(
            (light, base_energy if base_energy is not None
             else light.data.energy))
        return light

    def add_practical_mat(self, material, base_strength=None):
        bsdf = material.node_tree.nodes["Principled BSDF"]
        cur = bsdf.inputs["Emission Strength"].default_value
        self.practical_mats.append(
            (material, base_strength if base_strength is not None else cur))
        return material

    def lightning(self, amount=1.0):
        """Queue a one-pose lightning flash for the next apply()."""
        self._flash = max(self._flash, amount)

    def apply(self, p, frame, t=0.0, flicker=0.0):
        for name, obj in self.lights.items():
            spec = p[name]
            energy = spec["energy"]
            if name == "rim" and self._flash > 0:
                energy += 2600.0 * self._flash
            obj.data.energy = energy
            obj.data.color = spec["color"]
            obj.location = spec["pos"]
            obj.rotation_euler = (Vector(self.target)
                                  - Vector(spec["pos"])).to_track_quat(
                                      '-Z', 'Y').to_euler()
            obj.data.keyframe_insert("energy", frame=frame)
            obj.data.keyframe_insert("color", frame=frame)
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)
        self._flash = 0.0
        fl = 1.0 + flicker * math.sin(t * 23.0) * math.sin(t * 7.3)
        for obj, base in self.practicals:
            obj.data.energy = base * p["practical"] * fl
            obj.data.keyframe_insert("energy", frame=frame)
        for material, base in self.practical_mats:
            bsdf = material.node_tree.nodes["Principled BSDF"]
            sock = bsdf.inputs["Emission Strength"]
            sock.default_value = base * p["practical"] * fl
            _key_socket(sock, frame)
        scene.view_settings.exposure = p["exposure"]
        try:
            scene.view_settings.keyframe_insert("exposure", frame=frame)
        except Exception:
            pass


# ---------------------------------------------------------------- atmosphere
class Atmosphere:
    """Depth-haze volume behind the subject (never in front of camera)."""

    def __init__(self, preset_name="dawn", center=(0, 4.6, 2.2),
                 size=(18, 7.6, 8.0)):
        p = LP.PRESETS[preset_name]
        m = bpy.data.materials.new("HazeVolume"); m.use_nodes = True
        nt = m.node_tree
        nt.nodes.remove(nt.nodes["Principled BSDF"])
        vol = nt.nodes.new("ShaderNodeVolumePrincipled")
        vol.inputs["Color"].default_value = (*p["fog_color"], 1)
        vol.inputs["Density"].default_value = p["fog_density"]
        if "Anisotropy" in vol.inputs:
            vol.inputs["Anisotropy"].default_value = 0.45
        nt.links.new(vol.outputs[0],
                     nt.nodes["Material Output"].inputs["Volume"])
        self.vol = vol
        bpy.ops.mesh.primitive_cube_add(location=center)
        o = bpy.context.object; o.name = "HazeCube"
        o.dimensions = size
        bpy.ops.object.select_all(action='DESELECT'); o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(location=False, rotation=False,
                                       scale=True)
        o.data.materials.append(m)
        o.visible_shadow = False
        self.obj = o

    def apply(self, p, frame):
        self.vol.inputs["Color"].default_value = (*p["fog_color"], 1)
        _key_socket(self.vol.inputs["Color"], frame)
        self.vol.inputs["Density"].default_value = p["fog_density"]
        _key_socket(self.vol.inputs["Density"], frame)


# ---------------------------------------------------------- background layers
def _ridge_mesh(name, y, profile, base_z=-0.6):
    """Silhouette ridge strip: profile = [(x, height), ...]."""
    verts, faces = [], []
    for x, h in profile:
        verts.append((x, y, base_z)); verts.append((x, y, h))
    for i in range(len(profile) - 1):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    return o

def _merged_pines(name, spots, material):
    """spots: [(x, y, z_base, height)] -> one mesh of 6-sided pines."""
    verts, faces = [], []
    for x, y, zb, h in spots:
        r = h * 0.20
        base = len(verts)
        for k in range(6):
            a = k / 6 * math.tau
            verts.append((x + math.cos(a) * r, y + math.sin(a) * r * 0.6,
                          zb))
        verts.append((x, y, zb + h))
        for k in range(6):
            faces.append((base + k, base + (k + 1) % 6, base + 6))
        # trunk
        b2 = len(verts); tw = h * 0.035
        verts += [(x - tw, y, zb - h * 0.22), (x + tw, y, zb - h * 0.22),
                  (x + tw, y, zb + h * 0.05), (x - tw, y, zb + h * 0.05)]
        faces.append((b2, b2 + 1, b2 + 2, b2 + 3))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    o.data.materials.append(material)
    return o

def _merged_stars(name, count, material, seed=11,
                  bounds=(-9, 9, 8.6, 1.2, 7.5)):
    rng = random.Random(seed)
    x0, x1, y, z0, z1 = bounds
    verts, faces = [], []
    for _ in range(count):
        x = rng.uniform(x0, x1); z = rng.uniform(z0, z1)
        r = rng.uniform(0.012, 0.038) * (0.6 + z / z1)
        b = len(verts)
        verts += [(x - r, y, z), (x + r, y, z), (x, y, z + r * 1.6),
                  (x, y, z - r * 1.6), (x, y - r, z), (x, y + r, z)]
        for a, c in ((0, 2), (2, 1), (1, 3), (3, 0)):
            faces.append((b + a, b + c, b + 4))
            faces.append((b + c, b + a, b + 5))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    o.data.materials.append(material)
    return o


class BackgroundLayers:
    """Layered miniature backdrop with atmospheric perspective.

    Depths (camera at -Y): foreground framing ~-2.4, near ridge 3.4,
    mid ridge 5.2, far ridge 7.0, stars 8.6, world sky behind all.
    Each layer's colour = lerp(dark base, sky horizon, depth haze),
    recomputed every apply() so a day cycle re-tints the whole set.
    """

    LAYERS = (  # name, y, height range, haze factor, pine count
        ("Far",  7.0, (1.7, 3.4), 0.50, 46),
        ("Mid",  5.2, (1.1, 2.5), 0.34, 40),
        ("Near", 3.4, (0.55, 1.55), 0.18, 30),
    )

    def __init__(self, preset_name="dawn", seed=5, aurora=True,
                 godrays=True, clouds=True, stars=260):
        rng = random.Random(seed)
        self.layer_mats = []      # (material, haze_factor, base_color)
        base_colors = {"Far": (0.10, 0.16, 0.24), "Mid": (0.06, 0.14, 0.16),
                       "Near": (0.03, 0.10, 0.10)}
        for name, y, (h0, h1), haze, npines in self.LAYERS:
            profile = []
            x = -10.0
            while x <= 10.0:
                profile.append((x, rng.uniform(h0, h1)))
                x += rng.uniform(0.9, 1.7)
            profile.append((10.5, rng.uniform(h0, h1)))
            m = emissive_mat(f"Ridge{name}", base_colors[name], 0.34)
            ridge = _ridge_mesh(f"Ridge{name}", y, profile)
            ridge.data.materials.append(m)
            spots = []
            for _ in range(npines):
                px = rng.uniform(-8.5, 8.5)
                # sit pines near the ridge line height at px (approx)
                ph = min(profile, key=lambda q: abs(q[0] - px))[1]
                spots.append((px, y - 0.12, ph - rng.uniform(0.15, 0.55),
                              rng.uniform(0.55, 1.15) * (y / 5.2)))
            _merged_pines(f"Pines{name}", spots, m)
            self.layer_mats.append((m, haze, base_colors[name]))
        # stars
        self.star_mat = emissive_mat("Stars", (0.95, 0.97, 1.0), 0.0)
        if stars:
            _merged_stars("StarField", stars, self.star_mat, seed=seed + 6)
        # sun/moon disc object + halo (crisp disc over shader glow)
        self.disc_mat = emissive_mat("SunDisc", (1.0, 0.8, 0.55), 2.6)
        self.disc = cyl("SunMoonDisc", (3.0, 8.2, 2.0), 0.42, 0.04,
                        self.disc_mat, rot=(math.radians(90), 0, 0),
                        verts=36)
        self.halo_mat = emissive_mat("SunHalo", (1.0, 0.75, 0.45), 0.55,
                                     alpha=0.30)
        self.halo = cyl("SunMoonHalo", (3.0, 8.35, 2.0), 0.78, 0.03,
                        self.halo_mat, rot=(math.radians(90), 0, 0),
                        verts=36)
        # felt cloud clusters (drift in apply)
        self.cloud_mat = emissive_mat("CloudFelt", (0.98, 0.85, 0.75), 0.16)
        self.clouds = []
        if clouds:
            for ci, (cx, cy, cz, cs) in enumerate([
                    (-4.6, 6.4, 4.3, 1.15), (3.9, 6.8, 4.9, 1.35),
                    (-1.2, 7.4, 5.6, 0.95), (5.8, 5.6, 3.5, 0.8),
                    (-6.2, 5.8, 3.3, 0.85), (0.9, 6.2, 4.0, 0.7)]):
                g = empty(f"Cloud{ci}", (cx, cy, cz))
                for k in range(7):
                    ox = (k - 3) * 0.34 * cs + rng.uniform(-0.08, 0.08)
                    oz = rng.uniform(-0.05, 0.16) * cs
                    r = rng.uniform(0.26, 0.44) * cs
                    ico(f"Cloud{ci}Puff{k}", (cx + ox, cy, cz + oz),
                        (r * 1.25, r * 0.55, r * 0.72), self.cloud_mat,
                        g, subdiv=2, jitter=0.10)
                self.clouds.append((g, cx, rng.uniform(0, 6.28)))
        # aurora ribbons (fade in with stars)
        self.aurora_mats = []
        self.auroras = []
        if aurora:
            for ai, (col, y, zb, amp, ph) in enumerate([
                    ((0.25, 0.95, 0.55), 8.3, 5.3, 0.55, 0.0),
                    ((0.30, 0.65, 0.95), 8.45, 5.9, 0.45, 2.1)]):
                m = emissive_mat(f"Aurora{ai}", col, 0.0, alpha=0.34)
                verts, faces = [], []
                for i in range(25):
                    x = -8.5 + i * (17.0 / 24)
                    z = zb + math.sin(i * 0.55 + ph) * amp
                    verts.append((x, y, z))
                    verts.append((x, y, z - 0.85 - 0.3 * math.sin(
                        i * 0.8 + ph)))
                for i in range(24):
                    a = i * 2
                    faces.append((a, a + 1, a + 3, a + 2))
                me = bpy.data.meshes.new(f"Aurora{ai}")
                me.from_pydata(verts, [], faces); me.update()
                o = bpy.data.objects.new(f"Aurora{ai}", me)
                scene.collection.objects.link(o)
                o.data.materials.append(m)
                self.aurora_mats.append(m)
                self.auroras.append((o, ph))
        # god-ray cones from the sun side, angled through the set
        self.ray_mat = emissive_mat("GodRays", (1.0, 0.78, 0.48), 0.9,
                                    alpha=0.10)
        self.rays = []
        if godrays:
            for i, (x, z, r) in enumerate([(-2.6, 3.4, 0.55),
                                           (-0.6, 3.9, 0.8),
                                           (1.5, 3.6, 0.62),
                                           (3.4, 3.1, 0.45)]):
                cone = cyl(f"GodRay{i}", (x, 2.6, z), r, 6.5,
                           self.ray_mat, r2=r * 0.25, verts=18)
                cone.visible_shadow = False
                self.rays.append(cone)
        # foreground framing silhouettes (soft, near camera, DOF blur)
        self.fg_mat = emissive_mat("ForegroundSil", (0.02, 0.05, 0.05), 0.35)
        _merged_pines("ForegroundPines",
                      [(-3.1, -2.5, -0.4, 2.6), (3.25, -2.6, -0.4, 2.9),
                       (-3.7, -2.2, -0.4, 1.9), (3.85, -2.3, -0.4, 2.1)],
                      self.fg_mat)

    def apply(self, p, frame, t=0.0):
        horizon = lerp3(p["sky"][0], p["horizon_glow"], 0.45)
        for material, haze, base in self.layer_mats:
            col = lerp3(base, horizon, haze)
            bsdf = material.node_tree.nodes["Principled BSDF"]
            for sock_name in ("Base Color", "Emission Color"):
                sock = bsdf.inputs[sock_name]
                sock.default_value = (*col, 1)
                _key_socket(sock, frame)
        # stars twinkle gently, strength from preset
        bsdf = self.star_mat.node_tree.nodes["Principled BSDF"]
        sock = bsdf.inputs["Emission Strength"]
        sock.default_value = p["stars"] * 2.3 * (0.9 + 0.1 * math.sin(
            t * 5.0))
        _key_socket(sock, frame)
        # disc follows sun direction, sized by strength
        d = Vector(p["sun_dir"])
        pos = Vector((d.x * 8.6, 8.2, max(0.55, d.z * 8.6)))
        for obj, y in ((self.disc, 8.2), (self.halo, 8.35)):
            key(obj, frame, loc=(pos.x, y, pos.z))
        for material, base in ((self.disc_mat, 2.6), (self.halo_mat, 0.55)):
            bsdf = material.node_tree.nodes["Principled BSDF"]
            for sock_name in ("Base Color", "Emission Color"):
                sock = bsdf.inputs[sock_name]
                sock.default_value = (*p["sun_color"], 1)
                _key_socket(sock, frame)
            sock = bsdf.inputs["Emission Strength"]
            sock.default_value = base * clamp01(p["sun_strength"] / 3.0)
            _key_socket(sock, frame)
        # clouds: colour + slow drift
        bsdf = self.cloud_mat.node_tree.nodes["Principled BSDF"]
        for sock_name in ("Base Color", "Emission Color"):
            sock = bsdf.inputs[sock_name]
            sock.default_value = (*p["cloud"], 1)
            _key_socket(sock, frame)
        for g, cx, ph in self.clouds:
            key(g, frame, loc=(cx + math.sin(t * 0.11 + ph) * 0.55,
                               g.location.y, g.location.z))
        # aurora with night
        for m in self.aurora_mats:
            bsdf = m.node_tree.nodes["Principled BSDF"]
            sock = bsdf.inputs["Emission Strength"]
            sock.default_value = p["stars"] * 1.15
            _key_socket(sock, frame)
        for o, ph in self.auroras:
            key(o, frame, loc=(math.sin(t * 0.23 + ph) * 0.35, 0, 0))
        # god rays: opacity + colour from preset, angled from sun
        bsdf = self.ray_mat.node_tree.nodes["Principled BSDF"]
        sock = bsdf.inputs["Alpha"]
        sock.default_value = 0.05 * p["godray"]
        _key_socket(sock, frame)
        for sock_name in ("Base Color", "Emission Color"):
            sock = bsdf.inputs[sock_name]
            sock.default_value = (*p["sun_color"], 1)
            _key_socket(sock, frame)
        tilt = math.atan2(p["sun_dir"][0], max(0.25, p["sun_dir"][2]))
        for i, cone in enumerate(self.rays):
            key(cone, frame, rot=(math.radians(24), tilt * 0.55,
                                  math.radians(-8 + i * 5)))


# ------------------------------------------------------------- particle field
class ParticleField:
    """Floating motes: dust in sun, fireflies at night, petals, embers.

    mode_strength: which preset value drives emission ('practical'
    for fireflies/lantern motes, 'godray' for sun dust, 'stars'...).
    """

    def __init__(self, name="Motes", count=42, color=(1.0, 0.85, 0.45),
                 bounds=(-2.8, 2.8, -1.4, 2.4, 0.25, 2.3),
                 mode_strength="practical", base_strength=2.4, seed=9,
                 rise=0.05):
        rng = random.Random(seed)
        self.material = emissive_mat(name + "Mat", color, base_strength)
        self.base_strength = base_strength
        self.mode_strength = mode_strength
        self.rise = rise
        self.parts = []
        x0, x1, y0, y1, z0, z1 = bounds
        for i in range(count):
            base = (rng.uniform(x0, x1), rng.uniform(y0, y1),
                    rng.uniform(z0, z1))
            r = rng.uniform(0.010, 0.022)
            o = ellipsoid(f"{name}{i}", base, (r, r, r), self.material,
                          seg=10, rings=8)
            self.parts.append((o, base, rng.uniform(0, 6.28),
                               rng.uniform(0.5, 1.0)))

    def apply(self, p, frame, t=0.0):
        bsdf = self.material.node_tree.nodes["Principled BSDF"]
        sock = bsdf.inputs["Emission Strength"]
        sock.default_value = self.base_strength * p[self.mode_strength]
        _key_socket(sock, frame)
        for o, base, ph, sp in self.parts:
            tw = 0.65 + 0.35 * math.sin(t * (2.2 * sp) + ph * 3.0)
            key(o, frame,
                loc=(base[0] + math.sin(t * 0.45 * sp + ph) * 0.22,
                     base[1] + math.cos(t * 0.38 * sp + ph) * 0.16,
                     base[2] + math.sin(t * 0.6 * sp + ph * 2.0) * 0.14
                     + self.rise * math.sin(t * 0.3 + ph)),
                scale=(tw, tw, tw))


# ------------------------------------------------------------------ umbrella
class LightingWorld:
    """One-call world: sky + rig + atmosphere + background + particles.

    timeline = [(0.0, "dawn"), (2.6, "golden"), (5.2, "dusk"),
                (8.0, "moon_night")]
    Call apply(t, frame) for every held stop-motion pose.
    """

    def __init__(self, timeline, target=(0, 0, 0.9), background=True,
                 atmosphere=True, seed=5):
        self.timeline = list(timeline)
        first = timeline[0][1]
        self.sky = SkyRig(first)
        self.rig = LightRig(first, target=target)
        self.atmosphere = Atmosphere(first) if atmosphere else None
        self.background = (BackgroundLayers(first, seed=seed)
                           if background else None)
        self.particle_fields = []

    def add_particles(self, field):
        self.particle_fields.append(field)
        return field

    def preset(self, t):
        return LP.preset_at(self.timeline, t)

    def apply(self, t, frame, flicker=0.0):
        p = self.preset(t)
        self.sky.apply(p, frame)
        self.rig.apply(p, frame, t=t, flicker=flicker)
        if self.atmosphere:
            self.atmosphere.apply(p, frame)
        if self.background:
            self.background.apply(p, frame, t=t)
        for field in self.particle_fields:
            field.apply(p, frame, t=t)
        return p


# ---------------------------------------------------------------------- grade
def grade(bloom=0.55, threshold=0.72, saturation=1.06, vignette=0.32):
    """Compositor grade: bloom + saturation + vignette (Blender 5.x)."""
    ng = bpy.data.node_groups.new("XSXGrade", 'CompositorNodeTree')
    ng.interface.new_socket(name='Image', in_out='INPUT',
                            socket_type='NodeSocketColor')
    ng.interface.new_socket(name='Image', in_out='OUTPUT',
                            socket_type='NodeSocketColor')
    gi = ng.nodes.new('NodeGroupInput'); gi.location = (-700, 0)
    go = ng.nodes.new('NodeGroupOutput'); go.location = (700, 0)
    glare = ng.nodes.new('CompositorNodeGlare'); glare.location = (-420, 0)
    for sock_name, val in (("Threshold", threshold), ("Strength", bloom),
                           ("Size", 0.55), ("Smoothness", 0.55)):
        if sock_name in glare.inputs:
            try:
                glare.inputs[sock_name].default_value = val
            except Exception:
                pass
    try:
        glare.inputs["Type"].default_value = 'Bloom'
    except Exception:
        pass
    ng.links.new(gi.outputs["Image"], glare.inputs["Image"])
    hs = ng.nodes.new('CompositorNodeHueSat'); hs.location = (-140, 0)
    hs.inputs["Saturation"].default_value = saturation
    ng.links.new(glare.outputs["Image"], hs.inputs["Image"])
    cur = hs.outputs["Image"]
    if vignette > 0:
        mask = ng.nodes.new('CompositorNodeEllipseMask')
        mask.location = (-140, -320)
        for sock_name, val in (("Value", 1.0),):
            if sock_name in mask.inputs:
                try:
                    mask.inputs[sock_name].default_value = val
                except Exception:
                    pass
        for sock_name, val in (("Position", (0.5, 0.5)),
                               ("Size", (0.92, 0.92))):
            if sock_name in mask.inputs:
                try:
                    mask.inputs[sock_name].default_value = val
                except Exception:
                    pass
        blur = ng.nodes.new('CompositorNodeBlur')
        blur.location = (60, -320)
        for sock_name, val in (("Size", (140, 140)),):
            if sock_name in blur.inputs:
                try:
                    blur.inputs[sock_name].default_value = val
                except Exception:
                    pass
        ng.links.new(mask.outputs["Mask"], blur.inputs["Image"])
        # multiply image by (1 - vignette + vignette * blurred mask)
        mix = ng.nodes.new("ShaderNodeMix"); mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'; mix.location = (320, 0)
        mix.inputs[0].default_value = 1.0
        ng.links.new(cur, mix.inputs[6])
        # mask -> colour via RGB ramp substitute: mix dark/white by mask
        dark = ng.nodes.new('CompositorNodeRGB'); dark.location = (60, -140)
        v = 1.0 - vignette
        dark.outputs[0].default_value = (v, v, v, 1)
        white = ng.nodes.new('CompositorNodeRGB'); white.location = (60, -40)
        white.outputs[0].default_value = (1, 1, 1, 1)
        vmix = ng.nodes.new("ShaderNodeMix"); vmix.data_type = 'RGBA'
        vmix.blend_type = 'MIX'; vmix.location = (240, -200)
        ng.links.new(blur.outputs["Image"], vmix.inputs[0])
        ng.links.new(dark.outputs[0], vmix.inputs[6])
        ng.links.new(white.outputs[0], vmix.inputs[7])
        ng.links.new(vmix.outputs[2], mix.inputs[7])
        cur = mix.outputs[2]
    ng.links.new(cur, go.inputs["Image"])
    scene.compositing_node_group = ng
    return ng


# --------------------------------------------------------------------- camera
def make_camera(lens=44, fstop=2.8, focus_obj=None, name="Cam"):
    cam_data = bpy.data.cameras.new(name); cam_data.lens = lens
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = fstop
    cam = bpy.data.objects.new(name, cam_data)
    scene.collection.objects.link(cam); scene.camera = cam
    target = empty(name + "Target", (0, 0, 1.0))
    con = cam.constraints.new('TRACK_TO')
    con.target = target; con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'
    if focus_obj is not None:
        cam_data.dof.focus_object = focus_obj
    return cam, target

def camera_path(cam, target, t, frame, keys, jitter=0.012, seed=3):
    """keys: [(t, cam_pos, target_pos), ...] smoothstep-interpolated,
    plus tiny held-pose handheld jitter (stop-motion camera feel)."""
    if t <= keys[0][0]:
        pos, tgt = keys[0][1], keys[0][2]
    elif t >= keys[-1][0]:
        pos, tgt = keys[-1][1], keys[-1][2]
    else:
        pos = tgt = None
        for (ta, pa, ga), (tb, pb, gb) in zip(keys, keys[1:]):
            if ta <= t <= tb:
                f = smooth((t - ta) / max(1e-6, tb - ta))
                pos, tgt = lerp3(pa, pb, f), lerp3(ga, gb, f)
                break
    rng = random.Random(seed * 1000 + frame)
    pos = tuple(pos[i] + rng.uniform(-jitter, jitter) for i in range(3))
    key(cam, frame, loc=pos)
    key(target, frame, loc=tgt)


# --------------------------------------------------------------------- render
def setup_cinematic(res_x, res_y, samples, volume_bounces=1):
    L.setup_render(res_x, res_y, samples)
    cy = scene.cycles
    cy.volume_bounces = volume_bounces
    cy.transparent_max_bounces = 6
    cy.max_bounces = 6
    if hasattr(cy, "use_light_tree"):
        cy.use_light_tree = True
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
