#!/usr/bin/env python3
"""
Direct DIGM v2 (.mesh) generator for the yellow Ukrainian Bohdan A092 city bus
(Kyiv Route 578, plate AA 1754 TP) for Dirt Town (Format 2).

Coordinate system (verified from reference truck.mesh / bd160.toml):
  +X = Left (driver side, LHD)
  +Y = Up (Y = 0 ground plane)
  +Z = Forward (-X = Right / curbside passenger doors)
  Triangle winding: Right-handed CCW outward ((e1 x e2) . normal > 0)

Usage:
  python tools/build_bohdan_mesh.py
  -> writes mod/bohdan.mesh
"""

import math
import pathlib
import struct

# Material IDs observed in Dirt Town Format 2 DIGM v2 meshes
MAT_GLASS = 5
MAT_EMISSIVE = 6
MAT_OPAQUE = 10
MAT_MIRROR = 11

# Color palette (RGBA8) matched to Kyiv Route 578 Bohdan A092 reference photo
COL_YELLOW = (244, 190, 10, 255)
COL_YELLOW_DARK = (218, 166, 8, 255)
COL_YELLOW_BUMPER = (238, 184, 12, 255)
COL_BLACK_TRIM = (24, 26, 30, 255)
COL_RUBBER = (28, 30, 34, 255)
COL_CHASSIS = (34, 37, 42, 255)
COL_CHROME = (196, 202, 210, 255)
COL_STEEL_RIM = (156, 162, 168, 255)
COL_STEEL_HUB = (88, 92, 98, 255)
COL_TIRE = (30, 33, 37, 255)
COL_TIRE_SIDE = (38, 41, 46, 255)
COL_GLASS = (66, 88, 104, 255)
COL_MIRROR = (188, 204, 218, 255)
COL_ROOF_HATCH = (232, 228, 214, 255)
COL_HEADLAMP = (255, 250, 232, 255)
COL_AMBER = (255, 162, 18, 255)
COL_TAIL_RED = (235, 28, 24, 255)
COL_BACKUP = (240, 246, 255, 255)
COL_EXHAUST = (72, 74, 78, 255)

# Interior palette (visible through panoramic glass)
COL_FLOOR = (56, 60, 64, 255)
COL_INT_WALL = (204, 200, 188, 255)
COL_INT_CEILING = (218, 216, 208, 255)
COL_DASH = (36, 39, 44, 255)
COL_SEAT_GREEN = (32, 92, 68, 255)
COL_SEAT_CUSHION = (44, 48, 54, 255)
COL_CURTAIN_BLUE = (26, 48, 114, 255)
COL_CURTAIN_FRINGE = (214, 180, 86, 255)
COL_HANDRAIL = (242, 194, 20, 255)

# Kyiv 578 route sign & Ukrainian plate colors
COL_SIGN_BLUE = (24, 128, 212, 255)
COL_SIGN_YELLOW = (250, 218, 36, 255)
COL_SIGN_RED = (208, 32, 26, 255)
COL_PLATE_WHITE = (242, 244, 248, 255)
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
        # material_id -> (verts: list[(x,y,z,nx,ny,nz,r,g,b,a)], indices: list[int])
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
        # +X
        if all_f or "+x" in faces:
            self.add_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), col, mat, (1, 0, 0))
        # -X
        if all_f or "-x" in faces:
            self.add_quad((x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (x0, y0, z0), col, mat, (-1, 0, 0))
        # +Y
        if all_f or "+y" in faces:
            self.add_quad((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), col, mat, (0, 1, 0))
        # -Y
        if all_f or "-y" in faces:
            self.add_quad((x0, y0, z1), (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), col, mat, (0, -1, 0))
        # +Z
        if all_f or "+z" in faces:
            self.add_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), col, mat, (0, 0, 1))
        # -Z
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
            # Outward radial check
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

    def add_disc_z(self, cx, cy, z_pos, rx, ry, segs, col, mat=MAT_OPAQUE, facing_z=1.0):
        dn = (0.0, 0.0, 1.0) if facing_z > 0 else (0.0, 0.0, -1.0)
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            p0 = (cx + rx * math.cos(a0), cy + ry * math.sin(a0), z_pos)
            p1 = (cx + rx * math.cos(a1), cy + ry * math.sin(a1), z_pos)
            self.add_tri((cx, cy, z_pos), p0, p1, col, mat, desired_n=dn)

    def add_disc_x(self, x_pos, cy, cz, ry, rz, segs, col, mat=MAT_OPAQUE, facing_x=-1.0):
        dn = (1.0, 0.0, 0.0) if facing_x > 0 else (-1.0, 0.0, 0.0)
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            p0 = (x_pos, cy + ry * math.sin(a0), cz + rz * math.cos(a0))
            p1 = (x_pos, cy + ry * math.sin(a1), cz + rz * math.cos(a1))
            self.add_tri((x_pos, cy, cz), p0, p1, col, mat, desired_n=dn)

    def add_tube(self, pts, radius, segs, col, mat=MAT_OPAQUE, closed=False):
        """Sweeps a circular tube along a 3D polyline."""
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

    def add_extruded_strip_z(self, z0, z1, profile_xy, col, mat=MAT_OPAQUE, cap_z0=False, cap_z1=False):
        """Extrudes an open/closed XY profile from z0 to z1 with outward normals."""
        for i in range(len(profile_xy) - 1):
            x0, y0 = profile_xy[i]
            x1, y1 = profile_xy[i + 1]
            dx, dy = x1 - x0, y1 - y0
            # Right-hand outward normal in XY for profile ordered from -X to +X over top (+Y)
            nx, ny = -dy, dx
            dn = v_norm((nx, ny, 0.0))
            p00 = (x0, y0, z0)
            p10 = (x1, y1, z0)
            p11 = (x1, y1, z1)
            p01 = (x0, y0, z1)
            self.add_quad(p00, p10, p11, p01, col, mat, desired_n=dn)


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
        # Header: magic, version=2, n_parts, n_draws, n_verts, n_idx
        out.extend(struct.pack("<4sIIIII", b"DIGM", 2, len(self.parts), len(draws), len(all_verts), len(all_indices)))

        # Parts (64 bytes each)
        for p in self.parts:
            name_b = p.name.encode("ascii")[:31]
            name_b = name_b + b"\x00" * (32 - len(name_b))
            out.extend(name_b)
            out.extend(struct.pack("<i7f", p.parent, p.pos[0], p.pos[1], p.pos[2], p.rot[0], p.rot[1], p.rot[2], p.rot[3]))

        # Draws (20 bytes each)
        for d in draws:
            out.extend(struct.pack("<5I", *d))

        # Vertices (28 bytes each)
        for v in all_verts:
            out.extend(struct.pack("<6f4B", *v))

        # Indices (uint32)
        for idx in all_indices:
            out.extend(struct.pack("<I", idx))

        out_path = pathlib.Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(out)
        return len(self.parts), len(draws), len(all_verts), len(all_indices), len(out)


# ---------------------------------------------------------------------------
# Crisp 5x7 Bitmap Font Helper (for legible "578" and "AA 1754 TP" geometry!)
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
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}


def draw_text_z(part, text, cx, cy, z_pos, char_w, char_h, spacing, col, facing_z=1.0, tilt_dz_per_y=0.0):
    """Draws crisp pixel-block text on a front (+Z) or rear (-Z) plane.
    In Dirt Town (+X left, +Y up, +Z forward):
      - Front face (facing_z > 0): observer looks toward -Z, so screen-right is +X (dir_x = +1).
      - Rear face  (facing_z < 0): observer looks toward +Z, so screen-right is -X (dir_x = -1).
    """
    n = len(text)
    total_w = n * char_w + max(0, n - 1) * spacing
    dir_x = 1.0 if facing_z > 0 else -1.0  # left-to-right when viewed from outside
    start_x = cx - dir_x * (total_w * 0.5)
    px_w = char_w / 5.0
    px_h = char_h / 7.0
    dn = (0.0, 0.0, 1.0) if facing_z > 0 else (0.0, 0.0, -1.0)

    for ci, ch in enumerate(text):
        glyph = FONT_5X7.get(ch.upper(), FONT_5X7[" "])
        gx0 = start_x + dir_x * ci * (char_w + spacing)
        for row_i, row in enumerate(glyph):
            y_top = cy + char_h * 0.5 - row_i * px_h
            y_bot = y_top - px_h
            for col_i, bit in enumerate(row):
                if bit != "1":
                    continue
                xa = gx0 + dir_x * col_i * px_w
                xb = xa + dir_x * px_w
                zt = z_pos + (y_top - cy) * tilt_dz_per_y
                zb = z_pos + (y_bot - cy) * tilt_dz_per_y
                part.add_quad((xa, y_bot, zb), (xb, y_bot, zb), (xb, y_top, zt), (xa, y_top, zt), col, MAT_OPAQUE, desired_n=dn)


def draw_text_x(part, text, x_pos, cy, cz, char_w, char_h, spacing, col, facing_x=-1.0):
    """Draws crisp pixel-block text on the right (-X) or left (+X) side plane.
    Looking at the right side (-X) from outside: screen-left is -Z (rear), screen-right is +Z (front).
    """
    n = len(text)
    total_w = n * char_w + max(0, n - 1) * spacing
    dir_z = 1.0 if facing_x < 0 else -1.0
    start_z = cz - dir_z * (total_w * 0.5)
    px_w = char_w / 5.0
    px_h = char_h / 7.0
    dn = (1.0, 0.0, 0.0) if facing_x > 0 else (-1.0, 0.0, 0.0)

    for ci, ch in enumerate(text):
        glyph = FONT_5X7.get(ch.upper(), FONT_5X7[" "])
        gz0 = start_z + dir_z * ci * (char_w + spacing)
        for row_i, row in enumerate(glyph):
            y_top = cy + char_h * 0.5 - row_i * px_h
            y_bot = y_top - px_h
            for col_i, bit in enumerate(row):
                if bit != "1":
                    continue
                za = gz0 + dir_z * col_i * px_w
                zb = za + dir_z * px_w
                part.add_quad((x_pos, y_bot, za), (x_pos, y_bot, zb), (x_pos, y_top, zb), (x_pos, y_top, za), col, MAT_OPAQUE, desired_n=dn)


# ---------------------------------------------------------------------------
# Bohdan A092 Geometry Builders
# ---------------------------------------------------------------------------

