# Static Structural Finite Element Analysis of a DJI FlameWheel F450 UAV Arm: Comparative Material Study of ABS vs. PETG

**Software:** Ansys Mechanical 2026 R1 (Student, Headless Batch Solver)  
**Geometry:** `FlameWheel_F450_Arm_Red.STEP` (213.55 mm × 40.75 mm × 55.05 mm; Volume = 39.16 cm³)  
**Date:** December 13, 2026  

---

## Abstract

This study presents a static structural Finite Element Analysis (FEA) of a DJI FlameWheel F450 quadcopter arm comparing two commonly used additive manufacturing and injection-molding thermoplastics: high-impact Acrylonitrile Butadiene Styrene (**ABS**) and Polyethylene Terephthalate Glycol (**PETG**). The arm was evaluated under a combined worst-case loading envelope consisting of upward motor thrust (7.50 N), motor reaction torque (125.00 N·mm), upward landing-leg ground reaction force (8.80 N), and Standard Earth Gravity (9.8066 m/s² downwards), while rigidly constrained at its three root mounting interfaces. Both materials satisfied static yield safety requirements, with **ABS** achieving a minimum safety factor of **2.43** (max von Mises stress **18.04 MPa**, max total deformation **10.02 mm**, arm mass **40.33 g**) and **PETG** achieving a minimum safety factor of **2.71** (max von Mises stress **18.43 MPa**, max total deformation **11.57 mm**, arm mass **49.73 g**). While PETG offers an 11.7% higher static yield margin due to its higher tensile yield strength, ABS reduces arm mass by 18.9% (37.6 g saved across a 4-arm quadcopter) and tip deflection by 13.4%, delivering 41.2% higher specific stiffness ($E/\rho$).

---

## 1. Introduction

Multirotor Unmanned Aerial Vehicles (UAVs) rely on lightweight cantilevered arms to transmit rotor thrust, reaction torque, and landing impact loads to the central airframe hub. Selecting an appropriate polymer for replacement or 3D-printed arms requires balancing mass, bending stiffness (to limit aeroelastic deflection and flight-controller vibration), and structural safety margin against yielding. This analysis quantifies the structural response of the FlameWheel F450 truss-reinforced arm fabricated from **ABS** versus **PETG** under identical combined loading and boundary conditions.

---

## 2. Methodology

### 2.1 Geometry and Coordinate System

The solid CAD model (`FlameWheel_F450_Arm_Red.STEP`) represents a single truss-reinforced F450 arm with an integrated landing leg beneath the motor mount:

| Geometric Parameter | Value |
|---|---|
| Overall Length ($Z$-axis, root to motor tip) | 213.55 mm |
| Maximum Width ($X$-axis, lateral) | 40.75 mm |
| Overall Height ($Y$-axis, landing leg tip to top rim) | 55.05 mm |
| Solid Volume | 39,157.75 mm³ (39.16 cm³) |

The global coordinate system is oriented with **$+Y$ vertically upward**, **$Z$ along the arm span** (root at $+Z$, motor mount at $-Z$), and **$X$ laterally symmetric**.

### 2.2 Material Properties

Isotropic linear elastic material models were defined in Ansys Engineering Data. ABS properties were taken directly from the Ansys Granta Design Typical Materials library (`Plastic, ABS (high-impact)`), and PETG properties represent standard isotropic engineering PETG:

| Property | ABS (High-Impact) | PETG (Standard) | Units |
|---|---|---|---|
| Density ($\rho$) | 1,030 | 1,270 | kg/m³ |
| Young's Modulus ($E$) | 2,405 | 2,100 | MPa |
| Poisson's Ratio ($\nu$) | 0.4089 | 0.3800 | — |
| Tensile Yield Strength ($\sigma_y$) | 43.82 | 50.00 | MPa |
| Specific Stiffness ($E / \rho$) | 2.335 | 1.654 | MN·m/kg |
| Specific Strength ($\sigma_y / \rho$) | 42.54 | 39.37 | kN·m/kg |
| Computed Single-Arm Mass | **40.33** | **49.73** | g |

### 2.3 Boundary Conditions and Loading

All loads were applied simultaneously in a single linear static structural load step to represent a combined peak structural envelope:

