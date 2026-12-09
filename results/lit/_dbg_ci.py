import sys, numpy as np
sys.path.insert(0, "code")
import build_inputs, common, model, carbon_flow
from two_stage_carbon import tou_profile
cfg = build_inputs.load_config(); scen = common.load_json("data/processed/scenario_main.json")
T=int(scen["T"]); tou=tou_profile(T); rate=np.asarray(scen["rate"],float)
jm=model.JointModel(scen,rate,task_mode="flex",time_limit=120,threads=8)
sol=jm.solve_cost(tou=tou)
ci=carbon_flow.nodal_intensity(scen,sol["pg"],sol["wind_used"],sol["pv_used"],sol["pdc"])
for b in scen["dc_buses"]:
    row=ci[int(b)-1]
    print("bus",b,"mean %.3f std %.3f min %.3f max %.3f" % (row.mean(),row.std(),row.min(),row.max()))
print("system mean per hour:", np.round(ci.mean(axis=0),3).tolist())