def build_wheel(part, is_left=True, is_rear=False):
    """Builds a detailed Bohdan A092 commercial 215/75 R17.5 wheel centered at local (0, 0, 0).
    Radius = 0.40 m, Rim radius = 0.235 m, Width = 0.225 m.
    Features:
      - Smooth rounded commercial tire sidewall profile (no boxy cylinder edge!)
      - 3D circumferential ribs + 32 shoulder tread lugs around the tire
      - Front: convex Isuzu/Bohdan stamped steel wheel with 6 lug nuts & center hub
      - Rear: deep-dish dual-style commercial wheel cavity with recessed hub & bolts
    Outward face is +X for left wheels, -X for right wheels.
    """
    radius = 0.40
    rim_r = 0.235
    width = 0.225
    segs = 32
    out_dir = 1.0 if is_left else -1.0
    half_w = width * 0.5
    x_out = out_dir * half_w
    x_in = -x_out

    # 1. Smooth Lathe Profile for Tire Carcass (x_signed_from_center, r)
    # Builds rounded bead -> bulging sidewall -> curved shoulder -> flat tread crown with 3 ribs
    profile = [
        (-half_w * 0.88, rim_r),
        (-half_w * 0.98, rim_r + 0.045),
        (-half_w * 1.02, rim_r + 0.100),   # subtle sidewall bulge
        (-half_w * 0.94, radius - 0.032),  # curved shoulder
        (-half_w * 0.78, radius - 0.008),  # outer tread edge
        (-half_w * 0.40, radius - 0.005),
        (-half_w * 0.30, radius - 0.015),  # longitudinal groove 1
        (-half_w * 0.22, radius - 0.004),
        (0.0,            radius - 0.003),  # center rib
        (half_w * 0.22,  radius - 0.004),
        (half_w * 0.30,  radius - 0.015),  # longitudinal groove 2
        (half_w * 0.40,  radius - 0.005),
        (half_w * 0.78,  radius - 0.008),
        (half_w * 0.94,  radius - 0.032),
        (half_w * 1.02,  rim_r + 0.100),
        (half_w * 0.98,  rim_r + 0.045),
        (half_w * 0.88,  rim_r),
    ]

    for p_i in range(len(profile) - 1):
        xa, ra = profile[p_i]
        xb, rb = profile[p_i + 1]
        is_tread = (abs(xa) <= half_w * 0.80 and abs(xb) <= half_w * 0.80)
        col = COL_TIRE if is_tread else COL_TIRE_SIDE
        # Outward profile normal in (x, r) plane
        dx = xb - xa
        dr = rb - ra
        # Since profile moves from -x to +x over top (+r), outward normal is (-dr, +dx)
        nx_p, nr_p = -dr, dx
        nl = math.sqrt(nx_p * nx_p + nr_p * nr_p) or 1.0
        nx_p, nr_p = nx_p / nl, nr_p / nl
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            p00 = (xa, ra * s0, ra * c0)
            p01 = (xa, ra * s1, ra * c1)
            p10 = (xb, rb * s0, rb * c0)
            p11 = (xb, rb * s1, rb * c1)
            n0 = v_norm((nx_p, nr_p * s0, nr_p * c0))
            n1 = v_norm((nx_p, nr_p * s1, nr_p * c1))
            mid_n = v_norm((nx_p, nr_p * (s0 + s1) * 0.5, nr_p * (c0 + c1) * 0.5))
            part.add_tri(p00, p10, p11, col, MAT_OPAQUE, n0=n0, n1=n0, n2=n1, desired_n=mid_n)
            part.add_tri(p00, p11, p01, col, MAT_OPAQUE, n0=n0, n1=n1, n2=n1, desired_n=mid_n)

    # 2. 3D Shoulder Tread Blocks around the tire (breaks up smooth cylinder silhouette!)
    n_lugs = 28
    lug_r_in = radius - 0.011
    lug_r_out = radius + 0.004
    for i in range(n_lugs):
        a0 = 2.0 * math.pi * i / n_lugs
        a1 = a0 + (2.0 * math.pi / n_lugs) * 0.58
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        mid_n = v_norm((0.0, (s0 + s1) * 0.5, (c0 + c1) * 0.5))
        for side_s in (-1.0, 1.0):
            # Outer shoulder tread lug
            x0 = side_s * (half_w * 0.42)
            x1 = side_s * (half_w * 0.78)
            if x0 > x1:
                x0, x1 = x1, x0
            # Top face of lug
            p00 = (x0, lug_r_out * s0, lug_r_out * c0)
            p01 = (x0, lug_r_out * s1, lug_r_out * c1)
            p10 = (x1, lug_r_out * s0, lug_r_out * c0)
            p11 = (x1, lug_r_out * s1, lug_r_out * c1)
            part.add_quad(p00, p10, p11, p01, COL_TIRE, MAT_OPAQUE, desired_n=mid_n)
            # Leading & trailing vertical lug walls
            q00 = (x0, lug_r_in * s0, lug_r_in * c0)
            q10 = (x1, lug_r_in * s0, lug_r_in * c0)
            q01 = (x0, lug_r_in * s1, lug_r_in * c1)
            q11 = (x1, lug_r_in * s1, lug_r_in * c1)
            t0 = v_norm((0.0, -c0, s0))
            t1 = v_norm((0.0, c1, -s1))
            part.add_quad(q00, q10, p10, p00, COL_TIRE, MAT_OPAQUE, desired_n=t0)
            part.add_quad(p01, p11, q11, q01, COL_TIRE, MAT_OPAQUE, desired_n=t1)

    # 3. Inner Brake Drum / Backing Plate
    part.add_cylinder_x(x_in * 0.55, 0.0, 0.0, rim_r * 0.96, width * 0.36, 24, COL_CHASSIS, MAT_OPAQUE, cap_left=True, cap_right=True)

    # 4. Authentic Bohdan A092 / Isuzu Commercial 17.5" Stamped Steel Rim
    x_rim_lip = out_dir * (half_w * 0.88)
    # Outer rolled steel rim flange ring
    part.add_annulus_x(x_rim_lip, 0.0, 0.0, rim_r - 0.026, rim_r + 0.004, segs, COL_STEEL_RIM, MAT_OPAQUE, facing_x=out_dir)

    if is_rear:
        # Rear wheel: deep concave dish (classic dual-rear commercial bus look!)
        x_dish = x_rim_lip - out_dir * 0.115
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            ro = rim_r - 0.026
            ri = rim_r * 0.72
            p00 = (x_rim_lip, ro * s0, ro * c0)
            p01 = (x_rim_lip, ro * s1, ro * c1)
            p10 = (x_dish, ri * s0, ri * c0)
            p11 = (x_dish, ri * s1, ri * c1)
            dn = v_norm((out_dir * 0.35, -(s0 + s1) * 0.5, -(c0 + c1) * 0.5))
            part.add_quad(p00, p10, p11, p01, COL_STEEL_RIM, MAT_OPAQUE, desired_n=dn)
        # Inner steel mounting face
        part.add_annulus_x(x_dish, 0.0, 0.0, 0.068, rim_r * 0.72, segs, COL_STEEL_RIM, MAT_OPAQUE, facing_x=out_dir)
        # Deep-set axle hub sticking out from center of dish
        part.add_cylinder_x(x_dish + out_dir * 0.042, 0.0, 0.0, 0.068, 0.084, 16, COL_STEEL_HUB, MAT_OPAQUE, cap_left=True, cap_right=True)
        bolt_x = x_dish + out_dir * 0.012
        vent_x = x_dish + out_dir * 0.005
    else:
        # Front wheel: stepped outer ring -> convex domed Isuzu/Bohdan steel wheel center!
        x_step = x_rim_lip - out_dir * 0.028
        x_dome = x_rim_lip + out_dir * 0.014
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            r0 = rim_r - 0.026
            r1 = rim_r - 0.046
            r2 = 0.135
            # Short recessed bead step
            dn_step = v_norm((out_dir * 0.4, -(s0 + s1) * 0.5, -(c0 + c1) * 0.5))
            part.add_quad((x_rim_lip, r0 * s0, r0 * c0), (x_step, r1 * s0, r1 * c0),
                          (x_step, r1 * s1, r1 * c1), (x_rim_lip, r0 * s1, r0 * c1),
                          COL_STEEL_RIM, MAT_OPAQUE, desired_n=dn_step)
            # Convex steel wheel dome rising outward toward center
            dn_dome = v_norm((out_dir * 0.85, (s0 + s1) * 0.25, (c0 + c1) * 0.25))
            part.add_quad((x_step, r1 * s0, r1 * c0), (x_dome, r2 * s0, r2 * c0),
                          (x_dome, r2 * s1, r2 * c1), (x_step, r1 * s1, r1 * c1),
                          COL_STEEL_RIM, MAT_OPAQUE, desired_n=dn_dome)
        # Flat center lug face & protruding front axle cap
        part.add_annulus_x(x_dome, 0.0, 0.0, 0.056, 0.135, segs, COL_STEEL_RIM, MAT_OPAQUE, facing_x=out_dir)
        part.add_cylinder_x(x_dome + out_dir * 0.018, 0.0, 0.0, 0.056, 0.036, 16, COL_STEEL_HUB, MAT_OPAQUE, cap_left=True, cap_right=True)
        bolt_x = x_dome + out_dir * 0.010
        vent_x = (x_step + x_dome) * 0.5 + out_dir * 0.004

    # 6 Lug nuts + 6 dark stamped ventilation holes around steel rim
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        ly = 0.098 * math.sin(ang)
        lz = 0.098 * math.cos(ang)
        part.add_cylinder_x(bolt_x, ly, lz, 0.013, 0.022, 6, COL_CHASSIS, MAT_OPAQUE)
        vy = 0.158 * math.sin(ang + math.pi / 6.0)
        vz = 0.158 * math.cos(ang + math.pi / 6.0)
        part.add_cylinder_x(vent_x, vy, vz, 0.020, 0.010, 10, COL_CHASSIS, MAT_OPAQUE)


