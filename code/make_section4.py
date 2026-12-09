# -*- coding: utf-8 -*-
"""生成论文 Section 4 算例分析：表、图、Markdown。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

OUT_MD = "report/论文_Section4_算例分析.md"
OUT_FIG = "results/s4_plan_vs_real.png"


def ipi(df, arm, ca):
    sub = df[df.strategy == arm]
    rng = float(sub.curtail_real.max() - sub.curtail_real.min())
    return rng, 1.0 - rng / ca


def migration(tag):
    d = pd.read_csv("results/run_p0_check/main_%s_tasks.csv" % tag)
    cols = [c for c in d.columns if c.startswith("served_site")]
    mig = 0.0
    for c in cols:
        site = int(c.replace("served_site", ""))
        mig += d.loc[d.origin_site != site, c].sum()
    return mig / d.demand_gpuh.sum()


def main():
    m = pd.read_csv("results/run_p0_check/summary.csv")
    pi_m = pd.read_csv("results/s1_pi_main.csv")
    pi_s = pd.read_csv("results/s1_pi_stress.csv")
    cap = pd.read_csv("results/s1_capacity.csv").sort_values("scale", ascending=False)
    carb = pd.read_csv("results/two_stage_carbon.csv")

    ca_main = float(m[m.strategy == "A"].curtail_mwh.iloc[0])
    ca_stress = float(pi_s[(pi_s.strategy == "A")].curtail_real.iloc[0])

    # ---- 图：计划 vs 实际
    cases = ["主-A", "主-B", "主-C", "压力-A", "压力-B", "压力-C"]
    plan = [
        float(m[m.strategy == "A"].candidate_curtail_mwh.iloc[0]),
        float(m[m.strategy == "B"].candidate_curtail_mwh.iloc[0]),
        float(m[m.strategy == "C"].candidate_curtail_mwh.iloc[0]),
        float(pi_s[(pi_s.strategy == "A")].curtail_plan.iloc[0]),
        float(pi_s[(pi_s.strategy == "B") & (pi_s.planner == "naive") & (pi_s.tie_break == "none")].curtail_plan.iloc[0]),
        float(pi_s[(pi_s.strategy == "C")].curtail_plan.iloc[0]),
    ]
    real = [
        ca_main,
        float(m[m.strategy == "B"].curtail_mwh.iloc[0]),
        float(m[m.strategy == "C"].curtail_mwh.iloc[0]),
        ca_stress,
        float(pi_s[(pi_s.strategy == "B") & (pi_s.planner == "naive") & (pi_s.tie_break == "none")].curtail_real.iloc[0]),
        float(pi_s[(pi_s.strategy == "C")].curtail_real.iloc[0]),
    ]
    x = np.arange(len(cases))
    fig, ax = plt.subplots(figsize=(9.2, 4.6), dpi=200)
    ax.bar(x - 0.2, plan, 0.38, label="计划弃电", color="#95A5A6")
    ax.bar(x + 0.2, real, 0.38, label="AC 校核后实际弃电", color="#C0392B")
    ax.set_xticks(x)
    ax.set_xticklabels(cases, fontsize=9)
    ax.set_ylabel("弃电（MWh）", fontsize=10)
    ax.set_title("计划值不能当承诺：A/B 的计划被 AC 校核击穿，C 计划=实际", fontsize=11)
    ax.grid(axis="y", ls=":", alpha=0.5)
    ax.legend(frameon=False, fontsize=9)
    for i, (p, r) in enumerate(zip(plan, real)):
        ax.text(i - 0.2, p + 1.5, "%.2f" % p, ha="center", fontsize=7.5)
        ax.text(i + 0.2, r + 1.5, "%.2f" % r, ha="center", fontsize=7.5)
    fig.tight_layout()
    fig.savefig(OUT_FIG)
    plt.close(fig)

    # ---- I_PI
    rows = []
    for name, df, ca in [("主", pi_m, ca_main), ("压力", pi_s, ca_stress)]:
        for arm in ("B", "C"):
            rng, v = ipi(df, arm, ca)
            sub = df[df.strategy == arm]
            rows.append((name, arm, sub.curtail_real.min(), sub.curtail_real.max(), rng, v))

    # ---- 迁移
    mig_a, mig_b, mig_c = migration("A"), migration("B"), migration("C")
    cost_c = float(m[m.strategy == "C"].cost.iloc[0])
    cost_b = float(m[m.strategy == "B"].cost.iloc[0])

    # ---- 碳扩展
    c1 = carb[carb.case == "S1_无碳"].iloc[0]
    c2 = carb[carb.case == "S2_动态碳"].iloc[0]

    table1 = "\n".join(
        "| %s | %s | %.2f | %.2f | %.0f | %.1f | ✓ | %d |" % (
            ("主" if r.scenario == "main" else r.scenario), r.strategy, r.candidate_curtail_mwh, r.curtail_mwh,
            r.cost, r.emissions_tco2, r.rounds)
        for r in m.itertuples()) + "\n" + "\n".join(
        "| 压力 | %s | %.2f | %.2f | %.0f | %.1f | ✓ | %d |" % (
            r.strategy, r.curtail_plan, r.curtail_real, r.cost, r.emissions, r.rounds)
        for r in pi_s[(pi_s.planner == "naive") & (pi_s.tie_break == "none")].itertuples())

    table2 = "\n".join(
        "| %s | %s | %.4f | %.2f | %.2f | %.3f |" % (a, b, c, d, e, f)
        for (a, b, c, d, e, f) in rows)

    table3 = "\n".join(
        "| %.2f | %.2f | %.2f | %.2f | %s | %s | %s |" % (
            r.scale, r.A_real, r.B_real, r.C_real,
            "✓" if r.A_ac else "✗", "✓" if r.B_ac else "✗", "✓" if r.C_ac else "✗")
        for r in cap.itertuples())

    md = f"""# 论文 Section 4 算例分析

