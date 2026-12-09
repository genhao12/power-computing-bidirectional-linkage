# -*- coding: utf-8 -*-
"""Week 2：高比例绿电场景（40/60/80% 容量渗透）下的 A/B/C。"""
import copy

import numpy as np
import pandas as pd

import build_inputs
import common
import experiment

# 当前 80 MW / 259 MW ≈ 30.9%；因子对应 40/60/80%
FACTORS = {"RE40": 1.30, "RE60": 1.95, "RE80": 2.60}


def main():
    cfg = build_inputs.load_config()
    base = common.load_json(common.path("data", "processed", "scenario_main.json"))
    rows = []
    for name, f in FACTORS.items():
        scen = copy.deepcopy(base)
        scen["wind_avail"] = (np.asarray(base["wind_avail"], float) * f).tolist()
        scen["pv_avail"] = (np.asarray(base["pv_avail"], float) * f).tolist()
        scen["name"] = name
        c = experiment.run_group(scen, "C", cfg, caps=None, run_id="re_C_%s" % name)
        caps = None
        if c.get("status") in ("AC_PASS", "AC_PASS_AFTER_ROLLBACK"):
            caps = dict(cost=c["cost"] * 1.2, emissions=c["emissions_tco2"] * 1.2)
        for s, r in (("C", c),
                     ("B", experiment.run_group(scen, "B", cfg, caps=caps, run_id="re_B_%s" % name)),
                     ("A", experiment.run_group(scen, "A", cfg, caps=caps, run_id="re_A_%s" % name))):
            rows.append(dict(scenario=name, factor=f, strategy=s, status=r.get("status"),
                             curtail=r.get("curtail_mwh"), cost=r.get("cost"),
                             emissions=r.get("emissions_tco2"),
                             avail=r.get("avail_mwh"), ac=r.get("ac_ok"),
                             ac_max_loading=r.get("ac_max_loading"),
                             rounds=r.get("n_rounds")))
            print("%s %s %s curt=%s load=%s" % (name, s, r.get("status"),
                  None if r.get("curtail_mwh") is None else round(r["curtail_mwh"], 1),
                  r.get("ac_max_loading")))
    pd.DataFrame(rows).to_csv("results/re_scenarios.csv", index=False, encoding="utf-8-sig")
    print("[done] results/re_scenarios.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
