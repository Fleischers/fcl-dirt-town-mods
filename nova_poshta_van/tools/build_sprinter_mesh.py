#!/usr/bin/env python3
"""
Direct DIGM v2 (.mesh) generator for the modern Ukrainian Nova Poshta courier van
(matched to reference photo: sculpted white courier body, vivid red rounded top/bottom
chevrons, chunky black side protective cladding, exact H-negative-space Nova Poshta
logo + stacked two-line "НОВА / ПОШТА", 12-hole silver steel wheels, plate НОВА 07,
and outward-swinging rear double cargo doors with parcels inside) for Dirt Town Format 2.

Coordinate system:
  +X = Left (driver side, LHD)
  +Y = Up (Y = 0 ground plane)
  +Z = Forward (-X = Right / curbside)
  Triangle winding: Right-handed CCW outward ((e1 x e2) . normal > 0)

Usage:
  python tools/build_sprinter_mesh.py
  -> writes mod/sprinter.mesh
"""

import math
import pathlib
import struct

# Material IDs observed in Dirt Town Format 2 DIGM v2 meshes
MAT_GLASS = 5
MAT_EMISSIVE = 6
MAT_OPAQUE = 10
MAT_MIRROR = 11

# Modern Nova Poshta courier van color palette (matched directly to reference photo)
COL_WHITE = (246, 247, 249, 255)         # Crisp bright gloss white body & roof
COL_WHITE_SHADE = (218, 222, 228, 255)   # Subtle panel crease / recessed groove
COL_NP_RED = (232, 36, 22, 255)          # Vivid modern Nova Poshta red-scarlet (#E82416)
COL_NP_RED_DARK = (196, 26, 16, 255)     # Shaded red edge
COL_CLADDING = (32, 34, 38, 255)         # Matte-black Airbump side cladding & bumpers
COL_CLADDING_TOP = (46, 49, 55, 255)     # Subtle highlight on top bevel of cladding
COL_BLACK_TRIM = (22, 24, 28, 255)       # Grille, window gaskets, mirrors, handles, seams
COL_RUBBER = (28, 30, 34, 255)
COL_CHASSIS = (34, 37, 42, 255)          # Underbody frame, wheelhouse tubs, axles
COL_CHROME = (206, 212, 220, 255)        # Grille accent / headlamp reflector
COL_STEEL_RIM = (194, 200, 206, 255)     # Bright silver 12-hole stamped steel wheels
COL_STEEL_HUB = (42, 45, 50, 255)        # Dark recessed center hub
COL_TIRE = (28, 31, 35, 255)
COL_TIRE_SIDE = (38, 41, 46, 255)
COL_MIRROR = (188, 204, 218, 255)
COL_HEADLAMP = (255, 252, 236, 255)
COL_AMBER = (255, 162, 18, 255)
COL_TAIL_RED = (232, 26, 22, 255)
COL_BACKUP = (242, 246, 255, 255)
COL_EXHAUST = (72, 74, 78, 255)

# Cab & cargo bay interior palette
COL_FLOOR = (46, 50, 54, 255)
COL_CARGO_WALL = (178, 182, 188, 255)
COL_CARGO_CEILING = (216, 219, 224, 255)
COL_DASH = (38, 41, 46, 255)
COL_SEAT_FABRIC = (54, 60, 72, 255)
COL_SEAT_CUSHION = (42, 46, 54, 255)

# Nova Poshta craft cardboard parcels inside cargo bay
COL_BOX_KRAFT = (188, 148, 98, 255)
COL_BOX_KRAFT_ALT = (168, 128, 82, 255)
COL_TAPE_RED = (232, 36, 22, 255)

# Ukrainian license plate ("НОВА 07")
COL_PLATE_WHITE = (244, 246, 250, 255)
COL_PLATE_UA_BLUE = (18, 82, 198, 255)
COL_PLATE_UA_YELLOW = (246, 212, 20, 255)
COL_TEXT_DARK = (22, 24, 28, 255)


# ---------------------------------------------------------------------------
# Vector math helpers
# ---------------------------------------------------------------------------

def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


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
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


# ---------------------------------------------------------------------------
# DIGM v2 Part & Mesh Builder
# ---------------------------------------------------------------------------

class PartBuilder:
    def __init__(self, name, parent=-1, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0, 1.0)):
        self.name = name
        self.parent = parent
        self.pos = pos
        self.rot = rot
        self.buckets = {}

    def _bucket(self, mat):
        if mat not in self.buckets:
            self.buckets[mat] = ([], [])
        return self.buckets[mat]

    def add_tri(self, p0, p1, p2, col, mat=MAT_OPAQUE, n0=None, n1=None, n2=None, desired_n=None):
        e1 = v_sub(p1, p0)
        e2 = v_sub(p2, p0)
        fn = v_cross(e1, e2)
        if v_dot(fn, fn) < 1e-16:
            return
        fn = v_norm(fn)
        if desired_n is not None and v_dot(fn, desired_n) < 0.0:
            p1, p2 = p2, p1
            n1, n2 = n2, n1
            fn = (-fn[0], -fn[1], -fn[2])
        if n0 is None:
            n0 = fn
        if n1 is None:
            n1 = fn
        if n2 is None:
            n2 = fn
        verts, idxs = self._bucket(mat)
        base = len(verts)
        r, g, b, a = col
        verts.append((p0[0], p0[1], p0[2], n0[0], n0[1], n0[2], r, g, b, a))
        verts.append((p1[0], p1[1], p1[2], n1[0], n1[1], n1[2], r, g, b, a))
        verts.append((p2[0], p2[1], p2[2], n2[0], n2[1], n2[2], r, g, b, a))
        idxs.extend((base, base + 1, base + 2))

    def add_quad(self, p0, p1, p2, p3, col, mat=MAT_OPAQUE, desired_n=None, double_sided=False):
        self.add_tri(p0, p1, p2, col, mat=mat, desired_n=desired_n)
        self.add_tri(p0, p2, p3, col, mat=mat, desired_n=desired_n)
        if double_sided:
            inv_n = None if desired_n is None else (-desired_n[0], -desired_n[1], -desired_n[2])
            self.add_tri(p0, p2, p1, col, mat=mat, desired_n=inv_n)
            self.add_tri(p0, p3, p2, col, mat=mat, desired_n=inv_n)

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

    def add_box_center(self, cx, cy, cz, sx, sy, sz, col, mat=MAT_OPAQUE, faces="all"):
        self.add_box(cx - sx * 0.5, cx + sx * 0.5, cy - sy * 0.5, cy + sy * 0.5, cz - sz * 0.5, cz + sz * 0.5, col, mat, faces)

    def add_cylinder_x(self, cx, cy, cz, radius, width, segs, col, mat=MAT_OPAQUE, cap_left=True, cap_right=True, col_caps=None):
        x0 = cx - width * 0.5
        x1 = cx + width * 0.5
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
            n0 = (0.0, s0, c0)
            n1 = (0.0, s1, c1)
            mid_n = v_norm((0.0, s0 + s1, c0 + c1))
            self.add_tri(p00, p10, p11, col, mat, n0=n0, n1=n0, n2=n1, desired_n=mid_n)
            self.add_tri(p00, p11, p01, col, mat, n0=n0, n1=n1, n2=n1, desired_n=mid_n)
            if cap_left:
                self.add_tri((x1, cy, cz), p10, p11, cc, mat, desired_n=(1, 0, 0))
            if cap_right:
                self.add_tri((x0, cy, cz), p01, p00, cc, mat, desired_n=(-1, 0, 0))

    def add_annulus_x(self, x_pos, cy, cz, r_in, r_out, segs, col, mat=MAT_OPAQUE, facing_x=1.0):
        dn = (1.0, 0.0, 0.0) if facing_x > 0 else (-1.0, 0.0, 0.0)
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            pi0 = (x_pos, cy + r_in * s0, cz + r_in * c0)
            pi1 = (x_pos, cy + r_in * s1, cz + r_in * c1)
            po0 = (x_pos, cy + r_out * s0, cz + r_out * c0)
            po1 = (x_pos, cy + r_out * s1, cz + r_out * c1)
            self.add_quad(pi0, po0, po1, pi1, col, mat, desired_n=dn)

    def add_cylinder_z(self, cx, cy, z0, z1, radius, segs, col, mat=MAT_OPAQUE, cap_front=True, cap_back=False, col_front=None):
        if z0 > z1:
            z0, z1 = z1, z0
        cf = col_front if col_front is not None else col
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            p00 = (cx + radius * c0, cy + radius * s0, z0)
            p01 = (cx + radius * c1, cy + radius * s1, z0)
            p10 = (cx + radius * c0, cy + radius * s0, z1)
            p11 = (cx + radius * c1, cy + radius * s1, z1)
            n0 = (c0, s0, 0.0)
            n1 = (c1, s1, 0.0)
            mid_n = v_norm((c0 + c1, s0 + s1, 0.0))
            self.add_tri(p00, p01, p11, col, mat, n0=n0, n1=n1, n2=n1, desired_n=mid_n)
            self.add_tri(p00, p11, p10, col, mat, n0=n0, n1=n1, n2=n0, desired_n=mid_n)
            if cap_front:
                self.add_tri((cx, cy, z1), p10, p11, cf, mat, desired_n=(0, 0, 1))
            if cap_back:
                self.add_tri((cx, cy, z0), p01, p00, cf, mat, desired_n=(0, 0, -1))

    def add_tube(self, pts, radius, segs, col, mat=MAT_OPAQUE, closed=False):
        n_pts = len(pts)
        if n_pts < 2:
            return
        rings = []
        for i in range(n_pts):
            if closed:
                p_prev = pts[(i - 1) % n_pts]
                p_next = pts[(i + 1) % n_pts]
                tang = v_norm(v_sub(p_next, p_prev))
            elif i == 0:
                tang = v_norm(v_sub(pts[1], pts[0]))
            elif i == n_pts - 1:
                tang = v_norm(v_sub(pts[-1], pts[-2]))
            else:
                tang = v_norm(v_add(v_norm(v_sub(pts[i], pts[i - 1])), v_norm(v_sub(pts[i + 1], pts[i]))))
            up = (0.0, 1.0, 0.0) if abs(tang[1]) < 0.92 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(up, tang))
            v = v_norm(v_cross(tang, u))
            ring = []
            for j in range(segs):
                a = 2.0 * math.pi * j / segs
                ca, sa = math.cos(a), math.sin(a)
                off = v_add(v_scale(u, ca * radius), v_scale(v, sa * radius))
                ring.append((v_add(pts[i], off), v_norm(off)))
            rings.append(ring)

        seg_count = n_pts if closed else n_pts - 1
        for i in range(seg_count):
            r0 = rings[i]
            r1 = rings[(i + 1) % n_pts]
            for j in range(segs):
                jn = (j + 1) % segs
                p00, n00 = r0[j]
                p01, n01 = r0[jn]
                p10, n10 = r1[j]
                p11, n11 = r1[jn]
                mid_n = v_norm(v_add(v_add(n00, n01), v_add(n10, n11)))
                self.add_tri(p00, p01, p11, col, mat, n0=n00, n1=n01, n2=n11, desired_n=mid_n)
                self.add_tri(p00, p11, p10, col, mat, n0=n00, n1=n11, n2=n10, desired_n=mid_n)

    def add_lofted_profiles(self, sections, col, mat=MAT_OPAQUE, ref_y=1.10):
        """Lofts smoothly between a list of 3D point rings (ordered -X -> top -> +X)."""
        for s in range(len(sections) - 1):
            r0 = sections[s]
            r1 = sections[s + 1]
            for i in range(len(r0) - 1):
                p00, p01 = r0[i], r0[i + 1]
                p10, p11 = r1[i], r1[i + 1]
                mx = 0.25 * (p00[0] + p01[0] + p10[0] + p11[0])
                my = 0.25 * (p00[1] + p01[1] + p10[1] + p11[1])
                e1 = v_sub(p01, p00)
                e2 = v_sub(p10, p00)
                fn = v_cross(e1, e2)
                ref = (mx, my - ref_y, 0.20 if p10[2] > 0.70 else 0.0)
                dn = fn if v_dot(fn, ref) >= 0 else (-fn[0], -fn[1], -fn[2])
                self.add_quad(p00, p01, p11, p10, col, mat, desired_n=v_norm(dn))


