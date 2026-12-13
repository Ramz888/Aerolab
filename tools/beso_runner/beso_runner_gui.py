"""Desktop GUI for Headless FreeCAD + Gmsh + CalculiX + BESO."""

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(SCRIPT_DIR, "beso_headless.py")


class BesoRunnerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Headless BESO Topology Optimization")
        self.geometry("760x660")
        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}

        # STEP file
        f_step = ttk.LabelFrame(self, text="1. Geometry (.step / .stp)")
        f_step.pack(fill="x", **pad)
        self.step_var = tk.StringVar(value=r"c:\Users\Lenovo\Downloads\FlameWheel_F450_Arm_Red.STEP")
        ttk.Entry(f_step, textvariable=self.step_var, width=72).pack(side="left", padx=6, pady=6, expand=True, fill="x")
        ttk.Button(f_step, text="Browse...", command=self._browse_step).pack(side="left", padx=4)
        ttk.Button(f_step, text="Inspect STEP", command=self._inspect_step).pack(side="left", padx=6)

        # Parameters
        f_cfg = ttk.LabelFrame(self, text="2. Material, Mesh & Optimization")
        f_cfg.pack(fill="x", **pad)

        ttk.Label(f_cfg, text="Material:").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        self.mat_var = tk.StringVar(value="ABS_HighImpact")
        ttk.Combobox(f_cfg, textvariable=self.mat_var, values=["ABS_HighImpact", "PETG_Standard"], state="readonly", width=18).grid(row=0, column=1, sticky="w", padx=4)

        ttk.Label(f_cfg, text="Mesh Size (mm):").grid(row=0, column=2, sticky="w", padx=12, pady=4)
        self.mesh_var = tk.StringVar(value="4.0")
        ttk.Entry(f_cfg, textvariable=self.mesh_var, width=8).grid(row=0, column=3, sticky="w")

        ttk.Label(f_cfg, text="Target Mass (0.1-0.9):").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        self.mass_var = tk.StringVar(value="0.50")
        ttk.Entry(f_cfg, textvariable=self.mass_var, width=10).grid(row=1, column=1, sticky="w", padx=4)

        ttk.Label(f_cfg, text="Max Iterations:").grid(row=1, column=2, sticky="w", padx=12, pady=4)
        self.iter_var = tk.StringVar(value="15")
        ttk.Entry(f_cfg, textvariable=self.iter_var, width=8).grid(row=1, column=3, sticky="w")

        # Boundary Conditions
        f_bc = ttk.LabelFrame(self, text="3. Boundary Conditions (Face names from Inspect STEP)")
        f_bc.pack(fill="x", **pad)

        ttk.Label(f_bc, text="Fixed Faces (comma-sep):").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        self.fixed_var = tk.StringVar(value="Face1")
        ttk.Entry(f_bc, textvariable=self.fixed_var, width=50).grid(row=0, column=1, columnspan=3, sticky="ew", padx=4)

        ttk.Label(f_bc, text="Load Faces (comma-sep):").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        self.load_faces_var = tk.StringVar(value="Face2")
        ttk.Entry(f_bc, textvariable=self.load_faces_var, width=25).grid(row=1, column=1, sticky="w", padx=4)

        ttk.Label(f_bc, text="Force (N):").grid(row=1, column=2, sticky="w", padx=8)
        self.force_var = tk.StringVar(value="10.0")
        ttk.Entry(f_bc, textvariable=self.force_var, width=10).grid(row=1, column=3, sticky="w")

        # Output folder & Run
        f_run = ttk.Frame(self)
        f_run.pack(fill="x", **pad)
        ttk.Label(f_run, text="Work Dir:").pack(side="left", padx=6)
        self.work_var = tk.StringVar(value=r"c:\Users\Lenovo\OneDrive\Documents\Aerolab\BESO_Run")
        ttk.Entry(f_run, textvariable=self.work_var, width=55).pack(side="left", padx=4, expand=True, fill="x")
        self.run_btn = ttk.Button(f_run, text="Run Headless BESO", command=self._run_beso)
        self.run_btn.pack(side="left", padx=6)

        # Log output
        self.log = scrolledtext.ScrolledText(self, height=20, font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=8, pady=6)

    def _append_log(self, text: str):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def _browse_step(self):
        p = filedialog.askopenfilename(filetypes=[("STEP files", "*.step *.stp"), ("All files", "*.*")])
        if p:
            self.step_var.set(p)

    def _inspect_step(self):
        step = self.step_var.get().strip()
        if not os.path.exists(step):
            messagebox.showerror("Error", f"File not found: {step}")
            return
        self._append_log(f"Inspecting {step}...")
        threading.Thread(target=self._do_inspect, args=(step,), daemon=True).start()

    def _do_inspect(self, step: str):
        res = subprocess.run([sys.executable, BACKEND, "inspect", step], capture_output=True, text=True)
        if res.returncode == 0:
            self.after(0, self._append_log, res.stdout.strip())
        else:
            self.after(0, self._append_log, f"Inspect failed:\n{res.stderr}")

    def _run_beso(self):
        work_dir = self.work_var.get().strip()
        os.makedirs(work_dir, exist_ok=True)
        cfg = {
            "step_path": self.step_var.get().strip(),
            "work_dir": work_dir,
            "material": self.mat_var.get(),
            "mesh_size_mm": float(self.mesh_var.get()),
            "target_mass_ratio": float(self.mass_var.get()),
            "max_iterations": int(self.iter_var.get()),
            "fixed_faces": [x.strip() for x in self.fixed_var.get().split(",") if x.strip()],
            "loads": [{
                "faces": [x.strip() for x in self.load_faces_var.get().split(",") if x.strip()],
                "force_N": float(self.force_var.get()),
            }],
        }
        cfg_path = os.path.join(work_dir, "beso_job.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)

        self.run_btn.config(state="disabled")
        self._append_log(f"Starting headless BESO job ({cfg_path})...")
        threading.Thread(target=self._do_run, args=(cfg_path,), daemon=True).start()

    def _do_run(self, cfg_path: str):
        proc = subprocess.Popen(
            [sys.executable, BACKEND, "run", cfg_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for line in proc.stdout:
            self.after(0, self._append_log, line.rstrip())
        proc.wait()
        self.after(0, lambda: self.run_btn.config(state="normal"))
        self.after(0, self._append_log, f"Finished with exit code {proc.returncode}.")


if __name__ == "__main__":
    app = BesoRunnerApp()
    app.mainloop()
