"""Blender scene for the cartridge PCB renders; started by render.py.

Run as: blender -b --factory-startup --python scene.py -- --glb ... (see
render.py). Works in metres at real size: the boards are 51.4 x 61 mm.
"""
import argparse
import json
import math
import os
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

MM = 0.001

ap = argparse.ArgumentParser()
for name in ("--glb", "--layers", "--config", "--out"):
    ap.add_argument(name, required=True)
ap.add_argument("--views", default="hero,top")
ap.add_argument("--samples", type=int, default=1024)
ap.add_argument("--width", type=int, default=1600)
ap.add_argument("--save-blend")
A = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
CONFIG = json.load(open(A.config, encoding="utf-8"))

bpy.ops.wm.read_factory_settings(use_empty=True)  # no default cube, camera or light
scene = bpy.context.scene


# --------------------------------------------------------------------------
# Render device: the NVIDIA GPU through OptiX (CUDA as a fallback), never CPU.

def use_gpu():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == kind
            scene.cycles.device = "GPU"
            print("RENDER DEVICE:", kind, ", ".join(d.name for d in gpus), flush=True)
            return
    sys.exit("No OptiX or CUDA GPU found; refusing to render on the CPU")


# --------------------------------------------------------------------------
# Import and centre the board.

bpy.ops.import_scene.gltf(filepath=A.glb)
meshes = [o for o in scene.objects if o.type == "MESH"]


