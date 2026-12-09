# -*- coding: utf-8 -*-
"""S1 核心实验：规划不变性与虚假灵活性（14 节点，A/B/C）。

做法：固定任务与风光，换“日前规划模型”（naive / qaware）与“并列最优规则”
（none / min_migration / max_migration），看 AC 校核后的实际弃电如何漂移。

用法：
    python code/run_pi.py --scenario main
    python code/run_pi.py --scenario stress --out results/s1_pi_stress.csv
"""
import argparse
import os

import pandas as pd

import build_inputs
import common
import experiment


def run_one(scen, strategy, cfg, caps, planner, tie, tag):
    res = experiment.run_group(scen, strategy, cfg, caps=caps, run_id=tag,
                               out_dir=None, planner=planner, tie_break=tie)
    rounds = res.get("rounds") or []
    cand = rounds[0].get("curtail_mwh") if rounds else None
    return dict(
        strategy=strategy, planner=planner,
        tie_break="none" if tie is None else tie,
        status=res.get("status"), ac_ok=bool(res.get("ac_ok")),
        curtail_real=res.get("curtail_mwh"), curtail_plan=cand,
        cost=res.get("cost"), emissions=res.get("emissions_tco2"),
        rounds=res.get("n_rounds"),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="main", choices=["main", "stress"])
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cfg = build_inputs.load_config()
    scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % args.scenario))
    out = args.out or common.path("results", "s1_pi_%s.csv" % args.scenario)

    # A 作为基准与共享上限（与 run_all.py 同口径）
    a = run_one(scen, "A", cfg, None, "naive", None, "pi_%s_A" % args.scenario)
    margin = float(cfg["objective"]["cap_margin"])
    caps = dict(cost=None if a["cost"] is None else a["cost"] * margin,
                emissions=None if a["emissions"] is None else a["emissions"] * margin)
    print("[A] real=%.4f plan=%.4f cost=%.1f" % (a["curtail_real"], a["curtail_plan"], a["cost"]))

    rows = [a]
    for strategy in ("B", "C"):
        for planner in ("naive", "qaware"):
            for tie in (None, "min_migration", "max_migration"):
                row = run_one(scen, strategy, cfg, caps, planner, tie,
                              "pi_%s_%s_%s_%s" % (args.scenario, strategy, planner,
                                                  "none" if tie is None else tie))
                rows.append(row)
                print("  %s %-5s %-10s real=%8.4f plan=%8.4f rounds=%s ac=%s"
                      % (strategy, planner, row["tie_break"], row["curtail_real"] or -1,
                         row["curtail_plan"] or -1, row["rounds"], row["ac_ok"]))

    df = pd.DataFrame(rows)
    df.to_csv(out, index=False, encoding="utf-8-sig")

    a_real, a_plan = a["curtail_real"], a["curtail_plan"]
    summary = dict(scenario=args.scenario, A_real=a_real, A_plan=a_plan,
                   caps=caps, metrics={}, rows=rows)
    for strategy in ("B", "C"):
        sub = df[(df.strategy == strategy) & df.curtail_real.notna()]
        if sub.empty:
            continue
        vals = sub.curtail_real.astype(float).tolist()
        i_pi = 1.0 - (max(vals) - min(vals)) / a_real if a_real else None
        rho = []
        for _, r in sub.iterrows():
            dp = a_plan - r.curtail_plan
            dr = a_real - r.curtail_real
            rho.append(((dp - dr) / dp) if abs(dp) > 1e-9 else None)
        summary["metrics"][strategy] = dict(
            n=len(vals), min=min(vals), max=max(vals), spread=max(vals) - min(vals),
            I_PI=i_pi, rho_mean=(sum(x for x in rho if x is not None) / max(1, len([x for x in rho if x is not None]))),
            rho=rho,
        )

    common.dump_json(summary, os.path.splitext(out)[0] + ".json")
    print("\n=== %s ===" % args.scenario)
    for k, v in summary["metrics"].items():
        print("%s: spread=%.4f MWh  I_PI=%.4f  rho_mean=%.4f"
              % (k, v["spread"], v["I_PI"], v["rho_mean"]))
    print("[done]", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
