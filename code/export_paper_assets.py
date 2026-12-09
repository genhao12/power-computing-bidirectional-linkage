# -*- coding: utf-8 -*-
"""导出论文用 LaTeX 表格与核心数字索引。

读取:
    results/round2/round2_summary.json          （Round 2 汇总：margin / degeneracy）
    results/round2/canonical/groups.csv         （Round 2 规范六组：主/压力工况 A/B/C）
    results/round3/round3_summary.json          （Round 3 全部工作包汇总）
    results/round3/forecast_error/summary_dual_basis.csv （WP1 双口径统计）
写入:
    report/paper_tables.tex     booktabs 规范排版的主表（数字全部来自结果文件）
    report/paper_numbers.json   面向 Abstract / Highlights 的扁平化键值对

用法:
    python code/export_paper_assets.py
"""
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

OUT_TEX = "report/paper_tables.tex"
OUT_JSON = "report/paper_numbers.json"


# ----------------------------------------------------------------- 读取
def _read_json(path):
    p = common.path(path)
    if not os.path.exists(p):
        raise SystemExit("缺少输入文件: %s" % path)
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _read_csv(path, required=True):
    p = common.path(path)
    if not os.path.exists(p):
        if required:
            raise SystemExit("缺少输入文件: %s" % path)
        return None
    return pd.read_csv(p)


# ----------------------------------------------------------------- 格式化
def _f(v, nd=3, dash="--"):
    try:
        if v is None:
            return dash
        f = float(v)
        if f != f:  # NaN
            return dash
        return ("%%.%df" % nd) % f
    except (TypeError, ValueError):
        return dash


def _g(v, nd=4, dash="--"):
    try:
        f = float(v)
        if f != f:
            return dash
        return ("%%.%dg" % nd) % f
    except (TypeError, ValueError):
        return dash


def _rate_pct(row, key="curtail_rate_pct", fallback="curtail_rate"):
    if key in row and pd.notna(row[key]):
        return float(row[key])
    if fallback in row and pd.notna(row[fallback]):
        return 100.0 * float(row[fallback])
    return None


# ----------------------------------------------------------------- 数据加工
def _canonical_table(rows):
    """Round 2 规范六组：从 canonical/groups.csv 读取。"""
    out = []
    for sc in ("main", "stress"):
        for st in ("A", "B", "C"):
            r = rows[(rows["scenario"] == sc) & (rows["strategy"] == st)]
            if r.empty:
                continue
            r = r.iloc[0]
            out.append(dict(scenario=sc, strategy=st,
                            curtail=float(r["curtail_mwh"]),
                            rate=_rate_pct(r),
                            emis=float(r["emissions_tco2"]),
                            cost=float(r["cost"]),
                            rounds=int(r["rounds"]) if pd.notna(r["rounds"]) else None,
                            ac="yes" if bool(r.get("ac_pass", True)) else "no"))
    return out


def _realistic_rows(summary):
    out = []
    for r in summary.get("realistic") or []:
        if abs(float(r.get("migration_cost_usd_per_gpuh") or 0.0)) > 1e-12:
            continue
        out.append(dict(scenario=r["scenario"], strategy=r["strategy"],
                        curtail=r.get("curtail_mwh"), rate=r.get("curtail_rate_pct"),
                        emis=r.get("emissions_tco2"), cost=r.get("cost_usd"),
                        rounds=r.get("rounds"), ac=r.get("ac_ok"),
                        status=r.get("status")))
    return out


def _wp1_rows(dual):
    out = []
    for _, r in dual.iterrows():
        out.append(dict(level=str(r["nrmse_pct"]), strategy=r["strategy"],
                        n=int(r["n_samples"]), feas=float(r["rt_ac_feasible_rate_pct"]),
                        rt_inf=int(r["n_rt_infeasible"]),
                        ac_fail=int(r["n_final_ac_fail"]),
                        n_common=int(r["n_common"]),
                        mean=r.get("curtail_mean_mwh"),
                        median=r.get("curtail_median_mwh"),
                        p90=r.get("curtail_p90_mwh"),
                        max=r.get("curtail_max_mwh"),
                        cost=r.get("cost_mean_usd"),
                        emis=r.get("emissions_mean_tco2"),
                        worse=r.get("share_worse_than_c")))
    return out


def _ees_equiv(ees, strategy, target):
    """线性插值求达到目标弃电所需的总储能（MWh）；未达返回 None。"""
    rows = [r for r in (ees or [])
            if r.get("strategy") == strategy and bool(r.get("ac_ok"))]
    rows = sorted(rows, key=lambda r: float(r["ees_mwh_total"]))
    if not rows:
        return None
    xs = [float(r["ees_mwh_total"]) for r in rows]
    ys = [float(r["curtail_mwh"]) for r in rows]
    if ys[-1] > target + 1e-9:
        return None
    for i in range(1, len(xs)):
        if ys[i] <= target + 1e-9:
            if abs(ys[i] - ys[i - 1]) < 1e-12:
                return xs[i]
            return xs[i - 1] + (ys[i - 1] - target) * (xs[i] - xs[i - 1]) / (
                ys[i - 1] - ys[i])
    return xs[0]