def world_bbox(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    return (Vector([min(p[i] for p in pts) for i in range(3)]),
            Vector([max(p[i] for p in pts) for i in range(3)]))


def xy_area(o):
    lo, hi = world_bbox([o])
    return (hi.x - lo.x) * (hi.y - lo.y)


body = max(meshes, key=xy_area)
lo, hi = world_bbox([body])
CX, CY = (lo.x + hi.x) / 2, (lo.y + hi.y) / 2
BW, BH = hi.x - lo.x, hi.y - lo.y
for o in scene.objects:
    if o.parent is None:
        o.location -= Vector((CX, CY, 0))
bpy.context.view_layer.update()

# Board body: own transform applied, so object space is world space.
mw = body.matrix_world.copy()
body.parent = None
body.matrix_world = mw
body.data = body.data.copy()
body.data.transform(body.matrix_world)
body.matrix_world = Matrix()
lo, hi = world_bbox([body])
TOP, BOTTOM = hi.z, lo.z


# --------------------------------------------------------------------------
# Materials.

def new_material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


def bsdf(nt, color, rough, metal=0.0, coat=0.0, coat_rough=0.05):
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = coat_rough
    return p


def micro_bump(nt, scale, strength, distance=0.02 * MM):
    """Fine noise bump in object space, for cast plastic and solder."""
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 6
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = strength
    bp.inputs["Distance"].default_value = distance
    nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
    return bp


def simple(name, color, rough, metal=0.0, bump=None, **kw):
    m, nt, out = new_material(name)
    p = bsdf(nt, color, rough, metal, **kw)
    if bump:
        nt.links.new(micro_bump(nt, *bump).outputs["Normal"], p.inputs["Normal"])
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    return m


MAT = {
    "tin": simple("tin", (0.86, 0.86, 0.86), 0.2, 1.0, bump=(4000, 0.05)),
    "gold": simple("gold", (1.0, 0.77, 0.34), 0.18, 1.0),
    "nickel": simple("nickel", (0.74, 0.72, 0.68), 0.14, 1.0),
    "epoxy": simple("epoxy", (0.016, 0.016, 0.018), 0.55, bump=(9000, 0.25)),
    "black": simple("black plastic", (0.018, 0.018, 0.02), 0.45),
    "mlcc": simple("mlcc", (0.20, 0.13, 0.075), 0.5, bump=(9000, 0.15)),
    "ceramic": simple("ceramic", (0.70, 0.70, 0.66), 0.5),
    "res_top": simple("resistor overcoat", (0.012, 0.012, 0.012), 0.35),
}


def classify(col):
    """KiCad's model colours to one of the materials above."""
    r, g, b = col[:3]
    near = lambda *t: all(abs(x - y) < 0.03 for x, y in zip((r, g, b), t))
    if near(0.65, 0.64, 0.57):
        return "tin"
    if near(0.71, 0.5, 0.21):
        return "gold"
    if near(0.12, 0.06, 0.04):
        return "mlcc"
    if near(0.78, 0.77, 0.63):
        return "ceramic"
    if near(0.44, 0.4, 0.32):
        return "epoxy"  # the pin 1 dimple of the QFP and TSOP models
    if max(r, g, b) < 0.012:
        return "res_top"
    if max(r, g, b) < 0.05:
        return "epoxy"
    if abs(r - g) < 0.02 and abs(g - b) < 0.02 and r > 0.1:
        return "nickel"
    return None


for o in meshes:
    if o is body:
        continue
    o.data = o.data.copy()  # per-part overrides must not leak to shared meshes
    for i, slot in enumerate(o.data.materials):
        if slot is None:
            continue
        kind = classify(slot.diffuse_color)
        if kind is None:
            print("unmapped material", slot.name, tuple(round(v, 3) for v in slot.diffuse_color), "on", o.parent.name)
            kind = "black"
        o.data.materials[i] = MAT[kind]


# Board surface: copper, mask openings and silkscreen from the KiCad layers.

def image(name):
    img = bpy.data.images.load(os.path.join(A.layers, name))
    img.colorspace_settings.name = "Non-Color"
    return img


def tex(nt, uv, name, interp="Cubic"):
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = image(name)
    t.interpolation = interp
    t.extension = "EXTEND"
    nt.links.new(uv.outputs["UV"], t.inputs["Vector"])
    return t.outputs["Color"]


def math_node(nt, op, a, b=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def mix_shader(nt, fac, a, b):
    n = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(fac, n.inputs[0])
    nt.links.new(a, n.inputs[1])
    nt.links.new(b, n.inputs[2])
    return n.outputs[0]


MASK = (0.010, 0.070, 0.022)       # standard green mask over bare laminate
MASK_CU = (0.045, 0.190, 0.030)    # the same mask over copper
# Exposed copper: tin-lead levelled (HASL) or immersion gold (ENIG).
# Colour, roughness, and the tint and strength of the studio the pads reflect
# (pad_studio). The gold is more saturated than measured: AgX pales it.
FINISH = {"hasl": ((0.80, 0.80, 0.82), 0.20, (0.80, 0.80, 0.82), 0.22),
          "enig": ((0.95, 0.60, 0.16), 0.22, (0.85, 0.50, 0.10), 0.35)}[CONFIG["finish"]]


def hdri(nt, name, coord, turn=0.0):
    """One of Blender's studio light HDRIs, looked up along coord (a direction
    output), turned about the vertical by turn degrees."""
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    path = os.path.join(bpy.utils.system_resource("DATAFILES"), "studiolights", "world", name + ".exr")
    env.image = bpy.data.images.load(path, check_existing=True)
    rot = nt.nodes.new("ShaderNodeMapping")
    rot.inputs["Rotation"].default_value = (0, 0, math.radians(turn))
    nt.links.new(coord, rot.inputs["Vector"])
    nt.links.new(rot.outputs["Vector"], env.inputs["Vector"])
    return env.outputs["Color"]


# The hero camera, looking down at the board from the front left.
HERO_AZ, HERO_EL = math.radians(-32), math.radians(42)
# Where a flat pad mirrors it to: the azimuth (from +x) and elevation of the
# reflected ray at the middle of the board. Across the edge fingers this runs
# about 6 degrees either way.
GLINT_AZ = math.atan2(math.cos(HERO_AZ), -math.sin(HERO_AZ))
GLINT_EL = HERO_EL

# The studio the pads reflect, as (azimuth from, to, elevation from, to, soft
# edge, brightness) in degrees: a softbox overhead, which the top view sees,
# and a strip at the hero's mirror direction that puts a glint across part of
# the edge fingers. Between them a dim room.
PAD_ROOM = 0.25
PAD_SOFTBOXES = [
    (-360, 360, 62, 120, 10, 1.25),
    (math.degrees(GLINT_AZ) - 7, math.degrees(GLINT_AZ) - 1, 25, 70, 2.5, 2.4),
]


def pad_studio(nt):
    """Brightness of the pads' studio along the reflected ray."""
    xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(nt.nodes.new("ShaderNodeTexCoord").outputs["Reflection"], xyz.inputs[0])
    el = math_node(nt, "DEGREES", math_node(nt, "ARCSINE", xyz.outputs["Z"]))
    az = math_node(nt, "DEGREES", math_node(nt, "ARCTAN2", xyz.outputs["Y"], xyz.outputs["X"]))

    def edge(value, soft):
        n = nt.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        nt.links.new(value, n.inputs["Value"])
        n.inputs["From Min"].default_value = -soft / 2
        n.inputs["From Max"].default_value = soft / 2
        return n.outputs["Result"]

    total = PAD_ROOM
    for a0, a1, e0, e1, soft, power in PAD_SOFTBOXES:
        box = power
        for value in (math_node(nt, "SUBTRACT", az, a0), math_node(nt, "SUBTRACT", a1, az),
                      math_node(nt, "SUBTRACT", el, e0), math_node(nt, "SUBTRACT", e1, el)):
            box = math_node(nt, "MULTIPLY", box, edge(value, soft))
        total = math_node(nt, "ADD", total, box)
    return total


def board_surface(side):
    m, nt, out = new_material(f"pcb {side}")
    uv = nt.nodes.new("ShaderNodeUVMap")
    cu = tex(nt, uv, f"{side}.Cu.png")
    soft = tex(nt, uv, f"{side}.Cu.soft.png")
    opening = tex(nt, uv, f"{side}.Mask.png")
    silk = tex(nt, uv, f"{side}.SilkS.png")
    covered = math_node(nt, "SUBTRACT", 1.0, opening)
    silk = math_node(nt, "MULTIPLY", silk, covered)

    tint = nt.nodes.new("ShaderNodeMix")
    tint.data_type = "RGBA"
    nt.links.new(soft, tint.inputs["Factor"])
    tint.inputs["A"].default_value = (*MASK, 1)
    tint.inputs["B"].default_value = (*MASK_CU, 1)
    mask = bsdf(nt, (0, 0, 0), 0.32, coat=0.7, coat_rough=0.1)
    nt.links.new(tint.outputs["Result"], mask.inputs["Base Color"])

    # Large flat pads (the edge fingers) mirror the dark studio and would read
    # as black. They reflect a studio of their own (pad_studio), seen by the
    # pads only, so the glossy mask keeps the dark one.
    pad_metal = bsdf(nt, FINISH[0], FINISH[1], 1.0)
    glow = nt.nodes.new("ShaderNodeEmission")
    glow.inputs["Color"].default_value = (*FINISH[2], 1)
    nt.links.new(math_node(nt, "MULTIPLY", pad_studio(nt), FINISH[3]), glow.inputs["Strength"])
    pad = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(pad_metal.outputs[0], pad.inputs[0])
    nt.links.new(glow.outputs[0], pad.inputs[1])
    laminate = bsdf(nt, (0.42, 0.33, 0.15), 0.55)
    ink = bsdf(nt, (0.82, 0.82, 0.80), 0.7)

    shader = mix_shader(nt, opening, mask.outputs[0], mix_shader(nt, cu, laminate.outputs[0], pad.outputs[0]))
    shader = mix_shader(nt, silk, shader, ink.outputs[0])

    # Relief: copper under the mask, the mask itself, ink on top, domed solder.
    h = math_node(nt, "MULTIPLY", soft, 0.5)
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", covered, 0.6))
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", silk, 0.5))
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", math_node(nt, "MULTIPLY", opening, cu), 0.9))
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 0.03 * MM
    bump.inputs["Strength"].default_value = 1.0 if side == "F" else -1.0
    nt.links.new(h, bump.inputs["Height"])
    pad_bump = micro_bump(nt, 2500, 0.25 if CONFIG["finish"] == "hasl" else 0.05)
    for p, n in ((mask, bump), (ink, bump), (laminate, bump), (pad_metal, pad_bump)):
        nt.links.new(n.outputs["Normal"], p.inputs["Normal"])
    nt.links.new(shader, out.inputs["Surface"])
    return m


def board_edge():
    m, nt, out = new_material("pcb edge")
    uv = nt.nodes.new("ShaderNodeUVMap")
    plated = math_node(nt, "MAXIMUM", tex(nt, uv, "F.Cu.closed.png", "Linear"),
                       tex(nt, uv, "B.Cu.closed.png", "Linear"))
    plated = math_node(nt, "GREATER_THAN", plated, 0.5)
    fr4 = bsdf(nt, (0.30, 0.25, 0.12), 0.6)
    nt.links.new(micro_bump(nt, 6000, 0.3).outputs["Normal"], fr4.inputs["Normal"])
    metal = bsdf(nt, tuple(0.95 * c for c in FINISH[0]), 0.25, 1.0)
    nt.links.new(mix_shader(nt, plated, fr4.outputs[0], metal.outputs[0]), out.inputs["Surface"])
    return m


def texture_board():
    me = body.data
    me.materials.clear()
    for m in (board_surface("F"), board_surface("B"), board_edge()):
        me.materials.append(m)
    uvl = me.uv_layers.new(name="UVMap")
    x0, y0 = -BW / 2, -BH / 2
    for poly in me.polygons:
        nz = poly.normal.z
        poly.material_index = 0 if nz > 0.5 else 1 if nz < -0.5 else 2
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uvl.data[li].uv = ((co.x - x0) / BW, (co.y - y0) / BH)


texture_board()


# --------------------------------------------------------------------------
# World, lights, ground.

def world():
    w = bpy.data.worlds.new("studio")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    studio = hdri(nt, "studio", nt.nodes.new("ShaderNodeTexCoord").outputs["Generated"])
    # Dim as fill light, bright in reflections, so metal reads as metal.
    dim, bright = (nt.nodes.new("ShaderNodeBackground") for _ in range(2))
    dim.inputs["Strength"].default_value = 0.3
    bright.inputs["Strength"].default_value = 1.6
    for bg in (dim, bright):
        nt.links.new(studio, bg.inputs["Color"])
    path_node = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(path_node.outputs["Is Glossy Ray"], mix.inputs[0])
    nt.links.new(dim.outputs[0], mix.inputs[1])
    nt.links.new(bright.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])


def area_light(name, loc, power, size, color=(1, 1, 1)):
    d = bpy.data.lights.new(name, "AREA")
    d.energy = power
    d.size = size
    d.color = color
    o = bpy.data.objects.new(name, d)
    scene.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


def lights(below=False):
    s = -1 if below else 1
    rig = [
        area_light("key", (-0.22, -0.16, 0.36 * s), 3.0, 0.22),
        area_light("fill", (0.30, -0.08, 0.20 * s), 0.6, 0.35, (0.92, 0.95, 1.0)),
        area_light("rim", (0.28, 0.26, 0.09 * s), 0.9, 0.12, (1.0, 0.97, 0.92)),
    ]
    # Softbox over the board seen only in reflections, and only by metal parts:
    # tinned leads mirror it and read as metal.
    over = area_light("reflection", (0.0, -0.03, 0.28 * s), 1.3, 0.4)
    for flag in ("visible_camera", "visible_diffuse", "visible_transmission", "visible_volume_scatter"):
        setattr(over, flag, False)
    over.light_linking.receiver_collection = METAL_PARTS
    rig.append(over)
    return rig


def metal_parts():
    """Collection of the metal surfaces. KiCad models are one mesh per part,
    so the metal faces of a part with plastic in it become their own object,
    and only the leads, not the package, see the reflection softbox."""
    metal = {MAT[k] for k in ("tin", "gold", "nickel")}
    coll = bpy.data.collections.new("metal parts")
    for o in list(scene.objects):
        if o.type != "MESH" or o is body:
            continue
        mats = o.data.materials
        idx = {i for i, m in enumerate(mats) if m in metal}
        if not idx:
            continue
        if len(idx) < len(mats):
            leads = o.data.copy()
            for me, keep_metal in ((leads, True), (o.data, False)):
                bm = bmesh.new()
                bm.from_mesh(me)
                bmesh.ops.delete(bm, geom=[f for f in bm.faces if (f.material_index in idx) != keep_metal],
                                 context="FACES")
                bm.to_mesh(me)
                bm.free()
            n = bpy.data.objects.new(o.name + " metal", leads)
            for c in o.users_collection:
                c.objects.link(n)
            n.parent = o.parent
            n.matrix_parent_inverse = o.matrix_parent_inverse.copy()
            n.matrix_basis = o.matrix_basis.copy()
            n.hide_render = o.hide_render
            o = n
        coll.objects.link(o)
    return coll


def ground(z):
    bpy.ops.mesh.primitive_plane_add(size=2.0, location=(0, 0, z))
    g = bpy.context.active_object
    g.name = "ground"
    g.is_shadow_catcher = True
    return g


# --------------------------------------------------------------------------
# Cameras.

def fit_camera(cam, target, direction, objs, margin):
    """Move cam along direction and shift its lens until the objects' vertices
    fill the frame, minus margin on every side. Returns the distance."""
    pts = [o.matrix_world @ v.co for o in objs for v in o.data.vertices]
    aspect = scene.render.resolution_y / scene.render.resolution_x

    def bounds():
        bpy.context.view_layer.update()
        vs = [world_to_camera_view(scene, cam, p) for p in pts]
        return min(v.x for v in vs), max(v.x for v in vs), min(v.y for v in vs), max(v.y for v in vs)

    for _ in range(3):
        lo_d, hi_d = 0.01, 5.0
        for _ in range(40):
            d = (lo_d + hi_d) / 2
            cam.location = target + direction * d
            x0, x1, y0, y1 = bounds()
            ok = x0 >= margin and x1 <= 1 - margin and y0 >= margin and y1 <= 1 - margin
            lo_d, hi_d = (lo_d, d) if ok else (d, hi_d)
        cam.location = target + direction * hi_d
        x0, x1, y0, y1 = bounds()
        cam.data.shift_x += ((x0 + x1) / 2 - 0.5)
        cam.data.shift_y += ((y0 + y1) / 2 - 0.5) * aspect
    return hi_d


def camera(name, ortho=False):
    d = bpy.data.cameras.new(name)
    d.clip_start = 1 * MM
    d.clip_end = 10
    if ortho:
        d.type = "ORTHO"
    o = bpy.data.objects.new(name, d)
    scene.collection.objects.link(o)
    scene.camera = o
    return o


def setup_render(width, height):
    scene.render.engine = "CYCLES"
    use_gpu()
    scene.cycles.samples = A.samples
    scene.cycles.adaptive_threshold = 0.004
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = True
    scene.cycles.max_bounces = 16
    scene.cycles.transmission_bounces = 12
    scene.render.film_transparent = True
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.compression = 100
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass


def clear(objs):
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)


