import sys, time
sys.path.insert(0, "code")
import build_inputs, common, experiment
cfg = build_inputs.load_config("config/case118.yaml")
scen = common.load_json("data/processed/scenario118_main.json")
print("qaware:", "rate_mw_qaware" in scen)
t0 = time.time()
a = experiment.run_group(scen, "A", cfg, caps=None, run_id="c118_A")
print("A", a.get("status"), "curt", round(a["curtail_mwh"],2) if a.get("curtail_mwh") else None,
      "rounds", a.get("n_rounds"), "sec", round(time.time()-t0,1))
caps = dict(cost=a["cost"]*1.2, emissions=a["emissions_tco2"]*1.2)
for s in ("B","C"):
    t1=time.time()
    r = experiment.run_group(scen, s, cfg, caps=caps, run_id="c118_"+s)
    print(s, r.get("status"), "curt", round(r["curtail_mwh"],2) if r.get("curtail_mwh") else None,
          "rounds", r.get("n_rounds"), "sec", round(time.time()-t1,1))
print("total", round(time.time()-t0,1))
