# -*- coding: utf-8 -*-
"""第二轮：规划保真度对照、容量扫描、留出日验证、多解敏感性。

用法:
    python code/round2.py --what all
    python code/round2.py --what canonical,degeneracy
输出:
    results/round2/<子实验>/
"""
import argparse
import copy
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_inputs as bi
import common
import experiment
import qaware as qa
import run_all
import tasks as T

PROFILE_DAILY = "data/processed/re_profiles_daily.csv"
RAW_ALI = "data/raw/alibaba/extracted"
INST_CSV = "data/raw/alibaba/extracted/pai_instance_table.csv"
STRESS_BRANCH = 14
ROUND2 = "results/round2"


def load_context():
    cfg = bi.load_config()
    net = bi.build_network(cfg)
    return cfg, net


def scenario_from(cfg, net, tasks_rec, date, name, scale_map=None, with_qaware=True):
    """用指定的轨迹窗口任务 + 指定日期的风光构造一个工况。"""
    daily = pd.read_csv(common.path(PROFILE_DAILY))
    rows = daily[daily["date"] == date].sort_values("hour")
    if len(rows) != 24:
        raise RuntimeError("日期 %s 的小时序列不完整" % date)
    order = [(t + 12) % 24 for t in range(24)]
    wind = cfg["renewables"]["wind_capacity_mw"] * rows["wind_cf"].values[order]
    pv = cfg["renewables"]["pv_capacity_mw"] * rows["pv_cf"].values[order]
    obj, x_fixed = bi.build_scenario(cfg, net, wind, pv, tasks_rec, name, scale_map or {"*": 1.0}, 24)
    obj["x_fixed"] = x_fixed
    obj["re_date"] = str(date)
    if with_qaware:
        lim = qa.add_qaware_limits(cfg, obj)
        if lim:
            obj["rate_mw_qaware"] = lim["rate_mw_qaware"]
            obj["qaware_stats"] = lim["q_stats"]
    return obj


def run_set(scen, cfg, outdir, tag, planner="naive", tie_break="min_migration"):
    """跑 A/B/C：A 先免费求一次作为共享成本/碳上限的参考。"""
    a_free = experiment.run_group(scen, "A", cfg, caps=None, run_id=tag, out_dir=None,
                                  planner=planner, tie_break=tie_break)
    margin = float(cfg["objective"]["cap_margin"])
    caps = dict(cost=None if a_free.get("cost") is None else a_free["cost"] * margin,
                emissions=None if a_free.get("emissions_tco2") is None else a_free["emissions_tco2"] * margin)
    out = {}
    for s in ("A", "B", "C"):
        out[s] = experiment.run_group(scen, s, cfg, caps=caps, run_id=tag, out_dir=outdir,
                                      planner=planner, tie_break=tie_break)
        out[s]["caps"] = caps
    return out


def _r(v):
    return None if v is None else round(float(v), 4)


def _d(a, b):
    if a.get("curtail_mwh") is None or b.get("curtail_mwh") is None:
        return None
    return a["curtail_mwh"] - b["curtail_mwh"]


def rows_for(scen_name, planner, out, extra=None):
    rows = []
    for s in ("A", "B", "C"):
        r = run_all._group_row(scen_name, s, out[s])
        r["planner"] = planner
        if extra:
            r.update(extra)
        rows.append(r)
    return rows


def pair_row(out, scen_name, planner, extra=None):
    a, b, c = out["A"], out["B"], out["C"]
    d = dict(scenario=scen_name, planner=planner,
             A=_r(a.get("curtail_mwh")), B=_r(b.get("curtail_mwh")), C=_r(c.get("curtail_mwh")),
             A_minus_B=_r(_d(a, b)), B_minus_C=_r(_d(b, c)),
             A_candidate=_r(((a.get("rounds") or [{}])[0]).get("curtail_mwh")),
             B_candidate=_r(((b.get("rounds") or [{}])[0]).get("curtail_mwh")),
             C_candidate=_r(((c.get("rounds") or [{}])[0]).get("curtail_mwh")),
             ac_ok=bool(a.get("ac_ok") and b.get("ac_ok") and c.get("ac_ok")),
             rounds=[a.get("n_rounds"), b.get("n_rounds"), c.get("n_rounds")],
             cost=[_r(a.get("cost")), _r(b.get("cost")), _r(c.get("cost"))],
             emissions=[_r(a.get("emissions_tco2")), _r(b.get("emissions_tco2")), _r(c.get("emissions_tco2"))])
    if extra:
        d.update(extra)
    return d