# ----------------------------------------------------------------- LaTeX
def _tex_table(caption, label, colspec, header, body, note=None, size="\\small"):
    lines = ["\\begin{table}[t]", "\\centering", size,
             "\\caption{%s}" % caption, "\\label{%s}" % label,
             "\\begin{tabular}{%s}" % colspec, "\\toprule",
             " & ".join(header) + " \\\\", "\\midrule"]
    lines += body
    lines += ["\\bottomrule", "\\end{tabular}"]
    if note:
        lines += ["\\par\\vspace{2pt}\\footnotesize %s" % note]
    lines.append("\\end{table}")
    return "\n".join(lines)


def build_tables(round2, groups, round3, dual):
    blocks = []
    canon = _canonical_table(groups)
    real = _realistic_rows(round3)
    name = {"A": "A (fixed tasks)", "B": "B (frozen plan)", "B-Linear": "B-Linear",
            "B-AC": "B-AC aware", "C": "C (bidirectional)", "C-Rolling": "C (rolling)"}

    # ---- Table 1: 主/压力工况 + 规划保真度
    body = ["\\multicolumn{7}{l}{\\textit{Panel A: Round 2 canonical (zero base load)}} \\\\"]
    for r in canon:
        body.append("%s & %s & %s & %s & %s & %s & %s \\\\" % (
            r["scenario"], name.get(r["strategy"], r["strategy"]),
            _f(r["curtail"], 4), _f(r["rate"], 3), _f(r["emis"], 2),
            _f(r["cost"], 1), "--" if r["rounds"] is None else r["rounds"]))
    body.append("\\midrule")
    body.append("\\multicolumn{7}{l}{\\textit{Panel B: Round 3 realistic setting "
                "(base load = 25\\% of peak, migration cost = 0)}} \\\\")
    for r in real:
        body.append("%s & %s & %s & %s & %s & %s & %s \\\\" % (
            r["scenario"], name.get(r["strategy"], r["strategy"]),
            _f(r["curtail"], 4), _f(r["rate"], 3), _f(r["emis"], 2),
            _f(r["cost"], 1), "--" if r["rounds"] is None else int(r["rounds"])))
    blocks.append(_tex_table(
        "Main and stressed operating conditions with planning-fidelity comparison. "
        "Panel A reproduces the Round~2 canonical runs (no base load); Panel B is the "
        "Round~3 realistic setting. Curtailment in MWh/day, curtailment rate in \\%, "
        "emissions in tCO$_2$/day, cost in USD/day.",
        "tab:main", "llrrrrr",
        ["Scenario", "Strategy", "Curtailment", "Rate (\\%)", "Emissions", "Cost",
         "AC rounds"], body,
        note="Entries marked ``--'' were not part of that experiment; strategies "
             "without an AC-feasible dispatch are reported in the text."))

    # ---- Table 2: WP1 双口径
    wp1 = _wp1_rows(dual)
    body = []
    last = None
    for r in wp1:
        lv = r["level"] if r["level"] != "all" else "All"
        if last is not None and lv != last:
            body.append("\\midrule")
        last = lv
        lv_tex = lv if lv == "All" else ("%s\\%%" % lv)
        body.append("%s & %s & %d & %s & %d & %d & %d & %s & %s & %s \\\\" % (
            lv_tex, name.get(r["strategy"], r["strategy"]), r["n"],
            _f(r["feas"], 1), r["rt_inf"], r["ac_fail"], r["n_common"],
            _f(r["mean"], 3), _f(r["p90"], 3),
            "--" if pd.isna(r["worse"]) else _f(100.0 * float(r["worse"]), 1)))
    blocks.append(_tex_table(
        "Day-ahead forecast error: dual-basis statistics. The feasible rate counts "
        "samples with an AC-feasible real-time dispatch (both solver-infeasible and "
        "late-stage AC failures are non-feasible). The remaining columns are computed "
        "on the common feasible subset, i.e.\\ samples where all four strategies pass "
        "the full AC check.",
        "tab:wp1", "llrrrrrrrr",  # 10 columns
        ["NRMSE", "Strategy", "Samples", "RT feasible (\\%)", "Solv.\\ inf.",
         "AC fail", "Common $n$", "Curtail mean", "Curtail P90", "B$>$C (\\%)"], body,
        note="B$>$C is the share of common-subset samples in which the frozen plan "
             "curtails more than the bidirectional rolling strategy."))

    # ---- Table 3: WP2 真实化 + 储能等效
    costs = sorted({float(r["migration_cost_usd_per_gpuh"])
                    for r in (round3.get("realistic") or [])})
    strategies = ["A", "B-Linear", "B-AC", "C"]
    body = []
    for mc in costs:
        cells = []
        for st in strategies:
            row = [r for r in (round3.get("realistic") or [])
                   if r["scenario"] == "main" and float(r["migration_cost_usd_per_gpuh"]) == mc
                   and r["strategy"] == st]
            cells.append(_f(row[0]["curtail_mwh"], 3) if row else "--")
        body.append("%s & %s \\\\" % (_f(mc, 3), " & ".join(cells)))
    c_ref = [r for r in (round3.get("ees") or [])
             if r["strategy"] == "C" and float(r["ees_mwh_total"]) == 0.0]
    target = float(c_ref[0]["curtail_mwh"]) if c_ref else 0.0
    eq_a = _ees_equiv(round3.get("ees"), "A+EES", target)
    eq_b = _ees_equiv(round3.get("ees"), "B-Linear+EES", target)
    body.append("\\midrule")
    body.append("\\multicolumn{5}{l}{\\textit{Storage equivalent of bidirectional "
                "coupling (main scenario)}} \\\\")
    body.append("\\multicolumn{2}{l}{Curtailment of C without storage: %s MWh/day} & "
                "\\multicolumn{3}{r}{} \\\\" % _f(target, 3))
    body.append("\\multicolumn{2}{l}{Storage needed by A to match C: %s MWh} & "
                "\\multicolumn{3}{r}{} \\\\" % ("--" if eq_a is None else _f(eq_a, 0)))
    body.append("\\multicolumn{2}{l}{Storage needed by B-Linear to match C: %s MWh} & "
                "\\multicolumn{3}{r}{} \\\\" % ("--" if eq_b is None else _f(eq_b, 0)))
    blocks.append(_tex_table(
        "Realistic data-centre model: sensitivity to the cross-site migration cost "
        "(MWh/day curtailment, main condition) and the storage capacity that makes a "
        "frozen-plan strategy match the bidirectional coupling.",
        "tab:wp2", "lrrrr",
        ["Migration cost (USD/GPU$\\cdot$h)", "A", "B-Linear", "B-AC", "C"], body))

    # ---- Table 4: WP4 外部基线 + IEEE 118
    body = []
    base = round3.get("baselines") or []
    for r in base:
        body.append("%s & %s & %s & %s & %s & %s & %s & -- \\\\" % (
            r["scenario"], r["strategy"], _f(r["curtail_mwh"], 3),
            _f(r["curtail_rate_pct"], 3), _f(r["emissions_tco2"], 2),
            _f(r["cost_usd"], 1), "yes" if bool(r["ac_ok"]) else "no"))
    body.append("\\midrule")
    body.append("\\multicolumn{8}{l}{\\textit{IEEE 118-bus scale-up}} \\\\")
    for r in (round3.get("case118") or []):
        body.append("%s & %s & %s & %s & %s & %s & %s & %s \\\\" % (
            r["scenario"], name.get(r["strategy"], r["strategy"]),
            _f(r["curtail_mwh"], 3), _f(r["curtail_rate_pct"], 3),
            _f(r["emissions_tco2"], 2), _f(r["cost_usd"], 1),
            "yes" if bool(r["ac_ok"]) else "no", _f(r.get("avg_solve_s"), 2)))
    blocks.append(_tex_table(
        "External one-way baselines (time-of-use price and carbon-intensity signals) "
        "and the IEEE 118-bus scale-up. The last column is the mean wall-clock time per "
        "AC-feedback round in seconds.",
        "tab:wp4", "llrrrrrr",
        ["Condition", "Strategy", "Curtailment", "Rate (\\%)", "Emissions", "Cost",
         "AC", "Time (s)"], body,
        note="Baselines are evaluated under the same realistic setting; a missing "
             "AC-feasible dispatch is marked ``no''."))
    return blocks


