"""Build the Ascent massif for the web app.

Run from web/:  npm run assets
  = blender -b -P blender/massif.py -- public/models public/img --render --samples 64

Writes to <models>: massif.glb (terrain, Y up, meshopt, baked ambient occlusion in
COLOR_0), massif.json (ledge heights and ring radii every degree) and
massif-height.bin (height field). With --render, writes posters to <img>:
massif-hero.jpg, massif-explore.jpg and og.jpg. The graph layout is not here:
the app places nodes itself (src/scene/layout.ts).

With --light, renders only the light-theme posters (massif-hero-light.jpg,
massif-explore-light.jpg): paper rock and ink contours, as the app's light scene
draws them (src/scene/palette.ts). Models are left as they are.
  blender -b -P blender/massif.py -- public/models public/img --light --samples 64

Coordinates in the JSON and the height field are three.js: Y up, phi = 0 faces +Z.
"""

import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector, noise

argv = sys.argv[sys.argv.index("--") + 1 :]
MODELS = Path(argv[0])
IMG = Path(argv[1])
MODELS.mkdir(parents=True, exist_ok=True)
IMG.mkdir(parents=True, exist_ok=True)
LIGHT = "--light" in argv
RENDER = "--render" in argv or LIGHT
SAMPLES = int(argv[argv.index("--samples") + 1]) if "--samples" in argv else 96
PCT = int(argv[argv.index("--percent") + 1]) if "--percent" in argv else 150  # poster size, % of 1440 x 900
KEY_LIGHT = float(argv[argv.index("--key") + 1]) if "--key" in argv else 900.0  # light posters: key light, W (900 matches the app's light scene)
SKY = float(argv[argv.index("--sky") + 1]) if "--sky" in argv else 0.4  # light posters: sky light on the rock (the camera always sees the full canvas)

# ---------------------------------------------------------------- massif shape
S = 0.15  # contour spacing; ledges sit midway between contour levels
LAYERS = ["identity", "agent", "ci", "cloud", "data"]
LEDGE_N = [2, 8, 14, 20, 26]
H = [(n + 0.5) * S for n in LEDGE_N]  # ledge heights
R = [9.6, 7.8, 6.3, 4.9, 2.4]  # outer radius of each ledge (data = summit plateau)
CLIFF = 0.30  # half width of the cliff transition
GROUND = -0.5 * S


def ring(k: int, phi: float) -> float:
    """Outer radius of ledge k at angle phi (phi = 0 faces the camera)."""
    c, s = math.cos(phi), math.sin(phi)
    n1 = noise.noise(Vector((c * 1.1 + 3.1 * k, s * 1.1 - 1.7 * k, 0.37 * k)))
    n2 = noise.noise(Vector((c * 2.6 + 9.0 + k, s * 2.6, 1.3 * k)))
    n3 = noise.noise(Vector((c * 6.0 - 4.0, s * 6.0 + k, 2.1 * k)))
    spur = max(0.0, math.sin(4 * phi + 1.7 * k + 0.6)) ** 6  # buttresses
    return R[k] * (1.0 + 0.11 * n1 + 0.045 * n2 + 0.012 * n3 + 0.07 * spur)


def cliff_width(k: int, phi: float) -> float:
    n = noise.noise(Vector((math.cos(phi) * 1.6 + 7 * k, math.sin(phi) * 1.6, 5.5)))
    return CLIFF * (0.75 + 0.55 * (n + 0.5))


