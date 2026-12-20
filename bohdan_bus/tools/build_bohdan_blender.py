#!/usr/bin/env python3
"""
Blender Python script for building, editing, and exporting the yellow Ukrainian
Bohdan A092 city bus (Kyiv Route 578, plate AA 1754 TP) for Dirt Town (Format 2).

What this script does when run inside Blender (Scripting workspace -> Run Script,
or headless via `blender --background --python tools/build_bohdan_blender.py`):
  1. Generates the exact Bohdan A092 mesh hierarchy using `build_bohdan_mesh.py`
     (or imports an existing `mod/bohdan.mesh`) directly into Blender with:
       - Proper axis conversion: Dirt Town (+X left, +Y up, +Z forward)
         <-> Blender (+X right, +Y forward, +Z up) [det = +1, preserves winding].
       - Exact part hierarchy & pivots (`body`, `cab_seat`, `cab_wheel` +
         marker empties `cab_wheel_axis`, `cab_wheel_grip_l`, `cab_wheel_grip_r`,
         and independent root wheels `wheel_fl`, `wheel_fr`, `wheel_rl`, `wheel_rr`).
       - Per-vertex Color Attribute ("Col") wired into Dirt Town material slots:
         `dt_opaque` (mat 10), `dt_glass` (mat 5), `dt_emissive` (mat 6), `dt_mirror` (mat 11).
  2. Saves an editable `bohdan_bus/bohdan_a092.blend` AND exports `bohdan_a092.glb`
     for external previewing.
  3. Includes `export_scene_to_digm(out_path)` so after sculpting/editing in Blender
     you can export straight back to Dirt Town's native `mod/bohdan.mesh` (DIGM v2)
     without needing external converters!

Usage inside Blender:
  - Open Blender -> Scripting tab -> Open `build_bohdan_blender.py` -> Run Script.
  - To re-export your Blender edits directly to Dirt Town `.mesh`, call:
      export_scene_to_digm(r"...\bohdan_bus\mod\bohdan.mesh")
    from Blender's Python Console (or flip REEXPORT_ONLY = True below).
"""

import math
import pathlib
import struct
import sys

try:
    import bpy
    import bmesh
    from mathutils import Matrix, Vector
except ImportError:
    print("This script must be run inside Blender (bpy module not found).")
    print("Tip: to generate the playable Dirt Town mesh without Blender, run:")
    print("  python tools/build_bohdan_mesh.py")
    sys.exit(1)

# Toggle this to True if you have already edited the bus in Blender and only want
# to export the current scene back to mod/bohdan.mesh (DIGM v2).
REEXPORT_ONLY = False

MAT_NAME_BY_ID = {
    5: "dt_glass",
    6: "dt_emissive",
    10: "dt_opaque",
    11: "dt_mirror",
}
MAT_ID_BY_NAME = {v: k for k, v in MAT_NAME_BY_ID.items()}


# ---------------------------------------------------------------------------
# Coordinate conversion (both right-handed, det = +1)
#   Dirt Town: +X = left,  +Y = up,      +Z = forward
#   Blender:   +X = right, +Y = forward, +Z = up
# ---------------------------------------------------------------------------

def dt_to_bl(x, y, z):
    return (-x, z, y)


def bl_to_dt(x, y, z):
    return (-x, z, y)


def srgb_to_linear(c):
    c = c / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb_u8(c):
    c = max(0.0, min(1.0, c))
    if c <= 0.0031308:
        v = c * 12.92
    else:
        v = 1.055 * (c ** (1.0 / 2.4)) - 0.055
    return max(0, min(255, int(round(v * 255.0))))


# ---------------------------------------------------------------------------
# Blender Material Setup (wired to Vertex Color attribute "Col")
# ---------------------------------------------------------------------------

