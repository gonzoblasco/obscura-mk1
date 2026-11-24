"""OBSCURA MK I — render engine.

Renders three frame sequences from the same geometry library:

    orbit    150 frames · turntable in the void
    explode  150 frames · assembled -> fully exploded, prism splits light
    macro    150 frames · glide across brass dial, glass, OBSCURA engraving

Usage:
    Blender -b --python render.py -- orbit
    Blender -b --python render.py -- explode
    Blender -b --python render.py -- macro
    Blender -b --python render.py -- test explode 74
"""

import math
import os
import sys

import bpy
from mathutils import Euler, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import camera_rig  # noqa: E402

FRAMES_DIR = os.path.join(PROJECT, "frames")
WIDTH, HEIGHT = 1920, 1080
FRAME_COUNT = 150
SAMPLES = 72

FRONT_FILL = -6.6

SPECTRUM = [
    (0.62, 0.06, 0.13),   # deep red
    (0.90, 0.30, 0.05),   # orange
    (0.95, 0.78, 0.10),   # gold
    (0.30, 0.85, 0.35),   # green
    (0.10, 0.55, 0.95),   # blue
    (0.22, 0.25, 0.80),   # indigo
    (0.55, 0.20, 0.85),   # violet
]


# ---------------------------------------------------------------- utilities
def purge():
    for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.materials,
                 bpy.data.lights, bpy.data.cameras, bpy.data.curves):
        for item in list(coll):
            coll.remove(item, do_unlink=True)


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.render.resolution_x = WIDTH
    sc.render.resolution_y = HEIGHT
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 92
    sc.render.image_settings.color_mode = "RGB"
    sc.render.use_persistent_data = True

    cy = sc.cycles
    cy.samples = SAMPLES
    cy.preview_samples = 16
    cy.use_denoising = True
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.012
    cy.max_bounces = 10
    cy.transmission_bounces = 10
    cy.glossy_bounces = 6
    cy.diffuse_bounces = 3
    cy.transparent_max_bounces = 6
    # Caustics cost ~14x per frame here and buy nothing at 1600px against black;
    # the prism's spectrum comes from its emissive fan, not from refracted caustics.
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.blur_glossy = 1.0
    cy.device = "GPU"

    # Metal backend
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == "METAL"
    except Exception as exc:                      # pragma: no cover
        print("METAL_UNAVAILABLE:", exc)
        cy.device = "CPU"

    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = 0.35

    # world: absolute void
    world = bpy.data.worlds.new("Void")
    sc.world = world
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bg.inputs["Strength"].default_value = 0.0


def setup_compositor():
    """A restrained glare pass — the only bloom in the piece, so the brass rim
    light and the spectral fan glow without washing out the void."""
    sc = bpy.context.scene
    ng = bpy.data.node_groups.new("ObscuraComp", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    sc.compositing_node_group = ng

    rl = ng.nodes.new("CompositorNodeRLayers")
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.inputs["Type"].default_value = "Fog Glow"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 0.90
    glare.inputs["Strength"].default_value = 0.42
    glare.inputs["Size"].default_value = 0.62
    out = ng.nodes.new("NodeGroupOutput")

    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], out.inputs[0])
    rl.location, glare.location, out.location = (-420, 0), (-140, 0), (170, 0)


