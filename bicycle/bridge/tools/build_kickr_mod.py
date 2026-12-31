#!/usr/bin/env python3
"""
Procedural DIGM v2 mesh generator, 1280x720 Forward Station thumbnail builder,
and Format 2 validator for `/mod` (Kickr Core 2 Smart Trainer Buggy).

Writes ONLY valid Dirt Town Format 2 asset files into `/mod`:
  - mod/kickr_buggy.mesh
  - mod/kickr_trainer_buggy.jpg
and verifies every TOML reference, hull clearance, wheel pivot, and CCW triangle normal.
"""

import math
import pathlib
import struct
import tomllib

MAT_GLASS = 5
MAT_EMISSIVE = 6
MAT_OPAQUE = 10

# Wahoo KICKR cyan / charcoal / high-vis palette (RGBA8)
COL_WAHOO_CYAN = (0, 178, 235, 255)
COL_WAHOO_DARK = (24, 28, 34, 255)
COL_FRAME_STEEL = (44, 49, 58, 255)
COL_FLYWHEEL = (176, 184, 196, 255)
COL_SEAT = (32, 35, 40, 255)
COL_TIRE = (28, 31, 35, 255)
COL_RIM = (0, 155, 210, 255)
COL_HEADLAMP = (255, 250, 232, 255)
COL_TAIL_RED = (235, 28, 24, 255)
COL_EXHAUST = (82, 86, 92, 255)
COL_DASH_BG = (16, 20, 26, 255)
COL_NEEDLE = (255, 196, 24, 255)
BAR_COLORS = [
    (46, 204, 113, 255),
    (88, 214, 141, 255),
    (241, 196, 15, 255),
    (243, 156, 18, 255),
    (231, 76, 60, 255),
]


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_norm(a):
    l = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    return (0.0, 1.0, 0.0) if l < 1e-12 else (a[0] / l, a[1] / l, a[2] / l)


class PartBuilder:
    def __init__(self, name, parent=-1, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0, 1.0)):
        self.name = name
        self.parent = parent
        self.pos = pos
        self.rot = rot
        self.buckets = {}

    def add_tri(self, p0, p1, p2, col, mat=MAT_OPAQUE, desired_n=None):
        fn = v_cross(v_sub(p1, p0), v_sub(p2, p0))
        if v_dot(fn, fn) < 1e-16:
            return
        fn = v_norm(fn)
        if desired_n is not None and v_dot(fn, desired_n) < 0.0:
            p1, p2 = p2, p1
            fn = (-fn[0], -fn[1], -fn[2])
        verts, idxs = self.buckets.setdefault(mat, ([], []))
        base = len(verts)
        r, g, b, a = col
        for p in (p0, p1, p2):
            verts.append((p[0], p[1], p[2], fn[0], fn[1], fn[2], r, g, b, a))
        idxs.extend((base, base + 1, base + 2))

    def add_quad(self, p0, p1, p2, p3, col, mat=MAT_OPAQUE, desired_n=None):
        self.add_tri(p0, p1, p2, col, mat=mat, desired_n=desired_n)
        self.add_tri(p0, p2, p3, col, mat=mat, desired_n=desired_n)

    def add_box(self, x0, x1, y0, y1, z0, z1, col, mat=MAT_OPAQUE, faces="all"):
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        if z0 > z1:
            z0, z1 = z1, z0
        all_f = faces == "all"
        if all_f or "+x" in faces:
            self.add_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), col, mat, (1, 0, 0))
        if all_f or "-x" in faces:
            self.add_quad((x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (x0, y0, z0), col, mat, (-1, 0, 0))
        if all_f or "+y" in faces:
            self.add_quad((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), col, mat, (0, 1, 0))
        if all_f or "-y" in faces:
            self.add_quad((x0, y0, z1), (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), col, mat, (0, -1, 0))
        if all_f or "+z" in faces:
            self.add_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), col, mat, (0, 0, 1))
        if all_f or "-z" in faces:
            self.add_quad((x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), col, mat, (0, 0, -1))

    def add_cylinder_x(self, cx, cy, cz, radius, width, segs, col, mat=MAT_OPAQUE, col_caps=None):
        x0, x1 = cx - width * 0.5, cx + width * 0.5
        cc = col_caps if col_caps is not None else col
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            p00 = (x0, cy + radius * s0, cz + radius * c0)
            p01 = (x0, cy + radius * s1, cz + radius * c1)
            p10 = (x1, cy + radius * s0, cz + radius * c0)
            p11 = (x1, cy + radius * s1, cz + radius * c1)
            mid_n = v_norm((0.0, s0 + s1, c0 + c1))
            self.add_tri(p00, p10, p11, col, mat, desired_n=mid_n)
            self.add_tri(p00, p11, p01, col, mat, desired_n=mid_n)
            self.add_tri((x1, cy, cz), p10, p11, cc, mat, desired_n=(1, 0, 0))
            self.add_tri((x0, cy, cz), p01, p00, cc, mat, desired_n=(-1, 0, 0))