class MeshFileBuilder:
    def __init__(self):
        self.parts = []
        self.part_index = {}

    def add_part(self, name, parent_name=None, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0, 1.0)):
        parent_idx = -1 if parent_name is None else self.part_index[parent_name]
        idx = len(self.parts)
        p = PartBuilder(name, parent=parent_idx, pos=pos, rot=rot)
        self.parts.append(p)
        self.part_index[name] = idx
        return p

    def write(self, out_path):
        draws = []
        all_verts = []
        all_indices = []
        for pi, part in enumerate(self.parts):
            for mat in sorted(part.buckets.keys()):
                verts, idxs = part.buckets[mat]
                if not idxs:
                    continue
                first_idx = len(all_indices)
                base_vert = len(all_verts)
                draws.append((pi, mat, first_idx, len(idxs), base_vert))
                all_verts.extend(verts)
                all_indices.extend(idxs)

        out = bytearray()
        out.extend(struct.pack("<4sIIIII", b"DIGM", 2, len(self.parts), len(draws), len(all_verts), len(all_indices)))

        for p in self.parts:
            name_b = p.name.encode("ascii")[:31]
            name_b = name_b + b"\x00" * (32 - len(name_b))
            out.extend(name_b)
            out.extend(struct.pack("<i7f", p.parent, p.pos[0], p.pos[1], p.pos[2], p.rot[0], p.rot[1], p.rot[2], p.rot[3]))

        for d in draws:
            out.extend(struct.pack("<5I", *d))

        for v in all_verts:
            out.extend(struct.pack("<6f4B", *v))

        for idx in all_indices:
            out.extend(struct.pack("<I", idx))

        out_path = pathlib.Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(out)
        return len(self.parts), len(draws), len(all_verts), len(all_indices), len(out)


# ---------------------------------------------------------------------------
# Crisp Cyrillic & Numeric Fonts ("НОВА / ПОШТА", "НОВА 07")
# ---------------------------------------------------------------------------

FONT_5X7 = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "Н": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "О": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "В": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "А": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "П": ["11111", "10001", "10001", "10001", "10001", "10001", "10001"],
    "Ш": ["10101", "10101", "10101", "10101", "10101", "10101", "11111"],
    "Т": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}

# Chunky modern rounded-sans 8x7 branding font matching the real Nova Poshta photo!
FONT_NP_8X7 = {
    "Н": [
        "11000011",
        "11000011",
        "11000011",
        "11111111",
        "11000011",
        "11000011",
        "11000011",
    ],
    "О": [
        "01111110",
        "11100111",
        "11000011",
        "11000011",
        "11000011",
        "11100111",
        "01111110",
    ],
    "В": [
        "11111100",
        "11000110",
        "11000110",
        "11111110",
        "11000011",
        "11000011",
        "11111110",
    ],
    "А": [
        "00111100",
        "01100110",
        "11000011",
        "11000011",
        "11111111",
        "11000011",
        "11000011",
    ],
    "П": [
        "11111111",
        "11111111",
        "11000011",
        "11000011",
        "11000011",
        "11000011",
        "11000011",
    ],
    "Ш": [
        "11011011",
        "11011011",
        "11011011",
        "11011011",
        "11011011",
        "11111111",
        "11111111",
    ],
    "Т": [
        "11111111",
        "11111111",
        "00011000",
        "00011000",
        "00011000",
        "00011000",
        "00011000",
    ],
    " ": ["00000000"] * 7,
}


def _row_runs(row_str):
    i = 0
    n = len(row_str)
    while i < n:
        if row_str[i] == "1":
            j = i + 1
            while j < n and row_str[j] == "1":
                j += 1
            yield i, j
            i = j
        else:
            i += 1


def draw_text_z(part, text, cx, cy, z_pos, char_w, char_h, spacing, col, facing_z=1.0, bold=False, align="center"):
    """Draws crisp non-mirrored text on front (+Z) or rear (-Z) planes.
    Front (+Z): screen-right is +X (dir_x = +1). Rear (-Z): screen-right is -X (dir_x = -1).
    """
    font = FONT_NP_8X7 if bold else FONT_5X7
    cols = 8 if bold else 5
    n = len(text)
    total_w = n * char_w + max(0, n - 1) * spacing
    dir_x = 1.0 if facing_z > 0 else -1.0
    if align == "left":
        start_x = cx
    else:
        start_x = cx - dir_x * (total_w * 0.5)
    px_w = char_w / float(cols)
    px_h = char_h / 7.0
    dn = (0.0, 0.0, 1.0) if facing_z > 0 else (0.0, 0.0, -1.0)

    for ci, ch in enumerate(text):
        glyph = font.get(ch.upper(), font[" "])
        gx0 = start_x + dir_x * ci * (char_w + spacing)
        for row_i, row in enumerate(glyph):
            y_top = cy + char_h * 0.5 - row_i * px_h
            y_bot = y_top - px_h
            for c0, c1 in _row_runs(row):
                xa = gx0 + dir_x * c0 * px_w
                xb = gx0 + dir_x * c1 * px_w
                part.add_quad((xa, y_bot, z_pos), (xb, y_bot, z_pos),
                              (xb, y_top, z_pos), (xa, y_top, z_pos),
                              col, MAT_OPAQUE, desired_n=dn)


def draw_text_side_curved(part, text, z_anchor, cy, char_w, char_h, spacing, col, sx, x_of_y_fn, align="left"):
    """Draws crisp non-mirrored bold text projected smoothly onto the curved tumblehome van side!
    Right side (sx=-1): screen-right is +Z (dir_z = +1).
    Left side  (sx=+1): screen-right is -Z (dir_z = -1).
    """
    font = FONT_NP_8X7
    cols = 8
    n = len(text)
    total_w = n * char_w + max(0, n - 1) * spacing
    dir_z = -1.0 if sx > 0 else 1.0
    start_z = z_anchor if align == "left" else (z_anchor - dir_z * (total_w * 0.5))
    px_w = char_w / float(cols)
    px_h = char_h / 7.0

    for ci, ch in enumerate(text):
        glyph = font.get(ch.upper(), font[" "])
        gz0 = start_z + dir_z * ci * (char_w + spacing)
        for row_i, row in enumerate(glyph):
            y_top = cy + char_h * 0.5 - row_i * px_h
            y_bot = y_top - px_h
            xt = sx * (x_of_y_fn(y_top) + 0.008)
            xb = sx * (x_of_y_fn(y_bot) + 0.008)
            dn = v_norm((sx, 0.16 if y_top > 1.15 else 0.0, 0.0))
            for c0, c1 in _row_runs(row):
                za = gz0 + dir_z * c0 * px_w
                zb = gz0 + dir_z * c1 * px_w
                part.add_quad((xb, y_bot, za), (xb, y_bot, zb),
                              (xt, y_top, zb), (xt, y_top, za),
                              col, MAT_OPAQUE, desired_n=dn)


def draw_nova_poshta_logo_uv(part, map_uv_fn, normal, col=COL_NP_RED):
    """Draws the EXACT Nova Poshta emblem from the reference photo using a 2D->3D projection
    map_uv_fn(u, v) -> (x, y, z) for u, v in [-1, 1].
    Exact geometry from photo:
      - Bold red top upward arrow (▲) with thick stem stopping above horizontal midline
      - Bold red bottom downward arrow (▼) with thick stem stopping below horizontal midline
      - Bold red left outward wing (◄) with flat inner vertical edge
      - Bold red right outward wing (►) with flat inner vertical edge
      -> Negative white space forms the iconic bold white letter "Н"!
    """
    p = map_uv_fn

    # 1. Top upward arrow (▲ + thick stem down to v = +0.16)
    part.add_tri(p(0.0, 1.00), p(-0.46, 0.54), p(0.46, 0.54), col, MAT_OPAQUE, desired_n=normal)
    part.add_quad(p(-0.21, 0.16), p(0.21, 0.16), p(0.21, 0.58), p(-0.21, 0.58), col, MAT_OPAQUE, desired_n=normal)

    # 2. Bottom downward arrow (▼ + thick stem up to v = -0.16)
    part.add_tri(p(0.0, -1.00), p(0.46, -0.54), p(-0.46, -0.54), col, MAT_OPAQUE, desired_n=normal)
    part.add_quad(p(-0.21, -0.58), p(0.21, -0.58), p(0.21, -0.16), p(-0.21, -0.16), col, MAT_OPAQUE, desired_n=normal)

    # 3. Left outward chevron/wing (◄) — crisp vertical inner edge at u = -0.46 forming left bar of white "Н"!
    part.add_tri(p(-0.96, 0.0), p(-0.56, -0.44), p(-0.56, 0.44), col, MAT_OPAQUE, desired_n=normal)
    part.add_quad(p(-0.58, -0.44), p(-0.46, -0.34), p(-0.46, 0.34), p(-0.58, 0.44), col, MAT_OPAQUE, desired_n=normal)

    # 4. Right outward chevron/wing (►) — crisp vertical inner edge at u = +0.46 forming right bar of white "Н"!
    part.add_tri(p(0.96, 0.0), p(0.56, 0.44), p(0.56, -0.44), col, MAT_OPAQUE, desired_n=normal)
    part.add_quad(p(0.46, -0.34), p(0.58, -0.44), p(0.58, 0.44), p(0.46, 0.34), col, MAT_OPAQUE, desired_n=normal)


def draw_nova_poshta_logo_plane(part, center, u_vec, v_vec, normal, radius, col=COL_NP_RED):
    def m(u, v):
        return (
            center[0] + (u_vec[0] * u + v_vec[0] * v) * radius,
            center[1] + (u_vec[1] * u + v_vec[1] * v) * radius,
            center[2] + (u_vec[2] * u + v_vec[2] * v) * radius,
        )
    draw_nova_poshta_logo_uv(part, m, normal, col)


def draw_rounded_chevron_side(part, sx, y_base, y_apex, z_center, half_w, x_of_y_fn, y_belt=1.16, col=COL_NP_RED):
    """Draws the iconic Nova Poshta smooth rounded-apex red triangle/chevron flush on the
    sculpted van side (either pointing DOWN from roof or UP from lower rocker sill!).
    Splits cleanly across y_belt so it hugs the curved tumblehome with zero z-fighting.
    """
    r_round = 0.24
    s_max = math.sqrt(1.0 + r_round * r_round)
    n_seg = 22

    def height_frac(u):
        return max(0.0, (s_max - math.sqrt(u * u + r_round * r_round)) / (s_max - r_round))

    def emit_strip(z0, z1, ya0, yb0, ya1, yb1):
        # ya* <= yb* always
        if ya0 > yb0:
            ya0, yb0 = yb0, ya0
        if ya1 > yb1:
            ya1, yb1 = yb1, ya1
        if abs(yb0 - ya0) < 1e-4 and abs(yb1 - ya1) < 1e-4:
            return
        x_a0 = sx * (x_of_y_fn(ya0) + 0.006)
        x_b0 = sx * (x_of_y_fn(yb0) + 0.006)
        x_a1 = sx * (x_of_y_fn(ya1) + 0.006)
        x_b1 = sx * (x_of_y_fn(yb1) + 0.006)
        dn = v_norm((sx, 0.16 if max(yb0, yb1) > y_belt else 0.0, 0.0))
        part.add_quad((x_a0, ya0, z0), (x_a1, ya1, z1), (x_b1, yb1, z1), (x_b0, yb0, z0),
                      col, MAT_OPAQUE, desired_n=dn)

    for i in range(n_seg):
        u0 = -1.0 + 2.0 * i / n_seg
        u1 = -1.0 + 2.0 * (i + 1) / n_seg
        z0 = z_center + u0 * half_w
        z1 = z_center + u1 * half_w
        y_tip0 = y_base + (y_apex - y_base) * height_frac(u0)
        y_tip1 = y_base + (y_apex - y_base) * height_frac(u1)
        emit_strip(z0, z1, y_base, y_tip0, y_base, y_tip1)