def build_numbers(round2, groups, round3, dual):
    nums = {}
    canon = {(r["scenario"], r["strategy"]): r for r in _canonical_table(groups)}
    for (sc, st), r in canon.items():
        nums["round2_%s_%s_curtail_mwh" % (sc, st)] = round(r["curtail"], 4)
        nums["round2_%s_%s_emissions_tco2" % (sc, st)] = round(r["emis"], 4)
        nums["round2_%s_%s_cost_usd" % (sc, st)] = round(r["cost"], 2)

    for r in _realistic_rows(round3):
        key = "round3_realistic_%s_%s" % (r["scenario"], r["strategy"].lower().replace("-", "_"))
        if r["curtail"] is not None:
            nums[key + "_curtail_mwh"] = round(float(r["curtail"]), 4)
        if r["cost"] is not None:
            nums[key + "_cost_usd"] = round(float(r["cost"]), 2)

    wp1 = _wp1_rows(dual)
    for r in wp1:
        tag = "wp1_%s_%s" % ("all" if r["level"] == "all" else ("nrmse%s" % r["level"]),
                             r["strategy"].lower().replace("-", "_"))
        nums[tag + "_rt_ac_feasible_rate_pct"] = r["feas"]
        nums[tag + "_n_samples"] = r["n"]
        nums[tag + "_n_rt_infeasible"] = r["rt_inf"]
        if r["mean"] is not None:
            nums[tag + "_common_curtail_mean_mwh"] = round(float(r["mean"]), 4)
        if r["p90"] is not None:
            nums[tag + "_common_curtail_p90_mwh"] = round(float(r["p90"]), 4)
        if not pd.isna(r["worse"]):
            nums[tag + "_share_worse_than_c"] = round(float(r["worse"]), 4)

    c_ref = [r for r in (round3.get("ees") or [])
             if r["strategy"] == "C" and float(r["ees_mwh_total"]) == 0.0]
    target = float(c_ref[0]["curtail_mwh"]) if c_ref else 0.0
    eq_a = _ees_equiv(round3.get("ees"), "A+EES", target)
    eq_b = _ees_equiv(round3.get("ees"), "B-Linear+EES", target)
    nums["wp2_c_curtail_no_storage_mwh"] = round(target, 4)
    nums["wp2_storage_equivalent_a_mwh"] = None if eq_a is None else round(eq_a, 1)
    nums["wp2_storage_equivalent_b_linear_mwh"] = None if eq_b is None else round(eq_b, 1)

    for r in (round3.get("baselines") or []):
        tag = "wp4_%s_%s" % (r["scenario"], r["strategy"].lower().replace("-", "_"))
        if r["curtail_mwh"] is not None:
            nums[tag + "_curtail_mwh"] = round(float(r["curtail_mwh"]), 4)
    for r in (round3.get("case118") or []):
        tag = "wp4_case118_%s_%s" % (r["scenario"],
                                     r["strategy"].lower().replace("-", "_"))
        if r["curtail_mwh"] is not None:
            nums[tag + "_curtail_mwh"] = round(float(r["curtail_mwh"]), 4)
        if r.get("avg_solve_s") is not None:
            nums[tag + "_mean_solve_s"] = round(float(r["avg_solve_s"]), 3)
        if r.get("rounds") is not None:
            nums[tag + "_rounds"] = int(r["rounds"])

    # 结论型指标
    if ("main", "A") in canon and ("main", "C") in canon:
        a = canon[("main", "A")]["curtail"]
        c = canon[("main", "C")]["curtail"]
        nums["headline_curtail_reduction_main_pct"] = round(100.0 * (a - c) / a, 2)
    if ("stress", "A") in canon and ("stress", "C") in canon:
        a = canon[("stress", "A")]["curtail"]
        c = canon[("stress", "C")]["curtail"]
        nums["headline_curtail_reduction_stress_pct"] = round(100.0 * (a - c) / a, 2)
    return nums


