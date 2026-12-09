# -*- coding: utf-8 -*-
import sys, os, copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, build_inputs, model as model_mod

cfg = build_inputs.load_config()
scen0 = common.load_json(common.path("data", "processed", "scenario_main.json"))
rate = np.asarray(scen0["rate"], dtype=float)

def solve(var):
    scen = copy.deepcopy(scen0)
    scen["site_capacity_gpuh"] = [c*10 for c in scen["site_capacity_gpuh"]]
    scen["migration_capacity_gpuh"] *= 10
    if var == "no_dc":
        for tk in scen["tasks"]:
            tk["demand"] = 0.0
    elif var.startswith("site"):
        s = int(var[-1])
        for tk in scen["tasks"]:
            tk["origin"] = s
        scen["migratable_share"] = 0.0   # 全部锁定在指定站点
    jm = model_mod.JointModel(scen, rate, task_mode="flex", name="x", time_limit=300, threads=8)
    return jm.solve_lexicographic()

for v in ("baseline","no_dc","site0","site1","site2"):
    r = solve(v)
    if r.get("solve_status") != "OPTIMAL":
        print("%-9s FAILED %s" % (v, r.get("solve_status"))); continue
    pdc = np.asarray(r["pdc"])
    print("%-9s curt=%8.3f  emis=%8.2f cost=%9.1f  siteMW=%s  curt_hours=%s"
          % (v, r["curtail_mwh"], r["emissions_tco2"], r["cost"],
             np.round(pdc.mean(axis=1),1).tolist(),
             [(t, round(c,1)) for t,c in enumerate((np.asarray(r["wind_used"])*0 + 
              (np.asarray(scen0["wind_avail"])-np.asarray(r["wind_used"])) +
              (np.asarray(scen0["pv_avail"])-np.asarray(r["pv_used"]))).tolist()) if c > 0.05]))
