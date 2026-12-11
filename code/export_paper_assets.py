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

import numpy as np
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


def _tex_p(p, dash="--"):
    """LaTeX 科学计数法 p 值。"""
    try:
        v = float(p)
    except (TypeError, ValueError):
        return dash
    if v != v:
        return dash
    if v < 1e-3:
        exp = int(np.floor(np.log10(max(v, 1e-300))))
        man = v / (10.0 ** exp)
        return "$%.1f\\times10^{%d}$" % (man, exp)
    return "%.3f" % v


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


def build_tables(round2, groups, round3, dual, round4=None):
    round4 = round4 or {}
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
    # ---- Table 5: 信息×灵活性分解（完美预测 Oracle）
    dec = round3.get("wp1_decomposition") or []
    if dec:
        label = {"curtail_mwh": "Curtailment (MWh)", "cost_usd": "Cost (USD)",
                 "emissions_tco2": "Emissions (tCO$_2$)"}
        body = []
        last = None
        for r in dec:
            lv = str(r["nrmse_pct"])
            if last is not None and lv != last:
                body.append("\\midrule")
            last = lv
            body.append("%s & %s & %s & %s & %s & %s & %s & %s & %s \\\\" % (
                lv + "\\%" if lv != "all" else "All",
                label.get(r["metric"], r["metric"]),
                _f(r.get("A_err"), 2), _f(r.get("C_perfect"), 2),
                _f(r.get("C_err"), 2), _f(r.get("B_err"), 2),
                _f(r.get("evpi"), 2), _f(r.get("frozen"), 2), _f(r.get("total"), 2)))
        blocks.append(_tex_table(
            "Information versus flexibility decomposition under perfect information "
            "(C-perfect oracle). EVPI is $C_{\\mathrm{err}}-C_{\\mathrm{perfect}}$ and "
            "the frozen-plan cost is $B_{\\mathrm{err}}-C_{\\mathrm{err}}$; both are "
            "reported per forecast-error level and metric.",
            "tab:oracle", "llrrrrrrr",
            ["NRMSE", "Metric", "A", "$C_{\\mathrm{perf}}$", "$C_{\\mathrm{err}}$",
             "$B_{\\mathrm{err}}$", "EVPI", "Frozen", "Total"], body,
            note="Perfect information makes the frozen and rolling strategies coincide, "
                 "so C-perfect is also the B-perfect bound."))

    # ---- Table 6: WP1 配对显著性
    stats = round3.get("wp1_stats") or []
    if stats:
        sel = [r for r in stats if r.get("metric") == "curtail_mwh"
               and r.get("kind") == "paired_diff"]
        items = ["B-AC_minus_C-Rolling", "B-Linear_minus_C-Rolling",
                 "C-Rolling_minus_C_perfect"]
        name_items = {"B-AC_minus_C-Rolling": "$B_{\\mathrm{AC}}-C$",
                      "B-Linear_minus_C-Rolling": "$B_{\\mathrm{lin}}-C$",
                      "C-Rolling_minus_C_perfect": "$C-C_{\\mathrm{perf}}$"}
        levels = ["5", "10", "15", "all"]
        body = []
        for it in items:
            cells = []
            for lv in levels:
                g = [r for r in sel if str(r["nrmse_pct"]) == lv and r["item"] == it]
                if not g:
                    cells.append("--")
                    continue
                r = g[0]
                cells.append("%s [%s, %s] (p=%s)" % (
                    _f(r.get("mean"), 2), _f(r.get("ci_lo"), 2),
                    _f(r.get("ci_hi"), 2),
                    _g(r.get("p_two"), 2) if r.get("p_two") is not None else "--"))
            body.append("%s & %s \\\\" % (name_items.get(it, it), " & ".join(cells)))
        blocks.append(_tex_table(
            "Paired bootstrap 95\\% confidence intervals and two-sided Wilcoxon "
            "signed-rank $p$-values for curtailment differences (MWh/day), "
            "paired by hold-out window and seed.",
            "tab:wp1stats", "l" + "p{0.22\\textwidth}" * 4,
            ["Comparison", "5\\%", "10\\%", "15\\%", "All"], body,
            size="\\footnotesize",
            note="10{,}000 bootstrap resamples with a fixed seed; paired differences "
                 "use the common feasible set."))
    # ---- Table 7: Round 2 B-AC 口径统一
    r2b = round3.get("r2_bac_unified") or []
    if r2b:
        body = []
        for r in r2b:
            body.append("%s & %s & %s & %s & %s & %s \\\\" % (
                r["scenario"], _f(r.get("old_bac_curtail_mwh"), 4),
                _f(r.get("new_bac_curtail_mwh"), 4), _f(r.get("delta_mwh"), 4),
                int(r["rounds"]) if r.get("rounds") is not None else "--",
                "yes" if r.get("ac_ok") else "no"))
        blocks.append(_tex_table(
            "B-AC execution semantics across rounds. The legacy Round-2 semantics "
            "applied the AC-aware derating to both planning and execution; the unified "
            "Round-3 semantics plans with the derating and executes against true limits. "
            "Frozen Round-2 artefacts are unchanged.",
            "tab:r2bac", "lrrrrr",
            ["Condition", "Legacy (MWh)", "Unified (MWh)", "Delta (MWh)", "Rounds",
             "AC"], body))

    # ---- Table 8: 共享限额统一协议
    shl = round3.get("shared_limit") or []
    if shl:
        body = []
        for grid in ("ieee14", "ieee118"):
            for sc in ("main", "stress"):
                sub = [r for r in shl if r.get("grid") == grid
                       and r.get("scenario") == sc]
                if not sub:
                    continue
                vals = {r["strategy"]: r for r in sub}
                mon = ("yes" if float(vals["C"]["curtail_mwh"])
                       <= float(vals["A"]["curtail_mwh"]) + 1e-6 else "no")
                body.append("%s & %s & %s & %s & %s & %s & %s & %s \\\\" % (
                    grid, sc, int(vals["A"]["rounds"]),
                    _f(vals["A"]["curtail_mwh"]), _f(vals["B-Linear"]["curtail_mwh"]),
                    _f(vals["B-AC"]["curtail_mwh"]), _f(vals["C"]["curtail_mwh"]), mon))
        blocks.append(_tex_table(
            "Common-limit protocol: all four strategies operate under the same "
            "tightened branch-rating vector (union of violations per round). Under "
            "identical information the rolling strategy weakly dominates the "
            "fixed-task strategy in curtailment ($C\\leq A$).",
            "tab:shared", "llrrrrrr",
            ["Grid", "Condition", "Rounds", "A", "B-Linear", "B-AC", "C",
             "$C\\leq A$"], body))
    # ---- Table 9/10: 稳健性（tie-break × solver）
    rw2 = round3.get("robust_wp2_summary") or []
    if rw2:
        body = ["%s & %s & %s & %s & [%s, %s] & %s \\\\" % (
            r["scenario"], r["strategy"], _f(r.get("primary")), _f(r.get("median")),
            _f(r.get("vmin")), _f(r.get("vmax")), _f(r.get("range_pct"), 1))
            for r in rw2]
        blocks.append(_tex_table(
            "Robustness of the deterministic scenarios to tie-breaking and solver "
            "settings (3 tie-break rules $\\times$ 2 solver configurations). The paper's "
            "primary setting is \\texttt{min\\_migration}; the interval spans the six "
            "combinations.",
            "tab:robustwp2", "llrrrr",
            ["Condition", "Strategy", "Primary (MWh)", "Median (MWh)",
             "[Min, Max] (MWh)", "Range/mean (\\%)"], body))
    rw1 = round3.get("robust_wp1_summary") or []
    if rw1:
        body = ["%s & %s & %s & %s & %s & %s & %s & %s & %s & %s \\\\" % (
            r["solver"], r["tie_break"], _f(r.get("bac_mean")), _f(r.get("c_mean")),
            _f(r.get("diff_mean")), _f(r.get("share_bac_worse"), 3),
            "%d/%d" % (int(r.get("bac_ac_fail", 0)), int(r.get("n_samples", 42))),
            "%d/%d" % (int(r.get("c_ac_fail", 0)), int(r.get("n_samples", 42))),
            _g(r.get("p_two"), 2) if r.get("p_two") is not None else "--",
            int(r.get("n_nonzero") or 0)) for r in rw1]
        blocks.append(_tex_table(
            "Robustness of the WP1 result on the 10\\% NRMSE subset (42 paired "
            "samples): B-AC minus C curtailment under six solver/tie-break "
            "configurations. The gap is significant only under the declared "
            "\\texttt{min\\_migration} rule; under other tie-break rules it is "
            "statistically indistinguishable from zero or reverses sign. The two "
            "count columns report AC-infeasible samples: the feasibility advantage "
            "does not belong to C.",
            "tab:robustwp1", "llrrrrrrrr",
            ["Solver", "Tie-break", "$B_{AC}$ (MWh)", "C (MWh)", "Paired diff",
             "Share $B>C$", "$B_{AC}$ infeas.", "C infeas.", "$p$", "$n_{\\neq 0}$"],
            body, size="\\footnotesize"))
    # ---- Table 11: IEEE 118 高比例风光变体（独立登记）
    hre = round3.get("case118_highRE") or {}
    hr_meta = hre.get("meta") or {}
    hr_rows = hre.get("summary") or []
    hr_shared = hre.get("shared") or []
    if hr_meta and hr_rows:
        body = []
        body.append("\\multicolumn{5}{l}{\\textit{Panel A: availability scaling scan "
                    "(A group, no caps)}} \\\\")
        for r in hr_meta.get("scan", []):
            body.append("$\\times$%.2f & %s & %s & %s & %s \\\\" % (
                float(r["scale"]), _f(r["avail_mwh"], 0),
                _f(r["a0_curtail_mwh"], 1),
                _f(r["a0_curtail_rate_pct"], 2) + "\\%", int(r.get("a0_rounds") or 0)))
        body.append("\\midrule")
        body.append("\\multicolumn{5}{l}{\\textit{Panel B: four strategies at the "
                    "selected scale ($\\times$%.2f)}} \\\\" % float(hr_meta["scale"]))
        for r in hr_rows:
            body.append("%s & %s & %s & %s & %s \\\\" % (
                r["strategy"], _f(r.get("curtail_mwh"), 2),
                _f(r.get("curtail_rate_pct"), 3), int(r.get("rounds") or 0),
                "yes" if r.get("ac_ok") else "no"))
        if hr_shared:
            body.append("\\midrule")
            body.append("\\multicolumn{5}{l}{\\textit{Panel C: common-limit "
                        "cross-check}} \\\\")
            for r in hr_shared:
                body.append("%s & %s & %s & %s & %s \\\\" % (
                    r["strategy"], _f(r.get("curtail_mwh"), 2),
                    _f(r.get("curtail_rate_pct"), 3), int(r.get("rounds") or 0),
                    "yes" if r.get("ac_ok") else "no"))
        blocks.append(_tex_table(
            "Registered high-renewable variant of the IEEE 118-bus case ($\\times$%.2f "
            "wind/PV capacity, %.0f + %.0f MW). The native 118 main/stress tables are "
            "unchanged. At this penetration the four strategies collapse to the same "
            "curtailment, i.e.\\ the spill is set by the export corridor rather than by "
            "computing-load flexibility." % (
                float(hr_meta["scale"]), float(hr_meta["wind_capacity_mw"]),
                float(hr_meta["pv_capacity_mw"])),
            "tab:case118highre", "lrrrr",
            ["Case", "Curtailment (MWh)", "Rate (\\%)", "Rounds", "AC"], body,
            size="\\footnotesize"))
    # ---- Table 12: IEEE 14 节点 5-IDC 空间站点扩展（独立登记）
    c5 = round3.get("case14_5idc") or {}
    c5_reg = c5.get("registration") or {}
    c5_rows = c5.get("summary") or []
    c5_sh = c5.get("shared") or []
    real3 = {(r["scenario"], r["strategy"]): r
             for r in (round3.get("realistic") or [])
             if float(r.get("migration_cost_usd_per_gpuh", -1)) == 0.0}
    if c5_rows and c5_reg:
        asg = c5_reg.get("assignment") or {}
        tot = c5_reg.get("totals") or {}
        sh5 = {(r["scenario"], r["strategy"]): r for r in c5_sh}
        body = []
        for r in c5_rows:
            st, sc = r["strategy"], r["scenario"]
            r3 = real3.get((sc, st))
            cur3 = None if r3 is None else r3.get("curtail_mwh")
            d = (float(r["curtail_mwh"]) - float(cur3)
                 if cur3 is not None and r.get("curtail_mwh") is not None
                 and not pd.isna(cur3) else None)
            srow = sh5.get((sc, st)) or {}
            body.append("%s & %s & %s & %s & %s & %s & %d & %s \\\\" % (
                sc, name.get(st, st), _f(cur3, 3), _f(r.get("curtail_mwh"), 3),
                _f(d, 3), _f(srow.get("curtail_mwh"), 4),
                int(r.get("rounds") or 0), "yes" if r.get("ac_ok") else "no"))
        blocks.append(_tex_table(
            "Registered 5-IDC spatial-site-expansion variant of the IEEE 14-bus case. "
            "The job set (600 jobs, 663{,}040 GPU$\\cdot$h) is identical to the 3-IDC "
            "realistic setting; only the site assignment is redistributed to "
            "$[8,3,9,4,14]$ with a fixed calibrated seed (%s), preserving total capacity "
            "(%.1f GPU$\\cdot$h) and the 25\\%% static base-load total. The 3-IDC column "
            "repeats the realistic setting of Table~\\ref{tab:main}; the common-limit "
            "column is the shared tightened-rating cross-check. $C\\leq A$ holds in both "
            "conditions, but at the weak terminal bus the bidirectional strategy retains "
            "a non-zero stressed-condition residual." % (
                asg.get("seed"), float(tot.get("capacity_sum_gpuh") or 0.0)),
            "tab:case14_5idc", "llrrrrrr",
            ["Condition", "Strategy", "3-IDC (MWh)", "5-IDC (MWh)", "$\\Delta$ (MWh)",
             "5-IDC common-limit (MWh)", "Rounds", "AC"], body, size="\\footnotesize"))
    # ==================== Round 4：严密性强化包（独立表格） ====================
    r4 = round4 or {}
    # ---- Table 13: N-1 安全扫描
    n1 = r4.get("n1") or {}
    n1_rows = n1.get("rows") or []
    if n1_rows:
        grid_name = {"ieee14_3idc": "3-IDC", "ieee14_5idc": "5-IDC"}
        body = ["%s & %s & %s & %s & %s & %s & %s & %s \\\\" % (
            grid_name.get(r["grid"], r["grid"]), r["scenario"],
            name.get(r["strategy"], r["strategy"]),
            _f(r["conv_rate_pct"], 2), _f(r["over100_pct"], 2),
            _f(r["over110_pct"], 2), _f(r["voltage_viol_pct"], 2),
            _f(r["worst_loading"], 4)) for r in n1_rows]
        blocks.append(_tex_table(
            "N-1 AC static-security screening of the final 24-h dispatches "
            "(3-IDC and 5-IDC, main/stress, four strategies). Each in-service "
            "non-radial branch is outaged per hour and the AC power flow is re-solved. "
            "The radial branch 7--8 (which islands bus~8) is excluded by construction. "
            "``$>100\\%$''/``$>110\\%$'' are the shares of N-1 cases with any branch "
            "loading above the threshold; ``V'' counts voltage violations outside "
            "0.90--1.10~pu. All N-1 flows converge; the network has no N-1 thermal "
            "margin under the calibrated ratings, independently of the task strategy.",
            "tab:r4n1", "llrrrrrr",
            ["Grid", "Condition", "Strategy", "Conv. (\\%)", "$>100\\%$",
             "$>110\\%$", "V viol. (\\%)", "Worst loading"], body,
            size="\\footnotesize"))
    # ---- Table 14: 动态 PUE + 基础负荷扫描
    pue = r4.get("pue") or {}
    if pue:
        b = {(r["scenario"], r["strategy"]): r for r in (pue.get("baseline") or [])}
        q = {(r["scenario"], r["strategy"]): r for r in (pue.get("pue_rows") or [])}
        body = []
        body.append("\\multicolumn{5}{l}{\\textit{Panel A: dynamic PUE(t), "
                    "mean = 1.25, range [1.15, 1.38] (main condition)}} \\\\")
        for st in ("A", "B-Linear", "B-AC", "C"):
            bb, qq = b.get(("main", st)) or {}, q.get(("main", st)) or {}
            d = (float(qq.get("curtail_mwh")) - float(bb.get("curtail_mwh"))
                 if bb.get("curtail_mwh") is not None
                 and qq.get("curtail_mwh") is not None else None)
            body.append("%s & %s & %s & %s & %s \\\\" % (
                name.get(st, st), _f(bb.get("curtail_mwh"), 4),
                _f(qq.get("curtail_mwh"), 4), _f(d, 4),
                "yes" if qq.get("ac_ok") else "no"))
        body.append("\\midrule")
        body.append("\\multicolumn{5}{l}{\\textit{Panel B: static base-load share "
                    "sweep, main-condition curtailment (MWh)}} \\\\")
        rows = pue.get("base_scan_rows") or []
        for ratio in (0.15, 0.25, 0.35):
            cells = []
            for st in ("A", "B-Linear", "B-AC", "C"):
                rr = [x for x in rows if x["scenario"] == "main"
                      and x["strategy"] == st
                      and abs(float(x["base_load_ratio"]) - ratio) < 1e-9]
                cells.append(_f(rr[0]["curtail_mwh"], 3) if rr else "--")
            body.append("%d\\%% & %s \\\\" % (int(round(ratio * 100)),
                                              " & ".join(cells)))
        blocks.append(_tex_table(
            "Data-centre physical realism. Panel A replaces the static PUE of 1.25 "
            "by a temperature-driven diurnal PUE(t) with exactly the same daily mean "
            "(IT energy unchanged), which re-orders B-Linear and B-AC but leaves the "
            "qualitative ranking and AC feasibility of the main condition unchanged. "
            "Panel B sweeps the static base-load share (15/25/35\\% of the fixed-plan "
            "peak); curtailment decreases monotonically with the load share.",
            "tab:r4pue", "lrrrrr",
            ["Strategy", "B0 (MWh)", "PUE(t) (MWh)", "$\\Delta$ (MWh)", "AC"], body,
            size="\\footnotesize"))
    # ---- Table 15: MEF 碳基线
    mef_meta = pue.get("mef_meta") or {}
    if mef_meta:
        rows = pue.get("mef_rows") or []
        body = []
        for r in rows:
            body.append("%s & %s & %s & %s & %s & %s & %s \\\\" % (
                r["scenario"], r["strategy"], _f(r.get("da_curtail_mwh"), 4),
                _f(r.get("curtail_mwh"), 4), _f(r.get("emissions_tco2"), 2),
                _f(r.get("cost_usd"), 1), "yes" if r.get("ac_ok") else "no"))
        dig = ((pue.get("mef_diagnostics") or {}).get("diagnostics") or {})
        try:
            pk = dig["main"]["B-Carbon-MEF"]["max_hourly_mw"]
            pk2 = dig["main"]["B-Carbon-avg"]["max_hourly_mw"]
            pk_txt = ("%.1f vs %.1f MW" % (float(pk), float(pk2)))
        except Exception:  # noqa: BLE001
            pk_txt = "--"
        blocks.append(_tex_table(
            "Marginal-emission-factor (MEF) open-loop baseline. MEF(t) is obtained by "
            "load-perturbation network-constrained economic dispatch on the A-group "
            "execution point (per-site $+1$~MW, load-weighted into an hourly scalar; "
            "mean %.3f vs average carbon intensity %.3f t/MWh). Both carbon baselines "
            "use the unified open-loop semantics (qaware plan, frozen tasks, true-limit "
            "AC execution). The MEF plan concentrates computing load into low-MEF hours "
            "(hourly peak %s) and becomes AC-infeasible under the true limits, whereas "
            "the average-intensity baseline stays feasible --- a safety caveat for "
            "marginal-signal-only carbon coordination."
            % (float((mef_meta.get("main") or {}).get("mef_mean") or 0.0),
               float((mef_meta.get("main") or {}).get("avg_ci_mean") or 0.0), pk_txt),
            "tab:r4mef", "llrrrrr",
            ["Condition", "Strategy", "DA curtail (MWh)", "RT curtail (MWh)",
             "Emissions (t)", "Cost (USD)", "AC"], body, size="\\footnotesize"))
    # ---- Table 16: 非高斯误差
    ramp = r4.get("ramp") or {}
    if ramp:
        st = ramp.get("stats") or {}
        body = []
        for s in ("A", "B-AC", "C-Rolling"):
            x = st.get(s) or {}
            body.append("%s & %s & %s & %s & %s & -- & %s \\\\" % (
                name.get(s, s), x.get("n_feasible"), _f(x.get("mean")),
                _f(x.get("median")), _f(x.get("iqr")), x.get("n_ac_fail")))
        body.append("\\midrule")
        pj = ramp.get("paired") or {}
        for label, key in (("$B_{AC}-C$", "bac_minus_c"),
                           ("$B_{AC}-A$", "bac_minus_a"),
                           ("$C-A$", "c_minus_a")):
            d = pj.get(key) or {}
            body.append("%s & %s & %s & %s & %s & [%s, %s] ($p=%s$) & -- \\\\" % (
                label, d.get("n"), _f(d.get("mean")), _f(d.get("median")),
                _f(d.get("iqr")), _f(d.get("ci_lo")), _f(d.get("ci_hi")),
                _tex_p(d.get("p_two"))))
        ref = ramp.get("gaussian_reference") or {}
        ref_note = ""
        if ref:
            ref_note = (" The Gaussian AR(1) reference (same 42 samples, same solver "
                        "semantics) gives $B_{AC}-C=%s$~MWh, i.e. the same sign and "
                        "order of magnitude." % _f((ref.get("diff_bac_c") or {}).get("mean")))
        blocks.append(_tex_table(
            "Non-Gaussian forecast-error robustness on the 42-sample WP1 subset "
            "(14 windows $\\times$ 3 seeds, exactly 10\\% NRMSE). The error model "
            "combines a heavy-tailed Student-$t$ AR(1) driver (df = 4) with a "
            "ramp-phase lag (systematic under-shoot on |$\\Delta$cf| $\\geq$ 0.05). "
            "Estimates are means over AC-feasible samples; the paired rows report "
            "bootstrap 95\\% CIs (10{,}000 resamples) and two-sided Wilcoxon p-values."
            + ref_note,
            "tab:r4ramp", "lrrrrrr",
            ["Strategy", "Feasible $n$", "Mean (MWh)", "Median (MWh)", "IQR (MWh)",
             "95\\% CI / $p$", "AC fails"], body, size="\\footnotesize"))
    # ---- Table 17: B-SSP
    ssp = r4.get("ssp") or {}
    if ssp:
        st = ssp.get("stats") or {}
        body = []
        for s in ("A", "B-AC", "C-Rolling", "B-SSP"):
            x = st.get(s) or {}
            body.append("%s & %s & %s & %s & %s & -- & %s \\\\" % (
                name.get(s, s), x.get("n_feasible"), _f(x.get("mean")),
                _f(x.get("median")), _f(x.get("iqr")), x.get("n_ac_fail")))
        body.append("\\midrule")
        for label, key in (("$B_{SSP}-B_{AC}$", "B-SSP_minus_B-AC"),
                           ("$B_{SSP}-C$", "B-SSP_minus_C-Rolling"),
                           ("$B_{AC}-C$", "B-AC_minus_C-Rolling")):
            d = (ssp.get("paired") or {}).get(key) or {}
            body.append("%s & %s & %s & %s & %s & [%s, %s] ($p=%s$) & -- \\\\" % (
                label, d.get("n"), _f(d.get("mean")), _f(d.get("median")),
                _f(d.get("iqr")), _f(d.get("ci_lo")), _f(d.get("ci_hi")),
                _tex_p(d.get("p_two"))))
        blocks.append(_tex_table(
            "Two-stage stochastic-programming open-loop baseline $B_{SSP}$ on the "
            "42-sample 10\\%% NRMSE subset. Stage~1 optimises a scenario-shared frozen "
            "compute schedule under qaware limits (min-migration tie-break); stage~2 "
            "optimises conventional generation and curtailment per scenario. "
            "S = %s independent AR(1) scenarios are generated with fixed seeds "
            "(9000+s) independent of the realised availability. The frozen stage-1 "
            "schedule is then executed under the true realisation with the true-limit "
            "AC loop. Paired rows: bootstrap 95\\%% CI and two-sided Wilcoxon p."
            % ((ssp.get("model") or {}).get("S")),
            "tab:r4ssp", "lrrrrrr",
            ["Strategy", "Feasible $n$", "Mean (MWh)", "Median (MWh)", "IQR (MWh)",
             "95\\% CI / $p$", "AC fails"], body, size="\\footnotesize"))
    return blocks