class MeshFileBuilder:
    def __init__(self):
        self.parts = []
        self.part_index = {}

    def add_part(self, name, parent_name=None, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0, 1.0)):
        parent_idx = -1 if parent_name is None else self.part_index[parent_name]
        p = PartBuilder(name, parent=parent_idx, pos=pos, rot=rot)
        self.part_index[name] = len(self.parts)
        self.parts.append(p)
        return p

    def write(self, out_path: pathlib.Path):
        draws, all_verts, all_indices = [], [], []
        for pi, part in enumerate(self.parts):
            for mat in sorted(part.buckets.keys()):
                verts, idxs = part.buckets[mat]
                if not idxs:
                    continue
                draws.append((pi, mat, len(all_indices), len(idxs), len(all_verts)))
                all_verts.extend(verts)
                all_indices.extend(idxs)

        out = bytearray()
        out.extend(struct.pack("<4sIIIII", b"DIGM", 2, len(self.parts), len(draws), len(all_verts), len(all_indices)))
        for p in self.parts:
            nb = p.name.encode("ascii")[:31]
            out.extend(nb + b"\x00" * (32 - len(nb)))
            out.extend(struct.pack("<i7f", p.parent, p.pos[0], p.pos[1], p.pos[2], p.rot[0], p.rot[1], p.rot[2], p.rot[3]))
        for d in draws:
            out.extend(struct.pack("<5I", *d))
        for v in all_verts:
            out.extend(struct.pack("<6f4B", *v))
        for idx in all_indices:
            out.extend(struct.pack("<I", idx))

        out_path.write_bytes(out)
        return len(self.parts), len(draws), len(all_verts), len(all_indices), len(out)