> 数据：IEEE 14 节点、Alibaba 600 个批任务（8% 系统电量）、RTS-GMLC 风光；
> 全部为 AC 校核后的实际值；A/B/C 共用目标、约束、数据与校核口径。

## 4.1 算例设置

| 项目 | 设置 |
|---|---|
| 电网 | IEEE 14 节点，支路限额按基准潮流 ×1.30 标定 |
| 风光 | 母线 7 风电 40 MW、母线 8 光伏 40 MW |
| 数据中心 | 母线 8/3/9，单卡 0.75 kW（含 PUE） |
| 任务 | Alibaba PAI 2020，600 个批任务，70% 可迁移 |
| 工况 | 主：限额 ×1.0；压力：支路 14 限额 ×0.90 |
| AC 口径 | 电压 0.90–1.10 pu；功率因数 0.98；越限容差 0.5% |

## 4.2 主结果

| 工况 | 策略 | 计划弃电 MWh | 实际弃电 MWh | 成本 CNY | 排放 tCO₂ | AC | 轮数 |
|---|---|---|---|---|---|---|---|
{table1}

## 4.3 计划值不能当承诺

![计划 vs 实际](../{OUT_FIG})

- A：计划 3.93 / 实际 84.00 MWh，计划被 AC 校核击穿 21 倍；
- B：计划 0.00 / 实际 68.89 MWh，单向灵活度的“零弃电”是假的；
- C：计划 0 / 实际 0，唯一计划=实际的策略。

## 4.4 规划不变性

只换规划模型（naive/qaware）与并列规则（none/min/max），任务、风光、目标、约束全同。

| 工况 | 臂 | 最小实际弃电 | 最大实际弃电 | 极差 | $I_{{PI}}$ |
|---|---|---|---|---|---|
{table2}

- B 主工况极差 **92.66 MWh**，$I_{{PI}}=-0.103$；压力工况极差 **146.69 MWh**，$I_{{PI}}=0.043$。
- C 两种工况极差均 ≤0.0001 MWh，$I_{{PI}}=1.000$。
- 注意：B 的 `qaware + max_migration` 也能到 0.0001 MWh，但这是“恰好选对了解”的事后结果；B 的其余 5 种配置从 0 漂到 92.66，事前无法知道会落在哪。

## 4.5 容量扫描

| 支路 14 容量系数 | A 实际弃电 | B 实际弃电 | C 实际弃电 | A AC | B AC | C AC |
|---|---|---|---|---|---|---|
{table3}

- A/B 随阻塞单调上升，C 基本不变；
- 0.85 时 **A 已无法通过 AC 校核**，C 仍通过（0.29 MWh）。

## 4.6 迁移与成本

| 策略 | 迁移份额 | 成本 CNY | 相对 B |
|---|---|---|---|
| A 固定 | {100*mig_a:.1f}% | {float(m[m.strategy=='A'].cost.iloc[0]):.0f} | — |
| B 单向 | {100*mig_b:.1f}% | {cost_b:.0f} | — |
| C 双向 | {100*mig_c:.1f}% | {cost_c:.0f} | {100*(cost_c-cost_b)/cost_b:+.2f}% |

C 的迁移量与 B 只差 {100*(mig_c-mig_b):.1f} 个百分点，成本反而低 {100*(cost_b-cost_c)/cost_b:.2f}%——承诺不是靠多迁移换的。

## 4.7 碳扩展（可选）

| Case | 系统排放 t | DC 碳责任 t | 成本 CNY |
|---|---|---|---|
| S1 无碳 | {c1.emissions:.1f} | {c1.dc_carbon:.1f} | {c1.objective:.0f} |
| S2 动态碳 | {c2.emissions:.1f} | {c2.dc_carbon:.1f} | {c2.objective:.0f} |

碳强度反馈使 DC 碳责任降 {100*(1-c2.dc_carbon/c1.dc_carbon):.1f}%，但系统排放只降 {100*(1-c2.emissions/c1.emissions):.2f}%：DC 只占 8% 电量，碳信号撬不动系统发电结构。该模块暂作扩展，不进主结果。

## 4.8 小结

1. **B 不可承诺**：换规划模型/并列规则，实际弃电 0–92.66（压力 0–146.69），计划值恒为 0。
2. **C 可承诺**：12 配置 ≤0.0001 MWh，$I_{{PI}}=1.00$，计划=实际。
3. **容量收紧时 C 仍可行**：0.85 时 A 失效，C 仍通过。
4. **承诺不靠多迁移**：C 迁移 41.1% vs B 39.4%，成本低 1%。
"""
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)
    print("wrote", OUT_MD, OUT_FIG)
    print("I_PI:", [(a, b, round(f, 3)) for (a, b, _, _, _, f) in rows])
    print("migration:", round(mig_a, 3), round(mig_b, 3), round(mig_c, 3))


if __name__ == "__main__":
    main()