def get_or_create_dt_materials():
    mats = {}
    for mat_id, name in MAT_NAME_BY_ID.items():
        mat = bpy.data.materials.get(name)
        if mat is None:
            mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out_node = nt.nodes.new("ShaderNodeOutputMaterial")
        out_node.location = (400, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (100, 0)
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        vcol.location = (-220, 0)

        nt.links.new(vcol.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

        if mat_id == 10:  # Opaque commercial yellow paint / trim / rubber / interior
            bsdf.inputs["Roughness"].default_value = 0.38
            bsdf.inputs["Metallic"].default_value = 0.08
        elif mat_id == 5:  # Translucent dark tinted glass
            bsdf.inputs["Roughness"].default_value = 0.06
            if "Alpha" in bsdf.inputs:
                bsdf.inputs["Alpha"].default_value = 0.42
            if hasattr(mat, "blend_method"):
                mat.blend_method = "BLEND"
        elif mat_id == 6:  # Emissive lamps
            bsdf.inputs["Roughness"].default_value = 0.15
            if "Emission Color" in bsdf.inputs:
                nt.links.new(vcol.outputs["Color"], bsdf.inputs["Emission Color"])
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = 3.0
        elif mat_id == 11:  # Reflective mirror glass
            bsdf.inputs["Roughness"].default_value = 0.04
            bsdf.inputs["Metallic"].default_value = 1.0

        mats[mat_id] = mat
    return mats


# ---------------------------------------------------------------------------
# Import DIGM v2 (.mesh) -> Editable Blender Scene
# ---------------------------------------------------------------------------

def import_digm_into_blender(mesh_path):
    data = pathlib.Path(mesh_path).read_bytes()
    magic, ver, n_parts, n_draws, n_verts, n_idx = struct.unpack_from("<4sIIIII", data, 0)
    if magic != b"DIGM" or ver != 2:
        raise ValueError(f"Unsupported mesh header: {magic!r} v{ver}")

    off = 24
    parts_meta = []
    for _ in range(n_parts):
        nm = data[off:off + 32].split(b"\x00", 1)[0].decode("utf-8", "replace")
        parent, tx, ty, tz, rx, ry, rz, rw = struct.unpack_from("<i7f", data, off + 32)
        parts_meta.append((nm, parent, (tx, ty, tz), (rx, ry, rz, rw)))
        off += 64

    draws = [struct.unpack_from("<5I", data, off + i * 20) for i in range(n_draws)]
    v_off = off + n_draws * 20
    i_off = v_off + n_verts * 28

    # Clear existing scene objects
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    dt_mats = get_or_create_dt_materials()
    coll = bpy.context.scene.collection

    # Group draws by part index
    draws_by_part = {i: [] for i in range(n_parts)}
    for d in draws:
        draws_by_part[d[0]].append(d)

    objs = []
    for pi, (nm, parent, pos, rot) in enumerate(parts_meta):
        pdraws = draws_by_part[pi]
        if not pdraws:
            # Empty marker node (e.g. cab_wheel_axis, cab_wheel_grip_l, cab_wheel_grip_r)
            obj = bpy.data.objects.new(nm, None)
            obj.empty_display_type = "PLAIN_AXES"
            obj.empty_display_size = 0.08
        else:
            mesh = bpy.data.meshes.new(nm + "_mesh")
            obj = bpy.data.objects.new(nm, mesh)

            bl_verts = []
            bl_faces = []
            face_mats = []
            loop_colors = []
            used_mat_slots = {}

            for _, mat_id, first_i, cnt_i, base_v in pdraws:
                if mat_id not in used_mat_slots:
                    used_mat_slots[mat_id] = len(mesh.materials)
                    mesh.materials.append(dt_mats[mat_id])
                slot_idx = used_mat_slots[mat_id]

                for t in range(0, cnt_i, 3):
                    i0, i1, i2 = struct.unpack_from("<3I", data, i_off + (first_i + t) * 4)
                    tri_start = len(bl_verts)
                    for idx_local in (i0, i1, i2):
                        x, y, z, nx, ny, nz, r, g, b, a = struct.unpack_from("<6f4B", data, v_off + (base_v + idx_local) * 28)
                        bl_verts.append(dt_to_bl(x, y, z))
                        loop_colors.append((srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), a / 255.0))
                    bl_faces.append((tri_start, tri_start + 1, tri_start + 2))
                    face_mats.append(slot_idx)

            mesh.from_pydata(bl_verts, [], bl_faces)
            mesh.update()

            # Assign material slots per polygon
            for poly, slot_idx in zip(mesh.polygons, face_mats):
                poly.material_index = slot_idx

            # Write vertex color attribute "Col"
            col_attr = mesh.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")
            for li, rgba in enumerate(loop_colors):
                col_attr.data[li].color = rgba

        coll.objects.link(obj)
        obj.location = dt_to_bl(*pos)
        objs.append((obj, parent))

    # Apply parent-child hierarchy (preserving local coordinates!)
    for obj, parent in objs:
        if parent >= 0:
            obj.parent = objs[parent][0]

    # Set nice viewport shading so vertex colors & yellow paint show immediately
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type == "VIEW_3D":
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.shading.type = "MATERIAL"


# ---------------------------------------------------------------------------
# Export Edited Blender Scene -> Dirt Town DIGM v2 (.mesh)
# ---------------------------------------------------------------------------

def export_scene_to_digm(out_mesh_path):
    """Exports all MESH and EMPTY objects in the current Blender scene back to
    a Dirt Town Format 2 DIGM v2 `.mesh` file.
    """
    scene_objs = [o for o in bpy.context.scene.objects if o.type in ("MESH", "EMPTY")]

    # Topological sort so parents always precede children
    ordered = []
    visited = set()

    def visit(o):
        if o in visited:
            return
        if o.parent is not None and o.parent in scene_objs:
            visit(o.parent)
        visited.add(o)
        ordered.append(o)

    # Prefer `body` first at index 0 (matching Dirt Town templates)
    body_obj = bpy.data.objects.get("body")
    if body_obj in scene_objs:
        visit(body_obj)
    for o in scene_objs:
        visit(o)

    obj_to_idx = {o: i for i, o in enumerate(ordered)}
    depsgraph = bpy.context.evaluated_depsgraph_get()

    draws = []
    all_verts = []
    all_indices = []

    for pi, obj in enumerate(ordered):
        if obj.type != "MESH":
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        me = eval_obj.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.to_mesh(me)
        bm.free()
        me.calc_normals_split() if hasattr(me, "calc_normals_split") else None

        col_attr = me.color_attributes.get("Col") or (me.color_attributes[0] if len(me.color_attributes) > 0 else None)

        buckets = {}  # mat_id -> (verts, idxs)
        for poly in me.polygons:
            mat_id = 10
            if poly.material_index < len(me.materials) and me.materials[poly.material_index]:
                mname = me.materials[poly.material_index].name
                mat_id = MAT_ID_BY_NAME.get(mname, 10)
            verts_b, idxs_b = buckets.setdefault(mat_id, ([], []))
            base = len(verts_b)
            for li in poly.loop_indices:
                loop = me.loops[li]
                vco = me.vertices[loop.vertex_index].co
                # Apply object local scale if non-unit
                sx, sy, sz = obj.scale
                px, py, pz = bl_to_dt(vco.x * sx, vco.y * sy, vco.z * sz)
                n = poly.normal
                nx, ny, nz = bl_to_dt(n.x, n.y, n.z)
                nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
                nx, ny, nz = nx / nl, ny / nl, nz / nl

                if col_attr is not None:
                    if col_attr.domain == "CORNER":
                        c = col_attr.data[li].color
                    else:
                        c = col_attr.data[loop.vertex_index].color
                    r, g, b, a = linear_to_srgb_u8(c[0]), linear_to_srgb_u8(c[1]), linear_to_srgb_u8(c[2]), int(round(c[3] * 255))
                else:
                    r, g, b, a = 244, 190, 10, 255
                verts_b.append((px, py, pz, nx, ny, nz, r, g, b, a))
            idxs_b.extend((base, base + 1, base + 2))

        eval_obj.to_mesh_clear()

        for mat_id in sorted(buckets.keys()):
            verts_b, idxs_b = buckets[mat_id]
            if not idxs_b:
                continue
            draws.append((pi, mat_id, len(all_indices), len(idxs_b), len(all_verts)))
            all_verts.extend(verts_b)
            all_indices.extend(idxs_b)

    out = bytearray()
    out.extend(struct.pack("<4sIIIII", b"DIGM", 2, len(ordered), len(draws), len(all_verts), len(all_indices)))
    for obj in ordered:
        name_b = obj.name.encode("ascii", "ignore")[:31]
        name_b = name_b + b"\x00" * (32 - len(name_b))
        parent_idx = obj_to_idx[obj.parent] if (obj.parent in obj_to_idx) else -1
        tx, ty, tz = bl_to_dt(obj.location.x, obj.location.y, obj.location.z)
        out.extend(name_b)
        out.extend(struct.pack("<i7f", parent_idx, tx, ty, tz, 0.0, 0.0, 0.0, 1.0))
    for d in draws:
        out.extend(struct.pack("<5I", *d))
    for v in all_verts:
        out.extend(struct.pack("<6f4B", *v))
    for idx in all_indices:
        out.extend(struct.pack("<I", idx))

    out_p = pathlib.Path(out_mesh_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(out)
    print(f"Exported DIGM v2 mesh to {out_p} ({len(ordered)} parts, {len(draws)} draws, {len(all_indices)//3} tris)")


def main():
    script_dir = pathlib.Path(__file__).resolve().parent
    project_dir = script_dir.parent
    mesh_path = project_dir / "mod" / "bohdan.mesh"
    blend_path = project_dir / "bohdan_a092.blend"
    glb_path = project_dir / "bohdan_a092.glb"

    if REEXPORT_ONLY:
        export_scene_to_digm(mesh_path)
        return

    # Ensure mod/bohdan.mesh exists (generate if missing)
    if not mesh_path.exists():
        sys.path.insert(0, str(script_dir))
        import build_bohdan_mesh
        build_bohdan_mesh.build_bohdan_mesh(mesh_path)

    import_digm_into_blender(mesh_path)

    # Save .blend and export preview .glb
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    try:
        bpy.ops.export_scene.gltf(filepath=str(glb_path), export_format="GLB")
        print(f"Saved {blend_path} and exported {glb_path}")
    except Exception as exc:
        print(f"Saved {blend_path} (GLB export skipped: {exc})")


if __name__ == "__main__":
    main()
