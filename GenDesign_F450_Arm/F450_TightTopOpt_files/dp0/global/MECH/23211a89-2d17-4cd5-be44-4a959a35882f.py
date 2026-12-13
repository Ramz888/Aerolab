import os
import json
import glob
import shutil
import traceback

out_dir = r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\GenDesign_F450_Arm"
fig_dir = os.path.join(out_dir, "figures_tight")
stl_dir = os.path.join(out_dir, "stl_tight")
for d in [fig_dir, stl_dir]:
    if not os.path.exists(d):
        os.makedirs(d)

log_path = os.path.join(out_dir, "topopt_tight.log")
def tlog(msg):
    with open(log_path, "a") as fp:
        fp.write(str(msg) + "\n")

with open(log_path, "w") as fp:
    fp.write("=== Tight DesignSpace Fine-Mesh 6-Variant Topology Optimization ===\n")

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

    geo_unit = str(ExtAPI.DataModel.GeoData.Unit).lower()
    scale = 1000.0 if geo_unit == "m" else 1.0

    all_bodies = geom.GetChildren(DataModelObjectCategory.Body, True)
    tlog("All bodies: " + str([(str(b.Name), float(b.Volume.Value)) for b in all_bodies]))
    pres_bodies = [b for b in all_bodies if "preserve" in str(b.Name).lower()]
    ds_bodies = [b for b in all_bodies if "preserve" not in str(b.Name).lower()]
    ds_body = max(ds_bodies, key=lambda b: float(b.Volume.Value))
    tlog("Bodies: DesignSpace=%s (count=%d), Preserve=%d" % (str(ds_body.Name), len(ds_bodies), len(pres_bodies)))

    # Export tight DesignSpace geometry preview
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

    export_img(geom, "00_tight_design_space_iso.png", ViewOrientationType.Iso)
    export_img(geom, "00_tight_design_space_right.png", ViewOrientationType.Right)

    # Identify the 5 target faces on the 5 Preserve bodies
    fixed_face_ids = []
    motor_face_ids = []
    leg_face_ids = []

    for b in pres_bodies:
        gb = b.GetGeoBody()
        bb = [x * scale for x in gb.GetBoundingBox()]
        ymin, ymax, zmin, zmax = bb[1], bb[4], bb[2], bb[5]
        for f in gb.Faces:
            if "Plane" not in str(f.SurfaceType):
                continue
            try:
                nz = float(f.NormalAtParam(0.5, 0.5)[2])
            except Exception:
                continue
            cz = float(f.Centroid[2]) * scale
            if ymax < -70.0 and abs(cz - 0.0) < 0.3 and nz > 0.95:
                fixed_face_ids.append(int(f.Id))
            elif ymax < -70.0 and abs(cz - (-38.60)) < 0.4 and nz < -0.95:
                fixed_face_ids.append(int(f.Id))
            elif ymin > 70.0 and abs(cz - 0.0) < 0.3 and nz > 0.95:
                motor_face_ids.append(int(f.Id))
            elif abs(cz - (-53.50)) < 0.4 and nz < -0.95:
                leg_face_ids.append(int(f.Id))

    tlog("Faces -> Fixed=%s, Motor=%s, Leg=%s" % (str(fixed_face_ids), str(motor_face_ids), str(leg_face_ids)))

    def make_sel(ids):
        sel = ExtAPI.SelectionManager.CreateSelectionInfo(SelectionTypeEnum.GeometryEntities)
        sel.Ids = ids
        return sel

    ns_fixed = model.AddNamedSelection(); ns_fixed.Name = "NS_Fixed_Root"; ns_fixed.Location = make_sel(fixed_face_ids)
    ns_motor = model.AddNamedSelection(); ns_motor.Name = "NS_Motor_Top"; ns_motor.Location = make_sel(motor_face_ids)
    ns_leg = model.AddNamedSelection(); ns_leg.Name = "NS_Landing_Leg"; ns_leg.Location = make_sel(leg_face_ids)
    ns_ds = model.AddNamedSelection(); ns_ds.Name = "NS_DesignSpace"; ns_ds.Location = make_sel([ds_body.GetGeoBody().Id])

    # Bonded contacts
    if model.Connections:
        contacts = model.Connections.GetChildren(DataModelObjectCategory.ContactRegion, True)
        for ct in contacts:
            ct.ContactType = ContactType.Bonded
        tlog("Bonded contacts: %d" % len(contacts))

    # Mesh: Try finest possible Linear TET4 under 128k Student limit (1.5 -> 1.8 -> 2.0 -> 2.2 -> 2.5 mm)
    mesh.ElementOrder = ElementOrder.Linear
    mesh.UseAdaptiveSizing = True
    try:
        mesh.AutomaticMeshBasedDefeaturing = 1
        mesh.DefeatureTolerance = Quantity("0.4 [mm]")
    except Exception:
        pass
    mesh.ElementSize = Quantity("3.0 [mm]")
    bs = mesh.AddSizing()
    bs.Location = ns_ds

    chosen_sz = None
    for sz in [1.5, 1.8, 2.0, 2.2, 2.5, 2.8]:
        bs.ElementSize = Quantity("%.1f [mm]" % sz)
        mesh.GenerateMesh()
        tlog("Try mesh %.1f mm: State=%s, Nodes=%d, Elements=%d" % (sz, str(mesh.ObjectState), mesh.Nodes, mesh.Elements))
        if ("Solved" in str(mesh.ObjectState)) and ("NotSolved" not in str(mesh.ObjectState)) and mesh.Nodes <= 118000 and mesh.Elements <= 118000:
            chosen_sz = sz
            break

    tlog("FINAL MESH: %.1f mm | Nodes=%d | Elements=%d" % (chosen_sz if chosen_sz else -1.0, mesh.Nodes, mesh.Elements))
    export_img(mesh, "01_tight_mesh_iso.png", ViewOrientationType.Iso)

    # Set up 2-step Static Structural (LH +125 Nmm & RH -125 Nmm torque)
    static_analysis.AnalysisSettings.NumberOfSteps = 2

    fixed = static_analysis.AddFixedSupport()
    fixed.Name = "Fixed Support (Root)"
    fixed.Location = ns_fixed

    force_motor = static_analysis.AddForce()
    force_motor.Name = "Motor Thrust (7.50 N +Z)"
    force_motor.Location = ns_motor
    force_motor.DefineBy = LoadDefineBy.Components
    force_motor.XComponent.Output.DiscreteValues = [Quantity("0 [N]"), Quantity("0 [N]")]
    force_motor.YComponent.Output.DiscreteValues = [Quantity("0 [N]"), Quantity("0 [N]")]
    force_motor.ZComponent.Output.DiscreteValues = [Quantity("7.5 [N]"), Quantity("7.5 [N]")]

    force_leg = static_analysis.AddForce()
    force_leg.Name = "Landing Leg Force (8.80 N +Z)"
    force_leg.Location = ns_leg
    force_leg.DefineBy = LoadDefineBy.Components
    force_leg.XComponent.Output.DiscreteValues = [Quantity("0 [N]"), Quantity("0 [N]")]
    force_leg.YComponent.Output.DiscreteValues = [Quantity("0 [N]"), Quantity("0 [N]")]
    force_leg.ZComponent.Output.DiscreteValues = [Quantity("8.8 [N]"), Quantity("8.8 [N]")]

    moment_motor = static_analysis.AddMoment()
    moment_motor.Name = "Motor Torque (+-125 N*mm Z)"
    moment_motor.Location = ns_motor
    moment_motor.DefineBy = LoadDefineBy.Components
    moment_motor.XComponent.Output.DiscreteValues = [Quantity("0 [N mm]"), Quantity("0 [N mm]")]
    moment_motor.YComponent.Output.DiscreteValues = [Quantity("0 [N mm]"), Quantity("0 [N mm]")]
    moment_motor.ZComponent.Output.DiscreteValues = [Quantity("125 [N mm]"), Quantity("-125 [N mm]")]

    grav = static_analysis.AddEarthGravity()
    try:
        grav.Direction = GravityOrientationType.NegativeZAxis
    except Exception:
        grav.Direction = CoordinateSystemAxisType.NegativeZAxis

    export_img(static_analysis, "02_tight_bcs_iso.png", ViewOrientationType.Iso)

    # Configure Optimization Region (DesignSpace only; 5 Preserve bodies excluded by scope)
    opt_reg = None
    for ch in list(topopt_analysis.Children):
        if "optimization region" in str(ch.Name).lower():
            opt_reg = ch
            break
    opt_reg.DesignRegionLocation = ns_ds
    opt_reg.ExclusionScopingMethod = GeometryDefineByType.BoundaryCondition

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

    def set_mass_percent(mc_obj, pct):
        db_type = type(mc_obj.DefineBy)
        if hasattr(db_type, "Constant"):
            mc_obj.DefineBy = getattr(db_type, "Constant")
            mc_obj.PercentageToRetain = pct
        else:
            mc_obj.PercentageToRetainMax = pct
            mc_obj.PercentageToRetainMin = max(1.0, pct - 3.0)

    # Member size: 2.0 * element size (at least 3.5 mm for clean printable connected struts)
    min_mem = max(3.5, round(2.0 * (chosen_sz if chosen_sz else 2.0), 1))
    tlog("Using Min Member Size = %.1f mm" % min_mem)

    variants = [
        {"name": "ABS_Unrestricted",  "mat": "ABS_HighImpact", "stress_lim": 21.91, "mass_pct": 24.0, "overhang": None},
        {"name": "ABS_Zplus",         "mat": "ABS_HighImpact", "stress_lim": 21.91, "mass_pct": 26.0, "overhang": "Z+"},
        {"name": "ABS_Zminus",        "mat": "ABS_HighImpact", "stress_lim": 21.91, "mass_pct": 26.0, "overhang": "Z-"},
        {"name": "PETG_Unrestricted", "mat": "PETG_Standard",  "stress_lim": 25.00, "mass_pct": 21.0, "overhang": None},
        {"name": "PETG_Zplus",        "mat": "PETG_Standard",  "stress_lim": 25.00, "mass_pct": 23.0, "overhang": "Z+"},
        {"name": "PETG_Zminus",       "mat": "PETG_Standard",  "stress_lim": 25.00, "mass_pct": 23.0, "overhang": "Z-"},
    ]

    all_results = {
        "mesh": {
            "nodes": int(mesh.Nodes),
            "elements": int(mesh.Elements),
            "design_space_elem_size_mm": float(chosen_sz) if chosen_sz else 0.0,
            "min_member_size_mm": min_mem
        },
        "variants": {}
    }

    current_mat = None
    topopt_analysis.AnalysisSettings.MaximumNumberOfIterations = 80

    for v in variants:
        vname = v["name"]
        tlog("\n================ %s ================" % vname)

        if current_mat != v["mat"]:
            for b in all_bodies:
                b.Material = v["mat"]
            static_sol.Solve(True)
            current_mat = v["mat"]
            tlog("Static Solved (%s): Preserve=%.2f g, DesignSpace=%.2f g" % (
                current_mat, get_mass_g(pres_bodies), get_mass_g([ds_body])))

        obj_node = None
        for ch in list(topopt_analysis.Children):
            cname = str(ch.Name).lower()
            if "objective" in cname:
                obj_node = ch
            elif any(k in cname for k in ["constraint", "symmetry", "member", "overhang"]):
                ch.Delete()

        obj_node.Worksheet.SetObjectiveType(0, ObjectiveType.MinimizeCompliance)

        mc = topopt_analysis.AddMassConstraint()
        set_mass_percent(mc, v["mass_pct"])

        sc = topopt_analysis.AddGlobalVonMisesStressConstraint()
        sc.Maximum.Output.SetDiscreteValue(0, Quantity("%.2f [MPa]" % v["stress_lim"]))

        sym = topopt_analysis.AddSymmetryManufacturingConstraint()
        sym.CoordinateSystem = global_cs
        sym.Axis = CoordinateSystemAxisType.PositiveXAxis

        ms = topopt_analysis.AddMemberSizeManufacturingConstraint()
        ms.Minimum = getattr(type(ms.Minimum), "Manual")
        ms.MinSize = Quantity("%.1f [mm]" % min_mem)

        if v["overhang"] is not None:
            oh = topopt_analysis.AddAMOverhangConstraint()
            oh.CoordinateSystem = global_cs
            oh.OverhangAngle = Quantity("45 [deg]")
            oh.BuildDirection = CoordinateSystemAxisType.PositiveZAxis if v["overhang"] == "Z+" else CoordinateSystemAxisType.NegativeZAxis

        topopt_sol.Solve(True)
        topopt_sol.EvaluateAllResults()
        tlog("  TopOpt State: %s" % str(topopt_sol.ObjectState))

        pres_mass_g = get_mass_g(pres_bodies)
        ds_orig_g = get_mass_g([ds_body])
        final_ds_g = 0.0
        pct_kept = 0.0

        for c in topopt_sol.Children:
            if "density" in str(c.Name).lower():
                # Set RetainedThreshold = 0.35 so marginal connecting struts stay solid & connected!
                try:
                    c.RetainedThreshold = 0.35
                    topopt_sol.EvaluateAllResults()
                except Exception:
                    pass
                fm_val = float(c.FinalMass.Value)
                fm_unit = str(c.FinalMass.Unit)
                final_ds_g = fm_val * 1e6 if fm_unit == "t" else (fm_val * 1e3 if fm_unit == "kg" else fm_val)
                pct_kept = float(c.PercentMassOfOriginal)
                tlog("  Kept DS Mass = %.2f g (%.2f%% of %.2f g) + Preserve = %.2f g => TOTAL = %.2f g" % (
                    final_ds_g, pct_kept, ds_orig_g, pres_mass_g, final_ds_g + pres_mass_g))

                export_img(c, "%s_iso.png" % vname, ViewOrientationType.Iso)
                export_img(c, "%s_right.png" % vname, ViewOrientationType.Right)
                export_img(c, "%s_top.png" % vname, ViewOrientationType.Top)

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

        with open(os.path.join(out_dir, "topopt_tight_results.json"), "w") as fp:
            json.dump(all_results, fp, indent=2)

    tlog("\n=== ALL 6 TIGHT FINE-MESH OPTIMIZATIONS COMPLETE ===")
except Exception as e:
    tlog("FATAL: " + str(e))
    tlog(traceback.format_exc())