def smooth(e0: float, e1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def height(x: float, z: float) -> float:
    """Height at three.js (x, z)."""
    r = math.hypot(x, z)
    phi = math.atan2(x, z)
    h = GROUND
    cliffness = 0.0
    prev = GROUND
    for k in range(len(R)):
        edge = ring(k, phi)
        w = cliff_width(k, phi)
        t = smooth(edge + w, edge - w, r)
        h += (H[k] - prev) * t
        cliffness += 4 * t * (1 - t)
        prev = H[k]
    # Ground outside the base ledge rolls gently, which draws a few wide contours.
    outside = smooth(R[0] - 0.4, R[0] + 2.5, r)
    roll = 0.30 * noise.noise(Vector((x * 0.11, z * 0.11, 4.2)))
    roll += 0.12 * noise.noise(Vector((x * 0.27, z * 0.27, 8.1)))
    h += outside * roll
    h -= outside * 0.05 * max(0.0, r - R[0]) ** 0.85
    # Ledges tilt a little; they stay between contour levels.
    h += (1 - outside) * 0.035 * noise.noise(Vector((x * 0.5, z * 0.5, 3.3)))
    # Rock texture on cliffs, almost none on ledges.
    c = min(1.0, cliffness)
    rock = noise.noise(Vector((x * 1.6, z * 1.6, h * 1.1)))
    ridged = 1 - abs(noise.noise(Vector((x * 3.4, z * 3.4, h * 2.0))))
    h += c * (0.12 * rock + 0.05 * ridged)
    h += (1 - outside) * 0.008 * noise.noise(Vector((x * 5.0, z * 5.0, 2.0)))
    return h


def ledge_mid(k: int, phi: float) -> float:
    outer = ring(k, phi)
    inner = ring(k + 1, phi) if k + 1 < len(R) else 0.0
    return (outer + inner) / 2


HSIZE, HEXT = 257, 15.0
heights = []
for j in range(HSIZE):
    z = -HEXT + 2 * HEXT * j / (HSIZE - 1)
    for i in range(HSIZE):
        x = -HEXT + 2 * HEXT * i / (HSIZE - 1)
        heights.append(height(x, z))
hmin, hmax = min(heights), max(heights)
q = [round((h - hmin) / (hmax - hmin) * 65535) for h in heights]
if not LIGHT:
    (MODELS / "massif-height.bin").write_bytes(struct.pack(f"<{len(q)}H", *q))
    (MODELS / "massif.json").write_text(
        json.dumps(
            {
                "layers": LAYERS,
                "contour_spacing": S,
                "ledge_heights": H,
                "ground": GROUND,
                "rings_deg": [[round(ring(k, math.radians(d - 180)), 5) for d in range(361)] for k in range(len(R))],
                "height": {"size": HSIZE, "extent": HEXT, "min": hmin, "max": hmax,
                           "file": "massif-height.bin", "encoding": "uint16-le"},
            }
        )
    )

# ---------------------------------------------------------------- Blender scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def srgb(hex_: str) -> tuple:
    """'#rrggbb' to linear RGBA, as Blender colour sockets take it."""
    c = [int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


# Light theme colours: the page canvas, paper rock and contour ink (src/scene/palette.ts, SCENE.light).
L_CANVAS, L_ROCK, L_INK = srgb("#f6f4f0"), srgb("#f3efe8"), srgb("#4a423a")


def b(p) -> Vector:
    """three (x, y, z) -> Blender (x, -z, y)."""
    return Vector((p[0], -p[2], p[1]))


def build_terrain(name: str, size: float, res: int):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    half = size / 2
    verts = []
    for j in range(res + 1):
        row = []
        for i in range(res + 1):
            x = -half + size * i / res
            z = -half + size * j / res
            row.append(bm.verts.new(b((x, height(x, z), z))))
        verts.append(row)
    for j in range(res):
        for i in range(res):
            bm.faces.new((verts[j][i], verts[j + 1][i], verts[j + 1][i + 1], verts[j][i + 1]))  # normals up (+Y in three)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    return ob


def contour_material() -> bpy.types.Material:
    m = bpy.data.materials.new("Rock")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.012, 0.016, 0.014, 1)
    bsdf.inputs["Roughness"].default_value = 0.92
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    # f = fract(z / S); d = S * min(f, 1 - f)
    div = nt.nodes.new("ShaderNodeMath"); div.operation = "DIVIDE"; div.inputs[1].default_value = S
    nt.links.new(sep.outputs["Z"], div.inputs[0])
    fr = nt.nodes.new("ShaderNodeMath"); fr.operation = "FRACT"
    nt.links.new(div.outputs[0], fr.inputs[0])
    inv = nt.nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
    nt.links.new(fr.outputs[0], inv.inputs[1])
    mn = nt.nodes.new("ShaderNodeMath"); mn.operation = "MINIMUM"
    nt.links.new(fr.outputs[0], mn.inputs[0]); nt.links.new(inv.outputs[0], mn.inputs[1])
    dz = nt.nodes.new("ShaderNodeMath"); dz.operation = "MULTIPLY"; dz.inputs[1].default_value = S
    nt.links.new(mn.outputs[0], dz.inputs[0])
    # slope: sin = length of normal xy
    sepn = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sepn.inputs[0])
    nz2 = nt.nodes.new("ShaderNodeMath"); nz2.operation = "MULTIPLY"
    nt.links.new(sepn.outputs["Z"], nz2.inputs[0]); nt.links.new(sepn.outputs["Z"], nz2.inputs[1])
    one_minus = nt.nodes.new("ShaderNodeMath"); one_minus.operation = "SUBTRACT"; one_minus.inputs[0].default_value = 1.0
    nt.links.new(nz2.outputs[0], one_minus.inputs[1])
    sq = nt.nodes.new("ShaderNodeMath"); sq.operation = "SQRT"
    nt.links.new(one_minus.outputs[0], sq.inputs[0])
    lw = nt.nodes.new("ShaderNodeMath"); lw.operation = "MULTIPLY"; lw.inputs[1].default_value = 0.0085
    nt.links.new(sq.outputs[0], lw.inputs[0])
    # line = 1 - smoothstep(lw*0.4, lw, dz)
    ratio = nt.nodes.new("ShaderNodeMath"); ratio.operation = "DIVIDE"
    nt.links.new(dz.outputs[0], ratio.inputs[0]); nt.links.new(lw.outputs[0], ratio.inputs[1])
    ramp = nt.nodes.new("ShaderNodeMapRange")
    ramp.interpolation_type = "SMOOTHSTEP"
    ramp.inputs["From Min"].default_value = 0.45
    ramp.inputs["From Max"].default_value = 1.0
    ramp.inputs["To Min"].default_value = 1.0
    ramp.inputs["To Max"].default_value = 0.0
    nt.links.new(ratio.outputs[0], ramp.inputs["Value"])
    # every fifth contour is an index contour: brighter
    idx = nt.nodes.new("ShaderNodeMath"); idx.operation = "DIVIDE"; idx.inputs[1].default_value = 5.0
    rnd = nt.nodes.new("ShaderNodeMath"); rnd.operation = "ROUND"
    nt.links.new(div.outputs[0], rnd.inputs[0])
    nt.links.new(rnd.outputs[0], idx.inputs[0])
    fr5 = nt.nodes.new("ShaderNodeMath"); fr5.operation = "FRACT"
    nt.links.new(idx.outputs[0], fr5.inputs[0])
    is_idx = nt.nodes.new("ShaderNodeMath"); is_idx.operation = "LESS_THAN"; is_idx.inputs[1].default_value = 0.05
    nt.links.new(fr5.outputs[0], is_idx.inputs[0])
    gain = nt.nodes.new("ShaderNodeMapRange")
    gain.inputs["To Min"].default_value = 0.3 if LIGHT else 0.28
    gain.inputs["To Max"].default_value = 0.72 if LIGHT else 0.95
    nt.links.new(is_idx.outputs[0], gain.inputs["Value"])
    strength0 = nt.nodes.new("ShaderNodeMath"); strength0.operation = "MULTIPLY"
    nt.links.new(ramp.outputs[0], strength0.inputs[0]); nt.links.new(gain.outputs[0], strength0.inputs[1])
    # fade lines and rock into the night with distance from the summit axis
    flat = nt.nodes.new("ShaderNodeVectorMath"); flat.operation = "MULTIPLY"
    flat.inputs[1].default_value = (1.0, 1.0, 0.0)
    nt.links.new(geo.outputs["Position"], flat.inputs[0])
    dist = nt.nodes.new("ShaderNodeVectorMath"); dist.operation = "LENGTH"
    nt.links.new(flat.outputs[0], dist.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.interpolation_type = "SMOOTHSTEP"
    fade.inputs["From Min"].default_value = 11.5
    fade.inputs["From Max"].default_value = 16.5
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    nt.links.new(dist.outputs["Value"], fade.inputs["Value"])
    strength = nt.nodes.new("ShaderNodeMath"); strength.operation = "MULTIPLY"
    nt.links.new(strength0.outputs[0], strength.inputs[0]); nt.links.new(fade.outputs[0], strength.inputs[1])
    if LIGHT:
        # Paper rock, ink contours at their own colour (as the app lays them over the lit rock), and the
        # ground fading into the page canvas with distance.
        bsdf.inputs["Base Color"].default_value = L_ROCK
        ink = nt.nodes.new("ShaderNodeEmission")
        ink.inputs["Color"].default_value = L_INK
        canvas = nt.nodes.new("ShaderNodeEmission")
        canvas.inputs["Color"].default_value = L_CANVAS
        inked = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(strength0.outputs[0], inked.inputs["Fac"])
        nt.links.new(bsdf.outputs[0], inked.inputs[1])
        nt.links.new(ink.outputs[0], inked.inputs[2])
        faded = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(fade.outputs[0], faded.inputs["Fac"])
        nt.links.new(canvas.outputs[0], faded.inputs[1])
        nt.links.new(inked.outputs[0], faded.inputs[2])
        nt.links.new(faded.outputs[0], out.inputs[0])
        return m
    alpha_mix = nt.nodes.new("ShaderNodeMix"); alpha_mix.data_type = "RGBA"
    alpha_mix.inputs["A"].default_value = (0.0035, 0.0043, 0.0040, 1)
    alpha_mix.inputs["B"].default_value = (0.014, 0.018, 0.016, 1)
    nt.links.new(fade.outputs[0], alpha_mix.inputs["Factor"])
    nt.links.new(alpha_mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Color"].default_value = (0.89, 0.88, 0.83, 1)
    nt.links.new(strength.outputs[0], bsdf.inputs["Emission Strength"])
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    return m


def bake_ao(ob) -> None:
    """Ambient occlusion into a byte colour attribute, exported as COLOR_0."""
    me = ob.data
    attr = me.color_attributes.new("AO", "BYTE_COLOR", "POINT")
    me.color_attributes.active_color = attr
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    try:
        bpy.ops.object.bake(type="AO", target="VERTEX_COLORS")
        print("baked AO")
    except Exception as exc:  # noqa: BLE001
        print("AO bake failed:", exc)


# --- web mesh: lower resolution, AO baked, exported alone (not in --light, which only renders posters)
if not LIGHT:
    web = build_terrain("massif", 30.0, 220)
    web.data.materials.append(bpy.data.materials.new("MassifWeb"))
    bake_ao(web)
    bpy.ops.object.select_all(action="DESELECT")
    web.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=str(MODELS / "massif.glb"),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=False,
        export_materials="NONE",
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_meshopt_compression_enable=True,
    )
    print("exported massif.glb")

if not RENDER:
    sys.exit(0)

# --- render mesh: higher resolution, contour material
if not LIGHT:
    bpy.data.objects.remove(web, do_unlink=True)
hi = build_terrain("massif_hi", 34.0, 460)
hi.data.materials.append(contour_material())

world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
# Light: the page canvas is both the sky the camera sees and the soft sky light on the paper rock.
bg.inputs["Color"].default_value = L_CANVAS if LIGHT else (0.0035, 0.0043, 0.0040, 1)
bg.inputs["Strength"].default_value = 1.0
if LIGHT:
    # The camera sees the sky at full strength (the canvas colour exactly); the rock is lit by a dimmer sky.
    wt = world.node_tree
    path = wt.nodes.new("ShaderNodeLightPath")
    strength = wt.nodes.new("ShaderNodeMapRange")
    strength.inputs["To Min"].default_value = SKY
    strength.inputs["To Max"].default_value = 1.0
    wt.links.new(path.outputs["Is Camera Ray"], strength.inputs["Value"])
    wt.links.new(strength.outputs["Result"], bg.inputs["Strength"])


def area(name, loc, rot, energy, size, color):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.size = size
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = [math.radians(a) for a in rot]
    scene.collection.objects.link(ob)


if LIGHT:
    area("Key", (-9, 6, 9), (40, 0, -125), KEY_LIGHT, 6, (1.0, 0.97, 0.92))
else:
    area("Key", (-9, 6, 9), (40, 0, -125), 2200, 6, (0.80, 0.86, 1.0))
    area("Rim", (8, 9, 4), (70, 0, 140), 380, 4, (1.0, 0.55, 0.35))
    area("Fill", (2, -14, 3), (80, 0, 10), 120, 10, (0.75, 0.8, 0.8))

scene.render.engine = "CYCLES"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    scene.cycles.device = "GPU"
except Exception as exc:  # noqa: BLE001
    print("GPU setup failed, CPU render:", exc)
if LIGHT:
    # No tone curve: the sky must come out as the page canvas exactly, as in the app (NoToneMapping).
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
else:
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
scene.render.resolution_x = 1440
scene.render.resolution_y = 900
scene.render.resolution_percentage = PCT
scene.render.image_settings.file_format = "PNG"


def camera(name, eye, target, lens, shift_x=0.0, shift_y=0.0):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.shift_x = shift_x
    cd.shift_y = shift_y
    ob = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(ob)
    ob.location = b(eye)
    direction = b(target) - ob.location
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return ob


CAMS = {
    "hero": dict(eye=(5.0, 7.6, 21.0), target=(-1.0, 1.4, 0.0), lens=44, shift_x=-0.18, shift_y=-0.05),
    "explore": dict(eye=(0.0, 14.0, 20.5), target=(0.0, 1.0, 1.6), lens=40, shift_x=0.0, shift_y=-0.02),
}


def save_jpeg(png: Path, dest: Path) -> None:
    img = bpy.data.images.load(str(png))
    img.file_format = "JPEG"
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 86
    img.save_render(str(dest), scene=scene)
    bpy.data.images.remove(img)
    png.unlink()
    scene.render.image_settings.file_format = "PNG"


cams = {}
for key, c in CAMS.items():
    cams[key] = camera(key, c["eye"], c["target"], c["lens"], c["shift_x"], c["shift_y"])
    scene.camera = cams[key]
    bpy.context.view_layer.update()
    suffix = "-light" if LIGHT else ""
    png = IMG / f"_{key}{suffix}.png"
    scene.render.filepath = str(png)
    bpy.ops.render.render(write_still=True)
    save_jpeg(png, IMG / f"massif-{key}{suffix}.jpg")
    print("rendered", key + suffix)

if LIGHT:
    print("done")
    sys.exit(0)

scene.camera = cams["hero"]
scene.render.resolution_x = 1200
scene.render.resolution_y = 630
scene.render.resolution_percentage = 100
png = IMG / "_og.png"
scene.render.filepath = str(png)
bpy.ops.render.render(write_still=True)
save_jpeg(png, IMG / "og.jpg")
print("rendered og")
print("done")
