# -*- coding: utf-8 -*-
import sys, os, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import common, build_inputs, experiment

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
for strat in ("B", "C"):
    res = experiment.run_group(scen, strat, cfg, caps=None, run_id="smoke",
                               out_dir=common.path("results", "smoke"))
    print("=== %s status=%s rounds=%d" % (strat, res["status"], res["n_rounds"]))
    for r in res["rounds"]:
        print("   ", {k: r.get(k) for k in ("round", "solve_status", "task_mode", "task_frozen", "curtail_mwh", "cost")})
