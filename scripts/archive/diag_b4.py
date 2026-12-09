# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, build_inputs, experiment, accheck, model as model_mod
from gurobipy import GRB

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
rate_true = np.asarray(scen["rate"], dtype=float)

jm = model_mod.JointModel(scen, rate_true, task_mode="flex", name="B0", time_limit=300, threads=8)
sol = jm.solve_lexicographic()
x0 = experiment._snap_frozen(np.asarray(sol["x"], dtype=float), scen)
case = experiment._case_from_scen(scen)
ac = accheck.check_execution(case, scen, sol["pg"], sol["wind_used"], sol["pv_used"], sol["pdc"],
                             cfg["ac_check"], rate_true=rate_true, rate_used=rate_true)
branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
rate_new, changes = experiment._tighten(rate_true, branch_v, rate_true, 0.98)
print("tighten:", changes)

jm2 = model_mod.JointModel(scen, rate_new, task_mode="flex", x_fix=x0, name="B1", time_limit=300, threads=8)
m = jm2.m
m.Params.Presolve = 0
m.setObjective(0)
m.optimize()
print("status", m.Status)
if m.Status == GRB.INFEASIBLE:
    m.computeIIS()
    rows = [c for c in m.getConstrs() if c.IISConstr]
    print("IIS constraints:", len(rows))
    for c in rows[:20]:
        print("   ", c.ConstrName)
    vs = [v for v in m.getVars() if v.IISLB or v.IISUB]
    print("IIS var bounds:", len(vs))
    for v in vs[:10]:
        print("   ", v.VarName, "lb=%.4f ub=%.4f" % (v.LB, v.UB))
