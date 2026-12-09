# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, build_inputs, model as model_mod

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
rate_true = np.asarray(scen["rate"], dtype=float)
jm = model_mod.JointModel(scen, rate_true, task_mode="flex", name="B0", time_limit=300, threads=8)
sol = jm.solve_lexicographic()
x = np.asarray(sol["x"], dtype=float)
demand = np.array([t["demand"] for t in scen["tasks"]])
s = x.sum(axis=(1,2))
print("max |sum - demand| =", np.max(np.abs(s - demand)))
print("first 5:", [(round(float(a),6), round(float(b),6)) for a,b in zip(s[:5], demand[:5])])
# 检查 allowed 覆盖
n_var = len(jm.x)
n_allowed = 0
for tk in scen["tasks"]:
    n_allowed += (int(tk["deadline"]) - int(tk["release"]) + 1) * 3
print("vars:", n_var, "expected:", n_allowed)
print("nonzero entries in x:", int(np.count_nonzero(x)))