def main():
    round2 = _read_json("results/round2/round2_summary.json")
    groups = _read_csv("results/round2/canonical/groups.csv")
    round3 = _read_json("results/round3/round3_summary.json")
    dual = _read_csv("results/round3/forecast_error/summary_dual_basis.csv")

    tex = ["% Auto-generated by code/export_paper_assets.py -- do not edit by hand.",
           "% Sources: results/round2/round2_summary.json, "
           "results/round2/canonical/groups.csv,",
           "%          results/round3/round3_summary.json, "
           "results/round3/forecast_error/summary_dual_basis.csv",
           "% Requires: \\usepackage{booktabs}", ""]
    tex += build_tables(round2, groups, round3, dual)
    tex.append("")
    tex_path = common.path(OUT_TEX)
    common.ensure_dir(os.path.dirname(tex_path))
    with open(tex_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(tex))

    numbers = build_numbers(round2, groups, round3, dual)
    json_path = common.path(OUT_JSON)
    common.dump_json(dict(created=common.now_iso() if hasattr(common, "now_iso") else None,
                          sources=dict(round2="results/round2/round2_summary.json",
                                       round2_canonical="results/round2/canonical/groups.csv",
                                       round3="results/round3/round3_summary.json",
                                       wp1_dual="results/round3/forecast_error/summary_dual_basis.csv"),
                          numbers=numbers), json_path)
    print("[export] %s（%d 个表）" % (common.relpath(tex_path), len(tex) and 4))
    print("[export] %s（%d 个指标）" % (common.relpath(json_path), len(numbers)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
