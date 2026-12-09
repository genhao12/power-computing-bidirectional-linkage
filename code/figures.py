# -*- coding: utf-8 -*-
"""第二轮结果图。输出 results/round2/figures/*.png。"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

OUT = "results/round2/figures"
C = dict(A="#4C72B0", B="#DD8452", C="#55A868")

plt.rcParams["font.family"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 130


def save(fig, name):
    d = common.ensure_dir(common.path(OUT))
    p = os.path.join(d, name)
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    print(p)


def _bars(ax, df, value_col, title, ylabel):
    scen = df["scenario"].unique()
    w = 0.25
    for k, s in enumerate(("A", "B", "C")):
        vals = [float(df[(df["scenario"] == n) & (df["strategy"] == s)][value_col].iloc[0]) for n in scen]
        ax.bar(np.arange(len(scen)) + (k - 1) * w, vals, w, label=s, color=C[s])
    ax.set_xticks(np.arange(len(scen)))
    ax.set_xticklabels(["主工况" if x == "main" else "压力工况" for x in scen])
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(title="策略")
    ax.grid(axis="y", alpha=0.3)


def fig_groups():
    paths = [("results/round2/canonical/groups.csv", "线性规划（朴素）"),
             ("results/round2/qaware/groups.csv", "AC 感知规划（无功折算）"),
             ("results/round2/margin/groups.csv", "统一 5% 保守裕度")]
    paths = [(p, t) for p, t in paths if os.path.exists(common.path(p))]
    fig, axes = plt.subplots(1, len(paths), figsize=(5 * len(paths), 4), squeeze=False)
    for ax, (p, title) in zip(axes[0], paths):
        _bars(ax, pd.read_csv(common.path(p)), "curtail_mwh", title, "弃电量 (MWh)")
    fig.suptitle("主/压力工况下三组策略的弃电量（三种规划方式）", y=1.02)
    save(fig, "fig1_curtail_groups.png")


def fig_scan():
    p = common.path("results/round2/scan/pairs.csv")
    if not os.path.exists(p):
        return
    d = pd.read_csv(p).sort_values("limit_scale")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for s in ("A", "B", "C"):
        axes[0].plot(d["limit_scale"], d[s], "o-", label=s, color=C[s])
        axes[1].plot(d["limit_scale"], d["A_minus_B"] if s == "A" else d["B_minus_C"], "o-",
                     label=("A−B" if s == "A" else "B−C"), color=C[s])
    axes[0].set_xlabel("关键支路（7-8 号）限额相对系数")
    axes[0].set_ylabel("弃电量 (MWh)")
    axes[0].set_title("弃电量随关键支路容量变化")
    axes[0].invert_xaxis()
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].set_xlabel("关键支路（7-8 号）限额相对系数")
    axes[1].set_ylabel("配对差值 (MWh)")
    axes[1].set_title("灵活性收益与反馈收益")
    axes[1].invert_xaxis()
    axes[1].axhline(0, color="k", lw=0.8)
    axes[1].legend()
    axes[1].grid(alpha=0.3)
    save(fig, "fig2_capacity_scan.png")


def fig_holdout():
    p = common.path("results/round2/holdout/pairs.csv")
    if not os.path.exists(p):
        return
    d = pd.read_csv(p)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for planner, ax in zip(("naive", "qaware"), axes):
        sub = d[d["planner"] == planner]
        data = [sub["A"].values, sub["B"].values, sub["C"].values]
        bp = ax.boxplot(data, labels=["A", "B", "C"], patch_artist=True, widths=0.5)
        for patch, s in zip(bp["boxes"], ("A", "B", "C")):
            patch.set_facecolor(C[s])
            patch.set_alpha(0.6)
        for i, (col, s) in enumerate(zip(("A", "B", "C"), ("A", "B", "C")), start=1):
            ax.scatter(np.full(len(sub), i) + np.random.RandomState(0).uniform(-0.08, 0.08, len(sub)),
                       sub[col].values, color="k", s=12, alpha=0.7)
        ax.set_title("线性规划" if planner == "naive" else "AC 感知规划")
        ax.set_ylabel("弃电量 (MWh)")
        ax.grid(axis="y", alpha=0.3)
    fig.suptitle("留出窗口上的弃电量分布（每个点为一次留出验证）", y=1.02)
    save(fig, "fig3_holdout.png")


def fig_profiles():
    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    for s in ("A", "B", "C"):
        p = common.path("results/round2/canonical/main_%s_timeseries.csv" % s)
        if not os.path.exists(p):
            continue
        d = pd.read_csv(p)
        axes[0].plot(d["hour"], d["curtail_mwh"], "o-", ms=3, label=s, color=C[s])
    axes[0].set_ylabel("逐时弃电量 (MWh)")
    axes[0].set_title("主工况：弃电量的时段分布")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    for d, name in enumerate(("8 号（光伏同点）", "3 号（负荷中心）", "9 号（通道节点）")):
        for s in ("A", "C"):
            p = common.path("results/round2/canonical/main_%s_timeseries.csv" % s)
            if not os.path.exists(p):
                continue
            df = pd.read_csv(p)
            axes[1].plot(df["hour"], df["pdc_site%d_mw" % d], "--" if s == "A" else "-",
                         color=["#1f77b4", "#d62728", "#2ca02c"][d], alpha=0.9,
                         label="站点 %d（%s）策略 %s" % (d, name, s))
    axes[1].set_xlabel("模型时隙（0 = 当地 12:00）")
    axes[1].set_ylabel("数据中心负荷 (MW)")
    axes[1].set_title("主工况：算力负荷的站点分布（实线 C，虚线 A）")
    axes[1].legend(fontsize=7, ncol=2)
    axes[1].grid(alpha=0.3)
    save(fig, "fig4_profiles.png")


def fig_v70():
    p = common.path("results/v70_unified/six_groups.csv")
    if not os.path.exists(p):
        return
    d = pd.read_csv(p)
    d = d[d["strategy"].isin(list("ABC"))]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, col, title in ((axes[0], "curtailment_mwh", "弃电量（绝对值）"),
                           (axes[1], "curtail_per_dc_mwh", "每 MWh 算力用电的弃电")):
        scen = ["main", "stress"]
        w = 0.25
        for k, s in enumerate("ABC"):
            vals = [float(d[(d["scenario"] == n) & (d["strategy"] == s)][col].iloc[0]) for n in scen]
            ax.bar(np.arange(len(scen)) + (k - 1) * w, vals, w, label=s, color=C[s])
        ax.set_xticks(np.arange(len(scen)))
        ax.set_xticklabels(["主工况", "压力工况"])
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.3)
        ax.legend(title="策略")
    fig.suptitle("V7.0 v3 统一口径（同目标、同碳预算、同安全校核）", y=1.03)
    save(fig, "fig5_v70_unified.png")


if __name__ == "__main__":
    fig_groups()
    fig_v70()
    fig_scan()
    fig_holdout()
    fig_profiles()