def build_license_plate(part, plate_text, cx, cy, z_pos, facing_z=1.0):
    """Builds Ukrainian license plate ('НОВА 07') with blue-yellow UA strip on viewer's left."""
    w = 0.48
    h = 0.108
    thick = 0.010
    z_face = z_pos + facing_z * thick
    dn = (0.0, 0.0, facing_z)

    part.add_box_center(cx, cy, z_pos + facing_z * (thick * 0.45), w + 0.018, h + 0.016, thick, COL_BLACK_TRIM)
    part.add_quad(
        (cx - w * 0.5, cy - h * 0.5, z_face),
        (cx + w * 0.5, cy - h * 0.5, z_face),
        (cx + w * 0.5, cy + h * 0.5, z_face),
        (cx - w * 0.5, cy + h * 0.5, z_face),
        COL_PLATE_WHITE, MAT_OPAQUE, desired_n=dn,
    )
    dir_x = 1.0 if facing_z > 0 else -1.0
    x_left = cx - dir_x * (w * 0.5)
    band_w = 0.054
    x_band_end = x_left + dir_x * band_w
    z_band = z_face + facing_z * 0.002
    part.add_quad(
        (x_left, cy - h * 0.5, z_band),
        (x_band_end, cy - h * 0.5, z_band),
        (x_band_end, cy + h * 0.5, z_band),
        (x_left, cy + h * 0.5, z_band),
        COL_PLATE_UA_BLUE, MAT_OPAQUE, desired_n=dn,
    )
    part.add_quad(
        (x_left + dir_x * 0.009, cy + 0.008, z_band + facing_z * 0.001),
        (x_band_end - dir_x * 0.009, cy + 0.008, z_band + facing_z * 0.001),
        (x_band_end - dir_x * 0.009, cy + 0.025, z_band + facing_z * 0.001),
        (x_left + dir_x * 0.009, cy + 0.025, z_band + facing_z * 0.001),
        COL_PLATE_UA_YELLOW, MAT_OPAQUE, desired_n=dn,
    )
    text_cx = cx + dir_x * (band_w * 0.48)
    draw_text_z(part, plate_text, text_cx, cy, z_face + facing_z * 0.003,
                0.042, 0.070, 0.009, COL_TEXT_DARK, facing_z=facing_z, bold=False)


# ---------------------------------------------------------------------------
# Wheel, Wheel-Arch, Cladding, Parcel & Rear Door Builders
# ---------------------------------------------------------------------------

def build_wheel(part, is_left=True):
    """Builds the crisp 12-hole silver stamped steel wheel seen in the reference photo!
    Radius = 0.34 m, Width = 0.22 m, Rim radius = 0.195 m.
    """
    radius = 0.34
    rim_r = 0.195
    width = 0.22
    segs = 30
    out_dir = 1.0 if is_left else -1.0
    x_out = out_dir * (width * 0.5)
    x_in = -x_out

    tread_w = width * 0.78
    part.add_cylinder_x(0.0, 0.0, 0.0, radius, tread_w, segs, COL_TIRE, MAT_OPAQUE, cap_left=False, cap_right=False)

    r_sh = radius - 0.020
    for side in (-1.0, 1.0):
        xa = side * (tread_w * 0.5)
        xb = side * (width * 0.5)
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            pa0 = (xa, radius * s0, radius * c0)
            pa1 = (xa, radius * s1, radius * c1)
            pb0 = (xb, r_sh * s0, r_sh * c0)
            pb1 = (xb, r_sh * s1, r_sh * c1)
            dn = v_norm((side * 0.6, (s0 + s1) * 0.5, (c0 + c1) * 0.5))
            part.add_quad(pa0, pb0, pb1, pa1, COL_TIRE_SIDE, MAT_OPAQUE, desired_n=dn)

    part.add_annulus_x(x_out, 0.0, 0.0, rim_r, r_sh, segs, COL_TIRE_SIDE, MAT_OPAQUE, facing_x=out_dir)
    part.add_annulus_x(x_in, 0.0, 0.0, rim_r, r_sh, segs, COL_TIRE_SIDE, MAT_OPAQUE, facing_x=-out_dir)
    part.add_cylinder_x(x_in * 0.55, 0.0, 0.0, rim_r, width * 0.45, segs, COL_CHASSIS, MAT_OPAQUE, cap_left=True, cap_right=True)

    # Bright silver sculpted rim lip & dish (exact look of photo's steel wheel!)
    dish_depth = 0.044
    x_dish = x_out - out_dir * dish_depth
    part.add_annulus_x(x_out, 0.0, 0.0, rim_r - 0.022, rim_r, segs, COL_STEEL_RIM, MAT_OPAQUE, facing_x=out_dir)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        ri = rim_r - 0.022
        p00 = (x_out, ri * s0, ri * c0)
        p01 = (x_out, ri * s1, ri * c1)
        p10 = (x_dish, ri * 0.88 * s0, ri * 0.88 * c0)
        p11 = (x_dish, ri * 0.88 * s1, ri * 0.88 * c1)
        dn = v_norm((out_dir * 0.25, -(s0 + s1) * 0.5, -(c0 + c1) * 0.5))
        part.add_quad(p00, p10, p11, p01, COL_STEEL_RIM, MAT_OPAQUE, desired_n=dn)

    part.add_annulus_x(x_dish, 0.0, 0.0, 0.048, (rim_r - 0.022) * 0.88, segs, COL_STEEL_RIM, MAT_OPAQUE, facing_x=out_dir)

    # Dark center hub + 5 lug bolts + iconic 12 bold circular dark cooling holes around perimeter!
    part.add_cylinder_x(x_dish + out_dir * 0.012, 0.0, 0.0, 0.048, 0.024, 16, COL_STEEL_HUB, MAT_OPAQUE, cap_left=True, cap_right=True)
    for k in range(5):
        ang = 2.0 * math.pi * k / 5.0
        part.add_cylinder_x(x_dish + out_dir * 0.008, 0.072 * math.sin(ang), 0.072 * math.cos(ang), 0.010, 0.016, 8, COL_CHASSIS)
    for k in range(12):
        ang = 2.0 * math.pi * k / 12.0
        part.add_cylinder_x(x_dish + out_dir * 0.004, 0.128 * math.sin(ang), 0.128 * math.cos(ang), 0.018, 0.007, 10, COL_BLACK_TRIM)


def build_side_lower_wall_with_arches(part, x_outer, x_inner, z_rear, z_front, y_bot, y_top_fn, arches, col_outer, col_inner):
    """Builds the sculpted white lower side body with tight, 100% light-tight wheelhouse tubs."""
    out_dir = 1.0 if x_outer > x_inner else -1.0
    dn_out = (out_dir, 0.0, 0.0)
    dn_in = (-out_dir, 0.0, 0.0)
    x_tub = out_dir * 0.56  # deep sealed wheelhouse tub wall (clears tire inner edge at 0.82 - 0.11 = 0.71 m!)

    features = sorted([(az - ar, az + ar, (az, ar, ay)) for az, ar, ay in arches], key=lambda item: item[0])
    spans = []
    cur_z = z_rear
    for f_start, f_end, fdata in features:
        if f_start > cur_z + 1e-4:
            spans.append(("solid", cur_z, f_start, None))
        spans.append(("arch", f_start, f_end, fdata))
        cur_z = max(cur_z, f_end)
    if cur_z < z_front - 1e-4:
        spans.append(("solid", cur_z, z_front, None))

    def add_seg(za, zb):
        ya = y_top_fn(za)
        yb = y_top_fn(zb)
        part.add_quad((x_outer, y_bot, za), (x_outer, y_bot, zb), (x_outer, yb, zb), (x_outer, ya, za),
                      col_outer, MAT_OPAQUE, desired_n=dn_out)
        part.add_quad((x_inner, y_bot, zb), (x_inner, y_bot, za), (x_inner, ya, za), (x_inner, yb, zb),
                      col_inner, MAT_OPAQUE, desired_n=dn_in)
        part.add_quad((x_inner, ya, za), (x_outer, ya, za), (x_outer, yb, zb), (x_inner, yb, zb),
                      col_outer, MAT_OPAQUE, desired_n=(0, 1, 0))
        part.add_quad((x_outer, y_bot, za), (x_inner, y_bot, za), (x_inner, y_bot, zb), (x_outer, y_bot, zb),
                      COL_CHASSIS, MAT_OPAQUE, desired_n=(0, -1, 0))

    for kind, za, zb, fdata in spans:
        if kind == "solid":
            if za < 1.56 < zb:
                add_seg(za, 1.56)
                add_seg(1.56, zb)
            else:
                add_seg(za, zb)
        else:
            az, ar, ay = fdata
            n_arc = 20
            for i in range(n_arc):
                t0 = math.pi * (1.0 - i / n_arc)
                t1 = math.pi * (1.0 - (i + 1) / n_arc)
                z0 = az + ar * math.cos(t0)
                y0 = max(y_bot, ay + ar * math.sin(t0))
                z1 = az + ar * math.cos(t1)
                y1 = max(y_bot, ay + ar * math.sin(t1))
                yt0 = y_top_fn(z0)
                yt1 = y_top_fn(z1)
                part.add_quad((x_outer, y0, z0), (x_outer, y1, z1), (x_outer, yt1, z1), (x_outer, yt0, z0),
                              col_outer, MAT_OPAQUE, desired_n=dn_out)
                part.add_quad((x_inner, y0, z0), (x_inner, yt0, z0), (x_inner, yt1, z1), (x_inner, y1, z1),
                              col_inner, MAT_OPAQUE, desired_n=dn_in)
                part.add_quad((x_inner, yt0, z0), (x_outer, yt0, z0), (x_outer, yt1, z1), (x_inner, yt1, z1),
                              col_outer, MAT_OPAQUE, desired_n=(0, 1, 0))
                rn = v_norm((0.0, -math.sin((t0 + t1) * 0.5), -math.cos((t0 + t1) * 0.5)))
                part.add_quad((x_outer, y0, z0), (x_tub, y0, z0), (x_tub, y1, z1), (x_outer, y1, z1),
                              COL_CHASSIS, MAT_OPAQUE, desired_n=rn, double_sided=True)

            y_tub_top = ay + ar + 0.035
            part.add_box(min(x_tub, x_tub - out_dir * 0.03), max(x_tub, x_tub - out_dir * 0.03),
                         y_bot - 0.02, y_tub_top, az - ar - 0.04, az + ar + 0.04, COL_CHASSIS, MAT_OPAQUE)

            for end_z, zn in [(az - ar, 1.0), (az + ar, -1.0)]:
                part.add_quad((x_outer, y_bot - 0.01, end_z), (x_tub, y_bot - 0.01, end_z),
                              (x_tub, y_tub_top, end_z), (x_outer, y_tub_top, end_z),
                              COL_CHASSIS, MAT_OPAQUE, desired_n=(0.0, 0.0, zn), double_sided=True)

            # Subtle sleek sculpted dark inner arch lip (matches photo's crisp clean white wheel arch!)
            flare_pts = []
            for i in range(n_arc + 1):
                t = math.pi * (1.0 - i / n_arc)
                fz = az + (ar + 0.008) * math.cos(t)
                fy = max(y_bot, ay + (ar + 0.008) * math.sin(t))
                flare_pts.append((x_outer + out_dir * 0.004, fy, fz))
            part.add_tube(flare_pts, 0.010, 6, COL_BLACK_TRIM, MAT_OPAQUE)


