# -*- coding: utf-8 -*-
"""绿电消纳率约束下的 A/B/C 对照（Week 1）。

green_target = 全天风光实际消纳 / 可用量。
"""
import copy

import pandas as pd

import build_inputs
import common
import experiment


def main():
    cfg = build_inputs.load_config()
    base = common.load_json(common.path("data", "processed", "scenario_main.json"))
    rows = []
    for rho in (0.95, 0.98, 1.00):
        scen = copy.deepcopy(base)
        scen["green_target"] = rho
        c = experiment.run_group(scen, "C", cfg, caps=None, run_id="green_C_%.2f" % rho)
        if c.get("status") in ("AC_PASS", "AC_PASS_AFTER_ROLLBACK"):
            caps = dict(cost=c["cost"] * 1.2, emissions=c["emissions_tco2"] * 1.2)
        else:
            caps = None
        for s, r in (("C", c),
                     ("B", experiment.run_group(scen, "B", cfg, caps=caps,
                                                run_id="green_B_%.2f" % rho)),
                     ("A", experiment.run_group(scen, "A", cfg, caps=caps,
                                                run_id="green_A_%.2f" % rho))):
            rows.append(dict(
                rho=rho, strategy=s, status=r.get("status"),
                curtail=r.get("curtail_mwh"), cost=r.get("cost"),
                emissions=r.get("emissions_tco2"),
                ren_share=(r.get("avail_mwh", 0) - r.get("curtail_mwh", 0))
                / max(r.get("avail_mwh", 1), 1e-9) if r.get("avail_mwh") else None,
                ac=r.get("ac_ok"), rounds=r.get("n_rounds"),
            ))
            print("rho %.2f %s %s curt=%s" % (rho, s, r.get("status"),
                  None if r.get("curtail_mwh") is None else round(r["curtail_mwh"], 2)))
    df = pd.DataFrame(rows)
    df.to_csv("results/green_target_cases.csv", index=False, encoding="utf-8-sig")
    print("[done] results/green_target_cases.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