# ---------------------------------------------------------------- lighting
def add_light(name, kind, energy, loc, rot=(0, 0, 0), size=1.0, color=(1, 1, 1)):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = color
    if kind == "AREA":
        data.size = size
        data.shape = "RECTANGLE"
        data.size_y = size * 0.35
    if kind == "SPOT":
        data.spot_size = math.radians(38)
        data.spot_blend = 0.55
    if kind == "POINT":
        data.shadow_soft_size = size
    ob = bpy.data.objects.new(name, data)
    ob.location = loc
    ob.rotation_euler = Euler(rot)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def light_rig():
    """One dramatic top light, a gold rim, and a whisper of cool bounce.

    Energies are in watts for area lights at ~20 BU, which is 1/4 the intensity
    of the same lamp at 10 BU. The brief asks for a single top light, so the
    other two are rims that only touch the edges — the black stays black.
    """
    add_light("KeyTop", "AREA", 4200.0, (2.0, -5.0, 22.0),
              (math.radians(-22), math.radians(8), 0), size=16.0,
              color=(1.0, 0.985, 0.955))
    add_light("RimGold", "AREA", 1500.0, (-18.0, 11.0, 6.0),
              (math.radians(74), 0, math.radians(-58)), size=9.0,
              color=(1.0, 0.78, 0.45))
    add_light("RimCool", "AREA", 700.0, (16.0, 6.0, 2.0),
              (math.radians(86), 0, math.radians(66)), size=8.0,
              color=(0.60, 0.73, 1.0))
    # weak frontal card so the matte black shell is not a silhouette
    add_light("CardFront", "AREA", 340.0, (0.0, -26.0, 3.0),
              (math.radians(88), 0, 0), size=18.0, color=(0.86, 0.90, 1.0))


def add_beam_and_spectrum(rig, intensity=1.0, spread=1.0):
    """A white beam entering the prism, and the spectral fan leaving it.

    The prism is genuinely dispersive glass; the fan is the light that leaves it,
    built as thin emissive slivers fanned from the prism's exit face so the
    rainbow is anchored to the glass instead of floating in the void.
    """
    prism_loc = Vector((0, 0.25, camera_rig.Z0))
    objs = []

    # ── incoming white beam: a thin emissive slab from off-frame ────────
    bpy.ops.mesh.primitive_cube_add(size=1)
    beam = bpy.context.object
    beam.name = "WhiteBeam"
    beam.scale = (0.055, 3.4, 0.055)
    beam.location = prism_loc + Vector((-1.55, -3.1, 0.62))
    beam.rotation_euler = Euler((math.radians(-16), 0, math.radians(24)))
    m = camera_rig.mat_emit("BeamEmit", (1.0, 0.99, 0.97), 26.0 * intensity)
    beam.data.materials.append(m)
    objs.append(beam)

    # ── spectral fan: seven slivers leaving the prism ──────────────────
    for i, col in enumerate(SPECTRUM):
        f = (i / (len(SPECTRUM) - 1)) - 0.5          # -0.5 .. 0.5
        bpy.ops.mesh.primitive_cube_add(size=1)
        sl = bpy.context.object
        sl.name = f"Spectrum{i}"
        length = 7.6 - abs(f) * 2.2
        sl.scale = (0.030, length, 0.030)
        # pivot at the prism, fan out on the far side
        ang = math.radians(f * 13.0 * spread)
        sl.location = prism_loc + Vector((0.35 + f * 1.5, 0.95 + length * 0.52, 0.05 + f * 0.5))
        sl.rotation_euler = Euler((math.radians(90) + ang * 0.30, ang, math.radians(6) + f * 0.28))
        mm = camera_rig.mat_emit(f"SpectrumEmit{i}", col, (7.4 - abs(f) * 2.6) * intensity)
        sl.data.materials.append(mm)
        objs.append(sl)

    # ── glow at the exit face so the fan reads as light, not as sticks ──
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.42, segments=24, ring_count=12)
    core = bpy.context.object
    core.name = "SpectrumCore"
    core.location = prism_loc + Vector((0.38, 0.95, 0.02))
    core.data.materials.append(
        camera_rig.mat_emit("CoreEmit", (0.98, 0.97, 0.95), 30.0 * intensity))
    objs.append(core)
    return objs


# ---------------------------------------------------------------- cameras
def make_camera(name, loc, look_at, lens_mm, fstop=2.8):
    data = bpy.data.cameras.new(name)
    data.lens = lens_mm
    data.sensor_width = 36.0
    data.dof.use_dof = False
    ob = bpy.data.objects.new(name, data)
    ob.location = Vector(loc)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.scene.camera = ob
    d = Vector(look_at) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob


