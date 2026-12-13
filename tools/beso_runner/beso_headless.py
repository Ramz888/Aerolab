"""Headless FreeCAD + Gmsh + CalculiX + BESO runner.

Usage:
  python beso_headless.py inspect <step_path>
  python beso_headless.py run <config.json>
"""

import json
import os
import subprocess
import sys

FREECAD_BIN = os.path.join(
    os.environ.get("LOCALAPPDATA", ""),
    "Programs",
    "FreeCAD_26.3",
    "FreeCAD_26.3-Windows-x86_64",
    "bin",
)
FREECAD_CMD = os.path.join(FREECAD_BIN, "freecadcmd.exe")
CCX_EXE = os.path.join(FREECAD_BIN, "ccx.exe")
BESO_DIR = os.path.join(
    os.environ.get("APPDATA", ""),
    "FreeCAD",
    "Macro",
)

MATERIALS = {
    "ABS_HighImpact": {"E_MPa": 2300.0, "nu": 0.35, "density_kg_m3": 1030.0},
    "PETG_Standard": {"E_MPa": 2100.0, "nu": 0.37, "density_kg_m3": 1270.0},
}


def inspect_step(step_path: str) -> dict:
    """Use FreeCADCmd headlessly to list solids and faces in a STEP file."""
    script = f"""
import json, Part, FreeCAD
doc = FreeCAD.newDocument("Inspect")
shape = Part.Shape()
shape.read(r"{step_path}")
solids = []
for i, s in enumerate(shape.Solids):
    bb = s.BoundBox
    solids.append({{
        "index": i + 1,
        "volume_mm3": round(s.Volume, 2),
        "faces": len(s.Faces),
        "bbox": [round(bb.XMin, 1), round(bb.YMin, 1), round(bb.ZMin, 1),
                 round(bb.XMax, 1), round(bb.YMax, 1), round(bb.ZMax, 1)],
    }})
faces = []
for i, f in enumerate(shape.Faces):
    c = f.CenterOfMass
    faces.append({{
        "name": f"Face{{i + 1}}",
        "area_mm2": round(f.Area, 2),
        "center": [round(c.x, 1), round(c.y, 1), round(c.z, 1)],
    }})
print("INSPECT_JSON:" + json.dumps({{"solids": solids, "faces": faces}}))
"""
    res = subprocess.run(
        [FREECAD_CMD, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    for line in res.stdout.splitlines():
        if line.startswith("INSPECT_JSON:"):
            return json.loads(line[len("INSPECT_JSON:") :])
    raise RuntimeError(f"Failed to inspect STEP:\n{res.stdout}\n{res.stderr}")


def run_headless(config_path: str) -> None:
    """Generate .inp via FreeCADCmd + Gmsh, then run BESO headlessly."""
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    work_dir = cfg["work_dir"]
    os.makedirs(work_dir, exist_ok=True)

    step_path = cfg["step_path"]
    mesh_mm = float(cfg.get("mesh_size_mm", 4.0))
    mat_name = cfg.get("material", "ABS_HighImpact")
    mat = MATERIALS.get(mat_name, cfg.get("custom_material", MATERIALS["ABS_HighImpact"]))
    fixed_faces = cfg.get("fixed_faces", [])
    loads = cfg.get("loads", [])
    mass_ratio = float(cfg.get("target_mass_ratio", 0.5))
    max_iter = int(cfg.get("max_iterations", 20))

    inp_path = os.path.join(work_dir, "analysis.inp")
    unv_path = os.path.join(work_dir, "mesh.unv")

    # 1a. Mesh STEP with Python gmsh
    print(f"[1/3] Meshing STEP at {mesh_mm} mm with Gmsh...")
    import gmsh as _gmsh

    _gmsh.initialize()
    _gmsh.option.setNumber("General.Terminal", 0)
    _gmsh.option.setNumber("Mesh.CharacteristicLengthMin", max(0.5, mesh_mm * 0.5))
    _gmsh.option.setNumber("Mesh.CharacteristicLengthMax", mesh_mm)
    _gmsh.model.occ.importShapes(step_path)
    _gmsh.model.occ.synchronize()
    _gmsh.model.mesh.generate(3)
    _gmsh.write(unv_path)
    _gmsh.finalize()

    # 1b. Build FEM analysis & write .inp in FreeCADCmd
    fc_script = os.path.join(work_dir, "_build_inp.py")
    with open(fc_script, "w", encoding="utf-8") as f:
        f.write(
            f"""import os, FreeCAD, Part, Fem, ObjectsFem
from femtools import ccxtools

doc = FreeCAD.newDocument("HeadlessBESO")
Part.insert(r"{step_path}", doc.Name)
part_obj = doc.Objects[0]

analysis = ObjectsFem.makeAnalysis(doc, "Analysis")
make_solver = (
    getattr(ObjectsFem, "makeSolverCalculixCcxTools", None)
    or getattr(ObjectsFem, "makeSolverCalculiX", None)
    or getattr(ObjectsFem, "makeSolverCalculix", None)
)
solver = make_solver(doc, "CalculiX")
if hasattr(solver, "WorkingDir"):
    solver.WorkingDir = r"{work_dir}"
analysis.addObject(solver)

mat_obj = ObjectsFem.makeMaterialSolid(doc, "Material")
m = mat_obj.Material
m["Name"] = "{mat_name}"
m["YoungsModulus"] = "{mat['E_MPa']} MPa"
m["PoissonRatio"] = "{mat['nu']}"
m["Density"] = "{mat['density_kg_m3']} kg/m^3"
mat_obj.Material = m
analysis.addObject(mat_obj)

if {fixed_faces!r}:
    fix = ObjectsFem.makeConstraintFixed(doc, "ConstraintFixed")
    fix.References = [(part_obj, face) for face in {fixed_faces!r}]
    analysis.addObject(fix)

for idx, ld in enumerate({loads!r}):
    fc = ObjectsFem.makeConstraintForce(doc, f"Force_{{idx}}")
    fc.References = [(part_obj, face) for face in ld["faces"]]
    fc.Force = float(ld["force_N"])
    d = ld.get("direction", [0, 1, 0])
    fc.Direction = None
    fc.Reversed = bool(ld.get("reversed", False))
    analysis.addObject(fc)

mesh = ObjectsFem.makeMeshGmsh(doc, "FEMMeshGmsh")
if hasattr(mesh, "Shape"):
    mesh.Shape = part_obj
else:
    mesh.Part = part_obj
mesh.FemMesh = Fem.read(r"{unv_path}")
analysis.addObject(mesh)

doc.recompute()
fea = ccxtools.FemToolsCcx(analysis, solver)
fea.update_objects()
fea.setup_working_dir(r"{work_dir}")
fea.write_inp_file()
inp_src = fea.inp_file_name
if inp_src != r"{inp_path}":
    import shutil
    shutil.copyfile(inp_src, r"{inp_path}")
print("INP_READY:" + r"{inp_path}")
"""
        )

    print(f"[1/2] Generating {mesh_mm} mm mesh and CalculiX .inp via FreeCADCmd...")
    res = subprocess.run([FREECAD_CMD, fc_script], text=True, check=False)
    if res.returncode != 0 or not os.path.exists(inp_path):
        raise RuntimeError("Failed to generate CalculiX .inp file.")

    # 2. Write beso_conf.py and run BESO
    conf_path = os.path.join(work_dir, "beso_conf.py")
    with open(conf_path, "w", encoding="utf-8") as f:
        f.write(
            f"""# Auto-generated BESO config
path_calculix = r"{CCX_EXE}"
file_name = r"{inp_path}"
domain_optimized = {{"Evolumes": True}}
domain_density = {{"Evolumes": [1.0]}}
domain_material = {{"Evolumes": ["*ELASTIC\\n{mat['E_MPa']}, {mat['nu']}"]}}
domain_thickness = {{"Evolumes": [0]}}
mass_goal_ratio = {mass_ratio}
iterations_limit = {max_iter}
"""
        )

    import shutil
    shutil.copyfile(conf_path, os.path.join(BESO_DIR, "beso_conf.py"))
    print(f"[2/2] Running BESO topology optimization (target mass={mass_ratio*100:.0f}%, max_iter={max_iter})...")
    res2 = subprocess.run(
        [
            os.path.join(FREECAD_BIN, "python.exe"),
            "-c",
            f"import sys; sys.path.insert(0, r'{work_dir}'); sys.path.append(r'{BESO_DIR}'); import beso_main",
        ],
        cwd=work_dir,
        text=True,
        check=False,
    )
    if res2.returncode != 0:
        raise RuntimeError(f"BESO exited with code {res2.returncode}")
    print("Done! Output files are in:", work_dir)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python beso_headless.py <inspect|run> <path>")
        sys.exit(1)
    cmd, target = sys.argv[1], sys.argv[2]
    if cmd == "inspect":
        print(json.dumps(inspect_step(target), indent=2))
    elif cmd == "run":
        run_headless(target)
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
