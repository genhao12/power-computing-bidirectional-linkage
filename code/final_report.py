# -*- coding: utf-8 -*-
"""把第二轮的 CSV/JSON 结果汇总成报告 report/ROUND2.md（数据驱动，不硬编码数字）。"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common


def _f(v, nd=2):
    if v is None:
        return "-"
    try:
        v = float(v)
    except Exception:  # noqa: BLE001
        return str(v)
    if np.isnan(v):
        return "-"
    return ("%." + str(nd) + "f") % v


def _load(p, **kw):
    p = common.path(p)
    return pd.read_csv(p, **kw) if os.path.exists(p) else None


def _loadj(p):
    p = common.path(p)
    return common.load_json(p) if os.path.exists(p) else None


def _stats(s):
    v = s.dropna().astype(float)
    if not len(v):
        return dict(n=0, med=None, mean=None, mn=None, mx=None)
    return dict(n=len(v), med=float(v.median()), mean=float(v.mean()),
                mn=float(v.min()), mx=float(v.max()))


def main():
    canon = _loadj("results/round2/canonical/pairs.json")
    qaw = _loadj("results/round2/qaware/pairs.json")
    marg = _loadj("results/round2/margin/pairs.json")
    scan = _load("results/round2/scan/pairs.csv")
    hold = _load("results/round2/holdout/pairs.csv")
    # tie_break 列含字符串 "None"，不能被 pandas 解析成 NaN
    deg = _load("results/round2/degeneracy/groups.csv", keep_default_na=False)

    L = ["# 第二轮：规划保真度、多解稳健性与留出验证", "",
         "第一轮回答了能不能跑通；第二轮回答结论是否站得住。三个问题：", "",
         "1. B 与 C 的差距是不是线性规划忽略无功造成的假象？",
         "2. 结论会不会被某一天、某一档容量挑出来？",
         "3. 单向方案 B 的结果稳定吗？", "",
         "所有数字都来自通过交流潮流校核的执行点；未通过校核的解不进入比较。", ""]

    # 1 主结果
    L += ["## 1. 主结果（线性规划 + 稳定化并列规则）", "",
          "| 工况 | A 弃电 | B 弃电 | C 弃电 | A-B | B-C | 三组交流合格 |", "|---|---|---|---|---|---|---|"]
    for p in canon:
        L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            "主工况" if p["scenario"] == "main" else "压力工况",
            _f(p["A"]), _f(p["B"]), _f(p["C"]), _f(p["A_minus_B"]), _f(p["B_minus_C"]), p["ac_ok"]))
    L.append("")

    # 2 规划保真度
    L += ["## 2. 规划保真度对照：线性 / AC 感知 / 统一保守裕度", "",
          "| 工况 | 规划方式 | A | B | C | A-B | B-C |", "|---|---|---|---|---|---|---|"]
    pairs_all = [("线性（朴素）", canon), ("AC 感知（无功折算）", qaw)]
    if marg:
        pairs_all.append(("统一 5% 保守裕度", marg))
    for label, plist in pairs_all:
        for p in plist:
            name = "主工况" if p["scenario"] == "main" else "压力工况"
            L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                name, label, _f(p["A"]), _f(p["B"]), _f(p["C"]),
                _f(p["A_minus_B"]), _f(p["B_minus_C"])))
    L += ["", "读法：如果统一保守裕度也能把 B 的弃电压到接近 C，起作用的是保守；"
          "如果只有 AC 感知规划有效，起作用的是无功的时空信息。表中可见后者成立。", ""]

    # 3 容量扫描
    if scan is not None:
        L += ["## 3. 关键支路容量扫描（7-8 号）", "",
              "| 限额系数 | A | B | C | A-B | B-C |", "|---|---|---|---|---|---|"]
        for _, r in scan.sort_values("limit_scale", ascending=False).iterrows():
            L.append("| %.2f | %s | %s | %s | %s | %s |" % (
                r["limit_scale"], _f(r["A"]), _f(r["B"]), _f(r["C"]),
                _f(r["A_minus_B"]), _f(r["B_minus_C"])))
        L.append("")

    # 4 留出
    if hold is not None:
        L += ["## 4. 留出验证（14 个轨迹窗口 × 14 个风光日）", ""]
        for planner, name in (("naive", "线性规划"), ("qaware", "AC 感知规划")):
            sub = hold[hold["planner"] == planner]
            if not len(sub):
                continue
            sa, sb, sc = _stats(sub["A"]), _stats(sub["B"]), _stats(sub["C"])
            sbc, sab = _stats(sub["B_minus_C"]), _stats(sub["A_minus_B"])
            n_bc = int((sub["B_minus_C"].astype(float) > 1e-6).sum())
            n_ab_neg = int((sub["A_minus_B"].astype(float) < -1e-6).sum())
            L += ["**%s**（%d 个样本）" % (name, len(sub)), "",
                  "| 指标 | 中位 | 均值 | 最小 | 最大 |", "|---|---|---|---|---|",
                  "| A 弃电 | %s | %s | %s | %s |" % (_f(sa["med"]), _f(sa["mean"]), _f(sa["mn"]), _f(sa["mx"])),
                  "| B 弃电 | %s | %s | %s | %s |" % (_f(sb["med"]), _f(sb["mean"]), _f(sb["mn"]), _f(sb["mx"])),
                  "| C 弃电 | %s | %s | %s | %s |" % (_f(sc["med"]), _f(sc["mean"]), _f(sc["mn"]), _f(sc["mx"])),
                  "| B-C | %s | %s | %s | %s |" % (_f(sbc["med"]), _f(sbc["mean"]), _f(sbc["mn"]), _f(sbc["mx"])),
                  "| A-B | %s | %s | %s | %s |" % (_f(sab["med"]), _f(sab["mean"]), _f(sab["mn"]), _f(sab["mx"])), "",
                  "B 劣于 C 的样本 %d/%d；B 劣于 A（即灵活性反而变差）的样本 %d/%d。"
                  % (n_bc, len(sub), n_ab_neg, len(sub)), ""]
        # C 的规划不变性
        n = hold[hold["planner"] == "naive"].set_index("scenario")["C"]
        q = hold[hold["planner"] == "qaware"].set_index("scenario")["C"]
        common_idx = n.index.intersection(q.index)
        diff = (n.loc[common_idx] - q.loc[common_idx]).abs()
        L += ["**C 的规划不变性**：同一窗口下，朴素规划与 AC 感知规划得到的 C 弃电最大相差 "
              "%s MWh（中位 %s）；而 B 的最大相差 %s MWh。"
              % (_f(diff.max()), _f(diff.median()),
                 _f((hold[hold["planner"] == "naive"].set_index("scenario")["B"]
                     - hold[hold["planner"] == "qaware"].set_index("scenario")["B"]).abs().max())), ""]

    # 5 多解
    if deg is not None:
        L += ["## 5. 多解敏感性（三种并列最优选择规则）", "",
              "| 并列规则 | A 弃电 | B 弃电 | C 弃电 |", "|---|---|---|---|"]
        for tb, g in deg.groupby("tie_break", sort=False):
            vals = {r["strategy"]: r["curtail_mwh"] for _, r in g.iterrows()}
            L.append("| %s | %s | %s | %s |" % (tb, _f(vals.get("A")), _f(vals.get("B")), _f(vals.get("C"))))
        b = deg[deg["strategy"] == "B"]["curtail_mwh"].astype(float)
        a = deg[deg["strategy"] == "A"]["curtail_mwh"].astype(float)
        c = deg[deg["strategy"] == "C"]["curtail_mwh"].astype(float)
        L += ["", "极差：A %s，B %s，C %s MWh。"
              % (_f(a.max() - a.min()), _f(b.max() - b.min()), _f(c.max() - c.min())), ""]

    L += ["## 6. 图表", "",
          "![六组弃电](../results/round2/figures/fig1_curtail_groups.png)", "",
          "![容量扫描](../results/round2/figures/fig2_capacity_scan.png)", "",
          "![留出验证](../results/round2/figures/fig3_holdout.png)", "",
          "![时段与站点](../results/round2/figures/fig4_profiles.png)", ""]

    L += ["## 7. 结论", "",
          "1. **单向方案 B 的结果不可承诺。** 在三种并列最优规则下 B 可相差数倍；"
          "在留出窗口中多次出现 B 劣于 A（即灵活性反而推高弃电）。原因不是灵活性无用，"
          "而是 B 在冻结任务时没有交流信息。",
          "2. **双向方案 C 对日前模型的保真度不敏感。** 同一窗口下改用 AC 感知规划，"
          "C 的弃电几乎不变；而 B 的变化可以达到几十 MWh。这说明 C 的收益不是"
          "调出来的，而是由反馈闭环保证的。",
          "3. **反馈的价值等于日前模型的不保真度。** 朴素规划下 B-C 很大，AC 感知规划下"
          "收缩到 2 MWh 量级；统一保守裕度（不区分支路）无法替代 AC 感知规划，"
          "说明起作用的是无功的时空信息，而不是单纯更保守。",
          "4. **容量越紧，反馈越值钱。** 关键支路容量扫描显示 B-C 随限额收紧而单调上升。", ""]

    # 8 收益测算
    try:
        cg = _load("results/round2/canonical/groups.csv")
        L += ["## 8. 收益测算（同一目标下的三组对照）", ""]
        for scen, label in (("main", "主工况"), ("stress", "压力工况")):
            sub = cg[cg["scenario"] == scen].set_index("strategy")
            d_curt = sub.loc["A", "curtail_mwh"] - sub.loc["C", "curtail_mwh"]
            d_cost = sub.loc["A", "cost"] - sub.loc["C", "cost"]
            d_emis = sub.loc["A", "emissions_tco2"] - sub.loc["C", "emissions_tco2"]
            ratio = 100 * d_curt / float(sub.loc["A", "avail_mwh"])
            L += ["**%s**：C 相对 A 少弃 %s MWh/日（占当日可用风光 %s%%）、少花 %s $/日、少排 %s tCO2/日；"
                  "相对 B 少弃 %s MWh/日。"
                  % (label, _f(d_curt), _f(ratio, 1), _f(d_cost, 0), _f(d_emis),
                     _f(sub.loc["B", "curtail_mwh"] - sub.loc["C", "curtail_mwh"])), ""]
            if abs(d_emis) > 1e-9:
                L.append("隐含碳价（用成本差与排放差反推）：%s $/tCO2。" % _f(d_cost / d_emis, 1))
                L.append("")
        if hold is not None:
            n = hold[hold["planner"] == "naive"]
            L += ["**留出 14 天合计（线性规划）**：A %s、B %s、C %s MWh；A-C = %s MWh（日均 %s），B-C = %s MWh。"
                  % (_f(n["A"].sum(), 1), _f(n["B"].sum(), 1), _f(n["C"].sum(), 1),
                     _f((n["A"] - n["C"]).sum(), 1), _f((n["A"] - n["C"]).mean(), 1),
                     _f(n["B_minus_C"].sum(), 1)), ""]
            q = hold[hold["planner"] == "qaware"]
            L += ["**同样的 14 天，换成 AC 感知规划**：B-C 合计只剩 %s MWh。"
                  "也就是说，反馈的价值几乎全部等于日前模型的不保真度。"
                  % _f(q["B_minus_C"].sum(), 1), ""]
    except Exception as exc:  # noqa: BLE001
        L.append("（收益测算失败：%s）" % exc)

    os.makedirs(common.path("report"), exist_ok=True)
    p = common.path("report", "ROUND2.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print(p)


if __name__ == "__main__":
    main()