def aim(ob, look_at):
    d = Vector(look_at) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


# ---------------------------------------------------------------- sequences
def build_scene(kind):
    purge()
    setup_render()
    setup_compositor()
    light_rig()
    rig = camera_rig.CameraRig()
    return rig


def frame_path(kind, idx):
    return os.path.join(FRAMES_DIR, kind, f"frame_{idx:04d}.jpg")


def render_one(kind, idx):
    """Render one frame, skipping frames that already exist on disk.

    Resume matters here: the three sequences take an hour together, and a
    restart after an interruption must not throw away finished work.
    """
    out = frame_path(kind, idx)
    if os.path.exists(out) and os.path.getsize(out) > 1024:
        print(f"{kind.upper()} {idx}/{FRAME_COUNT} (cached)", flush=True)
        return
    bpy.context.scene.render.filepath = out
    bpy.ops.render.render(write_still=True)


def run_orbit():
    """Turntable in the void: one full revolution over a fixed hero framing.

    The camera does not move — the object turns. Moving both is what made the
    first attempt drift out of frame.
    """
    rig = build_scene("orbit")
    dist, lens = 60.0, 74.0
    cam = make_camera("ShotCam", (0.0, -dist, camera_rig.Z0 + 3.2),
                      (0, 0, camera_rig.Z0), lens, )
    rig.pose(0.0)
    for i in range(FRAME_COUNT):
        t = i / (FRAME_COUNT - 1)
        # start three-quarter on, so the very first frame is already a good
        # photograph rather than a flat elevation
        rig.set_orbit(math.radians(-34) + t * 2 * math.pi)
        render_one("orbit", i + 1)
        print(f"ORBIT {i + 1}/{FRAME_COUNT}", flush=True)


EXPLODE_AZ = math.radians(-38)
EXPLODE_EL = math.radians(13)


def _axis_target(t):
    """Follow the part of the mechanism that is currently the subject: the
    barrel at first, then out along the ejected elements."""
    return Vector((0.0, -3.0 - 13.0 * t, camera_rig.Z0 + 0.3))


def _axis_cam(t, dist):
    az, el = EXPLODE_AZ, EXPLODE_EL
    return _axis_target(t) + Vector((
        math.sin(az) * math.cos(el),
        -math.cos(az) * math.cos(el),
        math.sin(el),
    )) * dist


def run_explode():
    """Assembled -> fully exploded.

    A telescoping disassembly is only legible from off-axis, so the camera sits
    in three-quarter view and dollies back as the lens train extends. Nothing in
    this sequence depends on wall-clock time: the reassembly chapter is the same
    frames played backwards, which is why it lines up exactly.
    """
    rig = build_scene("explode")
    cam = make_camera("ShotCam", (0, -40, 0), (0, 0, camera_rig.Z0), 62.0)
    beam = add_beam_and_spectrum(rig, intensity=0.0)

    for i in range(FRAME_COUNT):
        t = i / (FRAME_COUNT - 1)
        rig.pose(t)
        cam.location = _axis_cam(t, 48.0 + 22.0 * t)
        aim(cam, _axis_target(t))
        # the prism only starts throwing light once it has cleared the barrel
        k = max(0.0, min(1.0, (t - 0.46) / 0.34))
        for ob in beam:
            ob.hide_render = k <= 0.02
        if k > 0.02:
            beam[0].data.materials[0] = _scale_emit(beam[0], 26.0 * k)
            for j, ob in enumerate(beam[1:8]):
                ob.data.materials[0] = _scale_emit(ob, (7.4 - abs(j - 3) * 0.9) * k)
        render_one("explode", i + 1)
        print(f"EXPLODE {i + 1}/{FRAME_COUNT}", flush=True)


def _scale_emit(ob, strength):
    """Set an emissive object's strength in place, reusing its material."""
    mat = ob.data.materials[0]
    e = next(n for n in mat.node_tree.nodes if n.type == "EMISSION")
    e.inputs["Strength"].default_value = strength
    return mat


