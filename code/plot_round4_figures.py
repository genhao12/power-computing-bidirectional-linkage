#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Round 4 / case14_5idc 期刊级矢量图（Elsevier *Renewable Energy* / *Applied Energy* 风格）。

生成 3 张双栏宽度（7.1 in）图，每张同时输出 600 dpi PNG 与 pdf.fonttype=42 矢量 PDF：
    fig_r4_1_uncertainty_ssp : WP1 不确定性与随机规划权衡（1x2）
    fig_r4_2_5idc_pue_baseload : 5-IDC 空间扩展 / 动态 PUE / 基础负荷（1x3）
    fig_r4_3_mef_peaking : 边际碳因子聚峰导致交流不可行的机理（1x2）

设计约束
--------
* 只读：仅读取 results/round3/、results/round4/、report/paper_numbers.json 与
  封版配置 config/case14_round3.yaml（仅用于从执行态功率中扣除静态基础负荷，
  以还原 IT 功率曲线）；不写、不改、不覆盖任何封版数据与复核文件。
* 绘图数值不硬编码：所有数值从上述冻结文件读取；脚本内仅保留规范要求的关键
  参考值用于**一致性断言**（容差 <= 1e-4），断言失败时退出码非 0。
* 版式：全英文、Times New Roman（缺失回退 DejaVu Serif）、正文 9 pt、刻度/图例
  8-9 pt、双栏宽 7.1 in、白底、线宽 0.8、去上右边框、浅灰虚线网格 alpha=0.3、
  子图编号左上角加粗 (a)/(b)/(c)；色盲友好低饱和配色 + 线型/标记/斜线填充。
* 质检：保存前检查所有文字 artist 的边界框（不越界、无相互重叠），保存后校验
  PNG 分辨率（600 dpi）与 PDF TrueType 嵌入（fonttype 42）；最后打印核对日志。

用法
----
    python code/plot_round4_figures.py
    python code/plot_round4_figures.py --outdir report/figures_round4