def build_numbers(round2, groups, round3, dual, round4=None):
    round4 = round4 or {}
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
    # 信息×灵活性分解与配对统计
    for r in (round3.get("wp1_decomposition") or []):
        if str(r.get("nrmse_pct")) == "all" or True:
            tag = "wp1_%s_%s" % (("nrmse%s" % str(r["nrmse_pct"]))
                                 if str(r["nrmse_pct"]) != "all" else "all",
                                 {"curtail_mwh": "curtail", "cost_usd": "cost",
                                  "emissions_tco2": "emissions"}.get(r["metric"],
                                                                    r["metric"]))
            for key in ("A_err", "C_perfect", "C_err", "B_err", "evpi", "frozen",
                        "total"):
                nums[tag + "_" + key] = (None if r.get(key) is None
                                         else round(float(r[key]), 4))
    for r in (round3.get("wp1_stats") or []):
        if r.get("kind") != "paired_diff" or r.get("metric") != "curtail_mwh":
            continue
        tag = "wp1_%s_%s" % (("nrmse%s" % str(r["nrmse_pct"]))
                             if str(r["nrmse_pct"]) != "all" else "all",
                             r["item"].lower().replace("-", "_"))
        for key in ("mean", "ci_lo", "ci_hi", "median", "iqr", "p95", "p_two",
                    "p_greater", "zero_share"):
            if r.get(key) is not None:
                nums[tag + "_" + key] = (round(float(r[key]), 6)
                                         if key.startswith("p_") else round(float(r[key]), 4))
        if r.get("n_nonzero") is not None:
            nums[tag + "_n_nonzero"] = int(r["n_nonzero"])
    for r in (round3.get("wp1_oracle") or []):
        if r.get("basis") == "perfect_foresight":
            nums.setdefault("wp1_c_perfect_mean_curtail_mwh", None)
    for r in (round3.get("r2_bac_unified") or []):
        nums["r2_bac_%s_legacy_mwh" % r["scenario"]] = r.get("old_bac_curtail_mwh")
        nums["r2_bac_%s_unified_mwh" % r["scenario"]] = r.get("new_bac_curtail_mwh")
        nums["r2_bac_%s_delta_mwh" % r["scenario"]] = r.get("delta_mwh")
    for r in (round3.get("shared_limit") or []):
        tag = "shared_%s_%s_%s" % (r.get("grid"), r.get("scenario"),
                                   r["strategy"].lower().replace("-", "_"))
        nums[tag + "_curtail_mwh"] = r.get("curtail_mwh")
    orc2 = [r for r in (round3.get("wp1_oracle") or [])
            if r.get("basis") == "perfect_foresight"]
    if orc2:
        nums["wp1_c_perfect_mean_curtail_mwh"] = round(
            float(sum(float(r["curtail_mwh"]) for r in orc2) / len(orc2)), 4)
    for r in (round3.get("robust_wp2_summary") or []):
        tag = "robust_wp2_%s_%s" % (r["scenario"],
                                    r["strategy"].lower().replace("-", "_"))
        nums[tag + "_primary_mwh"] = r.get("primary")
        nums[tag + "_min_mwh"] = r.get("vmin")
        nums[tag + "_max_mwh"] = r.get("vmax")
    for r in (round3.get("robust_wp1_summary") or []):
        tag = "robust_wp1_%s_%s" % (r["solver"], r["tie_break"])
        nums[tag + "_diff_mean_mwh"] = r.get("diff_mean")
        nums[tag + "_share_bac_worse"] = r.get("share_bac_worse")
    hr = round3.get("case118_highRE") or {}
    if hr.get("meta"):
        m = hr["meta"]
        nums["case118_highre_scale"] = m.get("scale")
        nums["case118_highre_wind_mw"] = m.get("wind_capacity_mw")
        nums["case118_highre_pv_mw"] = m.get("pv_capacity_mw")
        nums["case118_highre_avail_mwh"] = m.get("avail_mwh")
        nums["case118_highre_a0_rate_pct"] = (m.get("chosen") or {}).get(
            "a0_curtail_rate_pct")
    for r in (hr.get("summary") or []):
        tag = "case118_highre_%s" % r["strategy"].lower().replace("-", "_")
        nums[tag + "_curtail_mwh"] = r.get("curtail_mwh")
        nums[tag + "_rate_pct"] = r.get("curtail_rate_pct")
    for r in (hr.get("shared") or []):
        tag = "case118_highre_shared_%s" % r["strategy"].lower().replace("-", "_")
        nums[tag + "_curtail_mwh"] = r.get("curtail_mwh")
    # IEEE 14 节点 5-IDC 空间站点扩展（独立登记）
    c5 = round3.get("case14_5idc") or {}
    c5_reg = c5.get("registration") or {}
    if c5_reg:
        asg = c5_reg.get("assignment") or {}
        tot = c5_reg.get("totals") or {}
        nums["case14_5idc_n_sites"] = len(c5_reg.get("sites") or [])
        nums["case14_5idc_sites"] = ",".join(str(b) for b in (c5_reg.get("sites") or []))
        nums["case14_5idc_seed"] = asg.get("seed")
        nums["case14_5idc_sum_peak_gpuh"] = asg.get("sum_peak_gpuh")
        nums["case14_5idc_total_capacity_gpuh"] = tot.get("capacity_sum_gpuh")
        nums["case14_5idc_base_load_sum_mw"] = tot.get("base_load_sum_mw")
        nums["case14_5idc_total_demand_gpuh"] = tot.get("total_demand_gpuh")
    real3 = {(r["scenario"], r["strategy"]): r
             for r in (round3.get("realistic") or [])
             if float(r.get("migration_cost_usd_per_gpuh", -1)) == 0.0}
    for r in (c5.get("summary") or []):
        tag = "case14_5idc_%s_%s" % (r["scenario"],
                                     r["strategy"].lower().replace("-", "_"))
        if r.get("curtail_mwh") is not None:
            nums[tag + "_curtail_mwh"] = round(float(r["curtail_mwh"]), 4)
        if r.get("curtail_rate_pct") is not None:
            nums[tag + "_curtail_rate_pct"] = round(float(r["curtail_rate_pct"]), 4)
        if r.get("rounds") is not None:
            nums[tag + "_rounds"] = int(r["rounds"])
        nums[tag + "_ac_ok"] = bool(r.get("ac_ok"))
        r3 = real3.get((r["scenario"], r["strategy"]))
        if r3 is not None and pd.notna(r3.get("curtail_mwh")) and r.get("curtail_mwh") is not None:
            nums[tag + "_delta_vs_3idc_mwh"] = round(
                float(r["curtail_mwh"]) - float(r3["curtail_mwh"]), 4)
    for r in (c5.get("shared") or []):
        tag = "case14_5idc_shared_%s_%s" % (r["scenario"],
                                            r["strategy"].lower().replace("-", "_"))
        nums[tag + "_curtail_mwh"] = r.get("curtail_mwh")
        nums[tag + "_rounds"] = r.get("rounds")
        nums[tag + "_ac_ok"] = bool(r.get("ac_ok"))
    wp1 = c5.get("wp1_10pct_summary") or {}
    f5 = wp1.get("five_idc") or {}
    if f5:
        nums["case14_5idc_wp1_n_samples"] = f5.get("n_samples")
        nums["case14_5idc_wp1_a_mean_mwh"] = f5.get("a_mean_mwh")
        nums["case14_5idc_wp1_bac_mean_mwh"] = f5.get("b_ac_mean_mwh")
        nums["case14_5idc_wp1_c_mean_mwh"] = f5.get("c_mean_mwh")
        nums["case14_5idc_wp1_diff_mean_mwh"] = f5.get("diff_mean")
        nums["case14_5idc_wp1_bac_ac_fail"] = f5.get("bac_ac_fail")
        nums["case14_5idc_wp1_c_ac_fail"] = f5.get("c_ac_fail")
    # ==================== Round 4：严密性强化包 ====================
    n1 = (round4 or {}).get("n1") or {}
    for row in (n1.get("rows") or []):
        tag = "round4_n1_%s_%s_%s" % (
            row["grid"], row["scenario"], str(row["strategy"]).lower().replace("-", "_"))
        for key in ("conv_rate_pct", "over100_pct", "over110_pct",
                    "voltage_viol_pct", "worst_loading", "min_vm"):
            if row.get(key) is not None:
                nums[tag + "_" + key] = round(float(row[key]), 6)
    cov = n1.get("coverage") or {}
    nums["round4_n1_cases_available"] = cov.get("n_cases_available")
    nums["round4_n1_cases_planned"] = cov.get("n_cases_planned")
    nums["round4_n1_valid_branch_hours"] = cov.get("n_valid_branch_hours")
    pue = (round4 or {}).get("pue") or {}
    pm = pue.get("pue_curve") or {}
    if pm:
        nums["round4_pue_mean"] = pm.get("pue_mean")
        nums["round4_pue_min"] = pm.get("pue_min")
        nums["round4_pue_max"] = pm.get("pue_max")
        nums["round4_pue_p"] = pm.get("p")
    b = {(r["scenario"], r["strategy"]): r for r in (pue.get("baseline") or [])}
    for r in (pue.get("pue_rows") or []):
        tag = "round4_pue_%s_%s" % (r["scenario"],
                                    str(r["strategy"]).lower().replace("-", "_"))
        nums[tag + "_curtail_mwh"] = r.get("curtail_mwh")
        nums[tag + "_ac_ok"] = bool(r.get("ac_ok"))
        bb = b.get((r["scenario"], r["strategy"]))
        if bb is not None and r.get("curtail_mwh") is not None \
                and bb.get("curtail_mwh") is not None:
            nums[tag + "_delta_vs_baseline_mwh"] = round(
                float(r["curtail_mwh"]) - float(bb["curtail_mwh"]), 4)
    for r in (pue.get("base_scan_rows") or []):
        tag = "round4_basescan_%d_%s_%s" % (
            int(round(100 * float(r["base_load_ratio"]))), r["scenario"],
            str(r["strategy"]).lower().replace("-", "_"))
        nums[tag + "_curtail_mwh"] = r.get("curtail_mwh")
        nums[tag + "_ac_ok"] = bool(r.get("ac_ok"))
    mef_meta = pue.get("mef_meta") or {}
    if mef_meta:
        for sc in ("main", "stress"):
            mm = mef_meta.get(sc) or {}
            nums["round4_mef_%s_mean" % sc] = mm.get("mef_mean")
            nums["round4_mef_%s_min" % sc] = mm.get("mef_min")
            nums["round4_mef_%s_max" % sc] = mm.get("mef_max")
            nums["round4_avg_ci_%s_mean" % sc] = mm.get("avg_ci_mean")
    for r in (pue.get("mef_rows") or []):
        tag = "round4_mef_%s_%s" % (r["scenario"],
                                    str(r["strategy"]).lower().replace("-", "_"))
        nums[tag + "_da_curtail_mwh"] = r.get("da_curtail_mwh")
        nums[tag + "_rt_curtail_mwh"] = r.get("curtail_mwh")
        nums[tag + "_ac_ok"] = bool(r.get("ac_ok"))
        nums[tag + "_status"] = r.get("status")
    ramp = (round4 or {}).get("ramp") or {}
    for s, x in (ramp.get("stats") or {}).items():
        tag = "round4_ramp_%s" % str(s).lower().replace("-", "_")
        nums[tag + "_mean_mwh"] = x.get("mean")
        nums[tag + "_median_mwh"] = x.get("median")
        nums[tag + "_iqr_mwh"] = x.get("iqr")
        nums[tag + "_zero_share"] = x.get("zero_share")
        nums[tag + "_ac_fail"] = x.get("n_ac_fail")
    for name, d in (ramp.get("paired") or {}).items():
        tag = "round4_ramp_paired_%s" % name
        for key in ("mean", "median", "ci_lo", "ci_hi", "p_two", "share_a_worse"):
            if (d or {}).get(key) is not None:
                nums[tag + "_" + key] = d[key]
    gd = ((ramp.get("gaussian_reference") or {}).get("diff_bac_c") or {})
    if gd:
        nums["round4_ramp_gaussian_diff_bac_c_mean"] = gd.get("mean")
    ssp = (round4 or {}).get("ssp") or {}
    for s, x in (ssp.get("stats") or {}).items():
        tag = "round4_ssp_%s" % str(s).lower().replace("-", "_")
        nums[tag + "_mean_mwh"] = x.get("mean")
        nums[tag + "_median_mwh"] = x.get("median")
        nums[tag + "_iqr_mwh"] = x.get("iqr")
        nums[tag + "_ac_fail"] = x.get("n_ac_fail")
    for name, d in (ssp.get("paired") or {}).items():
        tag = "round4_ssp_paired_%s" % name
        for key in ("mean", "median", "ci_lo", "ci_hi", "p_two"):
            if (d or {}).get(key) is not None:
                nums[tag + "_" + key] = d[key]
    nums["round4_ssp_S"] = (ssp.get("model") or {}).get("S")
    nums["round4_ssp_solve_s_mean"] = ssp.get("ssp_solve_s_mean")
    nums["round4_ssp_solve_s_max"] = ssp.get("ssp_solve_s_max")
    ver = (round4 or {}).get("verify") or {}
    if ver:
        nums["round4_verify_all_ok"] = bool(ver.get("all_ok"))
        nums["round4_verify_checks_ok"] = ver.get("n_checks_ok")
        nums["round4_verify_checks"] = ver.get("n_checks")
        nums["round4_verify_max_abs_diff"] = ver.get("max_abs_diff")
    return nums