def exp_canonical(cfg, net):
    outdir = common.ensure_dir(common.path(ROUND2, "canonical"))
    rows, pairs = [], []
    for name in ("main", "stress"):
        scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % name))
        o = run_set(scen, cfg, outdir, "r2_%s" % name)
        rows += rows_for(name, "naive", o)
        pairs.append(pair_row(o, name, "naive"))
        p = pairs[-1]
        print("[canonical] %-6s A=%.4f B=%.4f C=%.4f  A-B=%.4f B-C=%.4f"
              % (name, p["A"], p["B"], p["C"], p["A_minus_B"], p["B_minus_C"]))
    pd.DataFrame(rows).to_csv(os.path.join(outdir, "groups.csv"), index=False, encoding="utf-8-sig")
    common.dump_json(pairs, os.path.join(outdir, "pairs.json"))
    return rows, pairs


def exp_qaware(cfg, net):
    outdir = common.ensure_dir(common.path(ROUND2, "qaware"))
    rows, pairs = [], []
    for name in ("main", "stress"):
        scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % name))
        o = run_set(scen, cfg, outdir, "r2q_%s" % name, planner="qaware")
        rows += rows_for(name, "qaware", o)
        pairs.append(pair_row(o, name, "qaware"))
        p = pairs[-1]
        print("[qaware] %-6s A=%.4f B=%.4f C=%.4f  A-B=%.4f B-C=%.4f"
              % (name, p["A"], p["B"], p["C"], p["A_minus_B"], p["B_minus_C"]))
    pd.DataFrame(rows).to_csv(os.path.join(outdir, "groups.csv"), index=False, encoding="utf-8-sig")
    common.dump_json(pairs, os.path.join(outdir, "pairs.json"))
    return rows, pairs


def exp_scan(cfg, net):
    """只改关键支路（7-8，1-based 14）的限额，其余输入与主工况完全一致。"""
    outdir = common.ensure_dir(common.path(ROUND2, "scan"))
    base = common.load_json(common.path("data", "processed", "scenario_main.json"))
    b = STRESS_BRANCH - 1
    rows, pairs = [], []
    for scale in (1.10, 1.05, 1.00, 0.95, 0.90, 0.85):
        scen = copy.deepcopy(base)
        scen["name"] = "scale_%.2f" % scale
        scen["rate"][b] = round(float(base["rate"][b]) * scale, 4)
        scen.pop("rate_mw_qaware", None)
        scen["limit_changes"] = {"%d" % STRESS_BRANCH: dict(branch=STRESS_BRANCH, scale=scale)}
        o = run_set(scen, cfg, outdir, "scan_%02d" % int(round(scale * 100)))
        rows += rows_for("scale_%.2f" % scale, "naive", o, extra=dict(limit_scale=scale))
        pairs.append(pair_row(o, "scale_%.2f" % scale, "naive", extra=dict(limit_scale=scale)))
        p = pairs[-1]
        print("[scan] 支路%d x%.2f  A=%.3f B=%.3f C=%.3f  A-B=%.3f B-C=%.3f"
              % (STRESS_BRANCH, scale, p["A"], p["B"], p["C"], p["A_minus_B"], p["B_minus_C"]))
    pd.DataFrame(rows).to_csv(os.path.join(outdir, "groups.csv"), index=False, encoding="utf-8-sig")
    pd.DataFrame(pairs).to_csv(os.path.join(outdir, "pairs.csv"), index=False, encoding="utf-8-sig")
    return rows, pairs


def _holdout_windows(n=10):
    task = pd.read_csv(common.path(RAW_ALI, "pai_task_table.csv"), names=T.TASK_COLS)
    sel, stats = T.eligible_tasks(task)
    counts = pd.DataFrame(T.window_counts(sel))
    med = counts["count"].median()
    cand = counts[counts["count"] >= 0.6 * med].reset_index(drop=True)
    idx = np.unique(np.linspace(0, len(cand) - 1, n).astype(int))
    return sel, stats, cand.iloc[idx].to_dict("records")


def exp_margin(cfg, net):
    """统一保守裕度对照：所有支路同比例收紧 5%，其余与朴素规划相同。"""
    outdir = common.ensure_dir(common.path(ROUND2, "margin"))
    scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
    o = run_set(scen, cfg, outdir, "r2m", planner="conservative")
    rows = rows_for("main", "conservative", o)
    p = pair_row(o, "main", "conservative")
    pd.DataFrame(rows).to_csv(os.path.join(outdir, "groups.csv"), index=False, encoding="utf-8-sig")
    common.dump_json([p], os.path.join(outdir, "pairs.json"))
    print("[margin] 统一 5%% 裕度  A=%.3f B=%.3f C=%.3f  A-B=%.3f B-C=%.3f"
          % (p["A"], p["B"], p["C"], p["A_minus_B"], p["B_minus_C"]))
    return rows, [p]


