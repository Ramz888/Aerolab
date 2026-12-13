import os
import json
import glob
import shutil
import traceback

out_dir = r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\GenDesign_F450_Arm"
fig_dir = os.path.join(out_dir, "figures")
stl_dir = os.path.join(out_dir, "stl")
for d in [fig_dir, stl_dir]:
    if not os.path.exists(d):
        os.makedirs(d)

log_path = os.path.join(out_dir, "topopt_all6.log")
def tlog(msg):
    with open(log_path, "a") as fp:
        fp.write(str(msg) + "\n")

with open(log_path, "w") as fp:
    fp.write("=== 6-Variant Topology Optimization Batch Log ===\n")

try:
    ExtAPI.Application.ActiveUnitSystem = MechanicalUnitSystem.StandardNMM
    model = ExtAPI.DataModel.Project.Model
    geom = model.Geometry
    mesh = model.Mesh
    static_analysis = model.Analyses[0]
    static_sol = static_analysis.Solution
    topopt_analysis = model.Analyses[1]
    topopt_sol = topopt_analysis.Solution
    global_cs = model.CoordinateSystems.Children[0]

    all_bodies = geom.GetChildren(DataModelObjectCategory.Body, True)
    pres_bodies = [b for b in all_bodies if "designspace" not in str(b.Name).lower()]
    ds_body = [b for b in all_bodies if "designspace" in str(b.Name).lower()][0]

    # Crisp mesh: Adaptive global (4.0 mm) so Preserve bodies mesh cleanly + 3.0 mm Body Sizing on DesignSpace!
    mesh.ElementOrder = ElementOrder.Linear
    mesh.UseAdaptiveSizing = True
    try:
        mesh.AutomaticMeshBasedDefeaturing = 1
        mesh.DefeatureTolerance = Quantity("0.6 [mm]")
    except Exception:
        pass
    mesh.ElementSize = Quantity("4.0 [mm]")
    # Remove any old sizing controls
    for mc_ch in list(mesh.Children):
        mc_ch.Delete()
    ds_sel = ExtAPI.SelectionManager.CreateSelectionInfo(SelectionTypeEnum.GeometryEntities)
    ds_sel.Ids = [ds_body.GetGeoBody().Id]
    bs = mesh.AddSizing()
    bs.Location = ds_sel
    bs.ElementSize = Quantity("3.0 [mm]")
    mesh.GenerateMesh()
    tlog("Mesh (DesignSpace 3.0 mm Linear): State=%s, Nodes=%d, Elements=%d" % (
        str(mesh.ObjectState), mesh.Nodes, mesh.Elements))

    if ("Failed" in str(mesh.ObjectState)) or ("NotSolved" in str(mesh.ObjectState)) or mesh.Nodes > 110000:
        bs.ElementSize = Quantity("3.5 [mm]")
        mesh.GenerateMesh()
        tlog("Adjusted Mesh (DesignSpace 3.5 mm Linear): State=%s, Nodes=%d, Elements=%d" % (
            str(mesh.ObjectState), mesh.Nodes, mesh.Elements))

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

    def get_mass_g(body_list):
        total = 0.0
        for b in body_list:
            v = float(b.Mass.Value)
            u = str(b.Mass.Unit)
            if u == "t":
                total += v * 1e6
            elif u == "kg":
                total += v * 1e3
            else:
                total += v
        return total

    # Helper to configure MassConstraint percentage cleanly (Constant mode only!)
    def set_mass_percent(mc_obj, pct):
        mc_obj.PercentageToRetain = pct
        tlog("  MassConstraint: DefineBy=%s, PercentageToRetain=%s, State=%s" % (
            str(mc_obj.DefineBy), str(mc_obj.PercentageToRetain), str(mc_obj.ObjectState)))

    variants = [
        {"name": "ABS_Unrestricted",  "mat": "ABS_HighImpact", "stress_lim": 21.91, "mass_pct": 8.0, "overhang": None},
        {"name": "ABS_Zplus",         "mat": "ABS_HighImpact", "stress_lim": 21.91, "mass_pct": 9.0, "overhang": "Z+"},
        {"name": "ABS_Zminus",        "mat": "ABS_HighImpact", "stress_lim": 21.91, "mass_pct": 9.0, "overhang": "Z-"},
        {"name": "PETG_Unrestricted", "mat": "PETG_Standard",  "stress_lim": 25.00, "mass_pct": 7.0, "overhang": None},
        {"name": "PETG_Zplus",        "mat": "PETG_Standard",  "stress_lim": 25.00, "mass_pct": 8.0, "overhang": "Z+"},
        {"name": "PETG_Zminus",       "mat": "PETG_Standard",  "stress_lim": 25.00, "mass_pct": 8.0, "overhang": "Z-"},
    ]

    all_results = {
        "mesh": {"nodes": int(mesh.Nodes), "elements": int(mesh.Elements), "element_size_mm": float(mesh.ElementSize.Value)},
        "variants": {}
    }

    current_mat = None
    topopt_analysis.AnalysisSettings.MaximumNumberOfIterations = 80

    for v in variants:
        vname = v["name"]
        tlog("\n================ %s ================" % vname)

        # Switch material and re-solve Static Structural if needed
        if current_mat != v["mat"]:
            for b in all_bodies:
                b.Material = v["mat"]
            static_sol.Solve(True)
            current_mat = v["mat"]
            tlog("Solved Static Structural for %s (Preserve mass = %.2f g, DesignSpace mass = %.2f g)" % (
                current_mat, get_mass_g(pres_bodies), get_mass_g([ds_body])))

        # Clear old constraints from TopOpt
        obj_node = None
        for ch in list(topopt_analysis.Children):
            cname = str(ch.Name).lower()
            if "objective" in cname:
                obj_node = ch
            elif any(k in cname for k in ["constraint", "symmetry", "member", "overhang"]):
                ch.Delete()

        obj_node.Worksheet.SetObjectiveType(0, ObjectiveType.MinimizeCompliance)

        # 1. Mass Constraint
        mc = topopt_analysis.AddMassConstraint()
        set_mass_percent(mc, v["mass_pct"])

        # 2. Global von Mises Stress Constraint (SF >= 2.0)
        sc = topopt_analysis.AddGlobalVonMisesStressConstraint()
        sc.Maximum.Output.SetDiscreteValue(0, Quantity("%.2f [MPa]" % v["stress_lim"]))

        # 3. Plane Symmetry (X = 0)
        sym = topopt_analysis.AddSymmetryManufacturingConstraint()
        sym.CoordinateSystem = global_cs
        sym.Axis = CoordinateSystemAxisType.PositiveXAxis

        # 4. Member Size (Min = 5.0 mm for printability & clean mesh resolution)
        ms = topopt_analysis.AddMemberSizeManufacturingConstraint()
        ms.Minimum = getattr(type(ms.Minimum), "Manual")
        ms.MinSize = Quantity("5.0 [mm]")

        # 5. AM Overhang Constraint (45 deg) for Z+ / Z-
        if v["overhang"] is not None:
            oh = topopt_analysis.AddAMOverhangConstraint()
            oh.CoordinateSystem = global_cs
            oh.OverhangAngle = Quantity("45 [deg]")
            if v["overhang"] == "Z+":
                oh.BuildDirection = CoordinateSystemAxisType.PositiveZAxis
            else:
                oh.BuildDirection = CoordinateSystemAxisType.NegativeZAxis
            tlog("  Added AMOverhangConstraint (%s, 45 deg) State=%s" % (v["overhang"], str(oh.ObjectState)))

        # Log all pre-solve child states
        for ch in topopt_analysis.Children:
            if "UnderDefined" in str(ch.ObjectState):
                tlog("  WARNING UnderDefined child: %s" % str(ch.Name))

        # Solve!
        topopt_sol.Solve(True)
        topopt_sol.EvaluateAllResults()
        tlog("  TopOpt State: %s" % str(topopt_sol.ObjectState))

        pres_mass_g = get_mass_g(pres_bodies)
        ds_orig_g = get_mass_g([ds_body])
        final_ds_g = 0.0
        pct_kept = 0.0

        for c in topopt_sol.Children:
            if "density" in str(c.Name).lower():
                # Read FinalMass (kg -> g)
                fm_val = float(c.FinalMass.Value)
                fm_unit = str(c.FinalMass.Unit)
                final_ds_g = fm_val * 1e6 if fm_unit == "t" else (fm_val * 1e3 if fm_unit == "kg" else fm_val)
                pct_kept = float(c.PercentMassOfOriginal)
                tlog("  Kept DS Mass = %.2f g (%.2f%% of %.2f g) + Preserve = %.2f g => TOTAL = %.2f g" % (
                    final_ds_g, pct_kept, ds_orig_g, pres_mass_g, final_ds_g + pres_mass_g))

                export_img(c, "%s_iso.png" % vname, ViewOrientationType.Iso)
                export_img(c, "%s_right.png" % vname, ViewOrientationType.Right)
                export_img(c, "%s_top.png" % vname, ViewOrientationType.Top)

                # Copy any solver-generated STL if present in working dir
                try:
                    wdir = topopt_analysis.WorkingDir
                    stls = glob.glob(os.path.join(wdir, "*.stl"))
                    if stls:
                        dst = os.path.join(stl_dir, "%s.stl" % vname)
                        shutil.copy2(stls[0], dst)
                        tlog("  Copied STL: " + dst)
                except Exception as ex:
                    tlog("  STL copy note: " + str(ex))

        all_results["variants"][vname] = {
            "material": v["mat"],
            "overhang": v["overhang"] or "Unrestricted",
            "stress_limit_MPa": v["stress_lim"],
            "target_mass_pct": v["mass_pct"],
            "status": str(topopt_sol.ObjectState),
            "preserve_mass_g": pres_mass_g,
            "design_space_orig_g": ds_orig_g,
            "design_space_final_g": final_ds_g,
            "design_space_pct_kept": pct_kept,
            "total_optimized_mass_g": final_ds_g + pres_mass_g
        }

        # Save incremental JSON after every single variant!
        with open(os.path.join(out_dir, "topopt_all6_results.json"), "w") as fp:
            json.dump(all_results, fp, indent=2)

    tlog("\n=== ALL 6 TOPOLOGY OPTIMIZATIONS COMPLETE ===")
except Exception as e:
    tlog("FATAL: " + str(e))
    tlog(traceback.format_exc())