def add_airbump_cladding(part, sx, z0, z1, y0, y1, x_base, depth=0.026):
    """Builds the signature chunky rounded-end matte-black side protector pad ("Airbump")
    seen across the lower door & front cargo quarter in the reference photo!
    """
    x_in = sx * (x_base + 0.004)
    x_out = sx * (x_base + depth)
    cham = 0.09  # sleek angled/rounded ends like the Berlingo/Partner cladding
    yc_top = y1 - 0.035
    yc_bot = y0 + 0.025
    # Inner polygon against body (z0..z1) and slightly inset outer face (chamfered!)
    # 6-point pill silhouette in YZ:
    in_pts = [
        (z0, yc_bot), (z0 + cham, y0), (z1 - cham, y0),
        (z1, yc_bot), (z1 - cham * 0.65, y1), (z0 + cham * 0.65, y1),
    ]
    out_pts = [
        (z0 + 0.025, yc_bot + 0.008), (z0 + cham + 0.015, y0 + 0.014), (z1 - cham - 0.015, y0 + 0.014),
        (z1 - 0.025, yc_bot + 0.008), (z1 - cham * 0.65 - 0.015, y1 - 0.014), (z0 + cham * 0.65 + 0.015, y1 - 0.014),
    ]
    # Outer flat-ish face (fan around center)
    cz = 0.5 * (z0 + z1)
    cy = 0.5 * (y0 + y1)
    dn_out = (sx, 0.0, 0.0)
    for i in range(len(out_pts)):
        zn0, yn0 = out_pts[i]
        zn1, yn1 = out_pts[(i + 1) % len(out_pts)]
        part.add_tri((x_out, cy, cz), (x_out, yn0, zn0), (x_out, yn1, zn1), COL_CLADDING, MAT_OPAQUE, desired_n=dn_out)
    # Beveled perimeter rim connecting inner silhouette to outer face
    for i in range(len(in_pts)):
        ni = (i + 1) % len(in_pts)
        p0 = (x_in, in_pts[i][1], in_pts[i][0])
        p1 = (x_in, in_pts[ni][1], in_pts[ni][0])
        q1 = (x_out, out_pts[ni][1], out_pts[ni][0])
        q0 = (x_out, out_pts[i][1], out_pts[i][0])
        my = 0.5 * (in_pts[i][1] + in_pts[ni][1]) - cy
        mz = 0.5 * (in_pts[i][0] + in_pts[ni][0]) - cz
        dn_b = v_norm((sx * 0.5, my * 4.0, mz * 1.5))
        col_b = COL_CLADDING_TOP if my > 0.04 else COL_CLADDING
        part.add_quad(p0, p1, q1, q0, col_b, MAT_OPAQUE, desired_n=dn_b)


def add_nova_poshta_parcel(part, cx, y_bot, cz, sx, sy, sz, alt_kraft=False, yaw_deg=0.0):
    """Builds a craft cardboard Nova Poshta parcel with bright red packing tape & white label."""
    col_box = COL_BOX_KRAFT_ALT if alt_kraft else COL_BOX_KRAFT
    cy = y_bot + sy * 0.5
    ang = math.radians(yaw_deg)
    ca, sa = math.cos(ang), math.sin(ang)

    def rpt(lx, ly, lz):
        return (cx + lx * ca - lz * sa, cy + ly, cz + lx * sa + lz * ca)

    def add_rot_box(hx, hy, hz, col, y_off=0.0):
        c = [
            rpt(-hx, y_off - hy, -hz), rpt(hx, y_off - hy, -hz),
            rpt(hx, y_off + hy, -hz), rpt(-hx, y_off + hy, -hz),
            rpt(-hx, y_off - hy, hz), rpt(hx, y_off - hy, hz),
            rpt(hx, y_off + hy, hz), rpt(-hx, y_off + hy, hz),
        ]
        nxp, nxn = (ca, 0.0, sa), (-ca, 0.0, -sa)
        nzp, nzn = (-sa, 0.0, ca), (sa, 0.0, -ca)
        part.add_quad(c[1], c[0], c[3], c[2], col, MAT_OPAQUE, desired_n=nzn)
        part.add_quad(c[4], c[5], c[6], c[7], col, MAT_OPAQUE, desired_n=nzp)
        part.add_quad(c[5], c[1], c[2], c[6], col, MAT_OPAQUE, desired_n=nxp)
        part.add_quad(c[0], c[4], c[7], c[3], col, MAT_OPAQUE, desired_n=nxn)
        part.add_quad(c[3], c[7], c[6], c[2], col, MAT_OPAQUE, desired_n=(0, 1, 0))
        part.add_quad(c[0], c[1], c[5], c[4], col, MAT_OPAQUE, desired_n=(0, -1, 0))

    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    add_rot_box(hx, hy, hz, col_box)

    tape_w = min(0.052, sx * 0.22)
    add_rot_box(tape_w * 0.5, 0.004, hz + 0.003, COL_TAPE_RED, y_off=hy + 0.001)
    nzn = (sa, 0.0, -ca)
    part.add_quad(
        rpt(-tape_w * 0.5, hy - min(0.10, sy * 0.45), -hz - 0.004),
        rpt(tape_w * 0.5, hy - min(0.10, sy * 0.45), -hz - 0.004),
        rpt(tape_w * 0.5, hy + 0.003, -hz - 0.004),
        rpt(-tape_w * 0.5, hy + 0.003, -hz - 0.004),
        COL_TAPE_RED, MAT_OPAQUE, desired_n=nzn,
    )
    part.add_quad(
        rpt(-hx * 0.70, -0.022, -hz - 0.003),
        rpt(hx * 0.70, -0.022, -hz - 0.003),
        rpt(hx * 0.70, 0.022, -hz - 0.003),
        rpt(-hx * 0.70, 0.022, -hz - 0.003),
        COL_TAPE_RED, MAT_OPAQUE, desired_n=nzn,
    )
    lw = min(0.13, sx * 0.36)
    lh = min(0.08, sy * 0.28)
    part.add_quad(
        rpt(hx * 0.20 - lw * 0.5, hy * 0.14 - lh * 0.5, -hz - 0.004),
        rpt(hx * 0.20 + lw * 0.5, hy * 0.14 - lh * 0.5, -hz - 0.004),
        rpt(hx * 0.20 + lw * 0.5, hy * 0.14 + lh * 0.5, -hz - 0.004),
        rpt(hx * 0.20 - lw * 0.5, hy * 0.14 + lh * 0.5, -hz - 0.004),
        COL_PLATE_WHITE, MAT_OPAQUE, desired_n=nzn,
    )


def build_rear_door_leaf(door_part, is_left=True):
    """Builds one leaf of the modern white rear double cargo doors (swings 135 deg OUTWARD!).
    World pivot: (+0.76, 1.11, -2.35) left; (-0.76, 1.11, -2.35) right.
    Door spans world y = 0.50 .. 1.72 -> local y = -0.61 .. +0.61.
    """
    w = 0.755
    x0, x1 = (-w, 0.0) if is_left else (0.0, w)
    y_bot = -0.61
    y_top = 0.61
    z_out = -0.024
    z_in = 0.030

    # Pure crisp white rear door body
    door_part.add_box(x0, x1, y_bot, y_top, z_out, z_in, COL_WHITE)
    # Interior grey cargo lining
    door_part.add_quad((x0 + 0.02, y_bot + 0.02, z_in + 0.003),
                       (x1 - 0.02, y_bot + 0.02, z_in + 0.003),
                       (x1 - 0.02, y_top - 0.02, z_in + 0.003),
                       (x0 + 0.02, y_top - 0.02, z_in + 0.003),
                       COL_CARGO_WALL, MAT_OPAQUE, desired_n=(0, 0, 1))

    # Black perimeter rubber seal along center seam & top/bottom
    if is_left:
        door_part.add_box(x0, x0 + 0.012, y_bot, y_top, z_out - 0.003, z_in, COL_BLACK_TRIM)
    else:
        door_part.add_box(x1 - 0.012, x1, y_bot, y_top, z_out - 0.003, z_in, COL_BLACK_TRIM)
    door_part.add_box(x0, x1, y_bot, y_bot + 0.014, z_out - 0.003, z_in, COL_BLACK_TRIM)
    door_part.add_box(x0, x1, y_top - 0.014, y_top, z_out - 0.003, z_in, COL_BLACK_TRIM)

    # Top red downward chevron accent sweeping across the top center of the closed rear doors!
    # Center of rear doors in world space is x = 0 -> local x = -w on left door, +w on right door.
    z_dec = z_out - 0.007
    r_round = 0.24
    s_max = math.sqrt(1.0 + r_round * r_round)
    chev_hw = 0.56
    chev_drop = 0.28
    n_seg = 12
    for i in range(n_seg):
        u0 = i / float(n_seg)
        u1 = (i + 1) / float(n_seg)
        h0 = max(0.0, (s_max - math.sqrt(u0 * u0 + r_round * r_round)) / (s_max - r_round))
        h1 = max(0.0, (s_max - math.sqrt(u1 * u1 + r_round * r_round)) / (s_max - r_round))
        if is_left:
            # Left door center seam is at x = -w; extend toward +x (outer left)
            xa = -w + u0 * chev_hw
            xb = -w + u1 * chev_hw
        else:
            # Right door center seam is at x = +w; extend toward -x (outer right)
            xa = w - u1 * chev_hw
            xb = w - u0 * chev_hw
            h0, h1 = h1, h0
        door_part.add_quad((xb, y_top - chev_drop * h1, z_dec), (xa, y_top - chev_drop * h0, z_dec),
                           (xa, y_top - 0.014, z_dec), (xb, y_top - 0.014, z_dec),
                           COL_NP_RED, MAT_OPAQUE, desired_n=(0, 0, -1))

    # Rear Nova Poshta branding & plate "НОВА 07" (left door = viewer's LEFT, right door = viewer's RIGHT!)
    if is_left:
        # Exact Nova Poshta logo on left rear door + Ukrainian plate "НОВА 07" below
        draw_nova_poshta_logo_plane(door_part, (-0.38, 0.08, z_dec), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), 0.17, COL_NP_RED)
        build_license_plate(door_part, "НОВА 07", -0.38, -0.34, z_out - 0.002, facing_z=-1.0)
        door_part.add_box_center(-0.38, -0.26, z_out - 0.013, 0.22, 0.024, 0.024, COL_BLACK_TRIM)
    else:
        # Stacked bold two-line "НОВА" / "ПОШТА" right beside the logo (exact photo branding!)
        draw_text_z(door_part, "НОВА", 0.68, 0.16, z_dec, 0.105, 0.135, 0.018, COL_NP_RED, facing_z=-1.0, bold=True, align="left")
        draw_text_z(door_part, "ПОШТА", 0.68, -0.01, z_dec, 0.105, 0.135, 0.018, COL_NP_RED, facing_z=-1.0, bold=True, align="left")
        # Sleek black vertical door handle near center seam
        door_part.add_box_center(0.66, -0.26, z_out - 0.015, 0.038, 0.13, 0.026, COL_BLACK_TRIM)


# ---------------------------------------------------------------------------
# Main Modern Nova Poshta Courier Van Builder (matched to reference photo!)
# ---------------------------------------------------------------------------

