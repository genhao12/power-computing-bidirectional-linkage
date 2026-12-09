# -*- coding: utf-8 -*-
"""命题 3 检验：关键支路容量扫描（14 节点，A/B/C）。"""
import argparse
import copy

import pandas as pd

import build_inputs
import common
import experiment

SCALES = [1.10, 1.05, 1.00, 0.95, 0.90, 0.85]
BRANCH = 14  # 1-based，14 节点 7-8 通道


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", type=int, default=BRANCH)
    ap.add_argument("--out", default="results/s1_capacity.csv")
    args = ap.parse_args()

    cfg = build_inputs.load_config()
    scen0 = common.load_json(common.path("data", "processed", "scenario_main.json"))
    rows = []
    for scale in SCALES:
        scen = copy.deepcopy(scen0)
        scen["name"] = "cap_%.2f" % scale
        rate = list(scen["rate"])
        rate[args.branch - 1] *= scale
        scen["rate"] = rate
        a = experiment.run_group(scen, "A", cfg, caps=None, run_id="cap_A_%.2f" % scale)
        caps = dict(cost=a["cost"] * 1.2, emissions=a["emissions_tco2"] * 1.2)
        row = dict(scale=scale, A_real=a.get("curtail_mwh"), A_status=a.get("status"),
                   A_ac=a.get("ac_ok"), A_rounds=a.get("n_rounds"))
        for s in ("B", "C"):
            r = experiment.run_group(scen, s, cfg, caps=caps, run_id="cap_%s_%.2f" % (s, scale))
            row.update({"%s_real" % s: r.get("curtail_mwh"), "%s_status" % s: r.get("status"),
                        "%s_ac" % s: r.get("ac_ok"), "%s_rounds" % s: r.get("n_rounds"),
                        "%s_cost" % s: r.get("cost")})
        rows.append(row)
        print("scale %.2f: A=%.2f B=%.2f C=%.2f  ac=%s/%s/%s"
              % (scale, row.get("A_real") or -1, row.get("B_real") or -1,
                 row.get("C_real") or -1, row.get("A_ac"), row.get("B_ac"), row.get("C_ac")))
    df = pd.DataFrame(rows)
    df.to_csv(args.out, index=False, encoding="utf-8-sig")
    print("[done]", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