1. **Fixed Support (Root Mounting Hub):** Zero-displacement constraints applied to all three hub mounting faces — the top root mounting flange (568.44 mm², 4-bolt pattern) and the two symmetric bottom root post end faces (55.73 mm² each).
2. **Motor Thrust Force:** **7.50 N** applied vertically upward ($+Y$) distributed over the top planar face of the motor mount (578.16 mm²).
3. **Motor Reaction Moment (Torque):** **125.00 N·mm** applied about the vertical $+Y$ axis on the motor mount top face.
4. **Landing Leg Ground Reaction Force:** **8.80 N** applied vertically upward ($+Y$) on the bottom planar pad of the landing leg (33.91 mm²).
5. **Standard Earth Gravity:** **9.8066 m/s²** ($9,806.6\text{ mm/s}^2$) applied vertically downward ($-Y$) to the entire body.

![Boundary Conditions and Applied Loads](figures/01_setup_bcs_iso.png)
*Figure 1: Static structural boundary conditions and applied loads on the FlameWheel F450 arm (A: Fixed root faces; B: 7.50 N upward motor thrust; C: 8.80 N upward landing-leg force; D: 125.00 N·mm motor torque; E: Standard Earth Gravity downward).*

### 2.4 Discretization (Finite Element Mesh)

The geometry was discretized using Ansys Mechanical's patch-conforming tetrahedral mesher with automatic mesh-based defeaturing enabled to handle fine embossed logo geometry cleanly:

| Mesh Parameter | Value |
|---|---|
| Element Type | Linear Tetrahedral (SOLID185 / TET4) |
| Target Element Size | 2.50 mm |
| Total Nodes | 21,409 |
| Total Elements | 75,148 |

![Finite Element Mesh](figures/02_mesh_iso.png)
*Figure 2: Discretized tetrahedral finite element mesh of the FlameWheel F450 arm (21,409 nodes; 75,148 elements).*

---

## 3. Results and Verification

### 3.1 Static Equilibrium Verification

Reaction forces and moments extracted at the fixed root support confirm exact static equilibrium for both simulations:

- **Vertical Force Balance ($\sum F_y = 0$):**
  - Applied upward force = $7.50 + 8.80 = +16.30\text{ N}$
  - ABS self-weight = $-0.04033\text{ kg} \times 9.8066\text{ m/s}^2 = -0.3955\text{ N} \Rightarrow F_{y,\text{net}} = +15.9045\text{ N}$ vs. solved reaction **$R_y = -15.9031\text{ N}$** (0.009% residual).
  - PETG self-weight = $-0.04973\text{ kg} \times 9.8066\text{ m/s}^2 = -0.4877\text{ N} \Rightarrow F_{y,\text{net}} = +15.8123\text{ N}$ vs. solved reaction **$R_y = -15.8106\text{ N}$** (0.011% residual).
- **Torque Balance ($\sum M_y = 0$):**
  - Applied motor torque = $+125.00\text{ N}\cdot\text{mm}$ vs. solved reaction **$M_{y,\text{rxn}} = -125.0000\text{ N}\cdot\text{mm}$** for both materials.
- **Root Bending Moment ($M_x$):**
  - **$-2,719.36\text{ N}\cdot\text{mm}$** (ABS) and **$-2,711.49\text{ N}\cdot\text{mm}$** (PETG).

### 3.2 Comparative Structural Results

| Performance Metric | ABS (High-Impact) | PETG (Standard) | Difference (PETG vs. ABS) |
|---|---|---|---|
| **Single-Arm Mass (g)** | **40.33** | 49.73 | +23.3% (+9.40 g) |
| **4-Arm Quadcopter Mass (g)** | **161.33** | 198.92 | +23.3% (+37.59 g) |
| **Max Equivalent (von Mises) Stress (MPa)** | **18.04** | 18.43 | +2.1% |
| **Average Equivalent Stress (MPa)** | 2.25 | 2.26 | +0.4% |
| **Max Total Deformation (mm)** | **10.02** | 11.57 | +15.4% (+1.55 mm) |
| **Max Vertical Deflection, $+Y$ (mm)** | **10.02** | 11.57 | +15.4% |
| **Max Equivalent Elastic Strain (mm/mm)** | **0.00750** (0.75%) | 0.00878 (0.88%) | +17.0% |
| **Minimum Safety Factor (Yield)** | 2.43 | **2.71** | +11.7% |