def build_side_lower_wall_with_arches(part, x_outer, x_inner, z_rear, z_front, y_bot, y_top, arches, col_outer, col_inner, cutouts=None):
    """Builds the lower yellow side skirt (from y_bot to y_top) with sealed dark wheelhouse
    tubs around wheel arches AND optional full-height doorway cutouts (list of (z0, z1)).
    """
    out_dir = 1.0 if x_outer > x_inner else -1.0
    dn_out = (out_dir, 0.0, 0.0)
    dn_in = (-out_dir, 0.0, 0.0)
    x_tub = out_dir * 0.60  # deep vertical inner wall (clears steered front wheel at 36 deg!)

    # Merge wheel arches and doorway cutouts into sorted non-overlapping intervals
    features = []
    for az, ar, ay in arches:
        features.append(("arch", az - ar, az + ar, (az, ar, ay)))
    for cz0, cz1 in (cutouts or []):
        features.append(("door", cz0, cz1, None))
    features.sort(key=lambda item: item[1])

    spans = []
    cur_z = z_rear
    for kind, f_start, f_end, fdata in features:
        if f_start > cur_z + 1e-4:
            spans.append(("solid", cur_z, f_start, None))
        spans.append((kind, f_start, f_end, fdata))
        cur_z = max(cur_z, f_end)
    if cur_z < z_front - 1e-4:
        spans.append(("solid", cur_z, z_front, None))

    for kind, za, zb, fdata in spans:
        if kind == "door":
            # Leave doorway open from y_bot..y_top for the hinged door & step well!
            continue
        elif kind == "solid":
            # Subdivide outer yellow skirt into ~0.28m grid so Dirt Town's per-vertex wheel
            # mud/dirt splatter stays localized near arches instead of streaking across long quads!
            nz_sub = max(1, int(math.ceil((zb - za) / 0.28)))
            ny_sub = 4
            dz_s = (zb - za) / nz_sub
            dy_s = (y_top - y_bot) / ny_sub
            for iz in range(nz_sub):
                sza = za + iz * dz_s
                szb = sza + dz_s
                for iy in range(ny_sub):
                    sya = y_bot + iy * dy_s
                    syb = sya + dy_s
                    part.add_quad((x_outer, sya, sza), (x_outer, syb, sza),
                                  (x_outer, syb, szb), (x_outer, sya, szb),
                                  col_outer, MAT_OPAQUE, desired_n=dn_out)
            # Top, bottom, and end caps of lower wall box
            part.add_box(min(x_outer, x_inner), max(x_outer, x_inner), y_bot, y_top, za, zb, col_outer, MAT_OPAQUE,
                         faces=("-x" if out_dir > 0 else "+x", "+y", "-y", "+z", "-z"))
            # Clean cream interior lower panel on inside face
            part.add_quad((x_inner - out_dir * 0.002, y_bot + 0.42, za), (x_inner - out_dir * 0.002, y_top, za),
                          (x_inner - out_dir * 0.002, y_top, zb), (x_inner - out_dir * 0.002, y_bot + 0.42, zb),
                          col_inner, MAT_OPAQUE, desired_n=dn_in)
        else:
            az, ar, ay = fdata
            n_arc = 16
            # 1. Outer spandrel & sealed curved dark wheelhouse ceiling liner all the way to x_tub
            for i in range(n_arc):
                t0 = math.pi * (1.0 - i / n_arc)
                t1 = math.pi * (1.0 - (i + 1) / n_arc)
                z0 = az + ar * math.cos(t0)
                y0 = max(y_bot, ay + ar * math.sin(t0))
                z1 = az + ar * math.cos(t1)
                y1 = max(y_bot, ay + ar * math.sin(t1))
                # Outer yellow wall above arch
                part.add_quad((x_outer, y0, z0), (x_outer, y1, z1), (x_outer, y_top, z1), (x_outer, y_top, z0),
                              col_outer, MAT_OPAQUE, desired_n=dn_out)
                # Inner cabin wall above arch
                part.add_quad((x_inner, y0, z0), (x_inner, y_top, z0), (x_inner, y_top, z1), (x_inner, y1, z1),
                              col_inner, MAT_OPAQUE, desired_n=dn_in)
                # Full-depth curved dark wheelhouse roof/liner (double-sided so completely light-tight!)
                rn = v_norm((0.0, -math.sin((t0 + t1) * 0.5), -math.cos((t0 + t1) * 0.5)))
                part.add_quad((x_outer, y0, z0), (x_tub, y0, z0), (x_tub, y1, z1), (x_outer, y1, z1),
                              COL_CHASSIS, MAT_OPAQUE, desired_n=rn, double_sided=True)

            # 2. Sealed vertical inner wheelhouse tub back wall (blocks ALL view into chassis/cabin!)
            y_tub_top = ay + ar + 0.04
            part.add_box(min(x_tub, x_tub - out_dir * 0.03), max(x_tub, x_tub - out_dir * 0.03),
                         y_bot - 0.02, y_tub_top, az - ar - 0.04, az + ar + 0.04, COL_CHASSIS, MAT_OPAQUE)

            # 3. Sealed front & rear vertical wheelhouse splash bulkheads closing arch ends
            for end_z, zn in [(az - ar, 1.0), (az + ar, -1.0)]:
                part.add_quad((x_outer, y_bot, end_z), (x_tub, y_bot, end_z),
                              (x_tub, ay + 0.14, end_z), (x_outer, ay + 0.14, end_z),
                              COL_CHASSIS, MAT_OPAQUE, desired_n=(0.0, 0.0, zn), double_sided=True)

            # 4. Black rubber fender flare lip along outer arch edge
            flare_pts = []
            for i in range(n_arc + 1):
                t = math.pi * (1.0 - i / n_arc)
                fz = az + (ar + 0.015) * math.cos(t)
                fy = max(y_bot, ay + (ar + 0.015) * math.sin(t))
                flare_pts.append((x_outer + out_dir * 0.008, fy, fz))
            part.add_tube(flare_pts, 0.018, 6, COL_BLACK_TRIM, MAT_OPAQUE)


def build_door_leaf(door_part, width_z=0.72, y_bot_rel=-1.08, y_top_rel=1.03, y_belt_rel=-0.42):
    """Builds a Bohdan A092 inward-pivoting (plug/swing-arm) pneumatic door leaf in local
    coordinates around its interior vertical drive shaft at (0, 0, 0) = (-0.87, 1.46, dz1 - 0.37).
    In closed position (0 deg):
      - Door sits flush with right bus wall at lx = -0.31 (world x = -1.18),
        spanning lz in [-0.35, +0.37] (world z in [dz0, dz1]).
      - OUT (yellow painted side) faces -X; BACK (cream interior + grab rail) faces +X.
    When opened (+90 deg about axis = [0, +1, 0]):
      - Door sweeps INWARD along the front cheek wall (z = dz1 - 0.06, x in [-1.22, -0.50]).
      - OUT faces +Z (tucked forward against front cheek wall).
      - BACK (interior side with grab rail) faces -Z (toward the passenger entry steps!).
    """
    x_out = -0.332
    x_in = -0.278
    z0 = -0.35
    z1 = z0 + width_z  # +0.37

    # Clean single-leaf black outer door frame stiles & rails
    frame_t = 0.048
    door_part.add_box(x_out, x_in, y_bot_rel, y_top_rel, z0, z0 + frame_t, COL_BLACK_TRIM)       # rear stile
    door_part.add_box(x_out, x_in, y_bot_rel, y_top_rel, z1 - frame_t, z1, COL_BLACK_TRIM)       # front stile
    door_part.add_box(x_out, x_in, y_bot_rel, y_bot_rel + 0.05, z0, z1, COL_BLACK_TRIM)          # bottom rubber skirt
    door_part.add_box(x_out, x_in, y_top_rel - 0.045, y_top_rel, z0, z1, COL_BLACK_TRIM)         # top rail
    door_part.add_box(x_out, x_in, y_belt_rel - 0.03, y_belt_rel + 0.03, z0, z1, COL_BLACK_TRIM) # window sill bar

    # Yellow painted lower door panel (OUT face, -X) + cream interior panel (BACK face, +X)
    door_part.add_box(x_out + 0.004, x_in - 0.016, y_bot_rel + 0.05, y_belt_rel - 0.03, z0 + frame_t, z1 - frame_t, COL_YELLOW)
    door_part.add_quad((x_in - 0.014, y_bot_rel + 0.05, z0 + frame_t),
                       (x_in - 0.014, y_belt_rel - 0.03, z0 + frame_t),
                       (x_in - 0.014, y_belt_rel - 0.03, z1 - frame_t),
                       (x_in - 0.014, y_bot_rel + 0.05, z1 - frame_t),
                       COL_INT_WALL, MAT_OPAQUE, desired_n=(1, 0, 0))

    # Yellow interior grab rail on BACK face (clearly visible facing steps when open!)
    door_part.add_tube([(x_in + 0.032, -0.25, z0 + 0.14), (x_in + 0.032, 0.35, z0 + 0.14)], 0.015, 6, COL_HANDRAIL)

    # Authentic Bohdan A092 vertical pneumatic drive shaft tucked beside the front stile
    # (lx = -0.23, lz = +0.30 -> stays clear to the right of the doorway, never blocking passengers!)
    sx_sh, sz_sh = -0.23, 0.30
    door_part.add_tube([(sx_sh, y_bot_rel + 0.12, sz_sh), (sx_sh, y_top_rel - 0.02, sz_sh)], 0.015, 8, COL_CHASSIS)
    door_part.add_tube([(sx_sh, y_top_rel - 0.06, sz_sh), (x_in, y_top_rel - 0.06, sz_sh)], 0.013, 6, COL_CHASSIS)
    door_part.add_tube([(sx_sh, y_belt_rel, sz_sh), (x_in, y_belt_rel, sz_sh)], 0.013, 6, COL_CHASSIS)


