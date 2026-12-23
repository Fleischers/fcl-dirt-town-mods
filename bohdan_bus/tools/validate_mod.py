#!/usr/bin/env python3
"""Validates bohdan_bus/mod/ TOML configs, DIGM v2 mesh integrity, part references,
winding consistency, and wheel-axle alignment.
"""

import math
import pathlib
import py_compile
import struct
import tomllib


def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    tools_dir = root / "tools"
    mod_dir = root / "mod"

    # 1. Syntax check scripts
    for script in ("build_bohdan_mesh.py", "build_bohdan_blender.py"):
        py_compile.compile(str(tools_dir / script), doraise=True)
    print("OK: Python scripts compile cleanly")

    # 2. Parse TOMLs
    mod_toml = tomllib.loads((mod_dir / "mod.toml").read_text(encoding="utf-8"))
    veh_toml = tomllib.loads((mod_dir / "bohdan.toml").read_text(encoding="utf-8"))
    rig_toml = tomllib.loads((mod_dir / "bohdan_rig.toml").read_text(encoding="utf-8"))
    if veh_toml.get("model", {}).get("see"):
        assert veh_toml["model"].get("inside"), "[model] see = true requires a non-empty inside = [...] list"
    for sk, sv in veh_toml.get("scripts", {}).items():
        assert (mod_dir / sv).exists(), f"Missing script {sk} = {sv}"
    for bdef in veh_toml.get("body", []):
        if "cut" in bdef:
            for forbidden in ("damping", "solver", "friction"):
                assert forbidden not in bdef, f"Body '{bdef['name']}' has both 'cut' and '{forbidden}' (rejected by Dirt Town)"
        if bdef.get("grains"):
            for sh in bdef.get("shape", []):
                assert "grains" not in sh, f"Body '{bdef['name']}' sets grains=true on body AND shape (rejected by Dirt Town)"
        if "nose" in bdef:
            assert bdef.get("hull") is True, f"Body '{bdef['name']}' sets 'nose' without 'hull = true' (rejected by Dirt Town)"
        if bdef.get("hull") is True and len(bdef.get("shape", [])) > 1:
            s0 = bdef["shape"][0]
            base_bot = s0["at"][1] - s0["box"][1]
            rise = bdef.get("nose", {}).get("rise", 0.0)
            min_other = base_bot + rise + 0.01
            for idx_s, sh in enumerate(bdef["shape"][1:], start=1):
                if "box" in sh:
                    bot = sh["at"][1] - sh["box"][1]
                    assert bot >= min_other - 1e-6, (
                        f"Body '{bdef['name']}' box {idx_s} bottom {bot:.3f} < required {min_other:.3f} "
                        f"(box0 bottom {base_bot:.3f} + nose rise {rise:.3f} + 0.01)"
                    )
    print(f"OK: Parsed mod.toml (format={mod_toml['format']}, id={mod_toml['id']}, author={mod_toml['author']})")

    # 3. Validate DIGM v2 binary integrity
    mesh_file = mod_dir / veh_toml["model"]["file"]
    b = mesh_file.read_bytes()
    magic, ver, n_parts, n_draws, n_verts, n_idx = struct.unpack_from("<4sIIIII", b, 0)
    assert magic == b"DIGM" and ver == 2, f"Bad header: {magic!r} v{ver}"
    expected_size = 24 + n_parts * 64 + n_draws * 20 + n_verts * 28 + n_idx * 4
    assert len(b) == expected_size, f"Size mismatch: {len(b)} != {expected_size}"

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

    bad_winding = 0
    nan_verts = 0
    min_p = [1e9, 1e9, 1e9]
    max_p = [-1e9, -1e9, -1e9]
    for pi, mat, fi, cnt, bv in draws:
        assert mat in (5, 6, 10, 11), f"Unexpected mat {mat}"
        assert cnt % 3 == 0
        for t in range(0, cnt, 3):
            i0, i1, i2 = struct.unpack_from("<3I", b, i_off + (fi + t) * 4)
            v0 = struct.unpack_from("<6f", b, v_off + (bv + i0) * 28)
            v1 = struct.unpack_from("<6f", b, v_off + (bv + i1) * 28)
            v2 = struct.unpack_from("<6f", b, v_off + (bv + i2) * 28)
            if any(math.isnan(x) or math.isinf(x) for x in v0 + v1 + v2):
                nan_verts += 1
            px, py, pz = parts[part_list[pi]][2]
            for v in (v0, v1, v2):
                for ax, c in enumerate((v[0] + px, v[1] + py, v[2] + pz)):
                    min_p[ax] = min(min_p[ax], c)
                    max_p[ax] = max(max_p[ax], c)
            e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
            e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
            cx = e1[1] * e2[2] - e1[2] * e2[1]
            cy = e1[2] * e2[0] - e1[0] * e2[2]
            cz = e1[0] * e2[1] - e1[1] * e2[0]
            nx = (v0[3] + v1[3] + v2[3]) / 3.0
            ny = (v0[4] + v1[4] + v2[4]) / 3.0
            nz = (v0[5] + v1[5] + v2[5]) / 3.0
            if cx * nx + cy * ny + cz * nz <= 0.0:
                bad_winding += 1

    assert bad_winding == 0, f"Found {bad_winding} inverted triangles!"
    assert nan_verts == 0, f"Found {nan_verts} NaN/Inf vertices!"
    print(f"OK: DIGM v2 valid ({n_parts} parts, {n_draws} draws, {n_idx // 3} tris, 0 bad winding, 0 NaNs)")
    print(f"OK: Bounds X:[{min_p[0]:.2f}, {max_p[0]:.2f}] Y:[{min_p[1]:.2f}, {max_p[1]:.2f}] Z:[{min_p[2]:.2f}, {max_p[2]:.2f}]")

    # 4. Cross-check referenced parts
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
    refs.add("cab_wheel_axis")

    missing = [r for r in sorted(refs) if r not in parts]
    assert not missing, f"Missing mesh parts: {missing}"
    print(f"OK: All {len(refs)} referenced TOML/rig parts exist in bohdan.mesh")

    # 5. Check axle <-> wheel pivot alignment
    axles = {a["name"]: a for a in veh_toml["axle"]}
    expected_wheels = {
        "wheel_fl": (axles["front_axle"]["track"] / 2, axles["front_axle"]["y"], axles["front_axle"]["z"]),
        "wheel_fr": (-axles["front_axle"]["track"] / 2, axles["front_axle"]["y"], axles["front_axle"]["z"]),
        "wheel_rl": (axles["rear_axle"]["track"] / 2, axles["rear_axle"]["y"], axles["rear_axle"]["z"]),
        "wheel_rr": (-axles["rear_axle"]["track"] / 2, axles["rear_axle"]["y"], axles["rear_axle"]["z"]),
    }
    for wn, exp in expected_wheels.items():
        got = parts[wn][2]
        err = max(abs(a - b) for a, b in zip(got, exp))
        assert err < 1e-4, f"{wn} mismatch: got {got}, expected {exp}"
    print("OK: All 4 wheel pivots match axle definitions to <0.1 mm")

    total_bytes = sum(f.stat().st_size for f in mod_dir.iterdir() if f.is_file())
    print(f"OK: Total mod folder size = {total_bytes:,} bytes ({total_bytes / 1024:.1f} KB / 256 MB limit)")


if __name__ == "__main__":
    main()
