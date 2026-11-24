"""OBSCURA MK I — shared geometry library.

One canonical, fully-disassemblable mechanical camera. Every part knows two
transforms: `home` (assembled) and `explode` (suspended in the void). All three
render passes read from this same library, so scrubbing the explode sequence
backwards is a pixel-exact reassembly.
"""

import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

# ---------------------------------------------------------------- dimensions
# 1 BU = 10 mm. Body spans X/Z; the lens points at -Y, so the camera faces the
# viewer who stands at -Y.
BODY_W, BODY_H, BODY_D = 14.0, 9.4, 3.6
FRONT = -BODY_D / 2
TOP = BODY_H / 2
Z0 = -0.55                       # optical axis height
MOUNT_R = 3.30

BRASS = (0.76, 0.575, 0.30)
BRASS_DARK = (0.34, 0.245, 0.115)
BLACK = (0.022, 0.021, 0.0195)
STEEL = (0.44, 0.44, 0.46)


# ---------------------------------------------------------------- materials
def _mat(name):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
    return m


def mat_brass(name="Brass", rough=0.30, dark=False):
    m = _mat(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*(BRASS_DARK if dark else BRASS), 1)
    b.inputs["Metallic"].default_value = 1.0
    b.inputs["Roughness"].default_value = rough
    return m


def mat_black(name="MatteBlack", rough=0.40):
    """Matte black over brass: partly metallic, slight coat, micro-grain."""
    m = _mat(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*BLACK, 1)
    b.inputs["Metallic"].default_value = 0.68
    b.inputs["Roughness"].default_value = rough
    b.inputs["Coat Weight"].default_value = 0.26
    b.inputs["Coat Roughness"].default_value = 0.30
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.location = (-620, -260)
    tex.inputs["Scale"].default_value = 320.0
    tex.inputs["Detail"].default_value = 8.0
    tex.inputs["Roughness"].default_value = 0.68
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-360, -260)
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.006
    nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def mat_steel(name="Steel", rough=0.24):
    m = _mat(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*STEEL, 1)
    b.inputs["Metallic"].default_value = 1.0
    b.inputs["Roughness"].default_value = rough
    return m


def mat_glass(name="Glass", ior=1.68, disp=0.0):
    """Real transmissive glass. `disp` > 0 enables wavelength dispersion, so the
    prism physically separates white light into a spectrum."""
    m = _mat(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.955, 0.97, 0.98, 1)
    b.inputs["Metallic"].default_value = 0.0
    b.inputs["Roughness"].default_value = 0.012
    b.inputs["IOR"].default_value = ior
    b.inputs["Transmission Weight"].default_value = 1.0
    if "Transmission Dispersion Scale" in b.inputs:
        b.inputs["Transmission Dispersion Scale"].default_value = disp
    return m


def mat_emit(name, color, strength):
    m = _mat(name)
    nt = m.node_tree
    # Removing nodes invalidates Python references to them, so the output node is
    # resolved *after* the sweep, never before.
    for n in list(nt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(n)
    for link in list(nt.links):
        nt.links.remove(link)
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*color, 1)
    e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs["Emission"], out.inputs[0])
    return m


