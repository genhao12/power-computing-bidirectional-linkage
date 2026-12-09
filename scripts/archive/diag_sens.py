# -*- coding: utf-8 -*-
import sys, os, copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, build_inputs, model as model_mod

cfg = build_inputs.load_config()
scen0 = common.load_json(common.path("data", "processed", "scenario_main.json"))
rate = np.asarray(scen0["rate"], dtype=float)

def solve_with(force_site=None, no_tasks=False):
    scen = copy.deepcopy(scen0)
    if force_site is not None:
        for tk in scen["tasks"]:
            tk["origin"] = force_site
        # 重新冻结 x_fixed 以免与 origin 不一致（flex 模式不用 x_fixed）
    if no_tasks:
        for tk in scen["tasks"]:
            tk["demand"] = 0.0
    jm = model_mod.JointModel(scen, rate, task_mode="flex", name="x", time_limit=300, threads=8)
    return jm.solve_lexicographic()

base = solve_with()
print("baseline flex: curt=%.3f" % base["curtail_mwh"])
for s in (0,1,2):
    r = solve_with(force_site=s)
    print("all tasks forced at site %d: curt=%.3f  siteMWh=%s" % (s, r["curtail_mwh"],
          [round(v,1) for v in r["dc_energy_by_site_mwh"]]))
r = solve_with(no_tasks=True)
print("no DC load: curt=%.3f" % r["curtail_mwh"])
pdc = np.asarray(base["pdc"])
print("baseline pdc by site (MW avg):", np.round(pdc.mean(axis=1),2).tolist())
print("baseline pdc hourly site0:", np.round(pdc[0],1).tolist())
