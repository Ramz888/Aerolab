import os, FreeCAD, Part, Fem, ObjectsFem
from femtools import ccxtools

doc = FreeCAD.newDocument("HeadlessBESO")
Part.insert(r"C:\Users\Lenovo\Downloads\Base.step", doc.Name)
part_obj = doc.Objects[0]

analysis = ObjectsFem.makeAnalysis(doc, "Analysis")
make_solver = (
    getattr(ObjectsFem, "makeSolverCalculixCcxTools", None)
    or getattr(ObjectsFem, "makeSolverCalculiX", None)
    or getattr(ObjectsFem, "makeSolverCalculix", None)
)
solver = make_solver(doc, "CalculiX")
if hasattr(solver, "WorkingDir"):
    solver.WorkingDir = r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Sample"
analysis.addObject(solver)

mat_obj = ObjectsFem.makeMaterialSolid(doc, "Material")
m = mat_obj.Material
m["Name"] = "ABS_HighImpact"
m["YoungsModulus"] = "2300.0 MPa"
m["PoissonRatio"] = "0.35"
m["Density"] = "1030.0 kg/m^3"
mat_obj.Material = m
analysis.addObject(mat_obj)

if ['Face1']:
    fix = ObjectsFem.makeConstraintFixed(doc, "ConstraintFixed")
    fix.References = [(part_obj, face) for face in ['Face1']]
    analysis.addObject(fix)

for idx, ld in enumerate([{'faces': ['Face2'], 'force_N': 10.0}]):
    fc = ObjectsFem.makeConstraintForce(doc, f"Force_{idx}")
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
mesh.FemMesh = Fem.read(r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Sample\mesh.unv")
analysis.addObject(mesh)

doc.recompute()
fea = ccxtools.FemToolsCcx(analysis, solver)
fea.update_objects()
fea.setup_working_dir(r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Sample")
fea.write_inp_file()
inp_src = fea.inp_file_name
if inp_src != r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Sample\analysis.inp":
    import shutil
    shutil.copyfile(inp_src, r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Sample\analysis.inp")
print("INP_READY:" + r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Sample\analysis.inp")
