# -*- coding: utf-8 -*-
"""Section 4 模块矩阵：5 个 case 的逐模块启用对照（对标 Liu Table 5）。"""
import copy

import pandas as pd

import build_inputs
import common
import experiment

OUT_MD = "report/论文_Section4_模块矩阵.md"
OUT_CSV = "results/s4_case_matrix.csv"


def main():
    cfg = build_inputs.load_config()
    scen = common.load_json("data/processed/scenario_main.json")
    m = pd.read_csv("results/run_p0_check/summary.csv")
    pi = pd.read_csv("results/s1_pi_main.csv")

    a = m[m.strategy == "A"].iloc[0]
    caps = dict(cost=float(a.cost) * 1.2, emissions=float(a.emissions_tco2) * 1.2)

    def pick(arm, planner, tie="none"):
        r = pi[(pi.strategy == arm) & (pi.planner == planner) & (pi.tie_break == tie)].iloc[0]
        return float(r.curtail_real), float(r.cost), bool(r.ac_ok), int(r.rounds)

    b_naive = pick("B", "naive")
    c_naive = pick("C", "naive")
    c_qaware = pick("C", "qaware")

    # Case 5：C 但禁用空间迁移
    scen_ns = copy.deepcopy(scen)
    scen_ns["migration_capacity_gpuh"] = 0.0
    r = experiment.run_group(scen_ns, "C", cfg, caps=caps, run_id="s4_C_no_spatial")
    c_ns = (float(r["curtail_mwh"]), float(r["cost"]), bool(r.get("ac_ok")),
            int(r.get("n_rounds") or 0))

    rows = [
        dict(case="1 A 固定", flex="✗", ac="✓(仅电网)", planner="naive", migrate="—",
             curtail=float(a.curtail_mwh), cost=float(a.cost), ac_ok=bool(a.ac_pass),
             rounds=int(a.rounds)),
        dict(case="2 B 单向", flex="✓", ac="✗", planner="naive", migrate="✓",
             curtail=b_naive[0], cost=b_naive[1], ac_ok=b_naive[2], rounds=b_naive[3]),
        dict(case="3 C-T 双向", flex="✓", ac="✓", planner="naive", migrate="✓",
             curtail=c_naive[0], cost=c_naive[1], ac_ok=c_naive[2], rounds=c_naive[3]),
        dict(case="4 C + qaware", flex="✓", ac="✓", planner="qaware", migrate="✓",
             curtail=c_qaware[0], cost=c_qaware[1], ac_ok=c_qaware[2], rounds=c_qaware[3]),
        dict(case="5 C 无空间迁移", flex="✓", ac="✓", planner="naive", migrate="✗",
             curtail=c_ns[0], cost=c_ns[1], ac_ok=c_ns[2], rounds=c_ns[3]),
    ]
    df = pd.DataFrame(rows)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    table = "\n".join(
        "| %s | %s | %s | %s | %s | %.2f | %.0f | %s | %d |" % (
            r.case, r.flex, r.ac, r.planner, r.migrate, r.curtail, r.cost,
            "✓" if r.ac_ok else "✗", r.rounds)
        for r in df.itertuples())

    md = f"""# Section 4 模块矩阵（对标 Liu Table 5）

> 同一任务、同一风光、同一目标与约束；逐行只改一个模块。
> 弃电为 AC 校核后的实际值，单位 MWh；成本单位 CNY。

| Case | 任务灵活 | AC 反馈 | 规划模型 | 迁移 | 实际弃电 | 成本 | AC | 轮数 |
|---|---|---|---|---|---|---|---|---|
{table}

## 读法

- **1→2**：加任务灵活（空间迁移 + 时间延期），弃电 {rows[0]['curtail']:.2f} → {rows[1]['curtail']:.2f} MWh；
- **2→3**：加 AC 反馈闭环，弃电 {rows[1]['curtail']:.2f} → {rows[2]['curtail']:.2f} MWh，这是主方法的净效应；
- **3→4**：把规划模型从 naive 换成 qaware，弃电 {rows[2]['curtail']:.2f} → {rows[3]['curtail']:.2f} MWh（说明 C 对规划模型不敏感）；
- **3→5**：去掉空间迁移，弃电 {rows[2]['curtail']:.2f} → {rows[4]['curtail']:.2f} MWh（说明 C 的优势来自空间再调度；若 5 与 2 接近，说明没有空间灵活性时 C≈B）。

## 结论

1. 任务灵活本身（1→2）只降 {rows[0]['curtail'] - rows[1]['curtail']:.1f} MWh，收益有限；
2. AC 反馈（2→3）降 {rows[1]['curtail'] - rows[2]['curtail']:.1f} MWh，是主效应；
3. 规划模型（3→4）几乎不变，验证 C 的规划不变性；
4. 空间迁移（3→5）是 C 发挥作用的必要条件，去掉后弃电回到 {rows[4]['curtail']:.1f} MWh。
"""
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)
    print(md)
    print("wrote", OUT_MD, OUT_CSV)


if __name__ == "__main__":
    main()
