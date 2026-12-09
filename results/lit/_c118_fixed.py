import sys, time, numpy as np
sys.path.insert(0, "code")
import build_inputs, common, model
cfg = build_inputs.load_config("config/case118.yaml")
scen = common.load_json("data/processed/scenario118_main.json")
rate = np.asarray(scen["rate"], dtype=float)
t0 = time.time()
jm = model.JointModel(scen, rate, task_mode="fixed", time_limit=120, threads=8)
sol = jm.solve_lexicographic(tol_curt=1e-4, tol_emis=1e-4)
print("status", sol.get("solve_status"), "curt", sol.get("curtail_mwh"), "sec", round(time.time()-t0,1))
