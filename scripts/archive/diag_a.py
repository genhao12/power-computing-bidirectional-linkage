# -*- coding: utf-8 -*-
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np, pandas as pd
import common, build_inputs, experiment, accheck

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
print("avail MWh", round(sum(scen["wind_avail"]) + sum(scen["pv_avail"]), 2))
print("wind_avail", np.round(scen["wind_avail"], 1).tolist())
print("pv_avail  ", np.round(scen["pv_avail"], 1).tolist())
print("rate", np.round(scen["rate"], 1).tolist())
print("case14 bus base Vm:", np.round(np.array(json.load(open(common.path('data','processed','scenario_main.json')))['bus_pd']),1).tolist())

res = common.load_json(common.path("results", "smoke", "main_A_result.json"))
print("final status", res["status"], "curt", res["curtail_mwh"])
for r in res["rounds"]:
    a = r.get("ac") or {}
    print(" r%d"%r["round"], "curt=%.2f"%r["curtail_mwh"], "maxLoad=%.3f"%a.get("max_loading",0),
          "brv=%s"%a.get("n_branch_violations"), "vv=%s"%a.get("n_voltage_violations"),
          "vmin=%.3f vmax=%.3f"%(a.get("min_load_bus_vm") or 0, a.get("max_load_bus_vm") or 0))
# 末轮越限明细
last = res["rounds"][-1]
print("last round ac:", json.dumps({k:v for k,v in (last.get("ac") or {}).items()}, ensure_ascii=False))
ts = pd.read_csv(common.path("results","smoke","main_A_timeseries.csv"))
print(ts[["hour","wind_used","pv_used","curtail_mwh","vm_min_loadbus","vm_max_loadbus","max_loading","max_loading_branch"]].to_string(index=False))
