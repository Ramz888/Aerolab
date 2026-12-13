import os, traceback

out_dir = r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\GenDesign_F450_Arm"
fig_dir = os.path.join(out_dir, "figures")
stl_dir = os.path.join(out_dir, "stl")
log_path = os.path.join(out_dir, "topopt_pilot4.log")
def tlog(msg):
    with open(log_path, "a") as fp:
        fp.write(str(msg) + "\n")
with open(log_path, "w") as fp:
    fp.write("=== TopOpt Pilot v4 (MinimizeCompliance + Mass 8% + Stress<=21.91 MPa) ===\n")

try:
    ExtAPI.Application.ActiveUnitSystem = MechanicalUnitSystem.StandardNMM
    model = ExtAPI.DataModel.Project.Model
    mesh = model.Mesh
    static_sol = model.Analyses[0].Solution
    topopt_analysis = model.Analyses[1]
    topopt_sol = topopt_analysis.Solution

    # Refine mesh slightly to 2.5 mm Linear for crisp truss features
    mesh.ElementSize = Quantity("2.5 [mm]")
    mesh.GenerateMesh()
    tlog("Mesh (2.5 mm Linear): State=%s, Nodes=%d, Elements=%d" % (str(mesh.ObjectState), mesh.Nodes, mesh.Elements))
    if ("Failed" in str(mesh.ObjectState)) or ("NotSolved" in str(mesh.ObjectState)):
        mesh.ElementSize = Quantity("3.0 [mm]")
        mesh.GenerateMesh()
        tlog("Fallback Mesh (3.0 mm Linear): State=%s, Nodes=%d, Elements=%d" % (str(mesh.ObjectState), mesh.Nodes, mesh.Elements))

    # Re-solve Static Structural on new mesh
    static_sol.Solve(True)
    tlog("Static Solve State: " + str(static_sol.ObjectState))

    # Configure Objective -> MinimizeCompliance (maximizes stiffness for clean connected load paths!)
    obj_node = None
    for ch in list(topopt_analysis.Children):
        cname = str(ch.Name).lower()
        if "objective" in cname:
            obj_node = ch
        elif "constraint" in cname:
            ch.Delete()

    obj_node.Worksheet.SetObjectiveType(0, ObjectiveType.MinimizeCompliance)
    tlog("Objective set to MinimizeCompliance.")

    # 1. Mass Constraint: retain 8% of DesignSpace (~29.4 g + 5.5 g Preserve = ~35 g total vs 40.3 g Base!)
    mc = topopt_analysis.AddMassConstraint()
    mc.PercentageToRetain = 8.0
    tlog("Added MassConstraint: retain 8.0% of DesignSpace. State=" + str(mc.ObjectState))

    # 2. Global von Mises Stress Constraint: <= 21.91 MPa (SF >= 2.0 for ABS)
    sc = topopt_analysis.AddGlobalVonMisesStressConstraint()
    sc.Maximum.Output.SetDiscreteValue(0, Quantity("21.91 [MPa]"))
    tlog("Added GlobalVonMisesStressConstraint <= 21.91 MPa. State=" + str(sc.ObjectState))

    # 3. Plane Symmetry across X=0
    sym = topopt_analysis.AddSymmetryManufacturingConstraint()
    sym.CoordinateSystem = model.CoordinateSystems.Children[0]
    sym.Axis = CoordinateSystemAxisType.PositiveXAxis
    tlog("Added Plane Symmetry (X=0). State=" + str(sym.ObjectState))

    # 4. Min Member Size = 2.5 mm (or 5.0 mm? Note: must be >= 2*elem_size or Free if solver requires; let's set 5.0 mm = 2*2.5mm!)
    ms = topopt_analysis.AddMemberSizeManufacturingConstraint()
    ms.Minimum = getattr(type(ms.Minimum), "Manual")
    ms.MinSize = Quantity("5.0 [mm]")
    tlog("Added Min Member Size = 5.0 mm. State=" + str(ms.ObjectState))

    # Increase max iterations to 100 for full convergence
    try:
        topopt_analysis.AnalysisSettings.MaximumNumberOfIterations = 100
    except Exception:
        pass

    # Solve!
    tlog("Solving ABS Unrestricted (Compliance + 8% Mass + Stress <= 21.91 MPa)...")
    topopt_sol.Solve(True)
    topopt_sol.EvaluateAllResults()
    tlog("TopOpt Solve State: " + str(topopt_sol.ObjectState))
    for msg in ExtAPI.Application.Messages:
        tlog("  MSG [%s] %s" % (str(msg.Severity), str(msg.DisplayString)))

    img_settings = Ansys.Mechanical.Graphics.GraphicsImageExportSettings()
    img_settings.CurrentGraphicsDisplay = False
    img_settings.Width = 1920
    img_settings.Height = 1080
    img_settings.Resolution = GraphicsResolutionType.HighResolution
    img_settings.Background = GraphicsBackgroundType.White

    def export_img(obj, fname, orient=ViewOrientationType.Iso):
        obj.Activate()
        cam = ExtAPI.Graphics.Camera
        cam.SetSpecificViewOrientation(orient)
        cam.SetFit()
        ExtAPI.Graphics.ExportImage(os.path.join(fig_dir, fname), GraphicsImageExportFormat.PNG, img_settings)

    for c in topopt_sol.Children:
        if "density" in str(c.Name).lower():
            tlog("Density: OriginalMass=%s, FinalMass=%s, PercentMass=%s" % (
                str(c.OriginalMass), str(c.FinalMass), str(c.PercentMassOfOriginal)))
            export_img(c, "ABS_Unrestricted_topopt_iso.png", ViewOrientationType.Iso)
            export_img(c, "ABS_Unrestricted_topopt_front.png", ViewOrientationType.Front)
            export_img(c, "ABS_Unrestricted_topopt_right.png", ViewOrientationType.Right)
            # Export STL via Smoothing
            if len(c.Children) == 0:
                c.InternalObject.AddSTLSmoothing()
            sm = c.Children[0]
            try:
                sm.ExportModel = True
                topopt_sol.EvaluateAllResults()
                tlog("Smoothing evaluated. Dir: " + str([m for m in dir(sm) if "export" in m.lower() or "stl" in m.lower() or "file" in m.lower()]))
            except Exception as ex:
                tlog("Smoothing note: " + str(ex))

    tlog("=== PILOT V4 COMPLETE ===")
except Exception as e:
    tlog("FATAL: " + str(e))
    tlog(traceback.format_exc())