def build_sprinter_mesh(out_path):
    mb = MeshFileBuilder()

    body = mb.add_part("body", None, (0.0, 0.0, 0.0))
    trim = mb.add_part("body_trim", "body", (0.0, 0.0, 0.0))
    # Named "van_interior" (NOT "cab_*") so cab & cargo stay clearly visible through open windows!
    van_int = mb.add_part("van_interior", "body", (0.0, 0.0, 0.0))
    cab_seat = mb.add_part("cab_seat", "body", (0.46, 0.56, 0.60))

    mir_l = mb.add_part("mirror_glass_left", "body", (0.0, 0.0, 0.0))
    mir_r = mb.add_part("mirror_glass_right", "body", (0.0, 0.0, 0.0))

    hl_l = mb.add_part("headlamp_left", "body", (0.0, 0.0, 0.0))
    hl_r = mb.add_part("headlamp_right", "body", (0.0, 0.0, 0.0))
    mk_fl = mb.add_part("marker_front_left", "body", (0.0, 0.0, 0.0))
    mk_fr = mb.add_part("marker_front_right", "body", (0.0, 0.0, 0.0))
    rl_l = mb.add_part("rear_lamp_left", "body", (0.0, 0.0, 0.0))
    rl_r = mb.add_part("rear_lamp_right", "body", (0.0, 0.0, 0.0))
    rb_l = mb.add_part("rear_backup_left", "body", (0.0, 0.0, 0.0))
    rb_r = mb.add_part("rear_backup_right", "body", (0.0, 0.0, 0.0))
    exhaust = mb.add_part("rear_exhaust", "body", (0.0, 0.0, 0.0))

    # Rear double cargo doors (pivoted at outer vertical edges, swing 135 deg OUTWARD!)
    door_rear_l = mb.add_part("door_rear_l", "body", (0.76, 1.11, -2.35))
    door_rear_r = mb.add_part("door_rear_r", "body", (-0.76, 1.11, -2.35))

    # Steering wheel (root-level moving part with required marker empty children)
    cab_wheel = mb.add_part("cab_wheel", None, (0.46, 1.14, 1.06))
    mb.add_part("cab_wheel_axis", "cab_wheel", (0.0, -0.09, 0.08))
    mb.add_part("cab_wheel_grip_l", "cab_wheel", (0.17, 0.04, 0.03))
    mb.add_part("cab_wheel_grip_r", "cab_wheel", (-0.17, 0.04, 0.03))

    # 4 independent root wheels (exact axle coordinates from sprinter.toml)
    w_fl = mb.add_part("wheel_fl", None, (0.82, 0.39, 1.48))
    w_fr = mb.add_part("wheel_fr", None, (-0.82, 0.39, 1.48))
    w_rl = mb.add_part("wheel_rl", None, (0.82, 0.39, -1.48))
    w_rr = mb.add_part("wheel_rr", None, (-0.82, 0.39, -1.48))

    # -----------------------------------------------------------------------
    # Master Dimensions (sleek modern Nova Poshta courier van matching photo!)
    #   Length: 4.76 m (Z = -2.36 .. +2.40)
    #   Width:  1.92 m (X = -0.96 .. +0.96)
    #   Height: 1.90 m (Y = 0.00 .. +1.90)
    #   Wheelbase: 2.96 m (front Z=+1.48, rear Z=-1.48), Track: 1.64 m
    # -----------------------------------------------------------------------
    W_HALF = 0.96
    W_ROOF_SIDE = 0.85
    WALL_T = 0.060
    Z_REAR = -2.36
    Z_FRONT = 2.40
    Z_B_PILLAR = 0.18
    Z_WINDSHIELD_BOT = 1.56
    Z_WINDSHIELD_TOP = 0.78
    Z_HOOD_FRONT = 2.24

    Y_SKIRT = 0.28
    Y_FLOOR = 0.50
    Y_HOOD_FRONT = 0.96
    Y_BELT = 1.16
    Y_WINDSHIELD_BOT = 1.18
    Y_CAB_WIN_TOP = 1.72
    Y_ROOF_SIDE = 1.78
    Y_ROOF_TOP = 1.90

    # Tight, sealed wheel arches: ay = axle.y - 0.05 = 0.34, ar = wheel_r + 0.04 = 0.38
    arches = [(1.48, 0.38, 0.34), (-1.48, 0.38, 0.34)]

    def side_x_of_y(y):
        """Sculpted tumblehome side profile: vertical up to beltline, sleek inward curve to roof!"""
        if y <= Y_BELT:
            return W_HALF
        t = min(1.0, max(0.0, (y - Y_BELT) / (Y_ROOF_SIDE - Y_BELT)))
        return W_HALF + t * (W_ROOF_SIDE - W_HALF)

    def y_side_lower_top(z):
        if z <= Z_WINDSHIELD_BOT:
            return Y_BELT
        t = min(1.0, max(0.0, (z - Z_WINDSHIELD_BOT) / (Z_HOOD_FRONT - Z_WINDSHIELD_BOT)))
        return Y_BELT + t * (Y_HOOD_FRONT - Y_BELT)

    # -----------------------------------------------------------------------
    # 1. UNDERBODY CHASSIS, SEALED BELLY PANS & INTERIOR FLOOR / WHEELHOUSE HUMPS
    # -----------------------------------------------------------------------
    body.add_box(-0.56, 0.56, 0.34, Y_FLOOR - 0.02, Z_REAR + 0.08, Z_FRONT - 0.14, COL_CHASSIS)
    body.add_box(-0.92, 0.92, 0.34, Y_FLOOR - 0.02, 1.88, Z_FRONT - 0.12, COL_CHASSIS)
    body.add_box(-0.92, 0.92, 0.34, Y_FLOOR - 0.02, -1.08, 1.08, COL_CHASSIS)
    body.add_box(-0.92, 0.92, 0.34, Y_FLOOR - 0.02, Z_REAR + 0.08, -1.88, COL_CHASSIS)

    body.add_box(-0.72, 0.72, 0.34, 0.44, 1.42, 1.54, COL_CHASSIS)
    body.add_box(-0.72, 0.72, 0.34, 0.44, -1.54, -1.42, COL_CHASSIS)
    body.add_box(-0.12, 0.12, 0.30, 0.46, -1.58, -1.38, COL_CHASSIS)

    van_int.add_box(-(W_HALF - WALL_T), (W_HALF - WALL_T), Y_FLOOR - 0.03, Y_FLOOR,
                    Z_REAR + 0.04, Z_WINDSHIELD_BOT + 0.02, COL_FLOOR)
    for sx in (-1.0, 1.0):
        x0, x1 = (0.55, W_HALF - WALL_T) if sx > 0 else (-(W_HALF - WALL_T), -0.55)
        for az, ar, ay in arches:
            van_int.add_box(x0, x1, Y_FLOOR - 0.03, ay + ar + 0.03, az - ar - 0.03, az + ar + 0.03, COL_FLOOR)

    # -----------------------------------------------------------------------
    # 2. SCULPTED WHITE LOWER BODY SIDES + SEALED WHEEL ARCHES
    # -----------------------------------------------------------------------
    build_side_lower_wall_with_arches(
        body, W_HALF, W_HALF - WALL_T, Z_REAR + 0.04, Z_HOOD_FRONT,
        Y_SKIRT, y_side_lower_top, arches, COL_WHITE, COL_CARGO_WALL,
    )
    build_side_lower_wall_with_arches(
        body, -W_HALF, -(W_HALF - WALL_T), Z_REAR + 0.04, Z_HOOD_FRONT,
        Y_SKIRT, y_side_lower_top, arches, COL_WHITE, COL_CARGO_WALL,
    )

    # -----------------------------------------------------------------------
    # 3. MODERN FRONT BLACK BUMPER, WHITE NOSE, SWEPT HEADLAMPS & CURVED HOOD
    # -----------------------------------------------------------------------
    # Matte-black lower front bumper (visible at front left corner of reference photo!)
    body.add_box(-0.86, 0.86, 0.28, 0.62, Z_HOOD_FRONT - 0.04, Z_FRONT, COL_CLADDING)
    for sx in (-1.0, 1.0):
        xi = sx * 0.86
        xo = sx * (W_HALF + 0.008)
        dn = v_norm((sx * 0.65, 0.0, 0.76))
        # Curved black front bumper cheek wrapping cleanly to front wheel arch (z = 1.88 .. 2.40)
        body.add_quad((xi, 0.28, Z_FRONT), (xo, 0.28, Z_HOOD_FRONT - 0.02),
                      (xo, 0.60, Z_HOOD_FRONT - 0.02), (xi, 0.62, Z_FRONT),
                      COL_CLADDING, MAT_OPAQUE, desired_n=dn)
        body.add_quad((xo, 0.28, Z_HOOD_FRONT - 0.02), (xo, 0.28, 1.88),
                      (xo, 0.56, 1.88), (xo, 0.60, Z_HOOD_FRONT - 0.02),
                      COL_CLADDING, MAT_OPAQUE, desired_n=(sx, 0, 0))
        # Top cap of bumper corner
        body.add_quad((xi, 0.62, Z_FRONT), (xo, 0.60, Z_HOOD_FRONT - 0.02),
                      (xo, 0.60, Z_HOOD_FRONT - 0.10), (xi, 0.62, Z_HOOD_FRONT - 0.10),
                      COL_CLADDING, MAT_OPAQUE, desired_n=(0, 1, 0))

    # Recessed lower bumper air intake grille & front Ukrainian license plate "НОВА 07"
    trim.add_box(-0.54, 0.54, 0.32, 0.42, Z_FRONT - 0.01, Z_FRONT + 0.008, COL_BLACK_TRIM)
    build_license_plate(trim, "НОВА 07", 0.0, 0.48, Z_FRONT + 0.002, facing_z=1.0)

    # White sculpted upper front nose fascia (y = 0.62 .. 0.96, z = 2.38 -> 2.24)
    z_nose_bot = 2.38
    z_nose_top = Z_HOOD_FRONT
    body.add_quad((-0.86, 0.62, z_nose_bot), (0.86, 0.62, z_nose_bot),
                  (0.84, Y_HOOD_FRONT, z_nose_top), (-0.84, Y_HOOD_FRONT, z_nose_top),
                  COL_WHITE, MAT_OPAQUE, desired_n=(0, 0.36, 0.93))
    for sx in (-1.0, 1.0):
        dn = v_norm((sx * 0.72, 0.18, 0.67))
        body.add_quad((sx * 0.86, 0.62, z_nose_bot), (sx * W_HALF, 0.60, Z_HOOD_FRONT - 0.02),
                      (sx * W_HALF, Y_HOOD_FRONT, Z_HOOD_FRONT), (sx * 0.84, Y_HOOD_FRONT, z_nose_top),
                      COL_WHITE, MAT_OPAQUE, desired_n=dn)

    def nose_z(y):
        t = (y - 0.62) / (Y_HOOD_FRONT - 0.62)
        return z_nose_bot + t * (z_nose_top - z_nose_bot)

    # Modern black upper grille with sleek chrome horizontal accent bars (Berlingo / Partner style)
    gy0, gy1 = 0.68, 0.90
    trim.add_quad((-0.44, gy0, nose_z(gy0) + 0.008), (0.44, gy0, nose_z(gy0) + 0.008),
                  (0.42, gy1, nose_z(gy1) + 0.008), (-0.42, gy1, nose_z(gy1) + 0.008),
                  COL_BLACK_TRIM, MAT_OPAQUE, desired_n=(0, 0.36, 0.93))
    for slat_y in (0.74, 0.80, 0.86):
        sz = nose_z(slat_y) + 0.015
        trim.add_box(-0.40, 0.40, slat_y - 0.008, slat_y + 0.008, sz - 0.008, sz + 0.005, COL_CHROME if slat_y == 0.80 else COL_CLADDING_TOP)

    # Swept-back modern headlamps + corner amber turn indicators
    for sx, hl_part, mk_part in [(1.0, hl_l, mk_fl), (-1.0, hl_r, mk_fr)]:
        x_in, x_mid, x_out = sx * 0.46, sx * 0.78, sx * 0.86
        ly0, ly1_in, ly1_out = 0.70, 0.88, 0.92
        z0, z1 = nose_z(ly0) + 0.010, nose_z(ly1_in) + 0.010
        trim.add_quad((x_in, ly0 - 0.010, z0 - 0.003), (x_out, ly0 - 0.010, z0 - 0.003),
                      (x_out, ly1_out + 0.010, z1 - 0.003), (x_in, ly1_in + 0.010, z1 - 0.003),
                      COL_BLACK_TRIM, MAT_OPAQUE, desired_n=(0, 0.36, 0.93))
        hl_part.add_quad((x_in + sx * 0.010, ly0, z0 + 0.005), (x_mid, ly0, z0 + 0.005),
                         (x_mid, ly1_in, z1 + 0.005), (x_in + sx * 0.010, ly1_in - 0.010, z1 + 0.005),
                         COL_HEADLAMP, MAT_EMISSIVE, desired_n=(0, 0.36, 0.93))
        mk_part.add_quad((x_mid + sx * 0.006, ly0, z0 + 0.005), (x_out - sx * 0.004, ly0, z0 + 0.005),
                         (x_out - sx * 0.004, ly1_out, z1 + 0.005), (x_mid + sx * 0.006, ly1_in, z1 + 0.005),
                         COL_AMBER, MAT_EMISSIVE, desired_n=(0, 0.36, 0.93))
        dn_c = v_norm((sx * 0.72, 0.18, 0.67))
        mk_part.add_quad((x_out, ly0, z0), (sx * (W_HALF + 0.003), ly0 + 0.02, Z_HOOD_FRONT - 0.06),
                         (sx * (W_HALF + 0.003), ly1_out + 0.02, Z_HOOD_FRONT - 0.06), (x_out, ly1_out, z1),
                         COL_HEADLAMP, MAT_EMISSIVE, desired_n=dn_c)

    # Sculpted curved white hood (from y=0.96, z=2.24 up to windshield base y=1.18, z=1.56)
    hood_n = v_norm((0.0, Z_HOOD_FRONT - Z_WINDSHIELD_BOT, Y_WINDSHIELD_BOT - Y_HOOD_FRONT))
    body.add_quad((-0.84, Y_HOOD_FRONT, Z_HOOD_FRONT), (0.84, Y_HOOD_FRONT, Z_HOOD_FRONT),
                  (0.88, Y_WINDSHIELD_BOT, Z_WINDSHIELD_BOT), (-0.88, Y_WINDSHIELD_BOT, Z_WINDSHIELD_BOT),
                  COL_WHITE, MAT_OPAQUE, desired_n=hood_n)
    for sx in (-1.0, 1.0):
        body.add_quad((sx * 0.84, Y_HOOD_FRONT, Z_HOOD_FRONT), (sx * W_HALF, Y_HOOD_FRONT, Z_HOOD_FRONT),
                      (sx * W_HALF, Y_BELT, Z_WINDSHIELD_BOT), (sx * 0.88, Y_WINDSHIELD_BOT, Z_WINDSHIELD_BOT),
                      COL_WHITE, MAT_OPAQUE, desired_n=v_norm((sx * 0.45, 0.85, 0.25)))
    # Firewall bulkhead closing engine bay behind dash
    body.add_box(-0.90, 0.90, Y_FLOOR, Y_WINDSHIELD_BOT - 0.02, Z_WINDSHIELD_BOT - 0.06, Z_WINDSHIELD_BOT + 0.02, COL_CHASSIS)

    def hood_y(z):
        t = (z - Z_WINDSHIELD_BOT) / (Z_HOOD_FRONT - Z_WINDSHIELD_BOT)
        return Y_WINDSHIELD_BOT + t * (Y_HOOD_FRONT - Y_WINDSHIELD_BOT)

    # Black windshield wiper cowl trim strip at base of windshield
    trim.add_quad((-0.86, hood_y(1.66) + 0.006, 1.66), (0.86, hood_y(1.66) + 0.006, 1.66),
                  (0.86, hood_y(1.56) + 0.006, 1.56), (-0.86, hood_y(1.56) + 0.006, 1.56),
                  COL_BLACK_TRIM, MAT_OPAQUE, desired_n=hood_n)

    # Exact Nova Poshta logo centered on the curved white hood!
    z_lh = 1.96
    y_lh = hood_y(z_lh)
    v_hood = v_norm((0.0, Y_WINDSHIELD_BOT - Y_HOOD_FRONT, Z_WINDSHIELD_BOT - Z_HOOD_FRONT))
    draw_nova_poshta_logo_plane(
        trim,
        (0.0, y_lh + hood_n[1] * 0.007, z_lh + hood_n[2] * 0.007),
        (1.0, 0.0, 0.0), v_hood, hood_n, 0.165, COL_NP_RED,
    )

    # -----------------------------------------------------------------------
    # 4. RAKED A-PILLARS, OPEN CAB WINDOWS (WITH FRONT QUARTER TRIANGLE!), MIRRORS
    # -----------------------------------------------------------------------
    for sx in (-1.0, 1.0):
        xo = sx * W_HALF
        x_top = sx * W_ROOF_SIDE
        p_bo = (xo, Y_BELT, Z_WINDSHIELD_BOT)
        p_to = (x_top, Y_ROOF_SIDE, Z_WINDSHIELD_TOP)
        p_bf = (sx * 0.87, Y_WINDSHIELD_BOT, Z_WINDSHIELD_BOT + 0.01)
        p_tf = (sx * 0.78, Y_ROOF_SIDE, Z_WINDSHIELD_TOP + 0.02)
        dn_a = v_norm((sx * 0.65, 0.42, 0.63))
        body.add_quad(p_bo, p_bf, p_tf, p_to, COL_WHITE, MAT_OPAQUE, desired_n=dn_a)
        p_bo_back = (xo, Y_BELT, Z_WINDSHIELD_BOT - 0.10)
        p_to_back = (x_top, Y_ROOF_SIDE, Z_WINDSHIELD_TOP - 0.09)
        body.add_quad(p_bo_back, p_bo, p_to, p_to_back, COL_WHITE, MAT_OPAQUE, desired_n=v_norm((sx, 0.18, 0.0)))
        body.add_quad(p_bf, p_bo_back, p_to_back, p_tf, COL_DASH, MAT_OPAQUE, desired_n=(-sx, 0, -0.3))
        trim.add_tube([p_bf, p_tf], 0.018, 6, COL_BLACK_TRIM)

        # Signature photo detail: matte-black triangular corner mirror gusset at lower front of cab window!
        z_tri_front = Z_WINDSHIELD_BOT - 0.02
        z_tri_back = 1.24
        y_tri_top = 1.38
        x_tri_bot = sx * (side_x_of_y(Y_BELT) + 0.005)
        x_tri_top = sx * (side_x_of_y(y_tri_top) + 0.005)
        trim.add_tri((x_tri_bot, Y_BELT, z_tri_front), (x_tri_bot, Y_BELT, z_tri_back),
                     (x_tri_top, y_tri_top, z_tri_back), COL_BLACK_TRIM, MAT_OPAQUE,
                     desired_n=v_norm((sx, 0.18, 0.0)))
        trim.add_tri((x_tri_bot, Y_BELT, z_tri_front), (x_tri_top, y_tri_top, z_tri_back),
                     (x_tri_bot, Y_BELT, z_tri_back), COL_BLACK_TRIM, MAT_OPAQUE,
                     desired_n=v_norm((-sx, -0.18, 0.0)))
        # Sleek vertical black front quarter-window divider post (visible right behind mirror in photo!)
        y_q_top = Y_BELT + (Z_WINDSHIELD_BOT - z_tri_back) / (Z_WINDSHIELD_BOT - Z_WINDSHIELD_TOP) * (Y_ROOF_SIDE - Y_BELT)
        trim.add_tube([(x_tri_bot, Y_BELT, z_tri_back), (sx * side_x_of_y(y_q_top), y_q_top, z_tri_back)], 0.014, 6, COL_BLACK_TRIM)

    # Windshield top & bottom black rubber gaskets (NO mat=5 glass — cab stays crystal clear!)
    trim.add_box(-0.88, 0.88, Y_WINDSHIELD_BOT - 0.015, Y_WINDSHIELD_BOT + 0.022,
                 Z_WINDSHIELD_BOT - 0.02, Z_WINDSHIELD_BOT + 0.02, COL_BLACK_TRIM)
    trim.add_box(-0.80, 0.80, Y_CAB_WIN_TOP + 0.02, Y_ROOF_SIDE + 0.01,
                 Z_WINDSHIELD_TOP - 0.02, Z_WINDSHIELD_TOP + 0.03, COL_BLACK_TRIM)

    # Twin Front Windshield Wipers
    for wx0, wx1 in [(0.64, 0.04), (-0.06, -0.64)]:
        trim.add_tube([(wx0, Y_WINDSHIELD_BOT + 0.015, Z_WINDSHIELD_BOT + 0.02),
                       (wx1, Y_WINDSHIELD_BOT + 0.042, Z_WINDSHIELD_BOT - 0.01)], 0.010, 6, COL_BLACK_TRIM)

    # Cab B-pillars, upper door frames, gaskets, door handles & modern black side mirrors!
    for sx, mir_part in [(1.0, mir_l), (-1.0, mir_r)]:
        # Sloped B-pillar (follows exact tumblehome side_x_of_y!)
        x_b0, x_b1 = sx * W_HALF, sx * W_ROOF_SIDE
        x_i0, x_i1 = sx * (W_HALF - WALL_T), sx * (W_ROOF_SIDE - WALL_T)
        dn_s = v_norm((sx, 0.18, 0.0))
        body.add_quad((x_b0, Y_BELT, Z_B_PILLAR - 0.06), (x_b0, Y_BELT, Z_B_PILLAR + 0.06),
                      (x_b1, Y_ROOF_SIDE, Z_B_PILLAR + 0.05), (x_b1, Y_ROOF_SIDE, Z_B_PILLAR - 0.06),
                      COL_WHITE, MAT_OPAQUE, desired_n=dn_s)
        body.add_quad((x_i0, Y_BELT, Z_B_PILLAR + 0.06), (x_i0, Y_BELT, Z_B_PILLAR - 0.06),
                      (x_i1, Y_ROOF_SIDE, Z_B_PILLAR - 0.06), (x_i1, Y_ROOF_SIDE, Z_B_PILLAR + 0.05),
                      COL_DASH, MAT_OPAQUE, desired_n=(-sx, -0.18, 0.0))
        # Upper white roof-rail header above open cab side window
        x_wt = sx * side_x_of_y(Y_CAB_WIN_TOP)
        body.add_quad((x_wt, Y_CAB_WIN_TOP, Z_B_PILLAR + 0.04), (x_wt, Y_CAB_WIN_TOP, Z_WINDSHIELD_TOP + 0.02),
                      (x_b1, Y_ROOF_SIDE, Z_WINDSHIELD_TOP), (x_b1, Y_ROOF_SIDE, Z_B_PILLAR + 0.04),
                      COL_WHITE, MAT_OPAQUE, desired_n=dn_s)
        # Black rubber window sill & top/rear frame gaskets framing open cab side window
        trim.add_tube([(sx * (W_HALF + 0.004), Y_BELT, Z_B_PILLAR + 0.06),
                       (sx * (W_HALF + 0.004), Y_BELT, z_tri_back)], 0.015, 6, COL_BLACK_TRIM)
        trim.add_tube([(sx * (side_x_of_y(Y_CAB_WIN_TOP) + 0.004), Y_CAB_WIN_TOP, Z_B_PILLAR + 0.06),
                       (sx * (side_x_of_y(Y_CAB_WIN_TOP) + 0.004), Y_CAB_WIN_TOP, Z_WINDSHIELD_TOP + 0.05)], 0.014, 6, COL_BLACK_TRIM)
        trim.add_tube([(sx * (W_HALF + 0.004), Y_BELT, Z_B_PILLAR + 0.06),
                       (sx * (side_x_of_y(Y_CAB_WIN_TOP) + 0.004), Y_CAB_WIN_TOP, Z_B_PILLAR + 0.06)], 0.015, 6, COL_BLACK_TRIM)

        # Cab door vertical seam lines (matching photo: clean slim black vertical seam at B-pillar!)
        trim.add_box(min(sx * W_HALF, sx * (W_HALF + 0.005)), max(sx * W_HALF, sx * (W_HALF + 0.005)),
                     Y_SKIRT + 0.01, Y_BELT, Z_B_PILLAR - 0.006, Z_B_PILLAR + 0.006, COL_BLACK_TRIM)
        trim.add_box(min(sx * W_HALF, sx * (W_HALF + 0.005)), max(sx * W_HALF, sx * (W_HALF + 0.005)),
                     0.72, Y_BELT, 1.46, 1.472, COL_BLACK_TRIM)
        # Sleek black horizontal cab door handle right below window sill (exact photo position!)
        trim.add_box_center(sx * (W_HALF + 0.016), 1.02, 0.44, 0.028, 0.036, 0.145, COL_BLACK_TRIM)
        # Small sleek round amber/clear fender side turn indicator ahead of door (visible in photo!)
        trim.add_box_center(sx * (W_HALF + 0.008), 0.90, 1.56, 0.014, 0.026, 0.044, COL_CHROME)

        # Modern rounded black side wing mirror mounted on triangular corner gusset (mat = 11!)
        trim.add_tube([(sx * 0.94, 1.24, 1.32), (sx * 1.12, 1.27, 1.28)], 0.018, 6, COL_BLACK_TRIM)
        mx, my, mz = sx * 1.12, 1.32, 1.27
        trim.add_box_center(mx, my, mz, 0.12, 0.21, 0.075, COL_BLACK_TRIM)
        mir_part.add_quad(
            (mx + 0.048, my - 0.085, mz - 0.040),
            (mx - 0.048, my - 0.085, mz - 0.040),
            (mx - 0.048, my + 0.085, mz - 0.040),
            (mx + 0.048, my + 0.085, mz - 0.040),
            COL_MIRROR, MAT_MIRROR, desired_n=(0, 0, -1),
        )

    # -----------------------------------------------------------------------
    # 5. SCULPTED WHITE CARGO SIDES + EXACT MODERN NOVA POSHTA LIVERY FROM PHOTO!
    # -----------------------------------------------------------------------
    for sx in (-1.0, 1.0):
        x_b0, x_b1 = sx * W_HALF, sx * W_ROOF_SIDE
        x_i0, x_i1 = sx * (W_HALF - WALL_T), sx * (W_ROOF_SIDE - WALL_T)
        dn_out = v_norm((sx, 0.18, 0.0))
        dn_in = v_norm((-sx, -0.18, 0.0))
        z0 = Z_REAR + 0.04
        z1 = Z_B_PILLAR - 0.05

        # Smooth white sloped upper cargo side wall (y = Y_BELT .. Y_ROOF_SIDE)
        body.add_quad((x_b0, Y_BELT, z0), (x_b0, Y_BELT, z1), (x_b1, Y_ROOF_SIDE, z1), (x_b1, Y_ROOF_SIDE, z0),
                      COL_WHITE, MAT_OPAQUE, desired_n=dn_out)
        # Inner grey cargo wall
        body.add_quad((x_i0, Y_BELT, z1), (x_i0, Y_BELT, z0), (x_i1, Y_ROOF_SIDE, z0), (x_i1, Y_ROOF_SIDE, z1),
                      COL_CARGO_WALL, MAT_OPAQUE, desired_n=dn_in)

        # Subtle embossed rear side panel window outline (crisp thin groove like Berlingo/Partner in photo!)
        def add_side_groove(za, ya, zb, yb):
            xa = sx * (side_x_of_y(ya) + 0.004)
            xb = sx * (side_x_of_y(yb) + 0.004)
            trim.add_tube([(xa, ya, za), (xb, yb, zb)], 0.0045, 5, COL_WHITE_SHADE)

        add_side_groove(-2.12, 1.00, 0.04, 1.00)
        add_side_groove(-2.06, 1.71, -0.02, 1.71)
        add_side_groove(0.04, 1.00, -0.02, 1.71)
        add_side_groove(-2.12, 1.00, -2.06, 1.71)

        # Square fuel filler flap outline on LEFT side (+X) right ahead of rear wheel arch (from photo!)
        if sx > 0:
            fx0, fx1 = W_HALF + 0.001, W_HALF + 0.007
            trim.add_box(fx0, fx1, 0.74, 0.750, -1.30, -1.04, COL_WHITE_SHADE)
            trim.add_box(fx0, fx1, 0.93, 0.940, -1.30, -1.04, COL_WHITE_SHADE)
            trim.add_box(fx0, fx1, 0.74, 0.940, -1.30, -1.29, COL_WHITE_SHADE)
            trim.add_box(fx0, fx1, 0.74, 0.940, -1.05, -1.04, COL_WHITE_SHADE)

        # 1) BOTTOM RED ROUNDED UPWARD CHEVRON (▲) rising from sill behind the black Airbump cladding!
        draw_rounded_chevron_side(trim, sx, Y_SKIRT, 0.92, 0.26, 0.82, side_x_of_y, Y_BELT, COL_NP_RED)

        # 2) CHUNKY MATTE-BLACK LOWER SIDE PROTECTOR CLADDING ("Airbump", split cleanly at door seam!)
        # Front door section (z = +0.20 .. +0.98) + Rear quarter section (z = -0.36 .. +0.16)
        add_airbump_cladding(trim, sx, 0.20, 0.98, 0.44, 0.61, W_HALF, depth=0.025)
        add_airbump_cladding(trim, sx, -0.36, 0.16, 0.44, 0.61, W_HALF, depth=0.025)

        # 3) TOP RED ROUNDED DOWNWARD CHEVRON (▼) + EXACT H-LOGO + TWO-LINE "НОВА / ПОШТА"!
        if sx > 0:
            # LEFT SIDE (+X, EXACT side from user's photo! Viewer's left = +Z, right = -Z)
            draw_rounded_chevron_side(trim, sx, Y_ROOF_SIDE, 1.40, -1.04, 0.78, side_x_of_y, Y_BELT, COL_NP_RED)
            # Exact Nova Poshta logo right behind B-pillar seam (z = -0.26, y = 1.15)
            def map_l(u, v):
                z_p = -0.26 - u * 0.21
                y_p = 1.15 + v * 0.21
                return (side_x_of_y(y_p) + 0.008, y_p, z_p)
            draw_nova_poshta_logo_uv(trim, map_l, dn_out, COL_NP_RED)
            # Two-line bold stacked "НОВА" / "ПОШТА" left-aligned right beside the logo!
            draw_text_side_curved(trim, "НОВА", -0.56, 1.24, 0.145, 0.165, 0.026, COL_NP_RED, sx, side_x_of_y, align="left")
            draw_text_side_curved(trim, "ПОШТА", -0.56, 1.03, 0.145, 0.165, 0.026, COL_NP_RED, sx, side_x_of_y, align="left")
        else:
            # RIGHT SIDE (-X, Viewer's left = -Z, right = +Z -> 100% left-to-right readable!)
            draw_rounded_chevron_side(trim, sx, Y_ROOF_SIDE, 1.40, -0.84, 0.78, side_x_of_y, Y_BELT, COL_NP_RED)
            # Exact Nova Poshta logo on viewer's left (z = -1.68, y = 1.15)
            def map_r(u, v):
                z_p = -1.68 + u * 0.21
                y_p = 1.15 + v * 0.21
                return (-(side_x_of_y(y_p) + 0.008), y_p, z_p)
            draw_nova_poshta_logo_uv(trim, map_r, dn_out, COL_NP_RED)
            # Two-line bold stacked "НОВА" / "ПОШТА" left-aligned right beside the logo!
            draw_text_side_curved(trim, "НОВА", -1.38, 1.24, 0.145, 0.165, 0.026, COL_NP_RED, sx, side_x_of_y, align="left")
            draw_text_side_curved(trim, "ПОШТА", -1.38, 1.03, 0.145, 0.165, 0.026, COL_NP_RED, sx, side_x_of_y, align="left")

    # -----------------------------------------------------------------------
    # 6. SLEEK CROWNED WHITE ROOF WITH MATCHING RED ROOF-EDGE CHEVRON WRAP & ANTENNA
    # -----------------------------------------------------------------------
    def roof_ring(z, w_side, y_side, y_peak):
        h = y_peak - y_side
        return [
            (-w_side, y_side, z),
            (-w_side * 0.86, y_side + h * 0.52, z),
            (-w_side * 0.54, y_side + h * 0.90, z),
            (0.0, y_peak, z),
            (w_side * 0.54, y_side + h * 0.90, z),
            (w_side * 0.86, y_side + h * 0.52, z),
            (w_side, y_side, z),
        ]

    roof_sections = [
        roof_ring(Z_REAR + 0.02, W_ROOF_SIDE, Y_ROOF_SIDE, Y_ROOF_TOP),
        roof_ring(0.56, W_ROOF_SIDE, Y_ROOF_SIDE, Y_ROOF_TOP),
        roof_ring(0.70, W_ROOF_SIDE * 0.98, Y_ROOF_SIDE, Y_ROOF_TOP - 0.03),
        roof_ring(Z_WINDSHIELD_TOP, W_ROOF_SIDE * 0.95, Y_ROOF_SIDE, Y_ROOF_TOP - 0.08),
    ]
    body.add_lofted_profiles(roof_sections, COL_WHITE, MAT_OPAQUE, ref_y=1.20)

    # Close front windshield header edge of white roof
    fr = roof_sections[-1]
    for i in range(len(fr) - 1):
        p0, p1 = fr[i], fr[i + 1]
        body.add_quad((p0[0], Y_ROOF_SIDE, p0[2]), (p1[0], Y_ROOF_SIDE, p1[2]),
                      p1, p0, COL_WHITE, MAT_OPAQUE, desired_n=(0, 0, 1))

    # Red chevron continuation wrapping seamlessly onto the curved white roof shoulders!
    for sx, z_c in [(1.0, -1.04), (-1.0, -0.84)]:
        za, zb = z_c - 0.78, z_c + 0.78
        p_s0 = (sx * (W_ROOF_SIDE + 0.005), Y_ROOF_SIDE, za)
        p_s1 = (sx * (W_ROOF_SIDE + 0.005), Y_ROOF_SIDE, zb)
        p_m0 = (sx * (W_ROOF_SIDE * 0.86 + 0.005), Y_ROOF_SIDE + (Y_ROOF_TOP - Y_ROOF_SIDE) * 0.52 + 0.005, za + 0.06)
        p_m1 = (sx * (W_ROOF_SIDE * 0.86 + 0.005), Y_ROOF_SIDE + (Y_ROOF_TOP - Y_ROOF_SIDE) * 0.52 + 0.005, zb - 0.06)
        p_t0 = (sx * (W_ROOF_SIDE * 0.54), Y_ROOF_SIDE + (Y_ROOF_TOP - Y_ROOF_SIDE) * 0.90 + 0.006, za + 0.16)
        p_t1 = (sx * (W_ROOF_SIDE * 0.54), Y_ROOF_SIDE + (Y_ROOF_TOP - Y_ROOF_SIDE) * 0.90 + 0.006, zb - 0.16)
        trim.add_quad(p_s0, p_s1, p_m1, p_m0, COL_NP_RED, MAT_OPAQUE, desired_n=v_norm((sx * 0.6, 0.8, 0.0)))
        trim.add_quad(p_m0, p_m1, p_t1, p_t0, COL_NP_RED, MAT_OPAQUE, desired_n=v_norm((sx * 0.3, 0.95, 0.0)))

    # Interior ceiling headliner (100% solid & light-tight when rear doors open!)
    van_int.add_box(-(W_ROOF_SIDE - 0.08), (W_ROOF_SIDE - 0.08), 1.76, 1.80, Z_REAR + 0.05, 0.72, COL_CARGO_CEILING)
    # Sleek modern roof stub antenna at front center of roof
    trim.add_box_center(0.0, Y_ROOF_TOP - 0.04, 0.72, 0.032, 0.024, 0.050, COL_BLACK_TRIM)
    trim.add_tube([(0.0, Y_ROOF_TOP - 0.03, 0.72), (0.0, Y_ROOF_TOP + 0.28, 0.44)], 0.005, 6, COL_BLACK_TRIM)

    # -----------------------------------------------------------------------
    # 7. REAR FRAME, BLACK BUMPER, VERTICAL MODERN TAIL LIGHTS, EXHAUST & DOUBLE DOORS
    # -----------------------------------------------------------------------
    # Matte-black rear bumper (sleek modern wraparound)
    body.add_box(-W_HALF, W_HALF, Y_SKIRT, 0.50, Z_REAR - 0.035, Z_REAR + 0.08, COL_CLADDING)
    trim.add_box(-0.66, 0.66, 0.495, 0.510, Z_REAR - 0.032, Z_REAR + 0.01, COL_BLACK_TRIM)

    # Rear corner D-pillars framing the open rear doorway (x = ±0.76 .. ±side_x(y))
    for sx in (-1.0, 1.0):
        xa, xb = (0.76, W_HALF) if sx > 0 else (-W_HALF, -0.76)
        body.add_box(xa, xb, 0.50, Y_BELT, Z_REAR - 0.01, Z_REAR + 0.08, COL_WHITE)
        # Sloped upper D-pillar following tumblehome up to roof side
        p00 = (sx * 0.76, Y_BELT, Z_REAR - 0.01)
        p10 = (sx * W_HALF, Y_BELT, Z_REAR - 0.01)
        p11 = (sx * W_ROOF_SIDE, Y_ROOF_SIDE, Z_REAR - 0.01)
        p01 = (sx * 0.76, Y_ROOF_SIDE, Z_REAR - 0.01)
        body.add_quad(p00, p10, p11, p01, COL_WHITE, MAT_OPAQUE, desired_n=(0, 0, -1))
        body.add_quad((sx * 0.76, Y_BELT, Z_REAR + 0.06), (sx * 0.76, Y_BELT, Z_REAR - 0.01),
                      (sx * 0.76, Y_ROOF_SIDE, Z_REAR - 0.01), (sx * 0.76, Y_ROOF_SIDE, Z_REAR + 0.06),
                      COL_CARGO_WALL, MAT_OPAQUE, desired_n=(-sx, 0, 0))

    # Rear curved roof header above the rear double doors (y = 1.72 .. 1.90)
    rr = roof_sections[0]
    for i in range(len(rr) - 1):
        p0, p1 = rr[i], rr[i + 1]
        y_low = 1.72 if (abs(p0[0]) < 0.78 and abs(p1[0]) < 0.78) else Y_ROOF_SIDE
        body.add_quad((p1[0], y_low, p1[2]), (p0[0], y_low, p0[2]),
                      p0, p1, COL_WHITE, MAT_OPAQUE, desired_n=(0, 0, -1))
    body.add_box(-0.78, 0.78, 1.72, 1.79, Z_REAR - 0.01, Z_REAR + 0.08, COL_WHITE)
    # High-mounted third brake light
    trim.add_box_center(0.0, 1.81, Z_REAR + 0.005, 0.22, 0.036, 0.022, COL_BLACK_TRIM)
    trim.add_box_center(0.0, 1.81, Z_REAR - 0.008, 0.19, 0.024, 0.010, COL_TAIL_RED)

    # Rear doorway black perimeter rubber seal
    trim.add_box(-0.77, 0.77, 0.49, 0.51, Z_REAR - 0.01, Z_REAR + 0.05, COL_BLACK_TRIM)
    trim.add_box(-0.77, 0.77, 1.71, 1.73, Z_REAR - 0.01, Z_REAR + 0.05, COL_BLACK_TRIM)
    trim.add_box(0.75, 0.775, 0.50, 1.72, Z_REAR - 0.01, Z_REAR + 0.05, COL_BLACK_TRIM)
    trim.add_box(-0.775, -0.75, 0.50, 1.72, Z_REAR - 0.01, Z_REAR + 0.05, COL_BLACK_TRIM)

    # Modern Vertical Tail Light Clusters flanking rear doors
    for sx, tail_p, bak_p in [(1.0, rl_l, rb_l), (-1.0, rl_r, rb_r)]:
        lx = sx * 0.855
        trim.add_box_center(lx, 0.90, Z_REAR - 0.006, 0.140, 0.58, 0.032, COL_BLACK_TRIM)
        tail_p.add_box_center(lx, 1.08, Z_REAR - 0.024, 0.114, 0.18, 0.012, COL_TAIL_RED, MAT_EMISSIVE)
        tail_p.add_box_center(lx, 0.90, Z_REAR - 0.024, 0.114, 0.14, 0.012, COL_AMBER, MAT_EMISSIVE)
        bak_p.add_box_center(lx, 0.76, Z_REAR - 0.024, 0.114, 0.10, 0.012, COL_BACKUP, MAT_EMISSIVE)
        tail_p.add_box_center(lx, 0.66, Z_REAR - 0.024, 0.114, 0.07, 0.012, COL_TAIL_RED, MAT_EMISSIVE)

    exhaust.add_cylinder_z(0.58, 0.28, Z_REAR - 0.02, Z_REAR + 0.45, 0.028, 12, COL_EXHAUST, cap_front=False, cap_back=True)

    # Build the two outward-swinging rear cargo doors (135 deg outward on O!)
    build_rear_door_leaf(door_rear_l, is_left=True)
    build_rear_door_leaf(door_rear_r, is_left=False)

    # -----------------------------------------------------------------------
    # 8. CAB INTERIOR (DASH, SEATS, BULKHEAD) & CARGO BAY WITH NOVA POSHTA PARCELS
    # -----------------------------------------------------------------------
    van_int.add_box(-0.88, 0.88, Y_FLOOR, 1.08, 1.16, Z_WINDSHIELD_BOT - 0.02, COL_DASH)
    van_int.add_box(0.18, 0.74, 1.08, 1.18, 1.22, 1.48, COL_BLACK_TRIM)  # gauge cluster hood
    van_int.add_box(-0.14, 0.14, Y_FLOOR, 0.88, 0.96, 1.22, COL_DASH)    # center console
    van_int.add_tube([(0.06, 0.84, 1.06), (0.08, 1.00, 1.00)], 0.011, 6, COL_BLACK_TRIM)
    van_int.add_box_center(0.08, 1.02, 0.995, 0.038, 0.044, 0.038, COL_CLADDING_TOP)

    # Driver seat (local around cab_seat = (0.46, 0.56, 0.60))
    cab_seat.add_box_center(0.0, 0.14, 0.0, 0.34, 0.28, 0.34, COL_CHASSIS)
    cab_seat.add_box_center(0.0, 0.32, 0.03, 0.44, 0.09, 0.44, COL_SEAT_CUSHION)
    cab_seat.add_box_center(0.0, 0.64, -0.17, 0.44, 0.58, 0.09, COL_SEAT_FABRIC)
    cab_seat.add_box_center(0.0, 0.99, -0.18, 0.22, 0.15, 0.08, COL_SEAT_FABRIC)

    # 2-person front passenger bench matching [[passenger_seat]] at x=-0.06 and x=-0.50 (z=0.60)
    van_int.add_box(-0.76, 0.14, Y_FLOOR, Y_FLOOR + 0.30, 0.42, 0.80, COL_CHASSIS)
    van_int.add_box(-0.78, 0.16, Y_FLOOR + 0.30, Y_FLOOR + 0.40, 0.42, 0.84, COL_SEAT_CUSHION)
    van_int.add_box(-0.78, 0.16, Y_FLOOR + 0.38, Y_FLOOR + 0.96, 0.36, 0.46, COL_SEAT_FABRIC)
    for hx in (-0.06, -0.50):
        van_int.add_box_center(hx, Y_FLOOR + 1.04, 0.41, 0.21, 0.15, 0.08, COL_SEAT_FABRIC)

    # Steel Partition Bulkhead between cab and cargo bay (z = 0.14 .. 0.18, tucked neatly inside tumblehome!)
    van_int.add_box(-(W_HALF - WALL_T), (W_HALF - WALL_T), Y_FLOOR, Y_BELT, 0.14, 0.18, COL_CARGO_WALL)
    van_int.add_box(-(W_ROOF_SIDE - 0.06), -0.32, Y_BELT, Y_ROOF_SIDE - 0.02, 0.14, 0.18, COL_CARGO_WALL)
    van_int.add_box(0.32, (W_ROOF_SIDE - 0.06), Y_BELT, Y_ROOF_SIDE - 0.02, 0.14, 0.18, COL_CARGO_WALL)
    van_int.add_box(-0.32, 0.32, 1.56, Y_ROOF_SIDE - 0.02, 0.14, 0.18, COL_CARGO_WALL)
    for bx in (-0.20, -0.07, 0.07, 0.20):
        van_int.add_box(bx - 0.007, bx + 0.007, Y_BELT, 1.56, 0.152, 0.168, COL_CHASSIS)

    # Interior Cargo Bay Side Structural Ribs (stopping cleanly below tumblehome y = Y_BELT)
    for rz in (-2.04, -1.48, -0.92, -0.36):
        van_int.add_box(W_HALF - WALL_T - 0.022, W_HALF - WALL_T, Y_FLOOR, Y_BELT - 0.02, rz - 0.02, rz + 0.02, COL_CHASSIS)
        van_int.add_box(-(W_HALF - WALL_T), -(W_HALF - WALL_T) + 0.022, Y_FLOOR, Y_BELT - 0.02, rz - 0.02, rz + 0.02, COL_CHASSIS)

    # Stacked Nova Poshta craft cardboard parcels visible immediately when rear doors swing open!
    add_nova_poshta_parcel(van_int, 0.38, Y_FLOOR, -1.96, 0.50, 0.38, 0.46, alt_kraft=False, yaw_deg=4.0)
    add_nova_poshta_parcel(van_int, 0.40, Y_FLOOR + 0.38, -1.94, 0.40, 0.28, 0.38, alt_kraft=True, yaw_deg=-5.0)
    add_nova_poshta_parcel(van_int, -0.40, Y_FLOOR, -1.98, 0.52, 0.42, 0.44, alt_kraft=True, yaw_deg=-3.0)
    add_nova_poshta_parcel(van_int, -0.38, Y_FLOOR + 0.42, -1.96, 0.38, 0.26, 0.36, alt_kraft=False, yaw_deg=7.0)
    add_nova_poshta_parcel(van_int, -0.02, Y_FLOOR, -1.52, 0.44, 0.32, 0.40, alt_kraft=False, yaw_deg=-6.0)
    add_nova_poshta_parcel(van_int, 0.02, Y_FLOOR + 0.32, -1.50, 0.30, 0.20, 0.28, alt_kraft=True, yaw_deg=10.0)
    add_nova_poshta_parcel(van_int, 0.42, Y_FLOOR, -0.68, 0.56, 0.46, 0.54, alt_kraft=True, yaw_deg=2.0)
    add_nova_poshta_parcel(van_int, -0.42, Y_FLOOR, -0.62, 0.54, 0.42, 0.52, alt_kraft=False, yaw_deg=-2.0)

    # -----------------------------------------------------------------------
    # 9. STEERING WHEEL (local to cab_wheel at (0.46, 1.14, 1.06))
    # -----------------------------------------------------------------------
    rim_r = 0.175
    rim_pts = []
    tilt_rad = math.radians(52.0)
    ct, st = math.cos(tilt_rad), math.sin(tilt_rad)
    for i in range(24):
        a = 2.0 * math.pi * i / 24
        rim_pts.append((rim_r * math.cos(a), rim_r * math.sin(a) * st, rim_r * math.sin(a) * ct))
    cab_wheel.add_tube(rim_pts, 0.017, 8, COL_BLACK_TRIM, closed=True)
    cab_wheel.add_box_center(0.0, 0.0, 0.0, 0.10, 0.070, 0.070, COL_DASH)
    cab_wheel.add_tube([(-rim_r, 0.0, 0.0), (rim_r, 0.0, 0.0)], 0.013, 6, COL_BLACK_TRIM)
    cab_wheel.add_tube([(0.0, 0.0, 0.0), (0.0, -rim_r * st, -rim_r * ct)], 0.013, 6, COL_BLACK_TRIM)
    cab_wheel.add_tube([(0.0, 0.0, 0.0), (0.0, -0.26, 0.24)], 0.025, 10, COL_CHASSIS)

    # -----------------------------------------------------------------------
    # 10. FOUR INDEPENDENT WHEELS (12-hole silver steel wheels matching photo!)
    # -----------------------------------------------------------------------
    build_wheel(w_fl, is_left=True)
    build_wheel(w_fr, is_left=False)
    build_wheel(w_rl, is_left=True)
    build_wheel(w_rr, is_left=False)

    return mb.write(out_path)


if __name__ == "__main__":
    script_dir = pathlib.Path(__file__).resolve().parent
    out_file = script_dir.parent / "mod" / "sprinter.mesh"
    n_parts, n_draws, n_verts, n_idx, n_bytes = build_sprinter_mesh(out_file)
    print(f"Wrote {out_file}")
    print(f"  DIGM v2: parts={n_parts}, draws={n_draws}, verts={n_verts}, indices={n_idx}, tris={n_idx // 3}, size={n_bytes:,} bytes ({n_bytes / 1024:.1f} KB)")
