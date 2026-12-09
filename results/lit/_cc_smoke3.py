import sys, time
sys.path.insert(0, "code")
import build_inputs, common, experiment
cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
caps = dict(cost=290604.213 * 1.2, emissions=2988.6241 * 1.2)
t0 = time.time()
res = experiment.run_group(scen, "C", cfg, caps=caps, run_id="cc_smoke3", feedback="cut")
print("status", res.get("status"), "ac", res.get("ac_ok"), "curt", res.get("curtail_mwh"),
      "rounds", res.get("n_rounds"), "cuts", res.get("n_cuts"), "sec", round(time.time()-t0,1))
for r in res.get("rounds", []):
    print("round", r.get("round"), "curt", r.get("curtail_mwh"), "added", r.get("cuts_added"),
          "fallback", r.get("cut_fallback"), "status", r.get("solve_status"),
          "n_viol", len(r.get("feedback") or []))
