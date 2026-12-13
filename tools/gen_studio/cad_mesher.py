"""Gmsh-based STEP 3D parser, Auto Bounding Box + Boolean builder, and conformal mesher."""

import math
import os
import threading
import numpy as np
import gmsh

_GMSH_LOCK = threading.Lock()


def _detect_role(name: str) -> str:
    low = (name or "").lower()
    if "preserve" in low:
        return "preserve"
    if "obstacle" in low or "keepout" in low:
        return "obstacle"
    if "start" in low or "design" in low:
        return "starting"
    return "unassigned"


def parse_step_for_3d(step_path: str) -> dict:
    """Import a STEP file and return per-volume, per-face tessellated geometry for Three.js."""
    if not os.path.exists(step_path):
        raise FileNotFoundError(f"STEP file not found: {step_path}")

    with _GMSH_LOCK:
        gmsh.initialize()
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("preview")
            gmsh.model.occ.importShapes(step_path)
            gmsh.model.occ.synchronize()

            vols = gmsh.model.getEntities(3)
            if not vols:
                raise RuntimeError("No 3D solid volumes found in STEP file.")

            # Compute overall bounding box to pick a fast preview surface mesh size
            all_bb = [gmsh.model.getBoundingBox(3, t) for _, t in vols]
            gxmin = min(b[0] for b in all_bb)
            gymin = min(b[1] for b in all_bb)
            gzmin = min(b[2] for b in all_bb)
            gxmax = max(b[3] for b in all_bb)
            gymax = max(b[4] for b in all_bb)
            gzmax = max(b[5] for b in all_bb)
            diag = math.sqrt((gxmax - gxmin) ** 2 + (gymax - gymin) ** 2 + (gzmax - gzmin) ** 2)
            preview_lc = max(1.0, min(8.0, diag / 45.0))

            gmsh.option.setNumber("Mesh.CharacteristicLengthMin", preview_lc * 0.3)
            gmsh.option.setNumber("Mesh.CharacteristicLengthMax", preview_lc)
            gmsh.option.setNumber("Mesh.CharacteristicLengthFromCurvature", 1)
            gmsh.option.setNumber("Mesh.MinimumElementsPerTwoPi", 16)
            gmsh.model.mesh.generate(2)

            # Build node coordinate lookup
            node_tags, node_coords, _ = gmsh.model.mesh.getNodes()
            coords_arr = np.asarray(node_coords, dtype=np.float64).reshape(-1, 3)
            tag_to_coord = {int(t): coords_arr[i] for i, t in enumerate(node_tags)}

            volumes_out = []
            for idx, (dim, vtag) in enumerate(vols):
                raw_name = gmsh.model.getEntityName(dim, vtag) or f"Body_{vtag}"
                short_name = raw_name.split("/")[-1] if "/" in raw_name else raw_name
                vol_mm3 = float(gmsh.model.occ.getMass(dim, vtag))
                bb = [round(float(x), 3) for x in gmsh.model.getBoundingBox(dim, vtag)]

                # Boundary surfaces of this volume
                bnd = gmsh.model.getBoundary([(dim, vtag)], oriented=False, recursive=False)
                faces_out = []
                for fdim, ftag in bnd:
                    if fdim != 2:
                        continue
                    ftag_abs = abs(ftag)
                    area = float(gmsh.model.occ.getMass(2, ftag_abs))
                    com = [round(float(x), 3) for x in gmsh.model.occ.getCenterOfMass(2, ftag_abs)]

                    # Get triangles on this surface
                    etypes, _, enodes = gmsh.model.mesh.getElements(2, ftag_abs)
                    tri_nodes = None
                    for et, en in zip(etypes, enodes):
                        if et == 2:  # 3-node triangle
                            tri_nodes = np.asarray(en, dtype=np.int64).reshape(-1, 3)
                            break
                    if tri_nodes is None or len(tri_nodes) == 0:
                        continue

                    # Compact vertex array for this face
                    uniq_tags, inv = np.unique(tri_nodes.ravel(), return_inverse=True)
                    pts = np.vstack([tag_to_coord[int(t)] for t in uniq_tags])
                    tris = inv.reshape(-1, 3)

                    # Approximate average face normal
                    v0 = pts[tris[:, 0]]
                    v1 = pts[tris[:, 1]]
                    v2 = pts[tris[:, 2]]
                    cross = np.cross(v1 - v0, v2 - v0)
                    avg_n = cross.sum(axis=0)
                    n_len = float(np.linalg.norm(avg_n))
                    if n_len > 1e-12:
                        avg_n = (avg_n / n_len).tolist()
                    else:
                        avg_n = [0.0, 0.0, 1.0]

                    faces_out.append({
                        "face_tag": int(ftag_abs),
                        "vol_tag": int(vtag),
                        "area_mm2": round(area, 2),
                        "center": com,
                        "normal": [round(float(x), 4) for x in avg_n],
                        "positions": np.round(pts.ravel(), 3).tolist(),
                        "indices": tris.ravel().tolist(),
                    })

                volumes_out.append({
                    "vol_tag": int(vtag),
                    "name": f"{short_name} #{vtag}",
                    "raw_name": raw_name,
                    "role": _detect_role(raw_name),
                    "volume_mm3": round(vol_mm3, 2),
                    "bbox": bb,
                    "faces": faces_out,
                })

            return {
                "step_path": step_path,
                "filename": os.path.basename(step_path),
                "bbox": [round(float(x), 3) for x in [gxmin, gymin, gzmin, gxmax, gymax, gzmax]],
                "volumes": volumes_out,
            }
        finally:
            gmsh.finalize()