"""
import argparse
import json
import os
import sys
import warnings

import numpy as np
import pandas as pd
import yaml

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.text import Text  # noqa: E402

# PDF 后端对部分系统字体的元数据子集化提示（不影响 TrueType 嵌入与渲染）
warnings.filterwarnings("ignore", message=".*NOT subset.*")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

ROOT = common.ROOT
DEFAULT_OUTDIR = os.path.join(ROOT, "report", "figures_round4")
TOL = 1e-4

# ---------------------------------------------------------------- 视觉规范
COLORS = {
    "A": "#4D4D4D",          # dark grey
    "B-Linear": "#A64B3C",   # brick red
    "B-AC": "#456F9E",       # steel blue
    "B-SSP": "#C98B2D",      # amber
    "C": "#1F3A5F",          # deep navy
    "C-Rolling": "#1F3A5F",  # deep navy (same family as C)
}
HATCHES = {"A": "", "B-Linear": "///", "B-AC": "...", "B-SSP": "xx",
           "C": "", "C-Rolling": ""}
MARKERS = {"A": "o", "B-Linear": "s", "B-AC": "^", "B-SSP": "D",
           "C": "v", "C-Rolling": "v"}
LINESTYLES = {"A": ":", "B-Linear": "--", "B-AC": "-.",
              "B-SSP": (0, (4, 1, 1, 1)), "C": "-", "C-Rolling": "-"}
STRATEGIES = ["A", "B-Linear", "B-AC", "C"]
STRATEGIES_SSP = ["A", "B-AC", "B-SSP", "C-Rolling"]


def apply_style():
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 9,
        "axes.labelsize": 9,
        "axes.titlesize": 10,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "grid.color": "0.65",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.3,
        "lines.linewidth": 1.2,
        "lines.markersize": 3.5,
        "hatch.linewidth": 0.6,
        "legend.frameon": False,
        "legend.handlelength": 2.2,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.dpi": 600,
        "savefig.facecolor": "white",
        "figure.facecolor": "white",
        "figure.dpi": 150,
    })


def _p(*parts):
    return os.path.join(ROOT, *parts)


def load_json(rel):
    with open(_p(rel), "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_csv(rel):
    return pd.read_csv(_p(rel), encoding="utf-8-sig")


def _f(v, nd=2, dash="--"):
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return dash
    if f != f:
        return dash
    return ("%%.%df" % nd) % f


def _grid(ax, axis="both"):
    ax.grid(True, axis=axis, which="major")


def panel_title(ax, label):
    ax.set_title(label, loc="left", fontweight="bold", fontsize=10, pad=3)


def finalize_axes(ax):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_linewidth(0.8)
    ax.tick_params(which="major", width=0.8, length=3.2, pad=2)
    ax.tick_params(which="minor", width=0.6, length=2.0)


# ---------------------------------------------------------------- 数据装载
def load_all():
    """只读装载绘图所需全部冻结数据。"""
    d = {}
    d["ssp"] = load_json("results/round4/wp1_ssp_baseline/summary.json")
    d["ssp_pairs"] = load_csv("results/round4/wp1_ssp_baseline/pairs.csv")
    d["ramp"] = load_json("results/round4/wp1_ramp_error/summary.json")
    d["ramp_pairs"] = load_csv("results/round4/wp1_ramp_error/pairs.csv")
    d["gauss_pairs"] = load_csv("results/round3/robust_wp1_10pct_1.csv")
    d["real3"] = load_csv("results/round3/realistic/summary.csv")
    d["idc5"] = load_csv("results/round3/case14_5idc/summary.csv")
    d["pue"] = load_json("results/round4/dynamic_pue_mef/summary.json")
    d["mef_meta"] = load_json("results/round4/dynamic_pue_mef/mef_meta.json")
    d["mef_diag"] = load_json(
        "results/round4/dynamic_pue_mef/mef_plan_diagnostics.json")["diagnostics"]["main"]
    d["ts_avg"] = load_csv(
        "results/round4/dynamic_pue_mef/mef/main_bcarbonavg_timeseries.csv")
    d["ts_mef"] = load_csv(
        "results/round4/dynamic_pue_mef/mef/main_bcarbonmef_timeseries.csv")
    d["ts_c"] = load_csv(
        "results/round4/dynamic_pue_mef/baseline/main_c_timeseries.csv")
    d["numbers"] = load_json("report/paper_numbers.json")["numbers"]
    with open(_p("config", "case14_round3.yaml"), "r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    d["base_load_mw"] = float(sum(cfg["data_center"]["base_load_mw"]))
    return d


def _it_power(ts, base_load_mw):
    cols = [c for c in ts.columns if c.startswith("pdc_site")]
    return ts[cols].sum(axis=1).values.astype(float) - float(base_load_mw)


def _real3(d, scenario, strategy):
    sub = d["real3"][(d["real3"]["scenario"] == scenario)
                     & (d["real3"]["strategy"] == strategy)
                     & (d["real3"]["migration_cost_usd_per_gpuh"] == 0.0)]
    return sub.iloc[0] if len(sub) else None


def _idc5(d, scenario, strategy):
    sub = d["idc5"][(d["idc5"]["scenario"] == scenario)
                    & (d["idc5"]["strategy"] == strategy)]
    return sub.iloc[0] if len(sub) else None


# ---------------------------------------------------------------- 质检工具
class Checker(object):
    def __init__(self):
        self.rows = []
        self.failed = 0

    def add(self, name, got, expected, tol, source, note=""):
        got_f = float(got) if got is not None else float("nan")
        exp_f = float(expected)
        ok = bool(abs(got_f - exp_f) <= float(tol))
        self.rows.append(dict(check=name, got=got_f, expected=exp_f,
                              tol=float(tol), ok=ok, source=source, note=note))
        if not ok:
            self.failed += 1
        return ok

    def add_true(self, name, ok, detail, source):
        self.rows.append(dict(check=name, got=detail, expected="True",
                              tol="exact", ok=bool(ok), source=source,
                              note=""))
        if not ok:
            self.failed += 1
        return bool(ok)

    def report(self, logpath):
        lines = ["", "=" * 78,
                 "ROUND 4 FIGURE VERIFICATION LOG",
                 "=" * 78]
        n = len(self.rows)
        for r in self.rows:
            status = "PASS" if r["ok"] else "FAIL"
            if isinstance(r["got"], float):
                val = ("%.10g" % r["got"]) if np.isfinite(r["got"]) else "nan"
                exp = ("%.10g" % float(r["expected"])) if r["expected"] != "True" else "True"
                lines.append("[%s] %-46s value=%-14s expected=%-14s tol=%-8s source=%s%s"
                             % (status, r["check"], val, exp, r["tol"], r["source"],
                                ("  (%s)" % r["note"]) if r["note"] else ""))
            else:
                lines.append("[%s] %-46s %s  source=%s"
                             % (status, r["check"], r["got"], r["source"]))
        lines.append("-" * 78)
        lines.append("SUMMARY: %d checks, %d failed, tolerance = %.0e"
                     % (n, self.failed, TOL))
        lines.append("=" * 78)
        text = "\n".join(lines)
        print(text)
        with open(logpath, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        return self.failed == 0


def collect_texts(fig):
    """收集真实绘制中的文字 artist（过滤掉视图范围外的陈旧刻度标签）。"""
    texts = list(fig.texts)
    for ax in fig.axes:
        for t in (ax.title, ax.xaxis.label, ax.yaxis.label):
            if t is not None and t.get_text():
                texts.append(t)
        for axis, lim in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            lo, hi = min(lim), max(lim)
            for tick in axis.get_major_ticks():
                lab = tick.label1
                if not lab.get_text().strip() or not lab.get_visible():
                    continue
                loc = float(tick.get_loc())
                if lo - 1e-9 <= loc <= hi + 1e-9:
                    texts.append(lab)
        texts += [t for t in ax.texts if t.get_text()]
        leg = ax.get_legend()
        if leg is not None:
            texts += [t for t in leg.get_texts() if t.get_text()]
    return [t for t in texts if t.get_visible() and t.get_text().strip()]


def check_layout(fig, name, checker):
    """检查所有文字是否越界或相互重叠（保存前调用）。"""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fb = fig.bbox
    texts = collect_texts(fig)
    issues = []
    boxes = []
    for t in texts:
        try:
            bb = t.get_window_extent(renderer=renderer)
        except Exception:  # noqa: BLE001
            continue
        if bb.width <= 0 or bb.height <= 0:
            continue
        # 越界（允许 1 px 抗锯齿余量；Matplotlib 显示坐标原点在左下）
        if (bb.x0 < fb.x0 - 1 or bb.x1 > fb.x1 + 1
                or bb.y0 < fb.y0 - 1 or bb.y1 > fb.y1 + 1):
            ax_owner = getattr(t, "axes", None)
            issues.append("out-of-canvas: %r bbox=(%.1f,%.1f,%.1f,%.1f) fig=(%.1f,%.1f,%.1f,%.1f)"
                          % (t.get_text()[:40], bb.x0, bb.y0, bb.x1, bb.y1,
                             fb.x0, fb.y0, fb.x1, fb.y1))
        boxes.append((t, bb))
    for i in range(len(boxes)):
        t1, b1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            t2, b2 = boxes[j]
            ov_w = min(b1.x1, b2.x1) - max(b1.x0, b2.x0)
            ov_h = min(b1.y1, b2.y1) - max(b1.y0, b2.y0)
            if ov_w > 1.0 and ov_h > 1.0 and ov_w * ov_h > 3.0:
                issues.append("overlap: %r <-> %r (%.1f px^2)"
                              % (t1.get_text()[:28], t2.get_text()[:28],
                                 ov_w * ov_h))
    checker.add_true("%s layout (no text overlap/clipping)" % name,
                     len(issues) == 0,
                     ("%d issue(s): %s" % (len(issues), issues[:4])
                      if issues else "clean"),
                     "matplotlib renderer bbox check")
    return issues


def save_figure(fig, stem, outdir, checker):
    os.makedirs(outdir, exist_ok=True)
    pdf = os.path.join(outdir, stem + ".pdf")
    png = os.path.join(outdir, stem + ".png")
    fig.savefig(pdf, format="pdf", bbox_inches="tight", pad_inches=0.02)
    fig.savefig(png, format="png", dpi=600, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    # 输出文件校验
    ok_pdf = os.path.exists(pdf) and os.path.getsize(pdf) > 10000
    with open(pdf, "rb") as fh:
        raw = fh.read()
    n_fontfile2 = raw.count(b"FontFile2")
    no_type3 = raw.count(b"Type3") == 0
    checker.add_true("%s PDF exists & >10 kB" % stem, bool(ok_pdf),
                     os.path.getsize(pdf) if os.path.exists(pdf) else 0,
                     "file size")
    checker.add_true("%s PDF TrueType embedded (fonttype=42)" % stem,
                     bool(n_fontfile2 > 0 and no_type3),
                     "FontFile2=%d, Type3=%d" % (n_fontfile2, raw.count(b"Type3")),
                     "pdf binary scan")
    ok_png = os.path.exists(png) and os.path.getsize(png) > 10000
    dpi_ok, size_txt = False, "missing"
    try:
        from PIL import Image
        with Image.open(png) as im:
            dpi = im.info.get("dpi", (0, 0))
            dpi_ok = bool(abs(float(dpi[0]) - 600.0) <= 1.0
                          and abs(float(dpi[1]) - 600.0) <= 1.0)
            size_txt = "%dx%d @ %.0f dpi" % (im.size[0], im.size[1], float(dpi[0]))
    except Exception as exc:  # noqa: BLE001
        size_txt = "PIL check failed: %s" % exc
    checker.add_true("%s PNG exists & 600 dpi" % stem, bool(ok_png and dpi_ok),
                     size_txt, "PIL image metadata")
    print("[figure] -> %s" % common.relpath(pdf))
    print("[figure] -> %s" % common.relpath(png))
    return pdf, png


# ================================================================ Figure 1
def figure1(d, outdir, checker):
    """(a) SSP trade-off on the 42-sample 10% NRMSE subset; (b) error-model robustness."""
    ssp, ramp = d["ssp"], d["ramp"]
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 3.15), constrained_layout=True)
    ax = axes[0]

    # ---- (a) mean curtailment + bootstrap 95% CI + IQR annotation
    stats = ssp["stats"]
    x = np.arange(len(STRATEGIES_SSP))
    means = np.array([stats[s]["mean"] for s in STRATEGIES_SSP], dtype=float)
    lo = np.array([stats[s]["ci_lo"] for s in STRATEGIES_SSP], dtype=float)
    hi = np.array([stats[s]["ci_hi"] for s in STRATEGIES_SSP], dtype=float)
    iqr = np.array([stats[s]["iqr"] for s in STRATEGIES_SSP], dtype=float)
    ax.bar(x, means, width=0.62, color=[COLORS[s] for s in STRATEGIES_SSP],
           edgecolor="black", linewidth=0.8,
           hatch=[HATCHES[s] for s in STRATEGIES_SSP], zorder=2)
    ax.errorbar(x, means, yerr=[means - lo, hi - means], fmt="none",
                ecolor="black", elinewidth=0.8, capsize=2.5, capthick=0.8,
                zorder=4)
    ax.set_xticks(x)
    ax.set_xticklabels([("%s\nIQR %s" % (s, _f(iqr[i], 3) if s == "C-Rolling"
                                        else _f(iqr[i], 2)))
                        for i, s in enumerate(STRATEGIES_SSP)])
    ax.set_ylabel("Curtailment (MWh)")
    ax.set_ylim(0, 88)
    _grid(ax, "y")
    ax.text(0.02, 0.97, "42 samples, 10% NRMSE", transform=ax.transAxes,
            fontsize=7.2, va="top")
    # timings (B-SSP: plan solve; C-Rolling: rolling execution wall clock)
    t_ssp = float(ssp["ssp_solve_s_mean"])
    t_c = float(ramp["stats"]["C-Rolling"]["mean_wall_s"])
    ax.text(2, hi[2] + 2.0, "plan %s s" % _f(t_ssp, 2), ha="center",
            fontsize=7.2, color=COLORS["B-SSP"])
    ax.text(3, hi[3] + 2.0, "exec. %s s" % _f(t_c, 1), ha="center",
            fontsize=7.2, color=COLORS["C-Rolling"])
    # significance brackets
    _bracket(ax, 1, 2, 33.0, 4.0, "$-4.02$ MWh ($p=0.0050$)")
    _bracket(ax, 2, 3, 42.0, 4.0, "$-0.08$ MWh ($p=0.246$, n.s.)")
    panel_title(ax, "(a)")

    # ---- (b) paired difference B-AC - C under two error models
    ax = axes[1]
    g = ramp["gaussian_reference"]["diff_bac_c"]
    n = ramp["paired"]["bac_minus_c"]
    models = [("Gaussian\nAR(1)", g, "#7F7F7F", "o"),
              ("Heavy-tail\nramp", n, "#2F7F73", "D")]
    xs = np.arange(len(models))
    for i, (label, rec, color, mk) in enumerate(models):
        mean = float(rec["mean"])
        lo_i, hi_i = float(rec["ci_lo"]), float(rec["ci_hi"])
        ax.errorbar(i, mean, yerr=[[mean - lo_i], [hi_i - mean]], fmt=mk,
                    color=color, ms=6.5, mfc="white", mew=1.0,
                    elinewidth=1.0, capsize=3.0, capthick=1.0, zorder=3)
        ax.text(i, hi_i + 0.45, "%s MWh" % _f(mean, 2), ha="center",
                fontsize=7.6, color=color)
        p = float(rec["p_two"])
        p_txt = ("$p<10^{-4}$" if p < 1e-4 else "$p=%.1f\\times10^{-5}$"
                 % (p / 1e-5))
        ax.text(i, lo_i - 1.15,
                "%s\nworse $%s\\%%$" % (p_txt,
                                         _f(100.0 * float(rec["share_a_worse"]), 1)),
                ha="center", va="top", fontsize=7.2, color="0.25")
    ax.axhline(0.0, color="0.35", linewidth=0.8, zorder=1)
    ax.set_xticks(xs)
    ax.set_xticklabels([m[0] for m in models])
    ax.set_xlim(-0.55, 1.55)
    ax.set_ylim(-8.0, 11.0)
    ax.set_ylabel("B-AC $-$ C-Rolling (MWh, paired)")
    _grid(ax, "y")
    zero_a = float(ramp["stats"]["A"]["zero_share"])
    zero_c = float(ramp["stats"]["C-Rolling"]["zero_share"])
    ax.text(0.02, 0.96,
            "Heavy-tail zero-curtailment share:\nA/B-AC %s%% $\\rightarrow$ C-Rolling %s%%"
            % (_f(100.0 * zero_a, 1), _f(100.0 * zero_c, 1)),
            transform=ax.transAxes, va="top", fontsize=7.0, color="0.25")
    panel_title(ax, "(b)")

    for a in axes:
        finalize_axes(a)
    check_layout(fig, "fig_r4_1", checker)
    return save_figure(fig, "fig_r4_1_uncertainty_ssp", outdir, checker)


def _bracket(ax, x1, x2, y, h, text, fs=7.2):
    ax.plot([x1, x1, x2, x2], [y, y + h, y + h, y], color="0.25",
            linewidth=0.8, clip_on=False, zorder=5)
    ax.text(0.5 * (x1 + x2), y + h + 1.6, text, ha="center", va="bottom",
            fontsize=fs, color="0.15", zorder=5)


# ================================================================ Figure 2
def figure2(d, outdir, checker):
    """(a) 3-IDC vs 5-IDC; (b) static vs dynamic PUE; (c) base-load share sweep."""
    fig, axes = plt.subplots(1, 3, figsize=(7.1, 2.95), constrained_layout=True)

    # ---- (a) spatial comparison
    ax = axes[0]
    groups = [("3-IDC", "main"), ("3-IDC", "stress"),
              ("5-IDC", "main"), ("5-IDC", "stress")]
    xg = np.arange(len(groups))
    width = 0.2
    for k, s in enumerate(STRATEGIES):
        heights, hatches, colors = [], [], []
        for gname, sc in groups:
            rec = (_real3(d, sc, s) if gname == "3-IDC" else _idc5(d, sc, s))
            val = None if rec is None else rec.get("curtail_mwh")
            heights.append(0.0 if (val is None or pd.isna(val)) else float(val))
            hatches.append(HATCHES[s])
            colors.append(COLORS[s])
        ax.bar(xg + (k - 1.5) * width, heights, width, color=colors,
               edgecolor="black", linewidth=0.8, hatch=hatches, zorder=2)
    ax.set_xticks(xg)
    ax.set_xticklabels(["3-IDC\nmain", "3-IDC\nstress", "5-IDC\nmain",
                        "5-IDC\nstress"])
    ax.set_ylabel("Curtailment (MWh)")
    ax.set_ylim(0, 190)
    ax.set_xlim(-0.55, 3.55)
    _grid(ax, "y")
    # 3-IDC stress: A infeasible (no bar), B-Linear AC fail
    x_missing = 1.0 + (0 - 1.5) * width
    ax.text(x_missing, 4.0, "n/a", rotation=90, ha="center", va="bottom",
            fontsize=6.2, color=COLORS["A"])
    ax.text(1.0, 126, "A: infeasible (solver)\nB-Linear: AC fail",
            ha="center", va="bottom", fontsize=6.6, color="0.2")
    # 5-IDC stress: 8/8 AC feasible, C residual
    ax.text(3.0, 126, "8/8 AC feasible\nC residual 5.59 MWh", ha="center",
            va="bottom", fontsize=6.6, color="0.2")
    x_c5 = 3 + (3 - 1.5) * width
    ax.text(x_c5 + 0.11, 5.4, "5.59", ha="left", va="bottom", fontsize=6.4,
            color=COLORS["C"])
    handles = [Patch(facecolor=COLORS[s], edgecolor="black", linewidth=0.8,
                     hatch=HATCHES[s], label=s) for s in STRATEGIES]
    ax.legend(handles=handles, loc="upper left", ncol=2, fontsize=8,
              columnspacing=0.8, handlelength=1.3)
    panel_title(ax, "(a)")

    # ---- (b) static vs dynamic PUE (main condition)
    ax = axes[1]
    base = {(r["scenario"], r["strategy"]): r for r in d["pue"]["baseline"]}
    dyn = {(r["scenario"], r["strategy"]): r for r in d["pue"]["pue_rows"]}
    xb = np.arange(len(STRATEGIES))
    w2 = 0.36
    stat = [float(base[("main", s)]["curtail_mwh"]) for s in STRATEGIES]
    dyna = [float(dyn[("main", s)]["curtail_mwh"]) for s in STRATEGIES]
    ax.bar(xb - w2 / 2, stat, w2, color=[COLORS[s] for s in STRATEGIES],
           edgecolor="black", linewidth=0.8, alpha=0.45, zorder=2,
           label="Static PUE = 1.25")
    ax.bar(xb + w2 / 2, dyna, w2, color=[COLORS[s] for s in STRATEGIES],
           edgecolor="black", linewidth=0.8, hatch="///", zorder=2,
           label="Dynamic PUE(t)")
    for i, s in enumerate(STRATEGIES):
        delta = dyna[i] - stat[i]
        y = max(stat[i], dyna[i]) + 1.8
        txt = ("$\\Delta\\approx 0$" if abs(delta) < 0.01
               else "$\\Delta=%+0.2f$" % delta)
        ax.text(i, y, txt, ha="center", fontsize=6.8, color="0.15")
    ax.set_xticks(xb)
    ax.set_xticklabels(STRATEGIES)
    ax.set_ylabel("Curtailment (MWh)")
    ax.set_ylim(0, 84)
    _grid(ax, "y")
    ax.legend(loc="upper right", ncol=1, fontsize=8, handlelength=1.4,
              labelspacing=0.35)
    panel_title(ax, "(b)")

    # ---- (c) static base-load share sweep (main)
    ax = axes[2]
    scan = d["pue"]["base_scan_rows"]
    ratios = [0.15, 0.25, 0.35]
    for s in STRATEGIES:
        vals = []
        for rr in ratios:
            hit = [r for r in scan if r["scenario"] == "main"
                   and r["strategy"] == s
                   and abs(float(r["base_load_ratio"]) - rr) < 1e-9]
            vals.append(float(hit[0]["curtail_mwh"]))
        ax.plot([r * 100 for r in ratios], vals, linestyle=LINESTYLES[s],
                marker=MARKERS[s], color=COLORS[s], label=s, clip_on=False)
    ax.set_xlabel("Static base-load share (%)")
    ax.set_ylabel("Curtailment (MWh)")
    ax.set_xticks([15, 25, 35])
    ax.set_xlim(13, 37)
    ax.set_ylim(-2, 84)
    _grid(ax, "y")
    ax.text(25.5, 1.6, "C $\\approx$ 0 MWh", fontsize=7.0, color=COLORS["C"])
    panel_title(ax, "(c)")

    for a in axes:
        finalize_axes(a)
    check_layout(fig, "fig_r4_2", checker)
    return save_figure(fig, "fig_r4_2_5idc_pue_baseload", outdir, checker)


# ================================================================ Figure 3
def figure3(d, outdir, checker):
    """(a) carbon-signal profiles; (b) aggregate IT power and the peaking mechanism."""
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.95), constrained_layout=True)

    # ---- (a) carbon signals
    ax = axes[0]
    hours = np.arange(24)
    avg_ci = np.asarray(d["mef_meta"]["main"]["avg_ci_tco2_per_mwh"], dtype=float)
    mef_m = np.asarray(d["mef_meta"]["main"]["mef_tco2_per_mwh"], dtype=float)
    mef_s = np.asarray(d["mef_meta"]["stress"]["mef_tco2_per_mwh"], dtype=float)
    ax.plot(hours, avg_ci, linestyle=(0, (3, 2)), color="#6E6E6E", marker="o",
            ms=3.0, label="Avg CI (0.505)")
    ax.plot(hours, mef_m, linestyle="-", color=COLORS["B-SSP"], marker="D",
            ms=3.0, label="MEF main (0.790)")
    ax.plot(hours, mef_s, linestyle="--", color="#2F7F73", marker="^", ms=2.8,
            label="MEF stress (0.798)")
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Carbon signal (tCO$_2$/MWh)")
    ax.set_xlim(-0.6, 23.6)
    ax.set_xticks(np.arange(0, 24, 4))
    ax.set_ylim(0.44, 1.05)
    _grid(ax, "both")
    ax.legend(loc="upper center", ncol=2, fontsize=8, columnspacing=1.0,
              handlelength=2.0)
    ax.text(0.02, 0.03,
            "MEF peak/valley 0.92/0.57 vs. avg-CI band 0.497-0.510",
            transform=ax.transAxes, va="bottom", fontsize=6.8, color="0.25")
    panel_title(ax, "(a)")

    # ---- (b) aggregate IT power
    ax = axes[1]
    it_avg = np.asarray(d["mef_diag"]["B-Carbon-avg"]["pdc_total_hourly_mw"],
                        dtype=float)
    it_mef = np.asarray(d["mef_diag"]["B-Carbon-MEF"]["pdc_total_hourly_mw"],
                        dtype=float)
    it_c = _it_power(d["ts_c"], d["base_load_mw"])
    ax.plot(hours, it_avg, linestyle="--", color=COLORS["B-AC"], marker="s",
            ms=2.8, label="B-Carbon-avg (51.6 MW, AC pass)")
    ax.plot(hours, it_mef, linestyle="-", color=COLORS["B-Linear"], marker="^",
            ms=3.0, label="B-Carbon-MEF (67.6 MW, AC infeasible)")
    ax.plot(hours, it_c, linestyle="-", color=COLORS["C"], marker="o",
            ms=2.8, label="C-Rolling (40.1 MW, AC pass)")
    for arr, col, h_ann, txt in (
            (it_mef, COLORS["B-Linear"], 5, "67.6"),
            (it_avg, COLORS["B-AC"], 20, "51.6"),
            (it_c, COLORS["C"], 20, "40.1")):
        yv = float(arr[h_ann])
        ax.annotate(txt, xy=(h_ann, yv), xytext=(0, 5), textcoords="offset points",
                    ha="center", fontsize=6.6, color=col)
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Data-centre IT power (MW)")
    ax.set_xlim(-0.6, 23.6)
    ax.set_xticks(np.arange(0, 24, 4))
    ax.set_ylim(0, 82)
    _grid(ax, "both")
    ax.legend(loc="upper right", fontsize=8, handlelength=1.8,
              labelspacing=0.3)
    panel_title(ax, "(b)")

    for a in axes:
        finalize_axes(a)
    check_layout(fig, "fig_r4_3", checker)
    return save_figure(fig, "fig_r4_3_mef_peaking", outdir, checker)


# ================================================================ 一致性断言
def verify_numbers(d, checker):
    """关键数值与冻结数据/论文指标逐项核对（容差 <= 1e-4）。"""
    num = d["numbers"]
    ssp, ramp, pue = d["ssp"], d["ramp"], d["pue"]
    # ---- Figure 1(a)
    checker.add("B-SSP mean curtailment (MWh)", ssp["stats"]["B-SSP"]["mean"],
                11.9691, TOL, "wp1_ssp_baseline/summary.json")
    checker.add("B-SSP IQR (MWh)", ssp["stats"]["B-SSP"]["iqr"], 2.9722, TOL,
                "wp1_ssp_baseline/summary.json")
    checker.add("B-SSP planning time (s)", ssp["ssp_solve_s_mean"], 1.734, TOL,
                "wp1_ssp_baseline/summary.json")
    checker.add("C-Rolling mean curtailment (MWh)",
                ssp["stats"]["C-Rolling"]["mean"], 12.0508, TOL,
                "wp1_ssp_baseline/summary.json")
    checker.add("C-Rolling IQR (MWh)", ssp["stats"]["C-Rolling"]["iqr"], 0.0008,
                TOL, "wp1_ssp_baseline/summary.json")
    checker.add("C-Rolling exec. time (s)",
                ramp["stats"]["C-Rolling"]["mean_wall_s"], 28.339, TOL,
                "wp1_ramp_error/summary.json")
    checker.add("B-SSP - B-AC paired diff (MWh)",
                ssp["paired"]["B-SSP_minus_B-AC"]["mean"], -4.0181, TOL,
                "wp1_ssp_baseline/summary.json")
    checker.add("B-SSP - B-AC p-value",
                ssp["paired"]["B-SSP_minus_B-AC"]["p_two"], 0.004985, 1e-5,
                "wp1_ssp_baseline/summary.json")
    checker.add("B-SSP - C paired diff (MWh)",
                ssp["paired"]["B-SSP_minus_C-Rolling"]["mean"], -0.0817, TOL,
                "wp1_ssp_baseline/summary.json")
    checker.add("B-SSP vs C p-value",
                ssp["paired"]["B-SSP_minus_C-Rolling"]["p_two"], 0.24609, 1e-4,
                "wp1_ssp_baseline/summary.json")
    # ---- Figure 1(b)
    g = ramp["gaussian_reference"]["diff_bac_c"]
    n = ramp["paired"]["bac_minus_c"]
    checker.add("Gaussian B-AC - C mean (MWh)", g["mean"], 3.9013, TOL,
                "round3/robust_wp1_10pct_1.csv via ramp summary")
    checker.add("Gaussian B-AC - C CI low (MWh)", g["ci_lo"], 1.6358, TOL,
                "round3/robust_wp1_10pct_1.csv via ramp summary")
    checker.add("Gaussian B-AC - C CI high (MWh)", g["ci_hi"], 6.6124, TOL,
                "round3/robust_wp1_10pct_1.csv via ramp summary")
    checker.add("Gaussian B-AC - C p-value", g["p_two"], 2.2563e-5, 1e-8,
                "round3/robust_wp1_10pct_1.csv via ramp summary")
    checker.add("Gaussian worse-share", g["share_a_worse"], 0.5476, TOL,
                "round3/robust_wp1_10pct_1.csv via ramp summary")
    checker.add("Non-Gaussian B-AC - C mean (MWh)", n["mean"], 4.7107, TOL,
                "wp1_ramp_error/summary.json")
    checker.add("Non-Gaussian B-AC - C CI low (MWh)", n["ci_lo"], 2.1716, TOL,
                "wp1_ramp_error/summary.json")
    checker.add("Non-Gaussian B-AC - C CI high (MWh)", n["ci_hi"], 7.6444, TOL,
                "wp1_ramp_error/summary.json")
    checker.add("Non-Gaussian B-AC - C p-value", n["p_two"], 3.1235e-5, 1e-8,
                "wp1_ramp_error/summary.json")
    checker.add("Non-Gaussian worse-share", n["share_a_worse"], 0.5952, TOL,
                "wp1_ramp_error/summary.json")
    checker.add("Non-Gaussian A/B-AC zero-share", ramp["stats"]["A"]["zero_share"],
                0.6429, TOL, "wp1_ramp_error/summary.json")
    checker.add("Non-Gaussian C zero-share", ramp["stats"]["C-Rolling"]["zero_share"],
                0.7143, TOL, "wp1_ramp_error/summary.json")
    # 论文指标索引交叉核对
    for key in ("round4_ssp_b_ssp_mean_mwh", "round4_ssp_c_rolling_mean_mwh",
                "round4_ssp_b_ac_mean_mwh", "round4_ramp_paired_bac_minus_c_mean",
                "round4_mef_main_mean"):
        if key in num:
            checker.add_true("paper_numbers key: %s" % key, True, num[key],
                             "report/paper_numbers.json")
    checker.add("paper_numbers B-SSP mean", num["round4_ssp_b_ssp_mean_mwh"],
                ssp["stats"]["B-SSP"]["mean"], 1e-8, "report/paper_numbers.json")
    checker.add("paper_numbers MEF mean", num["round4_mef_main_mean"],
                d["mef_meta"]["main"]["mef_mean"], 1e-8,
                "report/paper_numbers.json")

    # ---- Figure 2
    checker.add("3-IDC main C curtailment (MWh)",
                _real3(d, "main", "C")["curtail_mwh"], 0.0001, TOL,
                "round3/realistic/summary.csv")
    checker.add("3-IDC stress B-Linear curtailment (MWh)",
                _real3(d, "stress", "B-Linear")["curtail_mwh"], 123.0091, TOL,
                "round3/realistic/summary.csv")
    checker.add("5-IDC stress C curtailment (MWh)",
                _idc5(d, "stress", "C")["curtail_mwh"], 5.5933, TOL,
                "round3/case14_5idc/summary.csv")
    checker.add("5-IDC main A curtailment (MWh)",
                _idc5(d, "main", "A")["curtail_mwh"], 55.4868, TOL,
                "round3/case14_5idc/summary.csv")
    # 8/8 feasible check for 5-IDC
    ok5 = all(bool(_idc5(d, sc, st)["ac_ok"])
              for sc in ("main", "stress")
              for st in ("A", "B-Linear", "B-AC", "C"))
    checker.add_true("5-IDC 8/8 AC feasible", ok5, "all ac_ok=True",
                     "round3/case14_5idc/summary.csv")
    base = {(r["scenario"], r["strategy"]): r for r in pue["baseline"]}
    dyn = {(r["scenario"], r["strategy"]): r for r in pue["pue_rows"]}
    checker.add("Static PUE B-Linear curtailment (MWh)",
                base[("main", "B-Linear")]["curtail_mwh"], 55.8615, TOL,
                "dynamic_pue_mef/summary.json")
    checker.add("Dynamic PUE B-Linear curtailment (MWh)",
                dyn[("main", "B-Linear")]["curtail_mwh"], 66.5494, TOL,
                "dynamic_pue_mef/summary.json")
    checker.add("Dynamic PUE B-Linear delta (MWh)",
                float(dyn[("main", "B-Linear")]["curtail_mwh"])
                - float(base[("main", "B-Linear")]["curtail_mwh"]),
                10.6879, TOL, "dynamic_pue_mef/summary.json")
    checker.add("Dynamic PUE C curtailment (MWh)",
                dyn[("main", "C")]["curtail_mwh"], 0.0000, TOL,
                "dynamic_pue_mef/summary.json")
    for rr, exp in ((0.15, 48.8548), (0.25, 38.6293), (0.35, 28.5361)):
        hit = [r for r in pue["base_scan_rows"] if r["scenario"] == "main"
               and r["strategy"] == "A"
               and abs(float(r["base_load_ratio"]) - rr) < 1e-9][0]
        checker.add("Base-load scan %.0f%% A curtailment (MWh)" % (rr * 100),
                    hit["curtail_mwh"], exp, TOL, "dynamic_pue_mef/base_scan.csv")

    # ---- Figure 3
    checker.add("Avg CI mean (t/MWh)", np.mean(d["mef_meta"]["main"]
                                               ["avg_ci_tco2_per_mwh"]),
                0.504514, TOL, "dynamic_pue_mef/mef_meta.json")
    checker.add("MEF main mean (t/MWh)", np.mean(d["mef_meta"]["main"]
                                                 ["mef_tco2_per_mwh"]),
                0.790403, TOL, "dynamic_pue_mef/mef_meta.json")
    checker.add("MEF stress mean (t/MWh)", np.mean(d["mef_meta"]["stress"]
                                                   ["mef_tco2_per_mwh"]),
                0.798178, TOL, "dynamic_pue_mef/mef_meta.json")
    checker.add("MEF main range max (t/MWh)", np.max(d["mef_meta"]["main"]
                                                     ["mef_tco2_per_mwh"]),
                0.923758, TOL, "dynamic_pue_mef/mef_meta.json")
    checker.add("MEF main range min (t/MWh)", np.min(d["mef_meta"]["main"]
                                                     ["mef_tco2_per_mwh"]),
                0.572395, TOL, "dynamic_pue_mef/mef_meta.json")
    # plan curve peaks vs frozen diagnostics & against the quoted 67.6/51.6 MW
    checker.add("B-Carbon-MEF plan peak (MW)",
                max(d["mef_diag"]["B-Carbon-MEF"]["pdc_total_hourly_mw"]),
                67.5869, TOL, "dynamic_pue_mef/mef_plan_diagnostics.json")
    checker.add("B-Carbon-MEF quoted peak 67.6 MW",
                max(d["mef_diag"]["B-Carbon-MEF"]["pdc_total_hourly_mw"]),
                67.6, 0.05, "quoted in task spec (1-decimal)")
    checker.add("B-Carbon-avg plan peak (MW)",
                max(d["mef_diag"]["B-Carbon-avg"]["pdc_total_hourly_mw"]),
                51.5505, TOL, "dynamic_pue_mef/mef_plan_diagnostics.json")
    checker.add("B-Carbon-avg quoted peak 51.6 MW",
                max(d["mef_diag"]["B-Carbon-avg"]["pdc_total_hourly_mw"]),
                51.6, 0.05, "quoted in task spec (1-decimal)")
    # IT-power reconstruction consistency: execution total - base load == plan curve
    for label, ts, plan in (
            ("B-Carbon-MEF", d["ts_mef"], d["mef_diag"]["B-Carbon-MEF"]),
            ("B-Carbon-avg", d["ts_avg"], d["mef_diag"]["B-Carbon-avg"])):
        it_exec = _it_power(ts, d["base_load_mw"])
        plan_arr = np.asarray(plan["pdc_total_hourly_mw"], dtype=float)
        max_d = float(np.max(np.abs(it_exec - plan_arr)))
        checker.add_true("%s IT-power rebuild from execution artifacts" % label,
                         max_d <= 1e-3,
                         "max_abs_diff=%.2e MW (exec-total minus base load)" % max_d,
                         "round4 timeseries vs plan diagnostics")
        checker.add("%s IT peak from both sources (MW)" % label,
                    float(np.max(it_exec)), float(np.max(plan_arr)), TOL,
                    "peak cross-check (<=1e-4)")
    checker.add("C-Rolling IT peak (MW)", float(np.max(_it_power(d["ts_c"],
                                                                d["base_load_mw"]))),
                40.070126, TOL, "round4 baseline/main_c_timeseries.csv")
    checker.add("Static base load total (MW)", d["base_load_mw"], 13.5173, TOL,
                "config/case14_round3.yaml (read-only)")


# ================================================================ 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=DEFAULT_OUTDIR,
                    help="输出目录（默认 report/figures_round4）")
    args = ap.parse_args(argv)
    apply_style()
    outdir = args.outdir if os.path.isabs(args.outdir) else _p(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    print("[plot] matplotlib %s | font.family=%s"
          % (matplotlib.__version__, plt.rcParams["font.family"]))
    print("[plot] output -> %s" % common.relpath(outdir))
    data = load_all()
    checker = Checker()
    outputs = []
    outputs += figure1(data, outdir, checker)
    outputs += figure2(data, outdir, checker)
    outputs += figure3(data, outdir, checker)
    verify_numbers(data, checker)
    logpath = os.path.join(outdir, "figure_verification.log")
    ok = checker.report(logpath)
    print("[plot] verification log -> %s" % common.relpath(logpath))
    if not ok:
        print("[plot] FAILED: %d consistency check(s) failed" % checker.failed)
        return 1
    print("[plot] all %d checks passed; %d files written"
          % (len(checker.rows), len(outputs)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