def build_license_plate(part, plate_text, cx, cy, z_pos, facing_z=1.0):
    """Builds Ukrainian license plate (white with blue UA left strip + crisp dark characters)."""
    w = 0.52
    h = 0.115
    thick = 0.010
    z_face = z_pos + facing_z * thick
    dn = (0.0, 0.0, facing_z)

    # Black plate frame
    part.add_box_center(cx, cy, z_pos + facing_z * (thick * 0.4), w + 0.022, h + 0.020, thick, COL_BLACK_TRIM)
    # White main field
    part.add_quad(
        (cx - w * 0.5, cy - h * 0.5, z_face),
        (cx + w * 0.5, cy - h * 0.5, z_face),
        (cx + w * 0.5, cy + h * 0.5, z_face),
        (cx - w * 0.5, cy + h * 0.5, z_face),
        COL_PLATE_WHITE, MAT_OPAQUE, desired_n=dn,
    )
    # Left blue UA band (observer screen-right is +X on front plate, -X on rear plate)
    dir_x = 1.0 if facing_z > 0 else -1.0  # left-to-right on plate
    x_left = cx - dir_x * (w * 0.5)
    band_w = 0.055
    x_band_end = x_left + dir_x * band_w
    z_band = z_face + facing_z * 0.002
    part.add_quad(
        (x_left, cy - h * 0.5, z_band),
        (x_band_end, cy - h * 0.5, z_band),
        (x_band_end, cy + h * 0.5, z_band),
        (x_left, cy + h * 0.5, z_band),
        COL_PLATE_UA_BLUE, MAT_OPAQUE, desired_n=dn,
    )
    # Tiny Ukrainian yellow flag accent inside the top of the blue strip
    part.add_quad(
        (x_left + dir_x * 0.010, cy + 0.010, z_band + facing_z * 0.001),
        (x_band_end - dir_x * 0.010, cy + 0.010, z_band + facing_z * 0.001),
        (x_band_end - dir_x * 0.010, cy + 0.028, z_band + facing_z * 0.001),
        (x_left + dir_x * 0.010, cy + 0.028, z_band + facing_z * 0.001),
        COL_PLATE_UA_YELLOW, MAT_OPAQUE, desired_n=dn,
    )

    # Crisp dark characters "AA 1754 TP" shifted right of the blue UA band
    text_cx = cx + dir_x * (band_w * 0.45)
    draw_text_z(part, plate_text, text_cx, cy, z_face + facing_z * 0.003, 0.036, 0.072, 0.008, COL_TEXT_DARK, facing_z=facing_z)


def build_route_578_front_plaque(part):
    """Builds the iconic Kyiv Route 578 plaque inside the lower-right (-X) front windshield:
    Blue board, yellow oval with bold red '578', yellow route destination panel with text bars.
    """
    # Windshield slopes from z=3.51 at y=1.50 to z=3.23 at y=2.52 -> dz/dy = -0.2745
    tilt = -0.2745
    cy = 1.72
    cx = -0.52  # Right/curbside half of front windshield
    cz = 3.51 + (cy - 1.50) * tilt - 0.06  # tucked just behind the windshield glass!
    w = 0.78
    h = 0.34

    def pt(x, y, dz=0.0):
        return (x, y, cz + (y - cy) * tilt + dz)

    # Blue backing rectangle
    part.add_quad(pt(cx - w * 0.5, cy - h * 0.5), pt(cx + w * 0.5, cy - h * 0.5),
                  pt(cx + w * 0.5, cy + h * 0.5), pt(cx - w * 0.5, cy + h * 0.5),
                  COL_SIGN_BLUE, MAT_OPAQUE, desired_n=(0, 0.26, 0.96), double_sided=True)

    # Yellow oval on the viewer's left (-X side of the front plaque) for "578"
    oval_cx = cx - 0.19
    oval_rx = 0.175
    oval_ry = 0.145
    segs = 20
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        p0 = pt(oval_cx + oval_rx * math.cos(a0), cy + oval_ry * math.sin(a0), 0.004)
        p1 = pt(oval_cx + oval_rx * math.cos(a1), cy + oval_ry * math.sin(a1), 0.004)
        part.add_tri(pt(oval_cx, cy, 0.004), p0, p1, COL_SIGN_YELLOW, MAT_OPAQUE, desired_n=(0, 0.26, 0.96))

    # Bold RED "578" digits inside the yellow oval (reads left-to-right from outside!)
    draw_text_z(part, "578", oval_cx, cy, cz + 0.008, 0.072, 0.125, 0.014, COL_SIGN_RED, facing_z=1.0, tilt_dz_per_y=tilt)

    # Yellow destination text oval/card on viewer's right (+X side of front plaque)
    card_cx = cx + 0.17
    card_rx = 0.195
    card_ry = 0.145
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        p0 = pt(card_cx + card_rx * math.cos(a0), cy + card_ry * math.sin(a0), 0.004)
        p1 = pt(card_cx + card_rx * math.cos(a1), cy + card_ry * math.sin(a1), 0.004)
        part.add_tri(pt(card_cx, cy, 0.004), p0, p1, COL_SIGN_YELLOW, MAT_OPAQUE, desired_n=(0, 0.26, 0.96))

    # Stylized Kyiv destination lines (red M-dot on viewer's left + dark route text stripes)
    part.add_quad(pt(card_cx - 0.15, cy + 0.075, 0.007), pt(card_cx - 0.12, cy + 0.075, 0.007),
                  pt(card_cx - 0.12, cy + 0.105, 0.007), pt(card_cx - 0.15, cy + 0.105, 0.007),
                  COL_SIGN_RED, MAT_OPAQUE, desired_n=(0, 0.26, 0.96))
    for row_y, half_l in [(0.088, 0.10), (0.032, 0.145), (-0.025, 0.150), (-0.082, 0.125)]:
        part.add_quad(pt(card_cx - half_l * 0.75, cy + row_y - 0.011, 0.007),
                      pt(card_cx + half_l, cy + row_y - 0.011, 0.007),
                      pt(card_cx + half_l, cy + row_y + 0.011, 0.007),
                      pt(card_cx - half_l * 0.75, cy + row_y + 0.011, 0.007),
                      COL_TEXT_DARK, MAT_OPAQUE, desired_n=(0, 0.26, 0.96))


def build_route_578_side_plaque(part):
    """Builds the matching smaller Route 578 sign visible inside the right-side mid window."""
    x_pos = -1.11  # just inside the right side window glass (-1.16)
    cy = 1.72
    cz = -0.35
    w = 0.56
    h = 0.26

    # Blue backing
    part.add_quad((x_pos, cy - h * 0.5, cz - w * 0.5), (x_pos, cy - h * 0.5, cz + w * 0.5),
                  (x_pos, cy + h * 0.5, cz + w * 0.5), (x_pos, cy + h * 0.5, cz - w * 0.5),
                  COL_SIGN_BLUE, MAT_OPAQUE, desired_n=(-1, 0, 0), double_sided=True)
    # Yellow circle for "578" (viewer's left = -Z side on right side of bus)
    part.add_disc_x(x_pos - 0.003, cy, cz - 0.14, 0.105, 0.115, 16, COL_SIGN_YELLOW, MAT_OPAQUE, facing_x=-1.0)
    draw_text_x(part, "578", x_pos - 0.006, cy, cz - 0.14, 0.048, 0.088, 0.010, COL_SIGN_RED, facing_x=-1.0)
    # Yellow route card on viewer's right (+Z)
    part.add_disc_x(x_pos - 0.003, cy, cz + 0.12, 0.105, 0.140, 16, COL_SIGN_YELLOW, MAT_OPAQUE, facing_x=-1.0)
    for row_y, half_l in [(0.055, 0.085), (0.005, 0.105), (-0.045, 0.095)]:
        part.add_quad((x_pos - 0.006, cy + row_y - 0.009, cz + 0.12 - half_l),
                      (x_pos - 0.006, cy + row_y - 0.009, cz + 0.12 + half_l),
                      (x_pos - 0.006, cy + row_y + 0.009, cz + 0.12 + half_l),
                      (x_pos - 0.006, cy + row_y + 0.009, cz + 0.12 - half_l),
                      COL_TEXT_DARK, MAT_OPAQUE, desired_n=(-1, 0, 0))


