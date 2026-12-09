import sys, numpy as np
sys.path.insert(0,"code")
import run_gcr, build_inputs, common
cfg=build_inputs.load_config(); base=common.load_json("data/processed/scenario_main.json")
xp=np.load("results/gcr_C_10_42/forecast_C_x.npz")["x"]
sol,st,ac=run_gcr.execute(base,xp,cfg,"dbg")
print("status",st,"curt",sol["curtail_mwh"] if sol else None,"ac",ac["ok"] if ac else None)
if ac:
    print("summary",ac["summary"])
    for v in ac["violations"][:3]: print(v)
