# -*- coding: utf-8 -*-
import json, sys
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
c = json.load(open(r"results/round2/canonical/pairs.json", encoding="utf-8"))
g = pd.read_csv(r"results/round2/canonical/groups.csv")
h = pd.read_csv(r"results/round2/holdout/pairs.csv")
print("== 主工况/压力工况 精确差值 ==")
for p in c:
    print(p["scenario"], "curt A/B/C =", round(p["A"],3), round(p["B"],3), round(p["C"],3),
          "| A-B", round(p["A_minus_B"],3), "| B-C", round(p["B_minus_C"],3))
print()
for scen in ("main","stress"):
    sub = g[g.scenario==scen].set_index("strategy")
    print(scen, "cost", {s: round(sub.loc[s,"cost"],1) for s in "ABC"},
          "emis", {s: round(sub.loc[s,"emissions_tco2"],2) for s in "ABC"},
          "avail", round(sub.loc["A","avail_mwh"],2))
print()
sub = g[g.scenario=="main"].set_index("strategy")
print("主工况 C vs A: 成本省 %.1f $/日, 排放省 %.2f t, 弃电省 %.3f MWh"
      % (sub.loc["A","cost"]-sub.loc["C","cost"], sub.loc["A","emissions_tco2"]-sub.loc["C","emissions_tco2"],
         sub.loc["A","curtail_mwh"]-sub.loc["C","curtail_mwh"]))
print("主工况 C vs B: 成本省 %.1f $/日, 排放省 %.2f t, 弃电省 %.3f MWh"
      % (sub.loc["B","cost"]-sub.loc["C","cost"], sub.loc["B","emissions_tco2"]-sub.loc["C","emissions_tco2"],
         sub.loc["B","curtail_mwh"]-sub.loc["C","curtail_mwh"]))
print()
print("隐含碳价 (C vs A): %.1f $/tCO2" % ((sub.loc["A","cost"]-sub.loc["C","cost"])/(sub.loc["A","emissions_tco2"]-sub.loc["C","emissions_tco2"])))
print("弃电削减占可用风光: %.1f%%; 占数据中心用电: %.1f%%"
      % (100*(sub.loc["A","curtail_mwh"]-sub.loc["C","curtail_mwh"])/sub.loc["A","avail_mwh"],
         100*(sub.loc["A","curtail_mwh"]-sub.loc["C","curtail_mwh"])/497.28))
print()
n = h[h.planner=="naive"]
print("留出 14 天(naive): A合计 %.1f, B合计 %.1f, C合计 %.1f, B-C合计 %.1f MWh"
      % (n["A"].sum(), n["B"].sum(), n["C"].sum(), n["B_minus_C"].sum()))
print("留出 14 天(naive): A-C合计 %.1f MWh, 日均 %.1f MWh/日" % ((n["A"]-n["C"]).sum(), (n["A"]-n["C"]).mean()))
q = h[h.planner=="qaware"]
print("留出 14 天(qaware): B-C 合计 %.1f MWh" % q["B_minus_C"].sum())
print("B 最坏一天比 C 多弃 %.1f MWh" % n["B_minus_C"].max())