# ---------------------------------------------------------------- primitives
def _finish(name, bm, mat, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if mat:
        ob.data.materials.append(mat)
    return ob


def cylinder(name, r, h, segs=64, mat=None, r2=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r, radius2=r if r2 is None else r2, depth=h)
    return _finish(name, bm, mat)


def ring(name, r_out, r_in, h, segs=96, mat=None):
    """Annulus — lens barrel, bezel, mount."""
    bm = bmesh.new()
    lo, hi = [], []
    for i in range(segs):
        a = 2 * math.pi * i / segs
        c, s = math.cos(a), math.sin(a)
        lo.append((bm.verts.new((c * r_out, s * r_out, -h / 2)),
                   bm.verts.new((c * r_in, s * r_in, -h / 2))))
        hi.append((bm.verts.new((c * r_out, s * r_out, h / 2)),
                   bm.verts.new((c * r_in, s * r_in, h / 2))))
    for i in range(segs):
        j = (i + 1) % segs
        o0, i0 = lo[i]
        o1, i1 = lo[j]
        o2, i2 = hi[j]
        o3, i3 = hi[i]
        bm.faces.new((o0, o1, o2, o3))
        bm.faces.new((i3, i2, i1, i0))
        bm.faces.new((o3, o2, i2, i3))
        bm.faces.new((o1, o0, i0, i1))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _finish(name, bm, mat)


def knurl_ring(name, r, r_in, h, flutes=64, amp=0.055, mat=None):
    """A fluted ring: outer radius oscillates so the silhouette reads as
    knurling — which a smooth ring never does at hero distance."""
    segs = flutes * 4
    bm = bmesh.new()
    lo, hi = [], []
    for i in range(segs):
        a = 2 * math.pi * i / segs
        c, s = math.cos(a), math.sin(a)
        ro = r + amp * math.cos(flutes * a)
        lo.append((bm.verts.new((c * ro, s * ro, -h / 2)),
                   bm.verts.new((c * r_in, s * r_in, -h / 2))))
        hi.append((bm.verts.new((c * ro, s * ro, h / 2)),
                   bm.verts.new((c * r_in, s * r_in, h / 2))))
    for i in range(segs):
        j = (i + 1) % segs
        o0, i0 = lo[i]
        o1, i1 = lo[j]
        o2, i2 = hi[j]
        o3, i3 = hi[i]
        bm.faces.new((o0, o1, o2, o3))
        bm.faces.new((i3, i2, i1, i0))
        bm.faces.new((o3, o2, i2, i3))
        bm.faces.new((o1, o0, i0, i1))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    ob = _finish(name, bm, mat)
    ob.data.shade_smooth()
    return ob


def box(name, sx, sy, sz, mat=None, bevel=0.0, segs=3):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    ob = _finish(name, bm, mat, smooth=False)
    if bevel > 0:
        md = ob.modifiers.new("Bevel", "BEVEL")
        md.width = bevel
        md.segments = segs
        md.limit_method = "ANGLE"
        md.angle_limit = math.radians(38)
        md.harden_normals = True
    return ob


def lens_element(name, r, thickness, mat=None, segs=72):
    """Biconvex element: a UV sphere flattened along its optical (Z) axis."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=segs // 2, radius=r)
    for v in bm.verts:
        v.co.z *= thickness
    return _finish(name, bm, mat)


def torus(name, R, r, mat=None, maj=128, minr=14):
    bm = bmesh.new()
    for i in range(maj):
        a = 2 * math.pi * i / maj
        c, s = math.cos(a), math.sin(a)
        for j in range(minr):
            b = 2 * math.pi * j / minr
            rr = R + r * math.cos(b)
            bm.verts.new((rr * c, rr * s, r * math.sin(b)))
    bm.verts.ensure_lookup_table()
    for i in range(maj):
        i2 = (i + 1) % maj
        for j in range(minr):
            j2 = (j + 1) % minr
            bm.faces.new((bm.verts[i * minr + j], bm.verts[i2 * minr + j],
                          bm.verts[i2 * minr + j2], bm.verts[i * minr + j2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _finish(name, bm, mat)


def gear(name, teeth=18, r_root=1.0, depth=0.34, mat=None):
    """Spur gear: alternating root/tip radii swept round the axis, then bored."""
    bm = bmesh.new()
    step = 2 * math.pi / teeth
    pts = []
    for t in range(teeth):
        a = t * step
        for frac, rad in ((0.04, 1.00), (0.30, 1.22), (0.60, 1.22), (0.86, 1.00)):
            ang = a + frac * step
            pts.append((r_root * rad * math.cos(ang), r_root * rad * math.sin(ang)))
    lo = [bm.verts.new((x, y, -depth / 2)) for x, y in pts]
    hi = [bm.verts.new((x, y, depth / 2)) for x, y in pts]
    for i in range(len(pts)):
        j = (i + 1) % len(pts)
        bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
    bm.faces.new(list(reversed(lo)))
    bm.faces.new(hi)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    ob = _finish(name, bm, mat, smooth=False)

    cutter = cylinder(name + "_cutter", r_root * 0.28, depth * 3.0, segs=32)
    md = ob.modifiers.new("Bore", "BOOLEAN")
    md.operation = "DIFFERENCE"
    md.object = cutter
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="Bore")
    bpy.data.objects.remove(cutter, do_unlink=True)
    return ob


def iris_blade(name, mat=None, r=1.0):
    """One aperture blade: a crescent with a hard inner edge."""
    bm = bmesh.new()
    steps = 20
    inner, outer = [], []
    for i in range(steps + 1):
        a = math.radians(16) + math.radians(150) * i / steps
        inner.append((r * 0.42 * math.cos(a), r * 0.42 * math.sin(a)))
        outer.append((r * math.cos(a), r * math.sin(a)))
    poly = inner + outer[::-1]
    lo = [bm.verts.new((x, y, -0.013)) for x, y in poly]
    hi = [bm.verts.new((x, y, 0.013)) for x, y in poly]
    for i in range(len(poly)):
        j = (i + 1) % len(poly)
        bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
    bm.faces.new(list(reversed(lo)))
    bm.faces.new(hi)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _finish(name, bm, mat, smooth=False)


def text_solid(name, body, font, size=1.0, extrude=0.04, mat=None):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.font = font
    cu.size = size
    cu.extrude = extrude
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    if mat:
        ob.data.materials.append(mat)
    return ob


def _suffix_int(name, prefix, default):
    """Name like "Element7" -> 7; anything unexpected falls back to `default`."""
    if not name.startswith(prefix):
        return default
    tail = name[len(prefix):]
    return int(tail) if tail.isdigit() else default


# ---------------------------------------------------------------- the rig
class CameraRig:
    """Owns the root empty, every part, its home and exploded transforms."""

    def __init__(self):
        self.root = bpy.data.objects.new("CAMERA_ROOT", None)
        self.root.empty_display_size = 1.0
        bpy.context.scene.collection.objects.link(self.root)
        self.parts = []
        self._materials()
        self._build()
        self._assign_explosion()
        self.pose(0.0)

    # -- registry ---------------------------------------------------------
    def add(self, ob, loc, rot=(0, 0, 0), group="shell", explode=None):
        ob.location = Vector(loc)
        ob.rotation_euler = Euler(rot)
        ob.parent = self.root
        ob.matrix_parent_inverse = Matrix.Identity(4)
        rec = {"obj": ob, "home_l": Vector(loc), "home_r": Euler(rot),
               "group": group, "explode": Vector(explode or loc),
               "spin": Vector((0, 0, 0))}
        self.parts.append(rec)
        return rec

    def _materials(self):
        self.m_brass = mat_brass()
        self.m_brass_d = mat_brass("BrassDark", rough=0.46, dark=True)
        self.m_black = mat_black()
        self.m_steel = mat_steel()
        self.m_glass = mat_glass("LensGlass", ior=1.68)
        self.m_prism = mat_glass("PrismGlass", ior=1.78, disp=1.0)

    # -- construction -----------------------------------------------------
    def _build(self):
        m_b, m_bd = self.m_brass, self.m_brass_d
        m_k, m_s, m_g = self.m_black, self.m_steel, self.m_glass

        # ── body: slab with top plate, baseplate and a front standard ────
        self.add(box("Body", BODY_W, BODY_D, BODY_H, m_k, bevel=0.26, segs=4),
                 (0, 0, 0), group="shell")
        self.add(box("TopPlate", BODY_W + 0.10, BODY_D - 0.12, 0.30, m_b,
                     bevel=0.05, segs=2), (0, 0, TOP + 0.15), group="shell")
        self.add(box("BasePlate", BODY_W + 0.10, BODY_D - 0.12, 0.26, m_bd,
                     bevel=0.05, segs=2), (0, 0, -TOP - 0.13), group="shell")
        # Four thin brass edge strips, not a plate: a solid standard would cover
        # the whole front face and hide the matte-black body it is meant to trim.
        fs_x, fs_z, fs_t = BODY_W - 1.5, BODY_H - 1.1, 0.34
        for nm, sx, sz, ox, oz in (
            ("FS_Top", fs_x, fs_t, 0, fs_z / 2),
            ("FS_Bottom", fs_x, fs_t, 0, -fs_z / 2),
            ("FS_Left", fs_t, fs_z, -fs_x / 2, 0),
            ("FS_Right", fs_t, fs_z, fs_x / 2, 0),
        ):
            self.add(box(nm, sx, 0.20, sz, m_bd, bevel=0.04, segs=2),
                     (ox, FRONT - 0.09, oz), group="shell")
        self.add(box("BackPlate", BODY_W - 1.3, 0.16, BODY_H - 1.3, m_k,
                     bevel=0.10, segs=3), (0, BODY_D / 2 + 0.06, 0), group="shell")
        # waistline: a brass seam, the one flourish on the shell
        self.add(box("WaistSeam", BODY_W + 0.03, BODY_D + 0.02, 0.10, m_b),
                 (0, 0, -TOP * 0.52), group="shell")

        # ── rangefinder hood ─────────────────────────────────────────────
        self.add(box("Hood", 3.20, 1.35, 1.15, m_k, bevel=0.12, segs=3),
                 (0, 0.20, TOP + 0.88), group="shell")
        self.add(box("HoodGlass", 2.45, 0.20, 0.80, m_g),
                 (0, -0.50, TOP + 0.88), group="glass")

        # ── lens barrel: mount, two knurled rings, bezel ─────────────────
        self.add(ring("Mount", MOUNT_R, MOUNT_R - 0.42, 0.30, mat=m_b),
                 (0, FRONT - 0.26, Z0), (math.pi / 2, 0, 0), group="barrel")
        self.add(cylinder("BarrelTube", MOUNT_R - 0.34, 0.62, mat=m_k),
                 (0, FRONT - 0.72, Z0), (math.pi / 2, 0, 0), group="barrel")
        self.add(knurl_ring("FocusRing", MOUNT_R - 0.16, MOUNT_R - 0.44, 0.58,
                            flutes=78, amp=0.05, mat=m_b),
                 (0, FRONT - 1.32, Z0), (math.pi / 2, 0, 0), group="barrel")
        self.add(cylinder("BarrelMid", MOUNT_R - 0.50, 0.46, mat=m_k),
                 (0, FRONT - 1.84, Z0), (math.pi / 2, 0, 0), group="barrel")
        self.add(knurl_ring("ApertureRing", MOUNT_R - 0.30, MOUNT_R - 0.62, 0.34,
                            flutes=52, amp=0.035, mat=m_b),
                 (0, FRONT - 2.24, Z0), (math.pi / 2, 0, 0), group="barrel")
        self.add(ring("Bezel", MOUNT_R - 0.46, MOUNT_R - 0.96, 0.34, mat=m_b),
                 (0, FRONT - 2.58, Z0), (math.pi / 2, 0, 0), group="barrel")

        # ── nine glass elements stacked in the barrel ────────────────────
        radii = (1.95, 1.74, 1.56, 1.38, 1.24, 1.12, 1.02, 0.93, 0.85)
        y_front = FRONT - 2.52
        for i, r in enumerate(radii):
            y = y_front + i * 0.235
            th = 0.52 if i in (0, 8) else 0.34
            self.add(lens_element(f"Element{i + 1}", r, th, m_g),
                     (0, y, Z0), (math.pi / 2, 0, 0), group="glass")
            if i not in (0, 8):
                self.add(ring(f"Spacer{i + 1}", r + 0.09, r - 0.04, 0.08, mat=m_bd),
                         (0, y + 0.117, Z0), (math.pi / 2, 0, 0), group="barrel")

        # ── iris: twelve blades fanned on a common hub ───────────────────
        y_iris = FRONT - 1.02
        for i in range(12):
            a = 2 * math.pi * i / 12
            hub = bpy.data.objects.new(f"IrisHub{i + 1:02d}", None)
            hub.empty_display_size = 0.15
            bpy.context.scene.collection.objects.link(hub)
            hub.parent = self.root
            hub.matrix_parent_inverse = Matrix.Identity(4)
            hub.location = (0, y_iris, Z0)
            hub.rotation_euler = Euler((0, 0, a))

            blade = iris_blade(f"Blade{i + 1:02d}", m_s, r=1.55)
            blade.parent = hub
            blade.matrix_parent_inverse = Matrix.Identity(4)
            blade.location = (0.44, 0, 0)
            blade.rotation_euler = Euler((math.pi / 2, 0, 0))

            self.parts.append({
                "obj": hub, "home_l": Vector((0, y_iris, Z0)),
                "home_r": Euler((0, 0, a)), "group": "iris",
                "explode": Vector((0, y_iris, Z0)), "spin": Vector((0, 0, 0)),
            })

        # ── prism behind the iris ────────────────────────────────────────
        self.add(cylinder("Prism", 1.02, 1.30, segs=3, mat=self.m_prism),
                 (0, 0.10, Z0), (math.pi / 2, 0, 0), group="prism")

        # ── shutter curtain: five narrow slats ───────────────────────────
        for i in range(5):
            self.add(box(f"Curtain{i + 1}", 3.1, 0.05, 0.42, m_k,
                         bevel=0.01, segs=1),
                     (0.85, FRONT + 0.30, Z0 + 0.92 - i * 0.46), group="shutter")

        # ── gears on the right flank ─────────────────────────────────────
        for i, (rr, teeth) in enumerate(((0.68, 22), (0.48, 16), (0.36, 12))):
            self.add(gear(f"Gear{i + 1}", teeth=teeth, r_root=rr, depth=0.30, mat=m_b),
                     (BODY_W / 2 + 0.22, -0.30 + i * 0.12, Z0 - 2.10 + i * 1.70),
                     group="gears")

        # ── top dials, sitting proud of the top plate ────────────────────
        dials = (("ShutterDial", 0.98, -4.40), ("SpeedDial", 0.74, 4.40))
        for nm, rr, x in dials:
            base_z = TOP + 0.30
            self.add(cylinder(nm, rr, 0.34, mat=m_b),
                     (x, 0, base_z + 0.17), group="dials")
            self.add(ring(nm + "Rim", rr + 0.11, rr + 0.03, 0.26, mat=m_bd),
                     (x, 0, base_z + 0.17), group="dials")
            # engraved tick marks around the rim
            for k in range(16):
                a = 2 * math.pi * k / 16
                self.add(box(f"{nm}Tick{k:02d}", 0.055, 0.16, 0.022, m_bd),
                         (x + math.sin(a) * (rr - 0.16),
                          0 + math.cos(a) * (rr - 0.16),
                          base_z + 0.35),
                         (0, 0, -a), group="dials")
            # index needle
            self.add(box(nm + "Needle", 0.045, rr * 0.62, 0.030, m_bd),
                     (x, rr * 0.34, base_z + 0.35), group="dials")

        # shutter release
        self.add(cylinder("Release", 0.20, 0.26, segs=32, mat=m_b),
                 (BODY_W / 2 - 0.75, 0, TOP + 0.44), group="dials")

        # ── screws ───────────────────────────────────────────────────────
        pts = []
        for i in range(8):
            a = 2 * math.pi * i / 8 + math.pi / 8
            pts.append((math.cos(a) * (MOUNT_R - 0.62), FRONT - 1.60,
                        Z0 + math.sin(a) * (MOUNT_R - 0.62)))
        for i in range(8):
            a = 2 * math.pi * i / 8
            pts.append((math.cos(a) * (BODY_W / 2 - 0.68), FRONT - 0.22,
                        math.sin(a) * (BODY_H / 2 - 0.66)))
        for i, p in enumerate(pts):
            self.add(cylinder(f"Screw{i + 1:02d}", 0.082, 0.12, segs=14, mat=m_s),
                     p, (math.pi / 2, 0, 0), group="screws")

        # ── internal frame rails ─────────────────────────────────────────
        for i, sx in enumerate((-1, 1)):
            self.add(box(f"Rail{i + 1}", 0.16, 1.35, BODY_H * 0.76, m_bd,
                         bevel=0.03, segs=1),
                     (sx * (BODY_W / 2 - 0.85), 0.35, 0), group="frame")

    # -- explosion targets -------------------------------------------------
    # The exploded state is a *telescoping disassembly along real mechanical
    # axes*, not a radial spray of debris. That choice is what makes it read:
    # every part travels along the axis it would actually be disassembled on, so
    # the frame shows a machine being taken apart rather than an explosion.
    #
    # 1 BU = 10 mm. The lens points at -Y, so -Y is "forward, toward the
    # viewer" and +Y is "back into the body".
    EXPLODE = {
        "glass_step": 2.75,      # spacing between consecutive lens elements
        "glass_start": -4.6,     # first element's extra forward travel
        "barrel_step": 2.30,     # ring spacing
        "barrel_swell": 1.34,    # each ring grows as it leaves the barrel
        "iris_spread": 2.45,     # blades open outward radially
        "iris_forward": -3.2,
        "plate_travel": 5.2,     # body plates separate along Y
        "dial_lift": 2.5,        # top dials rise
        "gear_out": 2.9,         # gears swing out on +X
        "shutter_travel": 3.4,
        "screw_out": 1.75,
        "prism_lift": 6.6,
        "prism_forward": -2.4,
    }

    def _layout_members(self, grp):
        return [r for r in self.parts if r["group"] == grp]

    def _assign_explosion(self):
        E = self.EXPLODE

        # ── lens elements: a spaced column marching forward ──────────────
        for i, rec in enumerate(sorted(self._layout_members("glass"),
                                       key=lambda r: _suffix_int(r["obj"].name, "Element", 0))):
            rec["explode"] = rec["home_l"] + Vector((
                0.0,
                E["glass_start"] - i * E["glass_step"],
                0.0,
            ))
            rec["spin"] = Vector((0, 0, math.radians(9) * (1 if i % 2 else -1)))

        # ── barrel rings: leave the barrel along -Y and swell outward ────
        rings = sorted(self._layout_members("barrel"),
                       key=lambda r: -r["home_l"].y)      # front-most first
        for i, rec in enumerate(rings):
            home = rec["home_l"]
            radial = Vector((home.x, 0.0, home.z - Z0))
            swell = radial.normalized() * (E["barrel_swell"] - 1.0) * 5.0 if radial.length > 1e-4 else Vector()
            rec["explode"] = Vector((
                home.x + swell.x,
                home.y - E["barrel_step"] * (i + 1) - 1.2,
                home.z + swell.z,
            ))
            rec["spin"] = Vector((0, 0, 0))

        # ── iris: twelve blades open outward in their own plane ──────────
        for i, rec in enumerate(self._layout_members("iris")):
            a = rec["home_r"].z
            rec["explode"] = rec["home_l"] + Vector((
                math.sin(a) * E["iris_spread"],
                E["iris_forward"],
                math.cos(a) * E["iris_spread"],
            ))
            rec["spin"] = Vector((0, 0, math.radians(38)))

        # ── shell: plates hinge apart along Y ───────────────────────────
        for rec in self._layout_members("shell"):
            home, name = rec["home_l"], rec["obj"].name
            dy = 0.0
            if name in ("BackPlate", "Hood", "HoodGlass"):
                dy = E["plate_travel"]
            elif name in ("TopPlate", "BasePlate", "WaistSeam"):
                dy = E["plate_travel"] * 0.42
            rec["explode"] = Vector((home.x, home.y + dy, home.z))
            rec["spin"] = Vector((0, 0, 0))

        # ── dials: rise on +Z ───────────────────────────────────────────
        for rec in self._layout_members("dials"):
            home = rec["home_l"]
            lift = E["dial_lift"] * (1.0 if "Shutter" in rec["obj"].name else 0.72)
            rec["explode"] = Vector((home.x, home.y, home.z + lift))
            rec["spin"] = Vector((0, 0, math.radians(24)))

        # ── gears: swing out on +X, each further than the last ──────────
        for i, rec in enumerate(sorted(self._layout_members("gears"),
                                       key=lambda r: r["home_l"].z)):
            home = rec["home_l"]
            rec["explode"] = Vector((
                home.x + E["gear_out"] + i * 1.15,
                home.y - i * 0.55,
                home.z,
            ))
            rec["spin"] = Vector((0, 0, math.radians(46) * (i + 1)))

        # ── shutter curtain: fold back into the body ────────────────────
        for rec in self._layout_members("shutter"):
            home = rec["home_l"]
            rec["explode"] = Vector((home.x, home.y + E["shutter_travel"], home.z))
            rec["spin"] = Vector((0, 0, math.radians(-14)))

        # ── screws: back out along their own axis ───────────────────────
        for rec in self._layout_members("screws"):
            home = rec["home_l"]
            radial = Vector((home.x, 0.0, home.z - Z0))
            d = radial.normalized() if radial.length > 1e-4 else Vector((0, 0, 1))
            rec["explode"] = Vector((
                home.x + d.x * E["screw_out"],
                home.y - E["screw_out"] * 0.55,
                home.z + d.z * E["screw_out"],
            ))
            rec["spin"] = Vector((math.radians(70), math.radians(40), 0))

        # ── prism: lifts clear, where it can throw its spectrum ─────────
        for rec in self._layout_members("prism"):
            home = rec["home_l"]
            rec["explode"] = Vector((home.x, home.y + E["prism_forward"],
                                     home.z + E["prism_lift"]))
            rec["spin"] = Vector((math.radians(-14), 0, math.radians(26)))

        # ── frame rails: out sideways ───────────────────────────────────
        for rec in self._layout_members("frame"):
            home = rec["home_l"]
            sx = -1.0 if rec["obj"].name.endswith("1") else 1.0
            rec["explode"] = Vector((home.x + sx * 2.6, home.y + 1.4, home.z))
            rec["spin"] = Vector((0, 0, 0))

    def cloud_extent(self):
        """Half-width and half-height of the exploded cloud, in BU."""
        xs = [abs(r["explode"].x) for r in self.parts]
        zs = [abs(r["explode"].z - Z0) for r in self.parts]
        ys = [r["explode"].y for r in self.parts]
        return max(xs), max(zs), min(ys), max(ys)

    # -- posing ------------------------------------------------------------
    def pose(self, t):
        """t in [0,1]: 0 = assembled, 1 = fully exploded."""
        t = min(max(t, 0.0), 1.0)
        e = t * t * (3 - 2 * t)
        for rec in self.parts:
            ob = rec["obj"]
            ob.location = rec["home_l"].lerp(rec["explode"], e)
            hr, sp = rec["home_r"], rec["spin"]
            ob.rotation_euler = Euler((hr.x + sp.x * e, hr.y + sp.y * e,
                                       hr.z + sp.z * e))

    def set_orbit(self, rad):
        self.root.rotation_euler = Euler((0, 0, rad))

    def reset(self):
        self.pose(0.0)
        self.set_orbit(0.0)
