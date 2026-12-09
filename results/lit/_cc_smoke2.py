import sys, json, time
sys.path.insert(0, "code")
import build_inputs, common, experiment
cfg = build_inputs.load_config()
cfg["experiment"]["cut_delta_mw"] = 1e9
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
caps = dict(cost=290604.213 * 1.2, emissions=2988.6241 * 1.2)
t0 = time.time()
res = experiment.run_group(scen, "C", cfg, caps=caps, run_id="cc_smoke2", feedback="cut")
print("status", res.get("status"), "ac", res.get("ac_ok"), "curt", res.get("curtail_mwh"),
      "rounds", res.get("n_rounds"), "cuts", res.get("n_cuts"), "sec", round(time.time()-t0,1))
for r in res.get("rounds", [])[:4]:
    print("round", r.get("round"), "curt", r.get("curtail_mwh"), "added", r.get("cuts_added"),
          "fb", r.get("feedback"), "status", r.get("solve_status"))
for c in res.get("cuts", [])[:3]:
    print("cut", c["meta"], "rhs", round(c["rhs"],4), "terms", [(t[1], t[2], round(t[3],4)) for t in c["terms"]])
