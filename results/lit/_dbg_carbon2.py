import sys, numpy as np
sys.path.insert(0, "code")
import build_inputs, common, model, carbon_flow
from two_stage_carbon import tou_profile
cfg = build_inputs.load_config()
scen = common.load_json("data/processed/scenario_main.json")
T = int(scen["T"]); tou = tou_profile(T)
rate = np.asarray(scen["rate"], float)
jm = model.JointModel(scen, rate, task_mode="flex", time_limit=120, threads=8)
sol = jm.solve_cost(tou=tou)
ci = carbon_flow.nodal_intensity(scen, sol["pg"], sol["wind_used"], sol["pv_used"], sol["pdc"])
for k in range(1,11):
    sol2 = jm.solve_cost(tou=tou, carbon_ci=ci, carbon_price=100.0)
    ci_new = carbon_flow.nodal_intensity(scen, sol2["pg"], sol2["wind_used"], sol2["pv_used"], sol2["pdc"])
    raw = float(np.max(np.abs(ci_new-ci)))
    ci = 0.5*ci + 0.5*ci_new
    print(k, "gen %.0f emis %.1f carb %.0f raw %.4f" % (sol2["gen_cost"], sol2["emissions_tco2"], sol2["carbon_cost"], raw))