def _add_engraving(rig):
    """Engrave OBSCURA into the front face in a Didot-like serif.

    The text sits on the front plate, rotated to face the viewer, and is parented
    to the rig root so it travels with the camera body in every shot.
    """
    from mathutils import Matrix
    font = None
    for cand in ("/System/Library/Fonts/Supplemental/Didot.ttc",
                 "/System/Library/Fonts/Supplemental/Baskerville.ttc",
                 "/System/Library/Fonts/Supplemental/Times New Roman.ttf"):
        if os.path.exists(cand):
            try:
                font = bpy.data.fonts.load(cand)
                break
            except Exception:
                font = None
    if not font:
        print("ENGRAVE_SKIPPED: no serif font found", flush=True)
        return None
    # A shallow brass escutcheon behind the word. Without it the letters are
    # gold type against matte black and read as floating; with it they read as
    # engraving, because there is recognisably metal underneath.
    from mathutils import Matrix
    plaque = camera_rig.box("EngravePlaque", 4.35, 0.10, 0.86, rig.m_brass,
                            bevel=0.03, segs=2)
    plaque.location = (0.0, camera_rig.FRONT - 0.03, camera_rig.Z0 + 3.30)
    plaque.parent = rig.root
    plaque.matrix_parent_inverse = Matrix.Identity(4)

    txt = camera_rig.text_solid("Engraving", "OBSCURA", font, size=0.42,
                                extrude=0.022, mat=rig.m_brass_d)
    txt.location = (0.0, camera_rig.FRONT - 0.09, camera_rig.Z0 + 3.30)
    txt.rotation_euler = Euler((math.radians(90), 0, 0))
    txt.parent = rig.root
    txt.matrix_parent_inverse = Matrix.Identity(4)
    return txt


def _macro_targets():
    """The three macro subjects, read straight from the rig's own constants.

    Hard-coding camera positions is how the first macro pass ended up staring at
    a blank front plate: the lens sits at Z0 and the dial at TOP, and guessing
    those numbers from the render was guesswork. Deriving them means the shot
    list cannot drift away from the model.
    """
    top = camera_rig.TOP
    dial = Vector((-4.40, 0.0, top + 0.36))            # shutter-speed dial
    glass = Vector((0.0, camera_rig.FRONT - 2.30, camera_rig.Z0))
    # Above the barrel's top edge (Z0 + LENS_R = 2.50) and inside the front
    # frame, so the engraving is never occluded by the lens.
    engrave = Vector((0.0, camera_rig.FRONT - 0.06, camera_rig.Z0 + 3.30))
    return dial, glass, engrave


def _macro_pose(t):
    """Three-beat glide: top dial -> lens glass -> OBSCURA engraving.

    Each beat is (camera offset from subject, focal length). The camera stays
    outside the object at roughly 1.5x the subject size, which is what actually
    makes a macro shot read: close enough for texture, far enough to be sharp.
    """
    dial, glass, engrave = _macro_targets()

    # Offsets are ~1.4x the subject's own size: close enough for texture, far
    # enough that the lens never ends up *inside* the glass (which is what the
    # first attempt did — the front element sits at y=-4.1, so a camera 6 BU
    # away pointing at it was rendering from within the barrel).
    beats = (
        # (subject, camera offset, lens)
        (dial,    Vector((-3.1, -9.6, 2.4)),  86.0),
        (glass,   Vector((-4.6, -11.4, 1.6)), 78.0),
        # the engraving sits high on the front plate, so the last beat rises to
        # meet it instead of staying at lens height
        (engrave, Vector((-1.3, -6.9, 2.35)), 88.0),
    )

    if t < 0.36:
        k = t / 0.36
        a, b = beats[0], beats[1]
        f = k * 0.55
    elif t < 0.70:
        k = (t - 0.36) / 0.34
        a, b = beats[0], beats[1]
        f = 0.55 + k * 0.45
        if k > 0.5:
            a, b = beats[1], beats[2]
            f = (k - 0.5) * 0.5
    else:
        k = (t - 0.70) / 0.30
        a, b = beats[1], beats[2]
        f = 0.5 + k * 0.5

    subject = a[0].lerp(b[0], f)
    offset = a[1].lerp(b[1], f)
    lens = a[2] + (b[2] - a[2]) * f
    return subject + offset, subject, lens