def render(view):
    path = os.path.join(A.out, f"render-{CONFIG['name']}-{view}.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("WROTE", path, flush=True)


world()
METAL_PARTS = metal_parts()
meshes = [o for o in scene.objects if o.type == "MESH"]
views = [v.strip() for v in A.views.split(",") if v.strip()]

for view in views:
    temp = []
    if view == "hero":
        setup_render(A.width, round(A.width * 2 / 3))
        temp += lights()
        temp.append(ground(BOTTOM))
        cam = camera("hero")
        cam.data.lens = 100
        cam.data.dof.use_dof = True
        cam.data.dof.aperture_fstop = 18
        target = Vector((0, 0, TOP))
        az, el = HERO_AZ, HERO_EL
        direction = Vector((math.sin(az), -math.cos(az), 0)) * math.cos(el) + Vector((0, 0, math.sin(el)))
        cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
        dist = fit_camera(cam, target, direction, [o for o in meshes if not o.hide_render], 0.06)
        cam.data.dof.focus_distance = dist
        temp.append(cam)
    elif view in ("top", "bottom"):
        setup_render(A.width, round(A.width * BH / BW))
        below = view == "bottom"
        temp += lights(below=below)
        if not below:
            temp.append(ground(BOTTOM - 0.5 * MM))
        cam = camera(view, ortho=True)
        cam.data.ortho_scale = max(BW, BH) * 1.06
        cam.location = (0, 0, (-0.3 if below else 0.3))
        cam.rotation_euler = (math.pi, 0, 0) if below else (0, 0, 0)
        temp.append(cam)
    else:
        sys.exit(f"unknown view {view}")
    render(view)
    if A.save_blend and view == views[-1]:
        bpy.ops.wm.save_as_mainfile(filepath=A.save_blend)
    clear(temp)
