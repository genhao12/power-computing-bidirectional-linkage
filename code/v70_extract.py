# -*- coding: utf-8 -*-
"""从 v70_lcc_v3 统一口径运行结果提取 A/B/C 六组，并与独立实现对照。"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

ARM2STRAT = {
    "fixed_task_same_objective": "A",
    "no_line_feedback": "B",
    "linked": "C",
    "benchmark_fixed_load_secure": "REF",
    "no_carbon_budget": "NB",
}
COLS = ["curtailment_mwh", "curtailment_rate", "emissions_t", "total_cost_cny",
        "total_cost_incl_sla_cny", "dc_energy_mwh", "dc_green_matching_rate",
        "batch_completion_rate", "batch_dropped_mwh", "sla_penalty_cny",
        "fallback_count", "fallback_shed_renewable_mwh", "ac_final_insecure_slots",
        "ac_max_loading_after"]


def main():
    frames = []
    for name in ("base", "stress"):
        p = common.path("results", "v70_unified", name, "summary.csv")
        if not os.path.exists(p):
            print("missing", p)
            continue
        df = pd.read_csv(p)
        df["scenario"] = "main" if name == "base" else "stress"
        frames.append(df)
    if not frames:
        return 1
    all_df = pd.concat(frames, ignore_index=True)
    all_df["strategy"] = all_df["arm"].map(ARM2STRAT)
    all_df = all_df[all_df["strategy"].notna()].copy()
    all_df["curtail_per_dc_mwh"] = all_df["curtailment_mwh"] / all_df["dc_energy_mwh"]
    all_df["dc_mwh_per_site"] = all_df["dc_energy_mwh"]
    keep = ["scenario", "strategy", "arm"] + COLS + ["curtail_per_dc_mwh"]
    out = all_df[keep]
    p = common.path("results", "v70_unified", "six_groups.csv")
    out.to_csv(p, index=False, encoding="utf-8-sig")
    print(out[["scenario", "strategy", "curtailment_mwh", "curtailment_rate",
               "curtail_per_dc_mwh", "emissions_t", "total_cost_cny",
               "batch_completion_rate", "fallback_count"]].to_string(index=False))

    ind = pd.read_csv(common.path("results", "round2", "canonical", "groups.csv"))
    L = ["# v70_lcc_v3 统一口径六组（A/B/C 同目标、同碳预算、同安全校核）", "",
         "三臂定义：A = fixed_task_same_objective（任务不迁移，带碳预算、带线路反馈）；",
         "B = no_line_feedback（任务可迁移，带碳预算，无线路反馈）；",
         "C = linked（任务可迁移，带碳预算，带线路反馈）。",
         "REF = benchmark_fixed_load_secure（无碳预算的固定负荷基准，仅作参照）；",
         "NB = no_carbon_budget（无碳预算的柔性基准，用于标定碳预算，不是 A/B/C 之一）。", "",
         "## 1. 六组结果", "",
         "| 工况 | 策略 | 弃电 MWh | 弃电率 | 每 MWh 算力用电的弃电 | 排放 t | 成本 CNY | 完成率 | 回退次数 | 回退弃可再生 MWh |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in out.iterrows():
        L.append("| %s | %s | %.2f | %.2f%% | %.4f | %.1f | %.0f | %.4f | %d | %.1f |" % (
            "主工况" if r["scenario"] == "main" else "压力工况", r["strategy"],
            r["curtailment_mwh"], 100 * r["curtailment_rate"], r["curtail_per_dc_mwh"],
            r["emissions_t"], r["total_cost_cny"], r["batch_completion_rate"],
            int(r["fallback_count"]), r["fallback_shed_renewable_mwh"]))
    L += ["", "## 2. 配对差值", "",
          "| 工况 | A | B | C | A-B | B-C | A-C |", "|---|---|---|---|---|---|---|"]
    for scen in ("main", "stress"):
        sub = out[out.scenario == scen].set_index("strategy")
        if not set("ABC").issubset(sub.index):
            continue
        a, b, c = (sub.loc[s, "curtailment_mwh"] for s in "ABC")
        L.append("| %s | %.2f | %.2f | %.2f | %.2f | %.2f | %.2f |" % (
            "主工况" if scen == "main" else "压力工况", a, b, c, a - b, b - c, a - c))
    L += ["", "## 3. 与独立实现的对照（仅方向性）", "",
          "| 工况 | 策略 | v70 弃电 | 独立实现弃电 | v70 每 MWh 算力弃电 | 独立实现每 MWh 算力弃电 |",
          "|---|---|---|---|---|---|"]
    for scen in ("main", "stress"):
        for s in "ABC":
            v = out[(out.scenario == scen) & (out.strategy == s)]
            i = ind[(ind.scenario == scen) & (ind.strategy == s)]
            if not len(v) or not len(i):
                continue
            v, i = v.iloc[0], i.iloc[0]
            L.append("| %s | %s | %.2f | %.2f | %.4f | %.4f |" % (
                "主工况" if scen == "main" else "压力工况", s, v["curtailment_mwh"],
                i["curtail_mwh"], v["curtail_per_dc_mwh"],
                i["curtail_mwh"] / 497.28))
    L += ["", "注：独立实现的风光容量 80 MW、数据中心用电 497 MWh/日、网络限额按基准潮流标定，",
          "v70 为 240 MW 风光、数据中心用电 941-1030 MWh/日、固定支路额定，两者规模不同，",
          "只应比较方向（谁更好、谁不稳），不比较绝对值。", "",
          "## 4. 三个必须写进论文的口径提醒", "",
          "1. **A 臂必须用 fixed_task_same_objective，不能用 benchmark。** benchmark 无碳预算",
          "   （carbon_cap_status=not_applicable），与 linked 不可比；v2 交付里的 A<C 是口径假象。",
          "2. **三臂的算力用电量并不相同**（A 1030 MWh vs C 941 MWh，差 9.4%），因为服务器",
          "   容量决策未被固定。弃电要同时报绝对值和每 MWh 算力用电的弃电。",
          "3. **压力工况 C 的回退弃掉 97.7 MWh 可再生**（A 只有 43.3），说明 AC 反馈不收敛时的",
          "   兜底动作偏向弃可再生；把回退顺序改为先降算力、再调电压、最后弃可再生，还有改进空间。", ""]
    rep = common.path("report", "V70_UNIFIED.md")
    with open(rep, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print("\n[write]", common.relpath(p), "|", common.relpath(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
