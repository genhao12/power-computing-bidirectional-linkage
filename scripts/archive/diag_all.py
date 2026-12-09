# -*- coding: utf-8 -*-
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np, pandas as pd
import common, build_inputs, experiment

cfg = build_inputs.load_config()
scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
out = {}
for strat in ("A", "B", "C"):
    res = experiment.run_group(scen, strat, cfg, caps=None, run_id="smoke",
                               out_dir=common.path("results", "smoke"))
    out[strat] = res
    print("%s: status=%s rounds=%d curt=%.3f  cost=%.1f  siteMWh=%s"
          % (strat, res["status"], res["n_rounds"], res["curtail_mwh"], res["cost"],
             [round(v,1) for v in res["dc_energy_by_site_mwh"]]))

print("\nA-B = %.4f   B-C = %.4f MWh" % (out["A"]["curtail_mwh"]-out["B"]["curtail_mwh"],
                                          out["B"]["curtail_mwh"]-out["C"]["curtail_mwh"]))
for strat in ("A","B","C"):
    df = pd.read_csv(common.path("results","smoke","main_%s_timeseries.csv"%strat))
    print("\n%s hourly curt:" % strat, np.round(df["curtail_mwh"].values,2).tolist())
    print("%s site MW: " % strat, [np.round(df["pdc_site%d_mw"%d].values,1).tolist() for d in range(3)])