def exp_holdout(cfg, net, n_windows=14):
    outdir = common.ensure_dir(common.path(ROUND2, "holdout"))
    sel, stats, wins = _holdout_windows(n_windows)
    all_keys = []
    for w in wins:
        in_w = T.window_tasks(sel, w["window_start_s"], n_tasks=600, seed=42)
        all_keys += list(zip(in_w["job_name"], in_w["task_name"]))
    print("[holdout] %d 个窗口, 待映射任务 %d 个, 扫描实例表" % (len(wins), len(all_keys)))
    mach = T.machine_lookup(common.path(INST_CSV), all_keys)
    print("[holdout] 机器号映射命中 %d / %d" % (len(mach), len(all_keys)))

    daily = pd.read_csv(common.path(PROFILE_DAILY))
    # 只保留小时序列完整的日期
    complete = daily.groupby("date").size()
    dates = sorted(complete[complete == 24].index)
    re_dates = [dates[i] for i in np.unique(np.linspace(0, len(dates) - 1, len(wins)).astype(int))]

    rows, pairs = [], []
    for k, (w, date) in enumerate(zip(wins, re_dates)):
        tasks_df, meta = T.build_tasks(RAW_ALI, w["window_start_s"], n_tasks=600, seed=42,
                                       inst_csv=None, machine_map=mach, sel=sel)
        meta["filters"] = stats
        scen_n = scenario_from(cfg, net, tasks_df.to_dict("records"), date, "ho_%02d" % k)
        tag = "ho_%02d" % k
        extra = dict(window=w["day_index"], re_date=str(date))
        o_n = run_set(scen_n, cfg, None, tag, planner="naive")
        rows += rows_for(tag, "naive", o_n, extra=extra)
        p_n = pair_row(o_n, tag, "naive", extra=extra)
        pairs.append(p_n)
        o_q = run_set(scen_n, cfg, None, tag, planner="qaware")
        rows += rows_for(tag, "qaware", o_q, extra=extra)
        p_q = pair_row(o_q, tag, "qaware", extra=extra)
        pairs.append(p_q)
        print("[holdout] %s window=%s re=%s | naive %.2f/%.2f/%.2f (B-C %+.2f) | qaware %.2f/%.2f/%.2f (B-C %+.2f)"
              % (tag, w["day_index"], date, p_n["A"], p_n["B"], p_n["C"], p_n["B_minus_C"],
                 p_q["A"], p_q["B"], p_q["C"], p_q["B_minus_C"]))
        # 每个窗口写盘一次，避免中途失败丢失已完成样本
        pd.DataFrame(rows).to_csv(os.path.join(outdir, "groups.csv"), index=False, encoding="utf-8-sig")
        pd.DataFrame(pairs).to_csv(os.path.join(outdir, "pairs.csv"), index=False, encoding="utf-8-sig")
    return rows, pairs


def exp_degeneracy(cfg, net):
    outdir = common.ensure_dir(common.path(ROUND2, "degeneracy"))
    scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
    a_free = experiment.run_group(scen, "A", cfg, caps=None, out_dir=None, tie_break=None)
    margin = float(cfg["objective"]["cap_margin"])
    caps = dict(cost=a_free["cost"] * margin, emissions=a_free["emissions_tco2"] * margin)
    rows = []
    for tb in (None, "min_migration", "max_migration"):
        for s in ("A", "B", "C"):
            r = experiment.run_group(scen, s, cfg, caps=caps, run_id="deg", out_dir=None, tie_break=tb)
            row = run_all._group_row("main", s, r)
            row["tie_break"] = str(tb)
            rows.append(row)
            print("[degeneracy] %s tie_break=%-14s curt=%.4f status=%s rounds=%s"
                  % (s, tb, r.get("curtail_mwh") or -1, r["status"], r["n_rounds"]))
    pd.DataFrame(rows).to_csv(os.path.join(outdir, "groups.csv"), index=False, encoding="utf-8-sig")
    return rows, []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all")
    args = ap.parse_args()
    todo = ["canonical", "qaware", "margin", "scan", "holdout", "degeneracy"] if args.what == "all" \
        else [x.strip() for x in args.what.split(",")]
    cfg, net = load_context()
    t0 = time.time()
    summary = {}
    if "canonical" in todo:
        _, p = exp_canonical(cfg, net)
        summary["canonical"] = p
    if "qaware" in todo:
        _, p = exp_qaware(cfg, net)
        summary["qaware"] = p
    if "margin" in todo:
        _, p = exp_margin(cfg, net)
        summary["margin"] = p
    if "scan" in todo:
        _, p = exp_scan(cfg, net)
        summary["scan"] = p
    if "degeneracy" in todo:
        r, _ = exp_degeneracy(cfg, net)
        summary["degeneracy"] = [dict(tie_break=x["tie_break"], curtail=x["curtail_mwh"]) for x in r]
    if "holdout" in todo:
        _, p = exp_holdout(cfg, net)
        summary["holdout"] = p
    common.dump_json(dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"), summary=summary),
                     common.path(ROUND2, "round2_summary.json"))
    print("[done] %.1f s" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
