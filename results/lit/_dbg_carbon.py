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
print("stage1 gen %.0f tou %.0f emis %.1f" % (sol["gen_cost"], sol["tou_cost"], sol["emissions_tco2"]))
print("CI min %.3f mean %.3f max %.3f p99 %.3f" % (ci.min(), ci.mean(), ci.max(), np.percentile(ci,99)))
print("CI by dc bus:", [(int(b), round(float(ci[int(b)-1].mean()),3)) for b in scen["dc_buses"]])
for k in range(1,6):
    sol2 = jm.solve_cost(tou=tou, carbon_ci=ci, carbon_price=100.0)
    ci2 = carbon_flow.nodal_intensity(scen, sol2["pg"], sol2["wind_used"], sol2["pv_used"], sol2["pdc"])
    d = float(np.max(np.abs(ci2-ci)))
    print("iter", k, "gen %.0f carb %.0f emis %.1f CI max %.2f diff %.4f" %
          (sol2["gen_cost"], sol2["carbon_cost"], sol2["emissions_tco2"], ci2.max(), d))
    ci = ci2