![ABS vs PETG Quantitative Comparison](figures/09_comparison_chart.png)
*Figure 3: Quantitative comparison of ABS and PETG across arm mass, peak von Mises stress, maximum total deformation, and minimum static safety factor.*

### 3.3 Stress, Deformation, and Safety Factor Distributions

#### ABS (High-Impact)

![ABS Equivalent von Mises Stress](figures/ABS_von_mises_iso.png)
*Figure 4: Equivalent (von Mises) stress distribution for ABS (Max = 18.04 MPa at the root truss rib transition).*

![ABS Total Deformation](figures/ABS_deformation_iso.png)
*Figure 5: Total deformation distribution for ABS (Max = 10.02 mm at the distal motor mount tip).*

![ABS Safety Factor](figures/ABS_safety_factor_iso.png)
*Figure 6: Static yield safety factor distribution for ABS (Min = 2.43).*

#### PETG (Standard)

![PETG Equivalent von Mises Stress](figures/PETG_von_mises_iso.png)
*Figure 7: Equivalent (von Mises) stress distribution for PETG (Max = 18.43 MPa at the root truss rib transition).*

![PETG Total Deformation](figures/PETG_deformation_iso.png)
*Figure 8: Total deformation distribution for PETG (Max = 11.57 mm at the distal motor mount tip).*

![PETG Safety Factor](figures/PETG_safety_factor_iso.png)
*Figure 9: Static yield safety factor distribution for PETG (Min = 2.71).*

---

## 4. Discussion

1. **Critical Stress Location:** In both materials, the peak von Mises stress (`18.04 MPa` for ABS, `18.43 MPa` for PETG) occurs at the **inner rib fillet transitioning from the truss web into the root mounting hub**, where the cantilever bending moment reaches its maximum (`~2.72 N·m`). The slightly higher peak stress in PETG (+2.1%) arises from Poisson's ratio differences ($\nu = 0.38$ vs. $0.4089$) in the local 3D stress concentration.
2. **Stiffness vs. Strength Trade-Off:**
   - **ABS** is **18.9% lighter** (`40.33 g` vs. `49.73 g`) and exhibits **13.4% lower tip deflection** (`10.02 mm` vs. `11.57 mm`) because of its higher elastic modulus (`2,405 MPa` vs. `2,100 MPa`). Its **41.2% higher specific stiffness** ($E/\rho$) makes ABS superior for minimizing structural flex and vibration-induced gyro noise during hover and aggressive maneuvers.
   - **PETG** provides a **11.7% higher yield safety factor** (`2.71` vs. `2.43`) due to its higher tensile yield strength (`50.0 MPa` vs. `43.82 MPa`), making it slightly more tolerant of static overload before plastic yielding, though at the expense of 37.6 g of additional frame weight across four arms.
3. **Modeling Assumptions and Limitations:**
   - The analysis assumes **homogeneous, isotropic, linear-elastic** material behavior and small-deflection static theory. If the arms are manufactured via Fused Deposition Modeling (FDM) rather than injection molding, interlayer (Z-direction) strength can be 20–40% lower than bulk datasheet values; parts should therefore be printed flat with continuous perimeters oriented along the arm span ($Z$-axis).
   - Because the combined loading simultaneously applies flight thrust, motor torque, and landing-leg reaction force, the reported safety factors represent a **conservative worst-case envelope**.
   - Linear tetrahedral elements (TET4) were used at 2.5 mm sizing (75,148 elements); a future mesh-convergence and modal/frequency study is recommended to evaluate natural vibration modes relative to motor RPM harmonics.

---

## 5. Conclusion

Both **ABS** and **PETG** are structurally viable for the DJI FlameWheel F450 arm under the combined 7.50 N thrust, 8.80 N landing-leg force, 125.00 N·mm motor torque, and gravity loading, achieving minimum static safety factors of **2.43** and **2.71**, respectively. For UAV flight performance where mass savings and bending rigidity are prioritized, **ABS** is the preferred choice (18.9% lighter, 13.4% stiffer, 41.2% higher specific stiffness). Where ease of 3D printing and higher static yield margin are prioritized over weight and stiffness, **PETG** provides a safe alternative.
