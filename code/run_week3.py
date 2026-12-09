# -*- coding: utf-8 -*-
"""Week 3：C+G（绿电约束）与 C+G+S（加安全收紧）对照。"""
import copy
from collections import Counter

import numpy as np
import pandas as pd

import build_inputs
import common
import experiment
import safety_metrics as sm


def _dispatch(path):
    ts = pd.read_csv(path)
    pdc_cols = [c for c in ts.columns if c.startswith("pdc_site")]
    pg_cols = [c for c in ts.columns if c.startswith("pg_g")]
    return (np.array([ts[c].values for c in pg_cols]),
            ts["wind_used"].values, ts["pv_used"].values,
            np.array([ts[c].values for c in pdc_cols]))


def main():
    cfg = build_inputs.load_config()
    scen0 = common.load_json(common.path("data", "processed", "scenario_main.json"))
    case_base = experiment._case_from_scen(scen0)
    rate_true = np.asarray(scen0["rate"], dtype=float)
    ac_cfg = cfg["ac_check"]

    # C+G
    scen = copy.deepcopy(scen0)
    scen["green_target"] = 0.95
    r1 = experiment.run_group(scen, "C", cfg, run_id="cg", out_dir="results/week3_cg")
    pg, wind, pv, pdc = _dispatch("results/week3_cg/main_C_timeseries.csv")
    n1_1, fails = sm.n1_pass(case_base, scen0, pg, wind, pv, pdc, ac_cfg, rate_true)

    # C+G+S：对 N-1 失败最多的 3 条支路收紧 10%，重跑
    cnt = Counter(l for _, l, _ in fails)
    top = [l for l, _ in cnt.most_common(3)]
    scen2 = copy.deepcopy(scen)
    rate2 = np.asarray(scen2["rate"], dtype=float).copy()
    for l in top:
        rate2[l] *= 0.90
    scen2["rate"] = rate2.tolist()
    r2 = experiment.run_group(scen2, "C", cfg, run_id="cgs", out_dir="results/week3_cgs")
    pg2, wind2, pv2, pdc2 = _dispatch("results/week3_cgs/main_C_timeseries.csv")
    n1_2, fails2 = sm.n1_pass(case_base, scen0, pg2, wind2, pv2, pdc2, ac_cfg, rate_true)

    rows = [
        dict(case="C+G", rho=0.95, status=r1.get("status"), curtail=r1.get("curtail_mwh"),
             cost=r1.get("cost"), emissions=r1.get("emissions_tco2"),
             n1_before=n1_1, n1_after=n1_1, tightened=""),
        dict(case="C+G+S", rho=0.95, status=r2.get("status"), curtail=r2.get("curtail_mwh"),
             cost=r2.get("cost"), emissions=r2.get("emissions_tco2"),
             n1_before=n1_1, n1_after=n1_2,
             tightened=",".join(str(l + 1) for l in top)),
    ]
    pd.DataFrame(rows).to_csv("results/week3_cgs.csv", index=False, encoding="utf-8-sig")
    for r in rows:
        print(r)
    print("[done] results/week3_cgs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