def main():
    round2 = _read_json("results/round2/round2_summary.json")
    groups = _read_csv("results/round2/canonical/groups.csv")
    round3 = _read_json("results/round3/round3_summary.json")
    dual = _read_csv("results/round3/forecast_error/summary_dual_basis.csv")
    r4p = common.path("results", "round4", "round4_summary.json")
    round4 = None
    if os.path.exists(r4p):
        with open(r4p, "r", encoding="utf-8") as fh:
            round4 = json.load(fh)

    tex = ["% Auto-generated by code/export_paper_assets.py -- do not edit by hand.",
           "% Sources: results/round2/round2_summary.json, "
           "results/round2/canonical/groups.csv,",
           "%          results/round3/round3_summary.json, "
           "results/round3/forecast_error/summary_dual_basis.csv,",
           "%          results/round4/round4_summary.json",
           "% Requires: \\usepackage{booktabs}", ""]
    tex += build_tables(round2, groups, round3, dual, round4)
    tex.append("")
    tex_path = common.path(OUT_TEX)
    common.ensure_dir(os.path.dirname(tex_path))
    with open(tex_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(tex))

    numbers = build_numbers(round2, groups, round3, dual, round4)
    json_path = common.path(OUT_JSON)
    common.dump_json(dict(created=common.now_iso() if hasattr(common, "now_iso") else None,
                          sources=dict(round2="results/round2/round2_summary.json",
                                       round2_canonical="results/round2/canonical/groups.csv",
                                       round3="results/round3/round3_summary.json",
                                       wp1_dual="results/round3/forecast_error/summary_dual_basis.csv",
                                       round4="results/round4/round4_summary.json"),
                          numbers=numbers), json_path)
    print("[export] %s（%d 个表）" % (common.relpath(tex_path),
                                     sum(1 for ln in tex if "\\begin{table}" in ln)))
    print("[export] %s（%d 个指标）" % (common.relpath(json_path), len(numbers)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