def build_kickr_mesh(out_path: pathlib.Path):
    mb = MeshFileBuilder()

    # 1. Main chassis body (Wahoo Kickr Core 2 themed off-road trail buggy)
    body = mb.add_part("body")
    body.add_box(-0.56, 0.56, 0.38, 0.66, -1.35, 1.45, COL_WAHOO_DARK)
    # Wahoo cyan side pods & hood
    body.add_box(-0.60, -0.44, 0.56, 0.84, -0.95, 1.15, COL_WAHOO_CYAN)
    body.add_box(0.44, 0.60, 0.56, 0.84, -0.95, 1.15, COL_WAHOO_CYAN)
    body.add_box(-0.46, 0.46, 0.66, 0.94, 0.65, 1.54, COL_WAHOO_CYAN)
    # Front & rear tubular bumpers
    body.add_box(-0.52, 0.52, 0.54, 0.70, 1.45, 1.62, COL_FRAME_STEEL)
    body.add_box(-0.54, 0.54, 0.56, 0.72, -1.60, -1.35, COL_FRAME_STEEL)
    # Rollcage pillars + roof bar
    for sx in (-0.48, 0.48):
        body.add_box(sx - 0.03, sx + 0.03, 0.84, 1.72, 0.52, 0.58, COL_FRAME_STEEL)
        body.add_box(sx - 0.03, sx + 0.03, 0.84, 1.72, -0.78, -0.72, COL_FRAME_STEEL)
        body.add_box(sx - 0.03, sx + 0.03, 1.68, 1.74, -0.78, 0.58, COL_FRAME_STEEL)
    body.add_box(-0.50, 0.50, 1.70, 1.75, -0.76, 0.56, COL_WAHOO_DARK)
    # Iconic rear-mounted Wahoo Kickr Core 2 chrome flywheel & A-frame legs
    body.add_cylinder_x(0.0, 0.96, -1.18, 0.24, 0.16, 20, COL_FLYWHEEL, col_caps=COL_WAHOO_DARK)
    body.add_box(-0.36, 0.36, 0.72, 0.82, -1.36, -0.96, COL_WAHOO_CYAN)
    # Handlebar dashboard console housing
    body.add_box(-0.24, 0.24, 1.12, 1.28, 0.56, 0.72, COL_DASH_BG)

    # 2. Internal non-colliding gravity inclinometer pendulum part (`pitch_bob`)
    bob = mb.add_part("pitch_bob", pos=(0.0, 0.80, 0.0))
    bob.add_box(-0.02, 0.02, -0.26, -0.22, -0.02, 0.02, COL_FLYWHEEL)

    # 3. Four road wheels matching `kickr_buggy.toml` axles: track=1.42 (±0.71), y=0.44, z=±1.18
    wheel_specs = [
        ("wheel_fl", (0.71, 0.44, 1.18)),
        ("wheel_fr", (-0.71, 0.44, 1.18)),
        ("wheel_rl", (0.71, 0.44, -1.18)),
        ("wheel_rr", (-0.71, 0.44, -1.18)),
    ]
    for wname, wpos in wheel_specs:
        wp = mb.add_part(wname, pos=wpos)
        wp.add_cylinder_x(0.0, 0.0, 0.0, 0.38, 0.25, 20, COL_TIRE, col_caps=COL_TIRE)
        wp.add_cylinder_x(0.0, 0.0, 0.0, 0.22, 0.256, 16, COL_RIM, col_caps=COL_WAHOO_DARK)

    # 4. Center rider seat (`seat`)
    seat = mb.add_part("seat", "body", pos=(0.0, 0.68, -0.08))
    seat.add_box(-0.24, 0.24, 0.0, 0.12, -0.22, 0.24, COL_SEAT)
    seat.add_box(-0.23, 0.23, 0.12, 0.68, -0.26, -0.14, COL_SEAT)

    # 5. Lamps & exhaust parts
    hl_l = mb.add_part("headlamp_left", "body")
    hl_l.add_box(0.30, 0.42, 0.88, 0.96, 1.52, 1.57, COL_HEADLAMP, MAT_EMISSIVE)
    hl_r = mb.add_part("headlamp_right", "body")
    hl_r.add_box(-0.42, -0.30, 0.88, 0.96, 1.52, 1.57, COL_HEADLAMP, MAT_EMISSIVE)

    rl_l = mb.add_part("rear_lamp_left", "body")
    rl_l.add_box(0.32, 0.44, 0.88, 0.95, -1.57, -1.52, COL_TAIL_RED, MAT_EMISSIVE)
    rl_r = mb.add_part("rear_lamp_right", "body")
    rl_r.add_box(-0.44, -0.32, 0.88, 0.95, -1.57, -1.52, COL_TAIL_RED, MAT_EMISSIVE)

    exh = mb.add_part("rear_exhaust", "body")
    exh.add_box(-0.32, -0.24, 0.60, 0.68, -1.60, -1.42, COL_EXHAUST)

    # 6. Steering handlebar / rim (`rim`, `rim_axis`, `rim_grip_l`, `rim_grip_r`)
    rim = mb.add_part("rim", pos=(0.0, 1.22, 0.48))
    rim.add_box(-0.26, 0.26, -0.02, 0.02, -0.02, 0.02, COL_FRAME_STEEL)
    rim.add_box(-0.32, -0.24, -0.025, 0.025, -0.04, 0.04, COL_WAHOO_CYAN)
    rim.add_box(0.24, 0.32, -0.025, 0.025, -0.04, 0.04, COL_WAHOO_CYAN)
    rim.add_box(-0.025, 0.025, -0.30, 0.0, -0.02, 0.14, COL_FRAME_STEEL)
    mb.add_part("rim_axis", "rim", pos=(0.0, -0.04, 0.09))
    mb.add_part("rim_grip_l", "rim", pos=(0.28, 0.01, 0.0))
    mb.add_part("rim_grip_r", "rim", pos=(-0.28, 0.01, 0.0))

    # 7. 3D Lit Handlebar Telemetry Bars (`hud_bar_0`..`hud_bar_4`) + Inclinometer Needle (`hud_needle`)
    # Turning by 180 deg around +X flips the front-facing lit quad into the dark console housing!
    for i in range(5):
        bx = 0.12 - i * 0.045
        bpart = mb.add_part(f"hud_bar_{i}", "body", pos=(bx, 1.22, 0.56))
        # Front lit face sits at z = -0.005 (facing driver at -Z); rotating 180 deg swings it inside +Z!
        bpart.add_box(-0.016, 0.016, 0.005, 0.045, -0.012, -0.002, BAR_COLORS[i], MAT_EMISSIVE, faces="-z")
        mb.add_part(f"hud_bar_{i}_axis", f"hud_bar_{i}", pos=(0.03, 0.0, 0.0))

    needle = mb.add_part("hud_needle", "body", pos=(-0.15, 1.20, 0.555))
    needle.add_box(-0.005, 0.005, 0.0, 0.055, -0.006, 0.002, COL_NEEDLE, MAT_EMISSIVE)
    mb.add_part("hud_needle_axis", "hud_needle", pos=(0.0, 0.0, -0.03))

    return mb.write(out_path)


