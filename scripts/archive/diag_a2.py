# -*- coding: utf-8 -*-
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, build_inputs, experiment

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
res = experiment.run_group(scen, "A", cfg, caps=None, run_id="smoke",
                           out_dir=common.path("results", "smoke"))
print("status", res["status"], "rounds", res["n_rounds"])
for r in res["rounds"]:
    a = r.get("ac") or {}
    print(" r%s" % r["round"], r["solve_status"], "curt=", r.get("curtail_mwh"),
          "maxLoad=", round(a.get("max_loading", -1),3), "brv=", a.get("n_branch_violations"),
          "vv=", a.get("n_voltage_violations"), "genv=", a.get("n_gen_violations"),
          "conv=", a.get("converged_hours"))
print("elapsed", json.dumps(res.get("rounds", [{}])[-1].get("elapsed_s")))
