# -*- coding: utf-8 -*-
"""校准记录：支路限额标定与压力工况关键支路选择。

做法（方案第 3 节 / 表 5 "公开工况首轮比较"）:
    1. 在公开基准负荷下跑交流潮流，得到每条支路两端较大视在功率 S_base；
    2. rate = max(margin * S_base, floor_mva)，margin/floor 在校准阶段一次性确定；
    3. 跑主工况 A 组，统计最终执行点各支路的交流负载率；
    4. 选平均负载率最高且出现过触限时隙的支路作为压力工况关键支路，限额取 0.90 倍。
输出:
    results/calibration/branch_ratings.csv
    results/calibration/branch_loading_A_main.csv
    results/calibration/calibration.md
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_inputs
import common
import experiment


def main():
    cfg = build_inputs.load_config()
    outdir = common.ensure_dir(common.path("results", "calibration"))
    scen = common.load_json(common.path("data", "processed", "scenario_main.json"))

    net = build_inputs.build_network(cfg)
    tbl = pd.DataFrame(dict(
        branch=np.arange(1, len(net["S_base"]) + 1),
        fbus=net["branch_fbus"], tbus=net["branch_tbus"],
        S_base_mva=np.round(net["S_base"], 4),
        rate_mva=np.round(net["rate_base"], 4),
    ))
    tbl["margin_applied"] = cfg["network"]["branch_rating"]["margin"]
    tbl["floor_applied"] = cfg["network"]["branch_rating"]["floor_mva"]
    tbl.to_csv(os.path.join(outdir, "branch_ratings.csv"), index=False, encoding="utf-8-sig")

    experiment.run_group(scen, "A", cfg, caps=None, run_id="calib", out_dir=outdir)
    acc = pd.read_csv(os.path.join(outdir, "main_A_ac_flows.csv"))
    stat = acc.groupby("branch").agg(
        max_loading=("loading", "max"), mean_loading=("loading", "mean"),
        hours_ge_099=("loading", lambda s: int((s >= 0.99).sum())),
        rate_mva=("rate_mva", "first")).reset_index()
    stat = stat.merge(tbl[["branch", "fbus", "tbus", "S_base_mva"]], on="branch", how="left")
    stat.to_csv(os.path.join(outdir, "branch_loading_A_main.csv"), index=False, encoding="utf-8-sig")

    cand = stat[stat["hours_ge_099"] > 0].sort_values("mean_loading", ascending=False)
    top = cand.iloc[0]
    lines = ["# 校准记录", "",
             "## 支路限额标定", "",
             "- 基值：公开基准负荷下交流潮流两端较大视在功率 S_base（data/raw/matpower/case14.m）",
             "- 规则：rate = max(%.2f x S_base, %.1f MVA)" % (
                 cfg["network"]["branch_rating"]["margin"], cfg["network"]["branch_rating"]["floor_mva"]),
             "- 结果：%d 条支路，限额区间 %.2f-%.2f MVA（中位 %.2f）" % (
                 len(tbl), tbl["rate_mva"].min(), tbl["rate_mva"].max(), tbl["rate_mva"].median()),
             "", "## 主工况 A 组的交流负载率", "",
             "| 支路 | 两端 | S_base MVA | 限额 MVA | 平均负载率 | 最大负载率 | 触限时隙数 |",
             "|---|---|---|---|---|---|---|"]
    for _, r in stat.sort_values("mean_loading", ascending=False).head(8).iterrows():
        lines.append("| %d | %d-%d | %.2f | %.2f | %.3f | %.3f | %d |" % (
            r["branch"], r["fbus"], r["tbus"], r["S_base_mva"], r["rate_mva"],
            r["mean_loading"], r["max_loading"], r["hours_ge_099"]))
    lines += ["", "## 压力工况关键支路", "",
              "- 选择：%d 号支路（%d-%d），平均负载率 %.3f，%d 个时隙达到额定值" % (
                  top["branch"], top["fbus"], top["tbus"], top["mean_loading"], top["hours_ge_099"]),
              "- 压力档位：关键支路限额 x %.2f" % cfg["scenario"]["stress"]["limit_scale"],
              "- 两个工况共用同一份风光、任务与站点容量，只有该支路限额不同。", ""]
    with open(os.path.join(outdir, "calibration.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("关键支路 %d (%d-%d), 平均负载率 %.3f" % (top["branch"], top["fbus"], top["tbus"], top["mean_loading"]))
    print("[calib] -> %s" % common.relpath(outdir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
