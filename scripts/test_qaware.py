# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import common, build_inputs, experiment
cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
for planner in ("naive", "qaware"):
    print("==", planner)
    caps = None
    for s in ("A","B","C"):
        r = experiment.run_group(scen, s, cfg, caps=caps, run_id="cmp", out_dir=None, planner=planner)
        print("  %s status=%s rounds=%s curt=%.4f cand=%.4f maxLoad=%s" % (
            s, r["status"], r["n_rounds"], r.get("curtail_mwh") or -1,
            r["rounds"][0].get("curtail_mwh") or -1, (r.get("ac") or {}).get("max_loading")))
