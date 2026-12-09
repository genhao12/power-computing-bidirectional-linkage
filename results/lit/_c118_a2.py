import sys, time
sys.path.insert(0, "code")
import build_inputs, common, experiment
cfg = build_inputs.load_config("config/case118.yaml")
scen = common.load_json("data/processed/scenario118_main.json")
t0=time.time()
a = experiment.run_group(scen, "A", cfg, caps=None, run_id="c118_A2")
print("A", a.get("status"), "curt", round(a["curtail_mwh"],2) if a.get("curtail_mwh") else None,
      "rounds", a.get("n_rounds"), "ac", a.get("ac_ok"), "sec", round(time.time()-t0,1))