def build_bohdan_mesh(out_path):
    mb = MeshFileBuilder()

    # Core structural & visual parts matching bohdan.toml & bohdan_rig.toml
    body = mb.add_part("body", None, (0.0, 0.0, 0.0))
    trim = mb.add_part("body_trim", "body", (0.0, 0.0, 0.0))
    # Named "bus_interior" (not "cab_*") so interior seats, curtains & 578 plaques
    # remain visible through the open see-through windows from outside!
    cab_int = mb.add_part("bus_interior", "body", (0.0, 0.0, 0.0))
    cab_seat = mb.add_part("cab_seat", "body", (0.66, 0.90, 2.45))

    mir_l = mb.add_part("mirror_glass_left", "body", (0.0, 0.0, 0.0))
    mir_r = mb.add_part("mirror_glass_right", "body", (0.0, 0.0, 0.0))

    hl_l = mb.add_part("headlamp_left", "body", (0.0, 0.0, 0.0))
    hl_r = mb.add_part("headlamp_right", "body", (0.0, 0.0, 0.0))
    mk_fl = mb.add_part("marker_front_left", "body", (0.0, 0.0, 0.0))
    mk_fr = mb.add_part("marker_front_right", "body", (0.0, 0.0, 0.0))
    mk_rl_roof = mb.add_part("roof_marker_left", "body", (0.0, 0.0, 0.0))
    mk_rr_roof = mb.add_part("roof_marker_right", "body", (0.0, 0.0, 0.0))
    rl_l = mb.add_part("rear_lamp_left", "body", (0.0, 0.0, 0.0))
    rl_r = mb.add_part("rear_lamp_right", "body", (0.0, 0.0, 0.0))
    rb_l = mb.add_part("rear_backup_left", "body", (0.0, 0.0, 0.0))
    rb_r = mb.add_part("rear_backup_right", "body", (0.0, 0.0, 0.0))
    exhaust = mb.add_part("rear_exhaust", "body", (0.0, 0.0, 0.0))

    # Hinged passenger door parts (parent="body", pivoted at interior drive shaft (-0.87, 1.46, dz1 - 0.37))
    door_front = mb.add_part("door_front", "body", (-0.87, 1.46, 0.95))
    door_rear = mb.add_part("door_rear", "body", (-0.87, 1.46, -2.83))

    # Steering wheel (root-level moving part with required empty marker children)
    cab_wheel = mb.add_part("cab_wheel", None, (0.66, 1.62, 2.86))
    mb.add_part("cab_wheel_axis", "cab_wheel", (0.0, -0.10, 0.08))
    mb.add_part("cab_wheel_grip_l", "cab_wheel", (0.20, 0.04, 0.03))
    mb.add_part("cab_wheel_grip_r", "cab_wheel", (-0.20, 0.04, 0.03))

    # 4 independent root wheels (exact axle coordinates from bohdan.toml: track=1.88, y=0.45)
    w_fl = mb.add_part("wheel_fl", None, (0.94, 0.45, 1.95))
    w_fr = mb.add_part("wheel_fr", None, (-0.94, 0.45, 1.95))
    w_rl = mb.add_part("wheel_rl", None, (0.94, 0.45, -1.85))
    w_rr = mb.add_part("wheel_rr", None, (-0.94, 0.45, -1.85))

    # -----------------------------------------------------------------------
    # Master Dimensions (meters)
    # -----------------------------------------------------------------------
    W_HALF = 1.18          # total width 2.36 m
    WALL_T = 0.075
    Z_REAR = -3.85
    Z_FRONT = 3.55
    Z_WINDSHIELD_TOP = 3.22
    Z_WINDSHIELD_BOT = 3.52
    Y_SKIRT = 0.35
    Y_FLOOR = 0.84
    Y_BELT = 1.50
    Y_WIN_TOP = 2.52
    Y_ROOF_SIDE = 2.68
    Y_ROOF_TOP = 2.80

    # Tight, authentic Bohdan A092 wheel arches matched to 0.40 m commercial tires:
    # Arch top at 0.42 + 0.47 = 0.89 m -> clears full bump compression (~0.84 m) with zero clipping!
    arches = [(1.95, 0.47, 0.42), (-1.85, 0.47, 0.42)]

    # -----------------------------------------------------------------------
    # 1. UNDERBODY CHASSIS FRAME, SEALED FLOOR & CLEAR WHEELHOUSE WELLS
    # -----------------------------------------------------------------------
    # Dark steel central chassis frame rails (strictly inside x_tub = +-0.60 m -> never clips wheels!)
    body.add_box(-0.58, 0.58, 0.44, Y_FLOOR - 0.02, Z_REAR + 0.14, Z_FRONT - 0.14, COL_CHASSIS)
    # Full-width sealed dark belly pans strictly BETWEEN wheel arches (zero overlap with wheel wells!)
    body.add_box(-1.12, 1.12, 0.44, Y_FLOOR - 0.02, 2.44, Z_FRONT - 0.14, COL_CHASSIS)       # ahead of front wheels
    body.add_box(-1.12, 1.12, 0.44, Y_FLOOR - 0.02, -1.36, 0.58, COL_CHASSIS)               # mid cabin (clears rear arch & front step well)
    body.add_box(-0.58, 1.12, 0.44, Y_FLOOR - 0.02, 0.58, 1.46, COL_CHASSIS)                # left side opposite front door step well
    body.add_box(-0.58, 1.12, 0.44, Y_FLOOR - 0.02, -3.22, -2.34, COL_CHASSIS)              # left side opposite rear door step well
    body.add_box(-1.12, 1.12, 0.44, Y_FLOOR - 0.02, Z_REAR + 0.14, -3.22, COL_CHASSIS)      # behind rear door

    # Axles visual beams underneath
    body.add_box(-0.84, 0.84, 0.42, 0.52, 1.88, 2.02, COL_CHASSIS)
    body.add_box(-0.84, 0.84, 0.40, 0.54, -1.94, -1.76, COL_CHASSIS)

    # Cabin interior floor deck:
    # 1) Full-length center aisle strictly between the inner wheelhouse tubs (-0.60..+0.60)
    cab_int.add_box(-0.60, 0.60, Y_FLOOR - 0.04, Y_FLOOR, Z_REAR + 0.08, Z_WINDSHIELD_BOT - 0.06, COL_FLOOR)
    # 2) Left side floor (+0.60..+1.105) strictly GAPPED around front (1.46..2.44) & rear (-2.34..-1.36) wheel wells!
    for fz0, fz1 in [(Z_REAR + 0.08, -2.34), (-1.36, 1.46), (2.44, Z_WINDSHIELD_BOT - 0.06)]:
        cab_int.add_box(0.60, W_HALF - WALL_T, Y_FLOOR - 0.04, Y_FLOOR, fz0, fz1, COL_FLOOR)
    # 3) Right side floor (-1.105..-0.60) strictly GAPPED around wheel wells AND curbside door step wells!
    for fz0, fz1 in [(Z_REAR + 0.08, -3.18), (-1.36, 0.60), (2.44, Z_WINDSHIELD_BOT - 0.06)]:
        cab_int.add_box(-(W_HALF - WALL_T), -0.60, Y_FLOOR - 0.04, Y_FLOOR, fz0, fz1, COL_FLOOR)

    # Interior wheelhouse arch cap sits ABOVE the curved arch top (y = 0.90..0.94) so it NEVER
    # pokes down into the wheel arch or clips the tire!
    for sx in (-1.0, 1.0):
        x0, x1 = (0.60, W_HALF - WALL_T) if sx > 0 else (-(W_HALF - WALL_T), -0.60)
        for az, ar, ay in arches:
            y_cap = ay + ar + 0.01
            cab_int.add_box(x0, x1, y_cap, y_cap + 0.035, az - ar, az + ar, COL_FLOOR)

    # Recessed passenger entry step wells at both curbside (-X) doorways!
    # Low flat entry deck near front hinge wall so inward-swinging door clears cleanly!
    door_cutouts = [(0.60, 1.32), (-3.18, -2.46)]
    for dz0, dz1 in door_cutouts:
        # Low entry threshold floor across entire doorway (y = 0.37)
        cab_int.add_box(-1.16, -0.62, 0.35, 0.39, dz0, dz1, COL_FLOOR)
        # Steps recessed slightly back from the front hinge swing slot (dz0..dz1-0.14)
        cab_int.add_box(-0.96, -0.76, 0.39, 0.61, dz0, dz1 - 0.14, COL_FLOOR)
        cab_int.add_box(-0.78, -0.62, 0.39, Y_FLOOR, dz0, dz1 - 0.14, COL_FLOOR)
        # Yellow safety step-edge strips!
        cab_int.add_box(-1.16, -1.13, 0.388, 0.402, dz0 + 0.02, dz1 - 0.02, COL_HANDRAIL)
        cab_int.add_box(-0.96, -0.93, 0.605, 0.62, dz0 + 0.02, dz1 - 0.15, COL_HANDRAIL)
        cab_int.add_box(-0.78, -0.75, Y_FLOOR - 0.005, Y_FLOOR + 0.01, dz0 + 0.02, dz1 - 0.15, COL_HANDRAIL)
        # Step well vertical side cheek walls closing off the cavity neatly
        cab_int.add_box(-1.16, -0.62, 0.35, Y_FLOOR, dz0 - 0.03, dz0 + 0.01, COL_CHASSIS)
        cab_int.add_box(-1.16, -0.62, 0.35, Y_FLOOR, dz1 - 0.01, dz1 + 0.03, COL_CHASSIS)
        # Boarding assist yellow handrail right inside rear edge of doorway
        cab_int.add_tube([(-0.82, 0.61, dz0 + 0.06), (-0.82, 1.56, dz0 + 0.06)], 0.016, 6, COL_HANDRAIL)
        cab_int.add_tube([(-0.82, 1.55, dz0 + 0.06), (-0.62, 1.55, dz0 + 0.06)], 0.016, 6, COL_HANDRAIL)

    # -----------------------------------------------------------------------
    # 2. LOWER EXTERIOR BODY SIDES (with sealed wheelhouse tubs & door cutouts)
    # -----------------------------------------------------------------------
    # Left side (+X): solid yellow lower skirt with front & rear sealed wheel arches
    build_side_lower_wall_with_arches(
        body, W_HALF, W_HALF - WALL_T, Z_REAR + 0.08, Z_FRONT - 0.12,
        Y_SKIRT, Y_BELT, arches, COL_YELLOW, COL_INT_WALL
    )
    # Right side (-X, curbside): lower skirt with sealed wheel arches + REAL doorway cutouts!
    build_side_lower_wall_with_arches(
        body, -W_HALF, -(W_HALF - WALL_T), Z_REAR + 0.08, Z_FRONT - 0.12,
        Y_SKIRT, Y_BELT, arches, COL_YELLOW, COL_INT_WALL, cutouts=door_cutouts
    )

    # Iconic amber side repeater ahead of front door (visible right behind front wheel in photo)
    trim.add_box(W_HALF, W_HALF + 0.025, 1.24, 1.30, 1.66, 1.78, COL_AMBER)
    trim.add_box(-W_HALF - 0.025, -W_HALF, 1.24, 1.30, 1.66, 1.78, COL_AMBER)

    # -----------------------------------------------------------------------
    # 3. FRONT MASK, BUMPER, GRILLE, TRIPLE ROUND LIGHTS & PLATE AA 1754 TP
    # -----------------------------------------------------------------------
    # Lower front bumper (slightly rounded front corners, y = 0.34..0.84)
    body.add_box(-1.08, 1.08, 0.34, 0.84, Z_FRONT - 0.20, Z_FRONT, COL_YELLOW_BUMPER)
    # Beveled front bumper corners
    for sx in (-1.0, 1.0):
        x_in = sx * 1.08
        x_out = sx * W_HALF
        p_f_in_b = (x_in, 0.34, Z_FRONT)
        p_f_in_t = (x_in, 0.84, Z_FRONT)
        p_s_out_b = (x_out, 0.36, Z_FRONT - 0.12)
        p_s_out_t = (x_out, 0.84, Z_FRONT - 0.12)
        dn = v_norm((sx * 0.7, 0.0, 0.7))
        body.add_quad(p_f_in_b, p_s_out_b, p_s_out_t, p_f_in_t, COL_YELLOW_BUMPER, MAT_OPAQUE, desired_n=dn)
        # Upper front mask corners (y = 0.84..1.50)
        p_m_in_t = (x_in, Y_BELT, Z_WINDSHIELD_BOT)
        p_m_out_t = (x_out, Y_BELT, Z_FRONT - 0.16)
        body.add_quad(p_f_in_t, p_s_out_t, p_m_out_t, p_m_in_t, COL_YELLOW, MAT_OPAQUE, desired_n=dn)

    # Upper smooth yellow front nose mask (y = 0.84..1.50, gentle rake from Z_FRONT to Z_WINDSHIELD_BOT)
    body.add_quad((-1.08, 0.84, Z_FRONT), (1.08, 0.84, Z_FRONT),
                  (1.08, Y_BELT, Z_WINDSHIELD_BOT), (-1.08, Y_BELT, Z_WINDSHIELD_BOT),
                  COL_YELLOW, MAT_OPAQUE, desired_n=(0, 0.05, 0.99))
    # Subtle horizontal bumper seam line between bumper and nose panel
    trim.add_box(-1.09, 1.09, 0.825, 0.848, Z_FRONT - 0.01, Z_FRONT + 0.012, COL_BLACK_TRIM)

    # Recessed dark front intake slot in center of bumper (iconic Bohdan A092 smile!)
    trim.add_box(-0.44, 0.44, 0.65, 0.76, Z_FRONT - 0.02, Z_FRONT + 0.010, COL_CHASSIS)
    trim.add_box(-0.41, 0.41, 0.695, 0.715, Z_FRONT, Z_FRONT + 0.015, COL_YELLOW_DARK)

    # Front license plate "AA 1754 TP"
    build_license_plate(trim, "AA 1754 TP", 0.0, 0.50, Z_FRONT + 0.002, facing_z=1.0)

    # Signature Bohdan A092 TRIPLE ROUND FRONT LIGHT CLUSTERS (each side at y = 0.63)
    for sx, hl_part, mk_part in [(1.0, hl_l, mk_fl), (-1.0, hl_r, mk_fr)]:
        # Outer amber turn/marker lamp (r = 0.052)
        trim.add_cylinder_z(sx * 0.98, 0.63, Z_FRONT - 0.02, Z_FRONT + 0.016, 0.062, 16, COL_BLACK_TRIM, cap_front=False)
        mk_part.add_disc_z(sx * 0.98, 0.63, Z_FRONT + 0.018, 0.050, 0.050, 16, COL_AMBER, MAT_EMISSIVE, facing_z=1.0)
        # Middle & inner round chrome-bezel headlights (r = 0.068)
        for hx in (0.82, 0.65):
            trim.add_cylinder_z(sx * hx, 0.63, Z_FRONT - 0.02, Z_FRONT + 0.018, 0.076, 18, COL_CHROME, cap_front=False)
            hl_part.add_disc_z(sx * hx, 0.63, Z_FRONT + 0.020, 0.064, 0.064, 18, COL_HEADLAMP, MAT_EMISSIVE, facing_z=1.0)

    # -----------------------------------------------------------------------
    # 4. REAR WALL, BUMPER, 4-ROUND BOHDAN A092 TAIL LIGHTS, EXHAUST & PLATE
    # -----------------------------------------------------------------------
    Y_REAR_WIN_BOT = 1.72
    Y_REAR_WIN_TOP = 2.46
    # Black rear lower step/guard bar with corner red reflectors (matches Bohdan A092 rear photo!)
    trim.add_box(-1.14, 1.14, 0.37, 0.45, Z_REAR - 0.055, Z_REAR + 0.04, COL_BLACK_TRIM)
    trim.add_box(1.01, 1.12, 0.385, 0.435, Z_REAR - 0.062, Z_REAR - 0.052, COL_TAIL_RED)
    trim.add_box(-1.12, -1.01, 0.385, 0.435, Z_REAR - 0.062, Z_REAR - 0.052, COL_TAIL_RED)

    # Rear yellow lower bumper & main rear wall up to rear window
    body.add_box(-1.14, 1.14, 0.45, 0.72, Z_REAR, Z_REAR + 0.14, COL_YELLOW_BUMPER)
    body.add_box(-W_HALF, W_HALF, 0.72, Y_REAR_WIN_BOT, Z_REAR + 0.02, Z_REAR + 0.12, COL_YELLOW)
    # Rear upper corners flanking compact Bohdan A092 rear window
    body.add_box(-W_HALF, -0.82, Y_REAR_WIN_BOT, Y_ROOF_SIDE, Z_REAR + 0.02, Z_REAR + 0.14, COL_YELLOW)
    body.add_box(0.82, W_HALF, Y_REAR_WIN_BOT, Y_ROOF_SIDE, Z_REAR + 0.02, Z_REAR + 0.14, COL_YELLOW)
    # Rear header above rear window
    body.add_box(-W_HALF, W_HALF, Y_REAR_WIN_TOP, Y_ROOF_SIDE, Z_REAR + 0.02, Z_REAR + 0.14, COL_YELLOW)

    # Rear black rubber window gasket (crystal-clear open rear window)
    trim.add_box(-0.85, 0.85, Y_REAR_WIN_BOT - 0.03, Y_REAR_WIN_BOT + 0.03, Z_REAR + 0.01, Z_REAR + 0.06, COL_BLACK_TRIM)
    trim.add_box(-0.85, 0.85, Y_REAR_WIN_TOP - 0.03, Y_REAR_WIN_TOP + 0.03, Z_REAR + 0.01, Z_REAR + 0.06, COL_BLACK_TRIM)
    trim.add_box(-0.85, -0.79, Y_REAR_WIN_BOT, Y_REAR_WIN_TOP, Z_REAR + 0.01, Z_REAR + 0.06, COL_BLACK_TRIM)
    trim.add_box(0.79, 0.85, Y_REAR_WIN_BOT, Y_REAR_WIN_TOP, Z_REAR + 0.01, Z_REAR + 0.06, COL_BLACK_TRIM)

    # Rear Route "578" square blue/yellow/red plaque in upper-right corner of rear window (-X side when viewed from behind!)
    rz_sign = Z_REAR + 0.055
    rx_sign = -0.63
    ry_sign = 2.27
    cab_int.add_quad((rx_sign + 0.13, ry_sign - 0.13, rz_sign), (rx_sign - 0.13, ry_sign - 0.13, rz_sign),
                     (rx_sign - 0.13, ry_sign + 0.13, rz_sign), (rx_sign + 0.13, ry_sign + 0.13, rz_sign),
                     COL_SIGN_BLUE, MAT_OPAQUE, desired_n=(0, 0, -1), double_sided=True)
    cab_int.add_disc_z(rx_sign, ry_sign, rz_sign - 0.004, 0.11, 0.11, 18, COL_SIGN_YELLOW, MAT_OPAQUE, facing_z=-1.0)
    draw_text_z(cab_int, "578", rx_sign, ry_sign, rz_sign - 0.008, 0.044, 0.080, 0.009, COL_SIGN_RED, facing_z=-1.0)

    # Subtle rear hatch panel seam lines & rear license plate low on bumper (matches real A092!)
    trim.add_box(-0.78, 0.78, 1.46, 1.475, Z_REAR + 0.010, Z_REAR + 0.022, COL_BLACK_TRIM)
    trim.add_box(-0.78, -0.765, 0.72, 1.475, Z_REAR + 0.010, Z_REAR + 0.022, COL_BLACK_TRIM)
    trim.add_box(0.765, 0.78, 0.72, 1.475, Z_REAR + 0.010, Z_REAR + 0.022, COL_BLACK_TRIM)
    trim.add_box(-1.14, 1.14, 0.715, 0.730, Z_REAR - 0.002, Z_REAR + 0.022, COL_BLACK_TRIM)
    build_license_plate(trim, "AA 1754 TP", 0.0, 0.585, Z_REAR - 0.002, facing_z=-1.0)

    # Signature Bohdan A092 4-ROUND VERTICAL REAR LIGHTS on each side!
    # Top->Bottom: red brake/tail, amber turn, white reverse, red lower tail
    for sx, tail_p, bak_p in [(1.0, rl_l, rb_l), (-1.0, rl_r, rb_r)]:
        lx = sx * 0.99
        for ly, lpart, lcol in [
            (1.25, tail_p, COL_TAIL_RED),
            (1.12, tail_p, COL_AMBER),
            (0.99, bak_p, COL_BACKUP),
            (0.86, tail_p, COL_TAIL_RED),
        ]:
            trim.add_cylinder_z(lx, ly, Z_REAR - 0.008, Z_REAR + 0.024, 0.056, 14, COL_BLACK_TRIM, cap_front=False, cap_back=False)
            lpart.add_disc_z(lx, ly, Z_REAR - 0.010, 0.046, 0.046, 14, lcol, MAT_EMISSIVE, facing_z=-1.0)
        # Small red rear upper roof corner marker lights (visible on top corners in rear photo!)
        trim.add_box_center(sx * 1.00, 2.75, Z_REAR + 0.14, 0.07, 0.06, 0.08, COL_TAIL_RED)

    # Rear exhaust tailpipe under rear left (+X)
    exhaust.add_cylinder_z(0.76, 0.34, Z_REAR - 0.04, Z_REAR + 0.55, 0.042, 12, COL_EXHAUST, cap_front=False, cap_back=True)

    # -----------------------------------------------------------------------
    # 5. UPPER WINDOW PILLARS, FOLDING DOORS & PANORAMIC GLASS
    # -----------------------------------------------------------------------
    # Roof side rails (upper yellow band above windows, y = Y_WIN_TOP..Y_ROOF_SIDE)
    body.add_box(W_HALF - WALL_T, W_HALF, Y_WIN_TOP, Y_ROOF_SIDE, Z_REAR + 0.12, Z_WINDSHIELD_TOP, COL_YELLOW)
    body.add_box(-W_HALF, -(W_HALF - WALL_T), Y_WIN_TOP, Y_ROOF_SIDE, Z_REAR + 0.12, Z_WINDSHIELD_TOP, COL_YELLOW)

    # Raked front A-pillars (yellow exterior + black inner windshield gasket)
    for sx in (-1.0, 1.0):
        xo = sx * W_HALF
        xi = sx * (W_HALF - 0.10)
        # Pillar runs from (y=Y_BELT, z=Z_WINDSHIELD_BOT) up to (y=Y_ROOF_SIDE, z=Z_WINDSHIELD_TOP)
        p_bo = (xo, Y_BELT, Z_WINDSHIELD_BOT - 0.14)
        p_to = (xo, Y_ROOF_SIDE, Z_WINDSHIELD_TOP - 0.04)
        p_bf = (xi, Y_BELT, Z_WINDSHIELD_BOT)
        p_tf = (xi, Y_ROOF_SIDE, Z_WINDSHIELD_TOP)
        dn = v_norm((sx * 0.75, 0.12, 0.65))
        body.add_quad(p_bo, p_bf, p_tf, p_to, COL_YELLOW, MAT_OPAQUE, desired_n=dn)
        # Side outer face of A-pillar
        p_bo_back = (xo, Y_BELT, Z_WINDSHIELD_BOT - 0.24)
        p_to_back = (xo, Y_ROOF_SIDE, Z_WINDSHIELD_TOP - 0.14)
        body.add_quad(p_bo_back, p_bo, p_to, p_to_back, COL_YELLOW, MAT_OPAQUE, desired_n=(sx, 0, 0))
        # Black rubber edge along windshield side
        trim.add_tube([p_bf, p_tf], 0.025, 6, COL_BLACK_TRIM)

    # Front header above windshield (curved slightly forward into roof brow)
    body.add_box(-1.08, 1.08, Y_WIN_TOP, Y_ROOF_SIDE + 0.04, Z_WINDSHIELD_TOP - 0.16, Z_WINDSHIELD_TOP + 0.02, COL_YELLOW)
    # Black rubber gasket along top & bottom of windshield
    trim.add_box(-1.10, 1.10, Y_BELT - 0.02, Y_BELT + 0.03, Z_WINDSHIELD_BOT - 0.04, Z_WINDSHIELD_BOT + 0.015, COL_BLACK_TRIM)
    trim.add_box(-1.10, 1.10, Y_WIN_TOP - 0.02, Y_WIN_TOP + 0.03, Z_WINDSHIELD_TOP - 0.03, Z_WINDSHIELD_TOP + 0.025, COL_BLACK_TRIM)

    # Front windshield left completely open (see-through) so the Route 578 plaque,
    # curtains, dash, steering wheel, driver & interior are clearly visible!

    # Twin Front Windshield Wipers (resting horizontally across lower windshield)
    for wx0, wx1 in [(0.82, 0.05), (-0.08, -0.82)]:
        trim.add_tube([(wx0, Y_BELT + 0.02, Z_WINDSHIELD_BOT + 0.02),
                       ((wx0 + wx1) * 0.5, Y_BELT + 0.06, Z_WINDSHIELD_BOT + 0.015),
                       (wx1, Y_BELT + 0.05, Z_WINDSHIELD_BOT + 0.018)], 0.014, 6, COL_BLACK_TRIM)
        trim.add_box(min(wx0, wx1), max(wx0, wx1), Y_BELT + 0.075, Y_BELT + 0.095, Z_WINDSHIELD_BOT - 0.01, Z_WINDSHIELD_BOT + 0.015, COL_RUBBER)

    # --- LEFT SIDE (+X) WINDOWS & PILLARS ---
    # Pillars along left side (z positions)
    left_pillars = [2.15, 1.25, 0.25, -0.75, -1.75, -2.75, -3.72]
    for pz in left_pillars:
        body.add_box(W_HALF - WALL_T, W_HALF, Y_BELT, Y_WIN_TOP, pz - 0.045, pz + 0.045, COL_YELLOW)
        trim.add_box(W_HALF - 0.01, W_HALF + 0.012, Y_BELT, Y_WIN_TOP, pz - 0.055, pz + 0.055, COL_BLACK_TRIM)
    # Black window sill & top gasket along left side
    trim.add_box(W_HALF - 0.01, W_HALF + 0.012, Y_BELT - 0.025, Y_BELT + 0.025, Z_REAR + 0.14, Z_WINDSHIELD_BOT - 0.20, COL_BLACK_TRIM)
    trim.add_box(W_HALF - 0.01, W_HALF + 0.012, Y_WIN_TOP - 0.025, Y_WIN_TOP + 0.025, Z_REAR + 0.14, Z_WINDSHIELD_TOP - 0.08, COL_BLACK_TRIM)
    # Sliding transom vent bars in upper third of side windows (y = 2.22)
    trim.add_box(W_HALF - 0.02, W_HALF + 0.010, 2.20, 2.24, -2.75, 1.25, COL_BLACK_TRIM)

    # --- RIGHT SIDE (-X, CURBSIDE) WINDOWS, FRONT DOOR & REAR DOOR ---
    # Matches the reference photo panel-for-panel!
    # Front-most dipping side window (z = 1.42 .. 3.28)
    # Front folding passenger door (z = 0.60 .. 1.32) — tall black frame, upper glass, yellow lower panel!
    # Mid-cabin long sliding window with 578 sign (z = -0.78 .. 0.52)
    # Rear-mid window over rear wheel (z = -2.35 .. -0.86)
    # Rear folding passenger door (z = -3.18 .. -2.46) — behind rear wheel!
    # Rear corner window (z = -3.72 .. -3.26)
    right_pillars = [2.25, 1.37, 0.56, -0.82, -1.60, -2.41, -3.22, -3.74]
    for pz in right_pillars:
        body.add_box(-W_HALF, -(W_HALF - WALL_T), Y_BELT, Y_WIN_TOP, pz - 0.045, pz + 0.045, COL_YELLOW)
        trim.add_box(-W_HALF - 0.012, -W_HALF + 0.01, Y_BELT, Y_WIN_TOP, pz - 0.055, pz + 0.055, COL_BLACK_TRIM)

    # Black window sill gaskets on right side (gapped across the two open doorways!)
    for gz0, gz1 in [(Z_REAR + 0.14, -3.22), (-2.42, 0.56), (1.36, Z_WINDSHIELD_BOT - 0.20)]:
        trim.add_box(-W_HALF - 0.012, -W_HALF + 0.01, Y_BELT - 0.025, Y_BELT + 0.025, gz0, gz1, COL_BLACK_TRIM)
    trim.add_box(-W_HALF - 0.012, -W_HALF + 0.01, Y_WIN_TOP - 0.025, Y_WIN_TOP + 0.025, Z_REAR + 0.14, Z_WINDSHIELD_TOP - 0.08, COL_BLACK_TRIM)
    trim.add_box(-W_HALF - 0.010, -W_HALF + 0.02, 2.20, 2.24, -0.82, 0.56, COL_BLACK_TRIM)

    # Iconic downward-dipping black rubber trim on front-right & front-left window sills (z = 2.25..3.25)
    for sx in (-1.0, 1.0):
        x_trim = sx * (W_HALF + 0.010)
        trim.add_tube([(x_trim, Y_BELT, 2.25), (x_trim, 1.38, 3.22)], 0.022, 6, COL_BLACK_TRIM)

    # Doorway perimeter rubber seals on body around the two open right-side doorways
    for dz0, dz1 in door_cutouts:
        trim.add_box(-W_HALF - 0.010, -W_HALF + WALL_T, Y_SKIRT, Y_WIN_TOP, dz0 - 0.024, dz0 + 0.004, COL_BLACK_TRIM)
        trim.add_box(-W_HALF - 0.010, -W_HALF + WALL_T, Y_SKIRT, Y_WIN_TOP, dz1 - 0.004, dz1 + 0.024, COL_BLACK_TRIM)
        trim.add_box(-W_HALF - 0.010, -W_HALF + WALL_T, Y_WIN_TOP - 0.025, Y_WIN_TOP + 0.02, dz0, dz1, COL_BLACK_TRIM)

    # Build the two hinged inward-swinging pneumatic door leaves (swing 86 deg inward on "O"!)
    build_door_leaf(door_front)
    build_door_leaf(door_rear)

    # Classic blue/yellow Ukrainian "ENTRY / EXIT" door sign stickers beside each doorway (from photo!)
    for sz in (0.45, -3.32):
        trim.add_box(-W_HALF - 0.008, -W_HALF + 0.002, 1.18, 1.38, sz - 0.08, sz + 0.08, COL_SIGN_BLUE)
        trim.add_box(-W_HALF - 0.011, -W_HALF - 0.006, 1.21, 1.35, sz - 0.055, sz + 0.055, COL_SIGN_YELLOW)
        trim.add_box(-W_HALF - 0.014, -W_HALF - 0.009, 1.22, 1.32, sz - 0.035, sz + 0.035, COL_SIGN_BLUE)

    # -----------------------------------------------------------------------
    # 6. CROWNED YELLOW ROOF, WHITE ESCAPE HATCH & CLEARANCE MARKERS
    # -----------------------------------------------------------------------
    # Smooth 5-segment arched roof cross-section from -X to +X
    roof_profile = [
        (-W_HALF, Y_ROOF_SIDE),
        (-1.06, 2.75),
        (-0.72, 2.79),
        (0.0, Y_ROOF_TOP),
        (0.72, 2.79),
        (1.06, 2.75),
        (W_HALF, Y_ROOF_SIDE),
    ]
    body.add_extruded_strip_z(Z_REAR + 0.06, Z_WINDSHIELD_TOP, roof_profile, COL_YELLOW)
    # Front & rear roof caps closing the arched roof ends
    for i in range(len(roof_profile) - 1):
        x0, y0 = roof_profile[i]
        x1, y1 = roof_profile[i + 1]
        body.add_quad((x0, Y_ROOF_SIDE, Z_WINDSHIELD_TOP), (x1, Y_ROOF_SIDE, Z_WINDSHIELD_TOP),
                      (x1, y1, Z_WINDSHIELD_TOP), (x0, y0, Z_WINDSHIELD_TOP), COL_YELLOW, MAT_OPAQUE, desired_n=(0, 0, 1))
        body.add_quad((x1, Y_ROOF_SIDE, Z_REAR + 0.06), (x0, Y_ROOF_SIDE, Z_REAR + 0.06),
                      (x0, y0, Z_REAR + 0.06), (x1, y1, Z_REAR + 0.06), COL_YELLOW, MAT_OPAQUE, desired_n=(0, 0, -1))
    # Interior ceiling panel
    cab_int.add_box(-(W_HALF - 0.12), (W_HALF - 0.12), Y_ROOF_SIDE - 0.04, Y_ROOF_SIDE, Z_REAR + 0.14, Z_WINDSHIELD_TOP - 0.06, COL_INT_CEILING)

    # Iconic raised white/cream roof escape hatch (visible on roof in reference photo!)
    trim.add_box(-0.44, 0.44, Y_ROOF_TOP - 0.02, Y_ROOF_TOP + 0.04, -0.15, 0.95, COL_BLACK_TRIM)
    trim.add_box(-0.40, 0.40, Y_ROOF_TOP + 0.03, Y_ROOF_TOP + 0.095, -0.10, 0.90, COL_ROOF_HATCH)

    # Front roof corner clearance markers
    for sx, rmk in [(1.0, mk_rl_roof), (-1.0, mk_rr_roof)]:
        trim.add_box_center(sx * 0.92, 2.71, Z_WINDSHIELD_TOP - 0.04, 0.10, 0.045, 0.08, COL_BLACK_TRIM)
        rmk.add_box_center(sx * 0.92, 2.71, Z_WINDSHIELD_TOP + 0.004, 0.075, 0.032, 0.016, COL_AMBER, MAT_EMISSIVE)

    # -----------------------------------------------------------------------
    # 7. ICONIC "ANTLER" OVERHEAD SIDE MIRRORS (both sides!)
    # -----------------------------------------------------------------------
    for sx, mir_part in [(1.0, mir_l), (-1.0, mir_r)]:
        # Upper curved tubular arm from top windshield corner out & forward
        arm_top = [
            (sx * 1.06, 2.60, Z_WINDSHIELD_TOP + 0.02),
            (sx * 1.24, 2.57, Z_WINDSHIELD_TOP + 0.22),
            (sx * 1.36, 2.44, Z_WINDSHIELD_TOP + 0.36),
            (sx * 1.37, 2.34, Z_WINDSHIELD_TOP + 0.36),
        ]
        trim.add_tube(arm_top, 0.016, 8, COL_BLACK_TRIM)
        # Lower diagonal stabilizer strut
        arm_bot = [
            (sx * 1.16, 2.12, Z_WINDSHIELD_TOP + 0.12),
            (sx * 1.35, 2.02, Z_WINDSHIELD_TOP + 0.34),
        ]
        trim.add_tube(arm_bot, 0.012, 6, COL_BLACK_TRIM)
        # Tall vertical black mirror housing
        mx = sx * 1.37
        mz = Z_WINDSHIELD_TOP + 0.36
        trim.add_box_center(mx, 2.12, mz, 0.14, 0.44, 0.075, COL_BLACK_TRIM)
        # Reflective mirror glass facing rearward (-Z)
        mir_part.add_quad(
            (mx + 0.058, 1.92, mz - 0.040),
            (mx - 0.058, 1.92, mz - 0.040),
            (mx - 0.058, 2.32, mz - 0.040),
            (mx + 0.058, 2.32, mz - 0.040),
            COL_MIRROR, MAT_MIRROR, desired_n=(0, 0, -1),
        )

    # -----------------------------------------------------------------------
    # 8. INTERIOR CABIN: CURTAINS, GREEN SEATS, DASH, GRAB POLES, ROUTE 578
    # -----------------------------------------------------------------------
    # Dark blue curtains with gold fringe along top of side windows & windshield
    # (gapped across both right-side doorways — no curtains inside bus doors!)
    # Left (+X) side: continuous along passenger windows
    cx_l = W_HALF - WALL_T - 0.025
    cab_int.add_quad((cx_l, 2.16, Z_REAR + 0.20), (cx_l, 2.16, Z_WINDSHIELD_TOP - 0.12),
                     (cx_l, 2.48, Z_WINDSHIELD_TOP - 0.12), (cx_l, 2.48, Z_REAR + 0.20),
                     COL_CURTAIN_BLUE, MAT_OPAQUE, desired_n=(1, 0, 0), double_sided=True)
    cab_int.add_quad((cx_l, 2.11, Z_REAR + 0.20), (cx_l, 2.11, Z_WINDSHIELD_TOP - 0.12),
                     (cx_l, 2.16, Z_WINDSHIELD_TOP - 0.12), (cx_l, 2.16, Z_REAR + 0.20),
                     COL_CURTAIN_FRINGE, MAT_OPAQUE, desired_n=(1, 0, 0), double_sided=True)
    # Right (-X) side: only in window bays, skipping rear door (-3.18..-2.46) & front door (0.60..1.32)
    cx_r = -(W_HALF - WALL_T - 0.025)
    for cz0, cz1 in [(Z_REAR + 0.18, -3.22), (-2.42, 0.56), (1.36, Z_WINDSHIELD_TOP - 0.12)]:
        cab_int.add_quad((cx_r, 2.16, cz0), (cx_r, 2.16, cz1),
                         (cx_r, 2.48, cz1), (cx_r, 2.48, cz0),
                         COL_CURTAIN_BLUE, MAT_OPAQUE, desired_n=(-1, 0, 0), double_sided=True)
        cab_int.add_quad((cx_r, 2.11, cz0), (cx_r, 2.11, cz1),
                         (cx_r, 2.16, cz1), (cx_r, 2.16, cz0),
                         COL_CURTAIN_FRINGE, MAT_OPAQUE, desired_n=(-1, 0, 0), double_sided=True)
    # Front windshield top sun curtain valance
    cab_int.add_quad((-1.02, 2.32, Z_WINDSHIELD_TOP - 0.02), (1.02, 2.32, Z_WINDSHIELD_TOP - 0.02),
                     (1.02, 2.49, Z_WINDSHIELD_TOP - 0.06), (-1.02, 2.49, Z_WINDSHIELD_TOP - 0.06),
                     COL_CURTAIN_BLUE, MAT_OPAQUE, desired_n=(0, 0, 1), double_sided=True)
    cab_int.add_quad((-1.02, 2.28, Z_WINDSHIELD_TOP - 0.01), (1.02, 2.28, Z_WINDSHIELD_TOP - 0.01),
                     (1.02, 2.32, Z_WINDSHIELD_TOP - 0.02), (-1.02, 2.32, Z_WINDSHIELD_TOP - 0.02),
                     COL_CURTAIN_FRINGE, MAT_OPAQUE, desired_n=(0, 0, 1), double_sided=True)

    # Dashboard & driver cockpit console
    cab_int.add_box(-1.05, 1.05, Y_FLOOR, 1.46, 2.95, Z_WINDSHIELD_BOT - 0.06, COL_DASH)
    cab_int.add_box(0.26, 1.02, 1.46, 1.56, 3.04, 3.36, COL_BLACK_TRIM)  # instrument cluster hood
    # Engine doghouse cover between driver and front-right door
    cab_int.add_box(-0.22, 0.26, Y_FLOOR, 1.24, 2.15, 3.10, COL_DASH)
    # Driver partition wall behind driver seat
    cab_int.add_box(0.24, 1.06, Y_FLOOR, 2.00, 1.98, 2.04, COL_DASH)

    # Yellow vertical cabin handrails / grab poles
    for px, pz in [(0.36, 1.40), (-0.36, 1.40), (0.36, -0.30), (-0.36, -0.30), (0.36, -2.10), (-0.36, -2.10)]:
        cab_int.add_tube([(px, Y_FLOOR, pz), (px, Y_ROOF_SIDE - 0.05, pz)], 0.018, 8, COL_HANDRAIL)
    # Overhead longitudinal grab bars
    for px in (-0.36, 0.36):
        cab_int.add_tube([(px, 2.34, -2.80), (px, 2.34, 1.50)], 0.016, 8, COL_HANDRAIL)

    # Green-backed passenger seats matching [[passenger_seat]] positions in bohdan.toml
    def add_bus_seat(part_dst, sx_pos, sz_pos, width=0.44):
        # Metal pedestal legs
        part_dst.add_box_center(sx_pos, Y_FLOOR + 0.21, sz_pos, width * 0.7, 0.42, 0.06, COL_CHASSIS)
        # Seat cushion
        part_dst.add_box_center(sx_pos, Y_FLOOR + 0.45, sz_pos + 0.04, width, 0.09, 0.44, COL_SEAT_CUSHION)
        # Tall iconic green backrest (visible through the side & front windows!)
        part_dst.add_box_center(sx_pos, Y_FLOOR + 0.84, sz_pos - 0.18, width, 0.72, 0.09, COL_SEAT_GREEN)

    for sz in [1.55, 0.70, -0.15, -1.00, -1.85, -2.65]:
        add_bus_seat(cab_int, 0.74, sz)
    for sz in [0.15, -0.65, -1.40]:
        add_bus_seat(cab_int, -0.74, sz)
    # Rear 4-person bench
    cab_int.add_box(-1.02, 1.02, Y_FLOOR, Y_FLOOR + 0.48, -3.65, -3.12, COL_CHASSIS)
    cab_int.add_box(-1.02, 1.02, Y_FLOOR + 0.48, Y_FLOOR + 0.57, -3.62, -3.12, COL_SEAT_CUSHION)
    cab_int.add_box(-1.02, 1.02, Y_FLOOR + 0.56, Y_FLOOR + 1.24, -3.72, -3.58, COL_SEAT_GREEN)

    # Driver seat (local coords around cab_seat pos = (0.66, 0.90, 2.45))
    cab_seat.add_box_center(0.0, 0.20, 0.0, 0.36, 0.40, 0.36, COL_CHASSIS)
    cab_seat.add_box_center(0.0, 0.44, 0.03, 0.48, 0.10, 0.46, COL_SEAT_CUSHION)
    cab_seat.add_box_center(0.0, 0.82, -0.19, 0.48, 0.72, 0.10, COL_SEAT_GREEN)

    # Iconic Kyiv Route 578 plaques (front windshield & right mid window)
    build_route_578_front_plaque(cab_int)
    build_route_578_side_plaque(cab_int)

    # -----------------------------------------------------------------------
    # 9. STEERING WHEEL (local to cab_wheel at (0.66, 1.62, 2.86))
    # -----------------------------------------------------------------------
    # Commercial bus steering wheel tilted slightly forward (axis ~(0, -0.78, +0.62))
    rim_r = 0.21
    rim_pts = []
    tilt_rad = math.radians(38.0)  # flattish commercial bus steering angle
    ct, st = math.cos(tilt_rad), math.sin(tilt_rad)
    for i in range(24):
        a = 2.0 * math.pi * i / 24
        lx = rim_r * math.cos(a)
        ly = rim_r * math.sin(a) * st
        lz = rim_r * math.sin(a) * ct
        rim_pts.append((lx, ly, lz))
    cab_wheel.add_tube(rim_pts, 0.020, 8, COL_BLACK_TRIM, closed=True)
    # Steering wheel center hub & 2 horizontal spokes
    cab_wheel.add_box_center(0.0, 0.0, 0.0, 0.12, 0.08, 0.08, COL_DASH)
    cab_wheel.add_tube([(-rim_r, 0.0, 0.0), (rim_r, 0.0, 0.0)], 0.015, 6, COL_BLACK_TRIM)
    cab_wheel.add_tube([(0.0, 0.0, 0.0), (0.0, -rim_r * st, -rim_r * ct)], 0.015, 6, COL_BLACK_TRIM)
    # Steering column shaft extending down toward dashboard
    cab_wheel.add_tube([(0.0, 0.0, 0.0), (0.0, -0.38, 0.30)], 0.032, 10, COL_CHASSIS)

    # -----------------------------------------------------------------------
    # 10. FOUR INDEPENDENT WHEELS (wheel_fl, wheel_fr, wheel_rl, wheel_rr)
    # -----------------------------------------------------------------------
    build_wheel(w_fl, is_left=True, is_rear=False)
    build_wheel(w_fr, is_left=False, is_rear=False)
    build_wheel(w_rl, is_left=True, is_rear=True)
    build_wheel(w_rr, is_left=False, is_rear=True)

    return mb.write(out_path)


if __name__ == "__main__":
    script_dir = pathlib.Path(__file__).resolve().parent
    out_file = script_dir.parent / "mod" / "bohdan.mesh"
    n_parts, n_draws, n_verts, n_idx, n_bytes = build_bohdan_mesh(out_file)
    print(f"Wrote {out_file}")
    print(f"  DIGM v2: parts={n_parts}, draws={n_draws}, verts={n_verts}, indices={n_idx}, tris={n_idx // 3}, size={n_bytes:,} bytes ({n_bytes / 1024:.1f} KB)")