def build_thumbnail(jpg_path: pathlib.Path):
    from PIL import Image, ImageDraw

    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (15, 22, 32))
    draw = ImageDraw.Draw(img)

    # Sky/horizon gradient + dirt trail bands
    for y in range(h):
        if y < 430:
            t = y / 430.0
            r = int(14 + 24 * t)
            g = int(26 + 52 * t)
            b = int(44 + 78 * t)
        else:
            t = (y - 430) / (h - 430)
            r = int(78 - 28 * t)
            g = int(58 - 22 * t)
            b = int(40 - 16 * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Stylized uphill dirt ramp & Kickr buggy silhouette
    draw.polygon([(0, 620), (1280, 390), (1280, 720), (0, 720)], fill=(92, 66, 44))
    draw.line([(0, 620), (1280, 390)], fill=(0, 178, 235), width=6)

    # Buggy chassis + wheels + flywheel emblem
    cx, cy = 640, 455
    draw.rounded_rectangle([cx - 190, cy - 85, cx + 190, cy + 15], radius=18, fill=(24, 28, 34), outline=(0, 178, 235), width=5)
    draw.polygon([(cx - 110, cy - 85), (cx - 75, cy - 175), (cx + 85, cy - 175), (cx + 125, cy - 85)], outline=(64, 74, 88), width=8)
    for wx in (cx - 135, cx + 135):
        draw.ellipse([wx - 58, cy - 12, wx + 58, cy + 104], fill=(26, 29, 34), outline=(12, 14, 18), width=4)
        draw.ellipse([wx - 30, cy + 16, wx + 30, cy + 76], fill=(0, 178, 235))
    # Flywheel disc on rear
    draw.ellipse([cx - 235, cy - 95, cx - 165, cy - 25], fill=(192, 200, 212), outline=(0, 178, 235), width=4)

    # HUD banner badge
    draw.rounded_rectangle([48, 42, 760, 158], radius=14, fill=(14, 18, 24), outline=(0, 178, 235), width=3)
    draw.text((76, 64), "WAHOO KICKR CORE 2  x  DIRT TOWN", fill=(0, 198, 255))
    draw.text((76, 98), "TWO-WAY SMART TRAINER BRIDGE & TRAIL BUGGY (FORMAT 2 + EXTENDED LUAU)", fill=(220, 230, 242))
    draw.text((76, 126), "LIVE WATTS / CADENCE -> THROTTLE   |   TERRAIN SLOPE & MUD -> KICKR GRADE", fill=(140, 215, 170))

    img.save(jpg_path, "JPEG", quality=92)


def validate_mod_dir(mod_dir: pathlib.Path):
    mod_toml = tomllib.loads((mod_dir / "mod.toml").read_text(encoding="utf-8"))
    veh_toml = tomllib.loads((mod_dir / "kickr_buggy.toml").read_text(encoding="utf-8"))
    rig_toml = tomllib.loads((mod_dir / "kickr_buggy_rig.toml").read_text(encoding="utf-8"))

    assert mod_toml["format"] == 2
    for sk, sv in veh_toml.get("scripts", {}).items():
        assert (mod_dir / sv).exists(), f"Missing script {sk} = {sv}"

    for bdef in veh_toml.get("body", []):
        if bdef.get("hull") is True and len(bdef.get("shape", [])) > 1:
            s0 = bdef["shape"][0]
            base_bot = s0["at"][1] - s0["box"][1]
            rise = bdef.get("nose", {}).get("rise", 0.0)
            min_other = base_bot + rise + 0.01
            for idx_s, sh in enumerate(bdef["shape"][1:], start=1):
                bot = sh["at"][1] - sh["box"][1]
                assert bot >= min_other - 1e-6, f"Box {idx_s} bottom {bot} < {min_other}"

    b = (mod_dir / veh_toml["model"]["file"]).read_bytes()
    magic, ver, n_parts, n_draws, n_verts, n_idx = struct.unpack_from("<4sIIIII", b, 0)
    assert magic == b"DIGM" and ver == 2
    assert len(b) == 24 + n_parts * 64 + n_draws * 20 + n_verts * 28 + n_idx * 4

    off = 24
    parts = {}
    part_list = []
    for i in range(n_parts):
        nm = b[off : off + 32].split(b"\x00", 1)[0].decode("ascii")
        parent, tx, ty, tz, rx, ry, rz, rw = struct.unpack_from("<i7f", b, off + 32)
        assert -1 <= parent < n_parts
        parts[nm] = (i, parent, (tx, ty, tz), (rx, ry, rz, rw))
        part_list.append(nm)
        off += 64

    draws = [struct.unpack_from("<5I", b, off + i * 20) for i in range(n_draws)]
    v_off = off + n_draws * 20
    i_off = v_off + n_verts * 28

    for pi, mat, fi, cnt, bv in draws:
        assert mat in (5, 6, 10, 11)
        assert cnt % 3 == 0
        for t in range(0, cnt, 3):
            i0, i1, i2 = struct.unpack_from("<3I", b, i_off + (fi + t) * 4)
            v0 = struct.unpack_from("<6f", b, v_off + (bv + i0) * 28)
            v1 = struct.unpack_from("<6f", b, v_off + (bv + i1) * 28)
            v2 = struct.unpack_from("<6f", b, v_off + (bv + i2) * 28)
            e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
            e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
            c = v_cross(e1, e2)
            n = ((v0[3] + v1[3] + v2[3]) / 3.0, (v0[4] + v1[4] + v2[4]) / 3.0, (v0[5] + v1[5] + v2[5]) / 3.0)
            assert v_dot(c, n) > 0.0, "Inverted triangle winding detected!"

    refs = set()
    for bdef in veh_toml.get("body", []):
        refs.add(bdef["part"])
    for s in veh_toml.get("seat", []):
        refs.add(s["part"])
    for l in veh_toml.get("lamp", []):
        refs.add(l["part"])
    if "exhaust" in veh_toml:
        refs.add(veh_toml["exhaust"]["part"])
    for d in veh_toml.get("driver", []):
        refs.add(d["on"])
        for h in d.get("hands", []):
            refs.add(h["part"])
            refs.add(f"{h['part']}_{h['mark']}")
    for rw in rig_toml.get("road_wheel", []):
        refs.add(rw["part"])
    refs.add("rim_axis")
    for i in range(5):
        refs.add(f"hud_bar_{i}")
        refs.add(f"hud_bar_{i}_axis")
    refs.add("hud_needle")
    refs.add("hud_needle_axis")

    missing = [r for r in sorted(refs) if r not in parts]
    assert not missing, f"Missing mesh parts: {missing}"

    axles = {a["name"]: a for a in veh_toml["axle"]}
    expected_wheels = {
        "wheel_fl": (axles["front_axle"]["track"] / 2, axles["front_axle"]["y"], axles["front_axle"]["z"]),
        "wheel_fr": (-axles["front_axle"]["track"] / 2, axles["front_axle"]["y"], axles["front_axle"]["z"]),
        "wheel_rl": (axles["rear_axle"]["track"] / 2, axles["rear_axle"]["y"], axles["rear_axle"]["z"]),
        "wheel_rr": (-axles["rear_axle"]["track"] / 2, axles["rear_axle"]["y"], axles["rear_axle"]["z"]),
    }
    for wn, exp in expected_wheels.items():
        got = parts[wn][2]
        assert max(abs(a - b) for a, b in zip(got, exp)) < 1e-4, f"Wheel mismatch {wn}: {got} vs {exp}"

    print(f"OK: Validated /mod ({n_parts} parts, {n_draws} draws, {n_idx // 3} tris, 0 winding errors)")


if __name__ == "__main__":
    repo_root = pathlib.Path(__file__).resolve().parent.parent.parent
    mod_dir = repo_root / "mod"
    mesh_out = mod_dir / "kickr_buggy.mesh"
    jpg_out = mod_dir / "kickr_trainer_buggy.jpg"
    stats = build_kickr_mesh(mesh_out)
    print(f"Wrote {mesh_out} (parts={stats[0]}, draws={stats[1]}, verts={stats[2]}, tris={stats[3] // 3}, bytes={stats[4]:,})")
    build_thumbnail(jpg_out)
    print(f"Wrote {jpg_out} ({jpg_out.stat().st_size:,} bytes)")
    validate_mod_dir(mod_dir)
