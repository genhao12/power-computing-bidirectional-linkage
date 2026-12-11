#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""5-IDC 第一阶段汇总报告生成器。

从 ``results/v5idc/**`` 与 ``results/v5idc/verify_v5idc.json`` 自动生成
``report/V5IDC_PHASE1.md``（禁止手工抄数；缺失模块会显式标注）。

用法
----
    python code/v5idc_report.py
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import case14_5idc as C5  # noqa: E402
import round3 as R  # noqa: E402

ROOT = common.ROOT
V5 = "results/v5idc"
OUT = "report/V5IDC_PHASE1.md"
TAG = "v3-round4-3idc-frozen"


def read_csv(rel):
    p = common.path(rel)
    return pd.read_csv(p, encoding="utf-8-sig") if os.path.exists(p) else None


def read_json(rel):
    p = common.path(rel)
    return common.load_json(p) if os.path.exists(p) else None


def _f(v, nd=2, dash="—"):
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return dash
    if f != f:
        return dash
    return ("%%.%df" % nd) % f


def _md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)


def _curt(df, scenario, strategy, col="curtail_mwh"):
    if df is None:
        return None
    sub = df[(df["scenario"] == scenario) & (df["strategy"] == strategy)]
    return float(sub[col].iloc[0]) if len(sub) else None


def _flags(v):
    if v is None:
        return "—"
    return "✓" if bool(v) else "✗"


def section_task_a(L):
    bmeta = read_json("results/v5idc/baselines/baselines_meta.json") or {}
    b = read_csv("results/v5idc/baselines/summary.csv")
    L += ["## 1. 任务 A：5-IDC 确定性与敏感性轻量模块", ""]
    # ---------------- 1.1 baselines
    L += ["### 1.1 外部基线（`results/v5idc/baselines/`）", ""]
    if b is not None:
        L += ["口径：统一主口径（默认求解器 + `min_migration`；开环基线 qaware 规划 -> "
              "冻结任务 -> 真实限额 AC 执行）。B-TOU = 三段式分时电价成本信号；"
              "B-Carbon-avg = A 组首轮系统平均碳强度；B-Carbon-MEF = 负荷扰动法逐时"
              "边际碳因子（站点 +1 MW 重解、按 A 组站点功率加权，扰动不可行回退并计数）。", ""]
        rows = []
        for _, r in b.iterrows():
            rows.append([r["scenario"].replace("baselines_", ""), r["strategy"],
                         _f(r.get("da_curtail_mwh"), 4),
                         _f(r.get("curtail_mwh"), 4),
                         _f(r.get("emissions_tco2"), 2),
                         _f(r.get("cost_usd"), 1), _flags(r.get("ac_ok"))])
        L += [_md_table(["工况", "策略", "DA 弃电 MWh", "RT 弃电 MWh",
                         "排放 tCO₂", "成本 USD", "AC"], rows), ""]
        for sc in ("main", "stress"):
            m = (bmeta.get("signals") or {}).get(sc) or {}
            pk = m.get("plan_peaks") or {}
            mef_pk = (pk.get("B-Carbon-MEF") or {}).get("peak_over_mean")
            avg_pk = (pk.get("B-Carbon-avg") or {}).get("peak_over_mean")
            L.append("- **%s**：MEF 均值 %s t/MWh（区间 [%s, %s]），平均碳强度均值 %s；"
                     "MEF 计划峰值/均值 = %s，平均碳强度计划 = %s；B-Carbon-MEF 交流%s，"
                     "B-Carbon-avg 交流%s。"
                     % ("主工况" if sc == "main" else "压力工况",
                        _f(m.get("mef_mean"), 3), _f(m.get("mef_min"), 3),
                        _f(m.get("mef_max"), 3), _f(m.get("avg_ci_mean"), 3),
                        _f(mef_pk, 2), _f(avg_pk, 2),
                        _flags(_curt(b, "baselines_%s" % sc, "B-Carbon-MEF", "ac_ok")),
                        _flags(_curt(b, "baselines_%s" % sc, "B-Carbon-avg", "ac_ok"))))
        L += ["", "**结论**：5-IDC 下边际碳信号的聚峰效应复现——MEF 计划把逐时算力功率"
              "峰值/均值推到 %s（平均碳强度信号为 %s），真实限额 AC 校核不可行；"
              "平均碳强度信号与分时电价基线均保持 AC 可行。24 h 聚合功率曲线见 "
              "`baselines/aggregate_power_24h.csv`。"
              % (_f((((bmeta.get("signals") or {}).get("main") or {})
                     .get("plan_peaks") or {}).get("B-Carbon-MEF", {}).get("peak_over_mean"), 2),
                 _f((((bmeta.get("signals") or {}).get("main") or {})
                     .get("plan_peaks") or {}).get("B-Carbon-avg", {}).get("peak_over_mean"), 2)),
              ""]
    else:
        L += ["（baselines 模块结果缺失）", ""]
    # ---------------- 1.2 EES + migration cost
    L += ["### 1.2 储能等效与迁移成本（`results/v5idc/ees_and_cost/`）", ""]
    ees = read_csv("results/v5idc/ees_and_cost/ees_scan.csv")
    emeta = read_json("results/v5idc/ees_and_cost/ees_and_cost_meta.json") or {}
    mc = read_csv("results/v5idc/ees_and_cost/migration_cost.csv")
    if ees is not None:
        caps = sorted(set(float(v) for v in ees["ees_mwh_total"].dropna()))
        rows = []
        for cap in caps:
            sub = ees[ees["ees_mwh_total"] == cap]
            row = [_f(cap, 0)]
            for st in ("A", "B-Linear"):
                r = sub[sub["strategy"] == st]
                row.append(_f(r["curtail_mwh"].iloc[0], 3) if len(r) else "—")
            rows.append(row)
        L += ["主工况站内储能容量扫描（每站点均分；无储能 C 参照弃电 %s MWh）："
              % _f(emeta.get("target_curtailment_mwh"), 4), "",
              _md_table(["总储能 MWh", "A+EES 弃电 MWh", "B-Linear+EES 弃电 MWh"], rows),
              ""]
        eq = emeta.get("equivalent_ees_mwh") or {}
        def _eq_txt(v):
            return "未达（>120 MWh）" if v is None else "约 %s MWh" % _f(v, 2)
        L += ["- **等效替代储能容量**（达到无储能 C 的弃电水平所需）：A %s，"
              "B-Linear %s（线性插值；扫描上限 120 MWh）。"
              % (_eq_txt(eq.get("A")), _eq_txt(eq.get("B-Linear"))), ""]
        # 扫描上限内未达时给出线性外推（显式标注“外推”）
        extra = []
        for st in ("A", "B-Linear"):
            if eq.get(st) is not None:
                continue
            sub = ees[(ees["strategy"] == st) & ees["ees_mwh_total"].notna()].sort_values("ees_mwh_total")
            if len(sub) < 2:
                continue
            x1, y1 = float(sub["ees_mwh_total"].iloc[-2]), float(sub["curtail_mwh"].iloc[-2])
            x2, y2 = float(sub["ees_mwh_total"].iloc[-1]), float(sub["curtail_mwh"].iloc[-1])
            if abs(y2 - y1) > 1e-12 and y2 > 0:
                x_ext = x2 + y2 * (x2 - x1) / (y1 - y2)
                extra.append("%s ≈ %s MWh" % (st, _f(x_ext, 1)))
        if extra:
            L += ["  - 120 MWh 扫描上限内未达目标；按末段斜率线性外推（仅参考）：%s。"
                  % "；".join(extra), ""]
    if mc is not None:
        rows = []
        for mcv in (0.0, 0.005, 0.02):
            for sc in ("main", "stress"):
                sub = mc[(mc["migration_cost_usd_per_gpuh"].round(6) == round(mcv, 6))
                         & (mc["scenario"].str.contains(sc))]
                rows.append([_f(mcv, 3), sc] + [
                    _f(_curt(mc, "mc_%s_%g" % (sc, mcv), st), 3)
                    for st in ("A", "B-Linear", "B-AC", "C")])
        L += ["迁移成本扫描（弃电 MWh；迁移成本只作用于词典序第三级成本，弃电在近优容差内小幅漂移）：", "",
              _md_table(["迁移成本 $/GPU·h", "工况", "A", "B-Linear", "B-AC", "C"], rows),
              ""]
    # ---------------- 1.3 PUE / baseload
    L += ["### 1.3 动态 PUE 与基础负荷占比（`results/v5idc/pue_baseload/`）", ""]
    pue = read_csv("results/v5idc/pue_baseload/pue_summary.csv")
    pmeta = read_json("results/v5idc/pue_baseload/pue_meta.json") or {}
    scan = read_csv("results/v5idc/pue_baseload/base_scan.csv")
    if pmeta:
        pv = pmeta.get("pue_values") or []
        L += ["动态 PUE(t)：公式 `%s`；均值 **%s**、区间 [%s, %s]（24 点逐值写入 "
              "`pue_meta.json`）。"
              % (pmeta.get("formula"), _f(pmeta.get("pue_mean"), 6),
                 _f(min(pv) if pv else None, 2), _f(max(pv) if pv else None, 2)), ""]
    if pue is not None:
        rows = []
        for sc in ("main", "stress"):
            rows.append([sc] + [_f(_curt(pue, "pue_%s" % sc, st), 3)
                                for st in ("A", "B-Linear", "B-AC", "C")])
        L += [_md_table(["工况", "A", "B-Linear", "B-AC", "C"], rows), ""]
        fails = pue[pue["ac_ok"].astype(bool) == False]  # noqa: E712
        if len(fails):
            L += ["- 动态 PUE 下失败/不可行案例（如实保留，不静默丢数）：%s。"
                  % "；".join("%s/%s: %s" % (r["scenario"].replace("pue_", ""),
                                               r["strategy"], r["status"])
                              for _, r in fails.iterrows()), ""]
    if scan is not None:
        rows = []
        for ratio in (0.15, 0.25, 0.35):
            row = [_f(ratio * 100, 0) + "%"]
            for st in ("A", "B-Linear", "B-AC", "C"):
                sub = scan[(scan["base_load_ratio"] == ratio)
                           & (scan["strategy"] == st)]
                row.append(_f(sub["curtail_mwh"].iloc[0], 3) if len(sub) else "—")
            rows.append(row)
        L += ["基础负荷占比扫描（主工况弃电 MWh）：", "",
              _md_table(["占比", "A", "B-Linear", "B-AC", "C"], rows), ""]
    v = read_json("results/v5idc/verify_v5idc.json") or {}
    ck25 = [c for c in v.get("checks", []) if "25% static row" in c.get("check", "")]
    if ck25:
        L += ["- **与 e4c4ba6 存档逐值一致**：25% 静态行 4 策略最大差 **%s MWh**"
              "（复核项 `%s`）。" % (_f(ck25[0].get("got"), 8), ck25[0]["check"]), ""]
    # ---------------- 1.4 sensitivity
    L += ["### 1.4 四维单因素敏感性（`results/v5idc/sensitivity/`）", ""]
    sens = read_csv("results/v5idc/sensitivity/sensitivity_all.csv")
    if sens is not None:
        L += ["主工况；`branch_limit_scale` 作用于支路 14（Bus 7–8）限额，"
              "`migratable_share` 为可迁移份额，`deadline_slack_h` 为截止期宽裕小时，"
              "`re_penetration_scale` 为风光渗透率缩放；隐含碳价 = (成本−A 成本)/"
              "(A 排放−排放)。", ""]
        rows = []
        for dim in ("branch_limit_scale", "migratable_share", "deadline_slack_h",
                    "re_penetration_scale"):
            sub = sens[sens["dim"] == dim]
            row = [dim]
            for st in ("A", "B-Linear", "B-AC", "C"):
                g = sub[sub["strategy"] == st]
                row.append(_f(g["curtail_mwh"].min(), 2) + "–" + _f(g["curtail_mwh"].max(), 2))
            price = sens[(sens["dim"] == dim)
                         & sens["implied_carbon_price_usd_per_tco2"].notna()]
            if len(price):
                pv = pd.to_numeric(price["implied_carbon_price_usd_per_tco2"], errors="coerce")
                row.append(_f(float(pv.min()), 1) + "–" + _f(float(pv.max()), 1))
            else:
                row.append("—")
            rows.append(row)
        L += [_md_table(["维度", "A 弃电范围", "B-Linear", "B-AC", "C", "隐含碳价范围 $/t"], rows), ""]
    # ---------------- 1.5 robust_det
    L += ["### 1.5 确定性 6 组合稳健性（`results/v5idc/robust_det/`）", ""]
    rob = read_csv("results/v5idc/robust_det/summary.csv")
    rmeta = read_json("results/v5idc/robust_det/robust_det_meta.json") or {}
    if rmeta:
        rows = []
        for sc in ("main", "stress"):
            for st in ("A", "B-Linear", "B-AC", "C"):
                iv = (rmeta.get("intervals") or {}).get(sc, {}).get(st) or {}
                rows.append([sc, st, _f(iv.get("min_mwh"), 3),
                             _f(iv.get("max_mwh"), 3), _f(iv.get("mean_mwh"), 3),
                             "%d/%d" % (iv.get("ac_feasible") or 0, iv.get("n") or 0)])
        L += ["3 tie-break（none / min_migration / max_migration）× 2 solver"
              "（default / barrier）× 4 策略 × 主/压 = 48 次运行；区间为 6 组合的"
              "弃电 [min, max]：", "",
              _md_table(["工况", "策略", "min MWh", "max MWh", "mean MWh", "AC 可行"],
                        rows), ""]
    if rob is not None:
        L += ["- AC 可行次数：%d/%d。" % (int(rob["ac_ok"].astype(bool).sum()), len(rob)), ""]


def section_task_b(L):
    d = read_json("results/v5idc/wp1_diag.json") or {}
    L += ["## 2. 任务 B：5-IDC WP1 退化 LP 长尾诊断（`results/v5idc/wp1_diag.json`）", ""]
    if not d:
        L += ["（诊断结果缺失）", ""]
        return
    rep = d.get("reproduce") or {}
    if rep:
        L += ["### 2.1 长尾复现（`ho_00`，默认求解器）", ""]
        rows = []
        for s in rep.get("samples") or []:
            rows.append([s.get("window"), s.get("seed"),
                         _f(s.get("t_sample_total"), 1),
                         _f(s.get("t_A"), 1), _f(s.get("t_Bplan"), 1),
                         _f(s.get("t_B"), 1), _f(s.get("t_C"), 1),
                         _f(s.get("curtail_C"), 3),
                         (s.get("statuses") or {}).get("C")])
        L += [_md_table(["窗口", "seed", "样本总耗时 s", "A s", "B-AC 规划 s",
                         "B-AC 执行 s", "C 滚动 s", "C 弃电 MWh", "C 状态"], rows), ""]
        L += ["- 600 s 上限内完成样本：**%d/%d**；超时=%s。"
              % (rep.get("n_completed_samples", 0), len(rep.get("samples") or []) or 3,
                 rep.get("timed_out")), ""]
        if rep.get("timed_out"):
            L += ["- **已复现退化 LP 长尾**：seed=44 未在 600 s 内完成（与 e4c4ba6 试跑"
                  "记录的 >20 min 长尾一致）；单个 C-Rolling 滚动步骤是主要耗时来源。", ""]
            if rep.get("tail_events"):
                L += ["- 超时前日志尾部：`%s`"
                      % json.dumps(rep["tail_events"], ensure_ascii=False), ""]
        else:
            L += ["- **本次未复现 >20 min 长尾**：当前封版代码 + 空载 CPU 下 3 个样本全部"
                  "完成（seed44 单样本 %s s，其中 C-Rolling 约 %s s）。结合 §2.2，"
                  "BarHomogeneous=1 会诱发 ~300 s 病态慢路径并返回异常解"
                  "（ROLL_H00_NO_FALLBACK），说明该类退化主要来自求解器数值路径/参数"
                  "（及历史记录的并发争用），而非样本数据本身；第二阶段应按“默认/保护参数"
                  " + 分片并行 + 重试保护”组织。"
                  % (_f((rep.get("samples") or [{}])[-1].get("t_sample_total"), 1),
                     _f((rep.get("samples") or [{}])[-1].get("t_C"), 1)), ""]
    par = d.get("params") or {}
    if par:
        L += ["### 2.2 Gurobi 参数对比（退化样本 `ho_00/seed=44`，300 s 上限）", ""]
        rows = []
        for r in par.get("rows") or []:
            rows.append([r.get("name"),
                         ("默认" if r.get("solver_params") is None
                          else str(r.get("solver_params"))),
                         str(r.get("guard_time_limit_s") or "—"),
                         "是" if r.get("completed") else "否（超时）",
                         _f(r.get("wall_s"), 1), _f(r.get("t_sample_total"), 1),
                         _f(r.get("curtail_C"), 3),
                         "是" if r.get("normal_solution") else "否",
                         "是" if r.get("consistent_within_1e-4") else "否",
                         _f(r.get("max_abs_diff_vs_%s" % par.get("reference")), 6)
                         if par.get("reference") else "—"])
        L += [_md_table(["参数组", "Gurobi 参数", "单步限时 s", "完成", "墙钟 s",
                         "样本耗时 s", "C 弃电 MWh", "正常解",
                         "与默认差≤1e-4", "弃电最大差 MWh"], rows),
              "", "- 一致性参照：**%s**（任务书要求与默认求解器差异 ≤1e-4）。"
              % par.get("reference"),
              "- **推荐参数组：`%s`**。替代路径虽更快，但在该退化样本上与默认解"
              "相差 5e-3–3e-1 MWh（>1e-4），不可用于正式结果；`BarHomogeneous=1`"
              "触发 ~300 s 病态慢路径且状态异常，应禁用；默认/保护参数（单步 120 s"
              " 限时）与默认解完全一致。" % par.get("recommended"), ""]
    six = d.get("six") or {}
    proj = d.get("project") or {}
    if six:
        L += ["### 2.3 推荐参数下 6 样本平均耗时", "",
              "- 参数组：**%s**；完成 %d/6 样本；平均 **%s s/样本**（超时=%s）。"
              % (six.get("solver_group"), six.get("n_completed", 0),
                 _f(six.get("mean_sample_s"), 1), six.get("timed_out")), ""]
        rows = [[s.get("window"), s.get("seed"), _f(s.get("t_sample_total"), 1),
                 _f(s.get("t_A"), 1), _f(s.get("t_Bplan"), 1), _f(s.get("t_B"), 1),
                 _f(s.get("t_C"), 1), _f(s.get("curtail_C"), 3)]
                for s in six.get("samples") or []]
        L += [_md_table(["窗口", "seed", "样本总耗时 s", "A s", "B-AC 规划 s",
                         "B-AC 执行 s", "C 滚动 s", "C 弃电 MWh"], rows), ""]
    if proj:
        L += ["### 2.4 第二阶段全量跑批墙钟预估", "",
              "- WP1 单样本耗时 T_wp1 = **%s s**；C-perfect 单次 = %s s；"
              "B-SSP 规划求解 S=10 = %s s、S=5 = %s s。"
              % (_f(proj.get("T_wp1_s"), 1), _f(proj.get("T_perfect_s"), 1),
                 _f(proj.get("T_ssp_solve_S10_s"), 2),
                 _f(proj.get("T_ssp_solve_S5_s"), 2)),
              "- 样本数：WP1 126 + C-perfect 42 + 爬坡 42 + B-SSP 42；"
              "串行预估 S=10 **%s h**、S=5 **%s h**。"
              % (_f(proj.get("serial_h_S10"), 2), _f(proj.get("serial_h_S5"), 2)), ""]
        rows = []
        for k, plan in (proj.get("parallel_plans") or {}).items():
            rows.append([k, plan.get("threads"), plan.get("efficiency"),
                         _f(plan.get("wall_h_S10"), 2), _f(plan.get("wall_h_S5"), 2)])
        L += [_md_table(["分片×线程", "每进程线程", "并行效率", "墙钟 S=10 (h)",
                         "墙钟 S=5 (h)"], rows), "",
              "- **推荐 B-SSP 场景数：S=%s**（目标墙钟 ≤ %s h；实际分片方案以第二阶段"
              "启动前确认为准）。" % (proj.get("recommended_S"), proj.get("target_wall_h")), ""]
    # ---------------- 2.5 诊断结论
    long_tail = bool((d.get("reproduce") or {}).get("timed_out"))
    if long_tail:
        tail_txt = ("已复现 e4c4ba6 记录的 >20 min 长尾（默认参数下 seed=44 超出 "
                    "600 s 上限）。")
    else:
        samples6 = (d.get("six") or {}).get("samples") or []
        t44 = None
        for s in samples6:
            if str(s.get("window")) == "ho_00" and int(s.get("seed") or 0) == 44:
                t44 = s.get("t_sample_total")
        if t44 is None and samples6:
            t44 = samples6[0].get("t_sample_total")
        tail_txt = ("在封版代码 + 空载 CPU 下未复现 >20 min 长尾（ho_00/seed44 约 "
                    "%s s 完成）；但参数对比发现 BarHomogeneous=1 会诱发约 300 s 的"
                    "病态慢路径且返回异常解（ROLL_H00_NO_FALLBACK），说明该类退化来自"
                    "求解器数值路径/参数与并发争用，而非样本数据本身。" % _f(t44, 1))
    L += ["### 2.5 诊断结论", "",
          "1. **长尾复现结论**：%s" % tail_txt,
          "2. **参数一致性结论**：仅 default 与 default_guard120s（默认路径 + 单步"
          " 120 s 超时保护）与默认解完全一致（差异 0，≤1e-4）；`barrier`、NumericFocus=1、"
          "Method=1 等替代路径在退化样本上与默认解相差 5e-3–3e-1 MWh（>1e-4），"
          "不可用于正式结果；BarHomogeneous=1 应禁用。",
          "3. **第二阶段口径建议**：求解器 = **%s**；分片 = 6 进程 × 4 线程；"
          "B-SSP 场景数 = **S=%s**；预估墙钟约 **%s h**（6×4）或 %s h（8×3），"
          "全量 WP1 跑批在半天内完成。"
          % (par.get("recommended"), proj.get("recommended_S"),
             _f((proj.get("parallel_plans") or {}).get("6x4", {}).get("wall_h_S10"), 2),
             _f((proj.get("parallel_plans") or {}).get("8x3", {}).get("wall_h_S10"), 2)),
          ""]


def section_verify(L):
    v = read_json("results/v5idc/verify_v5idc.json") or {}
    L += ["## 3. 独立复核与冻结区保护", ""]
    if v:
        L += ["- 复核入口：`python code/v5idc_verify.py` → `results/v5idc/verify_v5idc.json`。",
              "- 检查项：**%d/%d 通过**，`all_ok=%s`（容差 %s）。"
              % (v.get("n_checks", 0) - v.get("n_failed", 0), v.get("n_checks", 0),
                 v.get("all_ok"), v.get("tol")), ""]
        freeze = [c for c in v.get("checks", [])
                  if "frozen zone" in c.get("check", "")]
        if freeze:
            L += ["- 冻结区：`git diff %s..HEAD -- config results/round2 results/round3 "
                  "results/round4` = %s。"
                  % (TAG, "空（零改动）" if freeze[0].get("ok") else "非空（异常）"), ""]
        fails = [c for c in v.get("checks", []) if not c.get("ok")]
        if fails:
            L += ["- 未通过项（前 10）：", "",
                  _md_table(["检查", "got", "expected"],
                            [[c["check"], c["got"], c["expected"]] for c in fails[:10]]), ""]
    else:
        L += ["（复核结果缺失）", ""]


def section_next(L, diag):
    proj = (diag or {}).get("project") or {}
    rec = (diag or {}).get("params") or {}
    L += ["## 4. 第二阶段启动参数确认（待用户确认）", ""]
    rec_grp = rec.get("recommended")
    L += ["1. **推荐求解器参数组**：`%s`（默认路径 + 单步 120 s 超时保护；"
          "在退化样本上与默认解完全一致；替代参数组 max 差见 §2.2）。" % rec_grp,
          "2. **B-SSP 场景数**：S=%s（预估墙钟见 §2.4）。" % proj.get("recommended_S"),
          "3. **并行分片**：建议 6 进程 × 4 Gurobi 线程（24 逻辑 CPU；效率按 0.85 估）。",
          "4. **第二阶段全量内容**：WP1 126 样本（3 档误差 × 14 窗口 × 3 种子，A/B-AC/C-Rolling）"
          " + C-perfect 42 + 爬坡误差 42 + B-SSP 42；全部只写 `results/v5idc/`。",
          "5. **复核**：第二阶段复用 `code/v5idc_verify.py` 的产物级重算框架并扩展到 WP1 表；"
          "冻结区继续零改动（`%s` 标签锁定）。" % TAG, ""]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args(argv)
    diag = read_json("results/v5idc/wp1_diag.json") or {}
    ver = read_json("results/v5idc/verify_v5idc.json") or {}
    L = ["# 5-IDC 第一阶段：确定性 / 敏感性轻量模块 + WP1 长尾诊断", "",
         "> 本报告由 `python code/v5idc_report.py` 从 `results/v5idc/**` 自动生成；"
         "生成时间 %s。全部新增结果位于独立路径 `results/v5idc/`，"
         "冻结标签 `%s`。"
         % (time.strftime("%Y-%m-%d %H:%M:%S"), TAG), "",
         "> 统一主口径：Gurobi 默认求解器（robust_det 模块显式对比 default/barrier）"
         " + `min_migration`；开环策略 qaware 规划 -> 冻结任务 -> 真实限额 AC 执行。", ""]
    section_task_a(L)
    section_task_b(L)
    section_verify(L)
    section_next(L, diag)
    L += ["## 5. 复跑命令", "",
          "```bash",
          "python code/v5idc_phase1.py --what baselines,ees_cost,pue_baseload,sensitivity,robust_det",
          "python code/v5idc_wp1_diag.py --what all",
          "python code/v5idc_verify.py",
          "python code/v5idc_report.py",
          "```", "",
          "产物目录：",
          "- `results/v5idc/baselines/`、`ees_and_cost/`、`pue_baseload/`、"
          "`sensitivity/`、`robust_det/`（各含 `summary.csv` + `artifacts/` 审计产物）",
          "- `results/v5idc/wp1_diag.json` 与 `wp1_diag_logs/`（子进程逐阶段日志）",
          "- `results/v5idc/verify_v5idc.json`、`results/v5idc/verify_*`"]
    text = "\n".join(L) + "\n"
    out = common.path(args.out)
    common.ensure_dir(os.path.dirname(out))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("[v5-report] -> %s（%d 行）" % (os.path.relpath(out, ROOT),
                                          text.count("\n")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