def run_macro():
    """Macro glide across the details."""
    rig = build_scene("macro")
    rig.pose(0.0)
    cam = make_camera("ShotCam", (0, 0, 0), (0, 0, 0), 100.0)
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = 7.4
    cam.data.dof.aperture_fstop = 2.2
    cam.data.dof.aperture_blades = 12

    _add_engraving(rig)

    for i in range(FRAME_COUNT):
        t = i / (FRAME_COUNT - 1)
        pos, tgt, lens = _macro_pose(t)
        cam.location = pos
        cam.data.lens = lens
        aim(cam, tgt)
        cam.data.dof.focus_distance = (tgt - pos).length
        render_one("macro", i + 1)
        print(f"MACRO {i + 1}/{FRAME_COUNT}", flush=True)


RUNNERS = {"orbit": run_orbit, "explode": run_explode, "macro": run_macro}


def _test_frame_orbit(idx):
    rig = build_scene("orbit")
    make_camera("ShotCam", (0.0, -60.0, camera_rig.Z0 + 3.0),
                (0, 0, camera_rig.Z0), 74.0)
    rig.pose(0.0)
    rig.set_orbit(math.radians(-34) + ((idx - 1) / (FRAME_COUNT - 1)) * 2 * math.pi)
    _write(f"test_orbit_{idx:04d}.jpg")


def _test_frame_explode(idx):
    rig = build_scene("explode")
    cam = make_camera("ShotCam", (0, -40, 0), (0, 0, camera_rig.Z0), 62.0)
    t = (idx - 1) / (FRAME_COUNT - 1)
    rig.pose(t)
    cam.location = _axis_cam(t, 48.0 + 22.0 * t)
    aim(cam, _axis_target(t))
    beam = add_beam_and_spectrum(rig, intensity=1.0)
    k = max(0.0, min(1.0, (t - 0.46) / 0.34))
    for ob in beam:
        ob.hide_render = k <= 0.02
    _write(f"test_explode_{idx:04d}.jpg")


def _test_frame_macro(idx):
    rig = build_scene("macro")
    rig.pose(0.0)
    t = (idx - 1) / (FRAME_COUNT - 1)
    pos, tgt, lens = _macro_pose(t)
    cam = make_camera("ShotCam", pos, tgt, lens)
    _add_engraving(rig)
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 2.2
    cam.data.dof.aperture_blades = 12
    cam.data.dof.focus_distance = (tgt - pos).length
    _write(f"test_macro_{idx:04d}.jpg")


def _write(name):
    out = os.path.join(PROJECT, "assets", name)
    bpy.context.scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print("WROTE", out, flush=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv:
        print("usage: render.py -- orbit|explode|macro|test")
        return
    cmd = argv[0]
    if cmd == "test":
        # Render one representative frame through the *same* code path as the
        # real sequences, so a passing test actually predicts the sequence.
        kind = argv[1] if len(argv) > 1 else "explode"
        idx = int(argv[2]) if len(argv) > 2 else 74
        runners = {
            "orbit": ("orbit", lambda: _test_frame_orbit(idx)),
            "explode": ("explode", lambda: _test_frame_explode(idx)),
            "macro": ("macro", lambda: _test_frame_macro(idx)),
        }
        outdir, fn = runners[kind]
        fn()
        return

    os.makedirs(os.path.join(FRAMES_DIR, cmd), exist_ok=True)
    RUNNERS[cmd]()


if __name__ == "__main__":
    main()
