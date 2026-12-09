# -*- coding: utf-8 -*-
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, build_inputs, experiment, accheck, model as model_mod
from gurobipy import GRB

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
rate_true = np.asarray(scen["rate"], dtype=float)

# 复现 B round0
jm = model_mod.JointModel(scen, rate_true, task_mode="flex", name="B0",
                          time_limit=300, threads=8)
sol = jm.solve_lexicographic()
x0 = np.asarray(sol["x"], dtype=float)
case = experiment._case_from_scen(scen)
ac = accheck.check_execution(case, scen, sol["pg"], sol["wind_used"], sol["pv_used"], sol["pdc"],
                             cfg["ac_check"], rate_true=rate_true, rate_used=rate_true)
branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
print("B round0 AC ok=%s  branch_viol=%d  maxLoad=%.3f" % (ac["ok"], len(branch_v), ac["summary"]["max_loading"]))
worst = {}
for v in branch_v:
    worst[v["branch"]] = max(worst.get(v["branch"], 0), v["ratio"])
print("violating branches:", {k: round(x,3) for k,x in sorted(worst.items())})
print("rates of those:", {k: round(float(rate_true[k-1]),2) for k in sorted(worst)})

rate_new, changes = experiment._tighten(rate_true, branch_v, rate_true, 0.98)
print("tighten:", [(c["branch"], c["from_mva"], c["to_mva"], c["observed_ratio"]) for c in changes])

# 冻结任务 + 新限额 -> 是否可行
jm2 = model_mod.JointModel(scen, rate_new, task_mode="flex", x_fix=x0, name="B1", time_limit=300, threads=8)
sol2 = jm2.solve_lexicographic()
print("frozen solve status:", sol2.get("solve_status"), sol2.get("stage1_status"))
if sol2.get("solve_status") != "OPTIMAL":
    m = jm2.m
    m.computeIIS()
    name = common.path("results", "smoke", "B1_iis.ilp")
    m.write(name)
    print("IIS written", name)
    txt = open(name, encoding="utf-8", errors="replace").read().splitlines()
    bad = [l for l in txt if l.startswith(" c") or "bounds" in l.lower()]
    print("\n".join(bad[:60]))
