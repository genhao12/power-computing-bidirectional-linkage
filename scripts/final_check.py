# -*- coding: utf-8 -*-
import json, sys
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
g = pd.read_csv(r"results/round2/canonical/groups.csv")
print(g[["scenario","strategy","status","ac_pass","rounds","curtail_mwh","cost","emissions_tco2","ac_max_loading"]].to_string(index=False))
v = json.load(open(r"results/round2/canonical/verification.json", encoding="utf-8"))
print("verify all_ok:", [x["all_ok"] for x in v])
h = pd.read_csv(r"results/round2/holdout/pairs.csv")
print("holdout samples:", len(h), "| naive:", (h.planner=="naive").sum(), "qaware:", (h.planner=="qaware").sum())
d = pd.read_csv(r"results/round2/degeneracy/groups.csv", keep_default_na=False)
print(d[d.strategy=="B"][["tie_break","curtail_mwh"]].to_string(index=False))