def build_conformal_mesh(
    step_path: str,
    preserve_tags: list[int],
    obstacle_tags: list[int],
    starting_mode: str,
    starting_tags: list[int],
    box_bounds: list[float] | None,
    fixed_faces: list[dict],
    loads: list[dict],
    mesh_size_mm: float,
    log_cb=None,
) -> dict:
    """Build conformal DesignSpace + Preserve volume mesh in Gmsh and map BCs to nodes.

    Returns dict with:
      nodes: (N, 3) float64
      tets: (M, 4) int32 (0-based indices)
      elem_is_design: (M,) bool
      fixed_nodes: list[int] (1-based CalculiX node IDs)
      load_entries: list[dict] with node_ids (1-based), type, vector, center
    """
    def _log(msg: str):
        if log_cb:
            log_cb(msg)

    with _GMSH_LOCK:
        gmsh.initialize()
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("beso_mesh")
            gmsh.model.occ.importShapes(step_path)
            gmsh.model.occ.synchronize()

            all_vols = [t for _, t in gmsh.model.getEntities(3)]

            # Record geometry signature of requested fixed/load faces BEFORE booleans
            def _face_sig(ftag: int) -> dict:
                bb = gmsh.model.getBoundingBox(2, ftag)
                com = gmsh.model.occ.getCenterOfMass(2, ftag)
                area = gmsh.model.occ.getMass(2, ftag)
                return {"tag": ftag, "bb": bb, "com": np.array(com), "area": float(area)}

            fixed_sigs = [_face_sig(int(ff["face_tag"])) for ff in fixed_faces]
            load_sigs = []
            for ld in loads:
                load_sigs.append({
                    "type": ld["type"],  # "force" or "moment"
                    "vector": [float(x) for x in ld["vector"]],
                    "sigs": [_face_sig(int(ft)) for ft in ld["face_tags"]],
                })

            preserve_set = set(int(t) for t in preserve_tags)
            obstacle_set = set(int(t) for t in obstacle_tags)
            starting_set = set(int(t) for t in starting_tags)

            # Remove ignored volumes first
            keep_initial = preserve_set | obstacle_set | (starting_set if starting_mode == "existing" else set())
            to_remove = [(3, t) for t in all_vols if t not in keep_initial]
            if to_remove:
                gmsh.model.occ.remove(to_remove, recursive=True)

            # Create or pick Starting Geometry
            if starting_mode == "auto_box":
                if not box_bounds or len(box_bounds) != 6:
                    raise ValueError("Auto bounding box requires 6 bounds [xmin,ymin,zmin,xmax,ymax,zmax].")
                x0, y0, z0, x1, y1, z1 = [float(v) for v in box_bounds]
                dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
                if dx <= 0 or dy <= 0 or dz <= 0:
                    raise ValueError("Invalid bounding box dimensions (max must be > min).")
                box_tag = gmsh.model.occ.addBox(x0, y0, z0, dx, dy, dz)
                design_ents = [(3, box_tag)]
                _log(f"Created Auto Starting Box: {dx:.1f} x {dy:.1f} x {dz:.1f} mm")
            else:
                if not starting_set:
                    raise ValueError("Select at least one Starting Geometry body or use Auto Bounding Box.")
                design_ents = [(3, t) for t in sorted(starting_set)]
                _log(f"Using {len(design_ents)} existing Starting Geometry body(ies)")

            # Subtract Obstacles from Design Space
            obs_ents = [(3, t) for t in sorted(obstacle_set)]
            if obs_ents:
                _log(f"Subtracting {len(obs_ents)} obstacle(s) from Starting Geometry...")
                design_ents, _ = gmsh.model.occ.cut(design_ents, obs_ents, removeObject=True, removeTool=True)
                design_ents = [(d, t) for d, t in design_ents if d == 3]
                if not design_ents:
                    raise RuntimeError("Obstacles removed the entire Starting Geometry! Expand the bounding box.")

            # Subtract Preserves from Design Space (keep Preserve tools!)
            pres_ents = [(3, t) for t in sorted(preserve_set)]
            if pres_ents:
                _log(f"Carving {len(pres_ents)} preserve body(ies) out of Design Space...")
                design_ents, _ = gmsh.model.occ.cut(design_ents, pres_ents, removeObject=True, removeTool=False)
                design_ents = [(d, t) for d, t in design_ents if d == 3]
                if not design_ents:
                    raise RuntimeError("No Design Space remains after subtracting Preserves and Obstacles.")

                # Conformal fragment between Design Space and Preserves
                _log("Running conformal BooleanFragments between Design Space and Preserves...")
                out_ents, out_map = gmsh.model.occ.fragment(design_ents, pres_ents)
                n_ds = len(design_ents)
                final_ds_tags = set()
                for m in out_map[:n_ds]:
                    for d, t in m:
                        if d == 3:
                            final_ds_tags.add(t)
                final_pres_tags = set()
                for m in out_map[n_ds:]:
                    for d, t in m:
                        if d == 3:
                            final_pres_tags.add(t)
                # Ensure disjoint classification (preserve wins if any overlap)
                final_ds_tags -= final_pres_tags
            else:
                final_ds_tags = set(t for _, t in design_ents)
                final_pres_tags = set()

            gmsh.model.occ.synchronize()

            if not final_ds_tags:
                raise RuntimeError("Design Space volume is empty after boolean operations.")

            _log(f"Conformal geometry ready: {len(final_ds_tags)} Design Space vol(s), {len(final_pres_tags)} Preserve vol(s).")

            # Match post-boolean surfaces to original fixed/load face signatures
            post_surfs = gmsh.model.getEntities(2)
            surf_info = []
            for _, st in post_surfs:
                sbb = gmsh.model.getBoundingBox(2, st)
                scom = np.array(gmsh.model.occ.getCenterOfMass(2, st))
                sarea = float(gmsh.model.occ.getMass(2, st))
                surf_info.append((st, sbb, scom, sarea))

            def _match_surface(sig: dict) -> list[int]:
                # Match by centroid proximity + bounding box containment (handles split faces too)
                bb = sig["bb"]
                tol = max(0.5, mesh_size_mm * 0.25)
                matched = []
                best_tag = None
                best_dist = 1e18
                for st, sbb, scom, sarea in surf_info:
                    dist = float(np.linalg.norm(scom - sig["com"]))
                    if dist < best_dist:
                        best_dist = dist
                        best_tag = st
                    # Check if scom is inside original face bbox + tol
                    if (
                        bb[0] - tol <= scom[0] <= bb[3] + tol
                        and bb[1] - tol <= scom[1] <= bb[4] + tol
                        and bb[2] - tol <= scom[2] <= bb[5] + tol
                        and dist < max(2.0, tol * 4.0)
                    ):
                        matched.append(st)
                if not matched and best_tag is not None:
                    matched = [best_tag]
                return matched

            fixed_surf_tags = set()
            for sig in fixed_sigs:
                fixed_surf_tags.update(_match_surface(sig))

            load_surf_groups = []
            for ld in load_sigs:
                stags = set()
                for sig in ld["sigs"]:
                    stags.update(_match_surface(sig))
                load_surf_groups.append({
                    "type": ld["type"],
                    "vector": ld["vector"],
                    "surf_tags": sorted(stags),
                })

            # Mesh in 3D (Linear TET4)
            _log(f"Meshing 3D conformal volume at {mesh_size_mm:.2f} mm (TET4)...")
            gmsh.option.setNumber("Mesh.ElementOrder", 1)
            gmsh.option.setNumber("Mesh.CharacteristicLengthMin", max(0.4, mesh_size_mm * 0.4))
            gmsh.option.setNumber("Mesh.CharacteristicLengthMax", mesh_size_mm)
            gmsh.option.setNumber("Mesh.Algorithm3D", 1)  # Delaunay
            gmsh.option.setNumber("Mesh.Optimize", 1)
            gmsh.model.mesh.generate(3)

            # Extract nodes (renumber sequentially 0..N-1)
            node_tags, node_coords, _ = gmsh.model.mesh.getNodes()
            node_tags_int = np.asarray(node_tags, dtype=np.int64)
            coords = np.asarray(node_coords, dtype=np.float64).reshape(-1, 3)
            # Sort by node_tag for deterministic 1-based indexing
            order = np.argsort(node_tags_int)
            node_tags_int = node_tags_int[order]
            coords = coords[order]
            gmsh_to_idx = {int(t): i for i, t in enumerate(node_tags_int)}

            # Extract TET4 elements (type 4) per volume
            tets_list = []
            is_design_list = []

            def _collect_tets(vtags, is_ds: bool):
                for vt in sorted(vtags):
                    etypes, _, enodes = gmsh.model.mesh.getElements(3, vt)
                    for et, en in zip(etypes, enodes):
                        if et == 4:  # 4-node tetrahedron
                            arr = np.asarray(en, dtype=np.int64).reshape(-1, 4)
                            mapped = np.vectorize(gmsh_to_idx.__getitem__)(arr)
                            tets_list.append(mapped)
                            is_design_list.append(np.full(len(mapped), is_ds, dtype=bool))

            _collect_tets(final_ds_tags, True)
            _collect_tets(final_pres_tags, False)

            if not tets_list:
                raise RuntimeError("Gmsh generated 0 tetrahedral elements!")

            tets = np.vstack(tets_list).astype(np.int32)
            elem_is_design = np.concatenate(is_design_list)

            # Ensure positive Jacobian (oriented C3D4 for CalculiX)
            v0 = coords[tets[:, 0]]
            v1 = coords[tets[:, 1]]
            v2 = coords[tets[:, 2]]
            v3 = coords[tets[:, 3]]
            det = np.einsum("ij,ij->i", np.cross(v1 - v0, v2 - v0), v3 - v0)
            neg = det < 0
            if np.any(neg):
                tets[neg, 1], tets[neg, 2] = tets[neg, 2].copy(), tets[neg, 1].copy()

            # Collect boundary node indices (1-based for CalculiX)
            def _nodes_on_surfs(stags) -> list[int]:
                nset = set()
                for st in stags:
                    nt, _, _ = gmsh.model.mesh.getNodes(2, st, includeBoundary=True)
                    for t in nt:
                        idx = gmsh_to_idx.get(int(t))
                        if idx is not None:
                            nset.add(idx + 1)
                return sorted(nset)

            fixed_nodes = _nodes_on_surfs(fixed_surf_tags)
            load_entries = []
            for grp in load_surf_groups:
                nids = _nodes_on_surfs(grp["surf_tags"])
                if not nids:
                    continue
                pts = coords[np.array(nids) - 1]
                center = pts.mean(axis=0).tolist()
                load_entries.append({
                    "type": grp["type"],
                    "vector": grp["vector"],
                    "node_ids": nids,
                    "center": center,
                })

            _log(
                f"Mesh complete: {len(coords):,} nodes, {len(tets):,} TET4 elements "
                f"({int(elem_is_design.sum()):,} Design Space, {int((~elem_is_design).sum()):,} Preserve). "
                f"Fixed nodes: {len(fixed_nodes)}, Load groups: {len(load_entries)}."
            )

            return {
                "nodes": coords,
                "tets": tets,
                "elem_is_design": elem_is_design,
                "fixed_nodes": fixed_nodes,
                "load_entries": load_entries,
            }
        finally:
            gmsh.finalize()
