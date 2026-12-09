import sys, time
sys.path.insert(0, "code")
import build_inputs, common, experiment
cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_stress.json"))
t0 = time.time()
a = experiment.run_group(scen, "A", cfg, caps=None, run_id="st_A")
caps = dict(cost=a["cost"]*1.2, emissions=a["emissions_tco2"]*1.2)
print("A stress curt", round(a["curtail_mwh"],4), "cost", round(a["cost"],1))
for fb in ("tighten", "cut"):
    t1 = time.time()
    r = experiment.run_group(scen, "C", cfg, caps=caps, run_id="st_C_"+fb, feedback=fb)
    print(fb, "status", r.get("status"), "curt", round(r["curtail_mwh"],4) if r.get("curtail_mwh") is not None else None,
          "rounds", r.get("n_rounds"), "cuts", r.get("n_cuts"), "sec", round(time.time()-t1,1))
print("total", round(time.time()-t0,1))
