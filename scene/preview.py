"""Fast framing/lighting preview: low-res, low-sample, stills only.

    Blender -b --python preview.py -- <shot> <t> [lens] [dist] [key_energy]

`shot` is one of hero | explode | macro. Writes assets/prev_<shot>_<t>.jpg at
720x405 with 16 samples, so a framing decision takes seconds instead of minutes.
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
import render as R  # noqa: E402

R.WIDTH, R.HEIGHT = 720, 405
R.SAMPLES = 20


def parse():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    shot = a[0] if a else "hero"
    t = float(a[1]) if len(a) > 1 else 0.0
    lens = float(a[2]) if len(a) > 2 else 0.0
    dist = float(a[3]) if len(a) > 3 else 0.0
    key = float(a[4]) if len(a) > 4 else 0.0
    return shot, t, lens, dist, key


def main():
    shot, t, lens, dist, key = parse()
    R.purge()
    R.setup_render()
    R.setup_compositor()
    R.light_rig()
    if key:
        bpy.data.lights["KeyTop"].energy = key

    rig = camera_rig.CameraRig()

    # Distances come from sensor maths, not from eyeballing the viewport:
    # the body is ~11 BU tall and the exploded cloud ~17 BU, so the framing
    # distance for a given focal length is fixed rather than guessed.
    defaults = {
        "hero": (68.0, 66.0, (0, 0, camera_rig.Z0), 0.0),
        "explode": (58.0, 44.0, (0, 0, camera_rig.Z0), 1.0),
        "macro": (105.0, 11.0, (-2.4, -1.9, 3.6), 0.0),
    }
    d_lens, d_dist, target, d_t = defaults[shot]
    lens = lens or d_lens
    dist = dist or d_dist
    if shot != "macro":
        t = max(t, d_t) if t else d_t

    if shot == "explode":
        # three-quarter view along the optical axis: the only angle where a
        # telescoping disassembly reads as depth instead of as overlapping discs
        az, el = math.radians(-38), math.radians(13)
        tgt = Vector((0.0, -5.5, camera_rig.Z0 + 0.4))
        cam = R.make_camera(
            "PreviewCam",
            tgt + Vector((math.sin(az) * math.cos(el),
                          -math.cos(az) * math.cos(el),
                          math.sin(el))) * dist,
            tgt, lens,
        )
    else:
        cam = R.make_camera("PreviewCam", (0, -dist, target[2] + dist * 0.10), target, lens)

    if shot == "hero":
        rig.pose(0.0)
        rig.set_orbit(math.radians(28))
    elif shot == "explode":
        rig.pose(t)
        rig.set_orbit(math.radians(-16) * t)
        R.add_beam_and_spectrum(rig)
    else:
        rig.pose(0.0)
        font = None
        for cand in ("/System/Library/Fonts/Supplemental/Didot.ttc",):
            if os.path.exists(cand):
                try:
                    font = bpy.data.fonts.load(cand)
                    break
                except Exception:
                    font = None
        if font:
            txt = camera_rig.text_solid("Engraving", "OBSCURA", font, size=1.05,
                                        extrude=0.045, mat=rig.m_brass_d)
            txt.location = (-3.35, camera_rig.FRONT - 0.02, camera_rig.Z0 + 1.72)
            txt.rotation_euler = Euler((math.radians(90), 0, math.radians(90)))
            txt.parent = rig.root
            from mathutils import Matrix
            txt.matrix_parent_inverse = Matrix.Identity(4)

    out = os.path.join(PROJECT, "assets", f"prev_{shot}_{int(t * 100):03d}.jpg")
    bpy.context.scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print("PREVIEW", out)


main()
