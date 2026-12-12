#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""5-IDC 第二阶段全量跑批（WP1 主线/6 组合稳健性/非高斯爬坡/B-SSP + 储能补测）。

锁定参数（Phase 1 确认）：
  * 求解器 default_guard120s：默认求解器 + 单步 TimeLimit=120 s；禁用 BarHomogeneous=1；
  * 唯一工程主口径 min_migration；
  * 分片并行：6 进程 × 4 Gurobi 线程（--shard i/6 --threads 4）；
  * B-SSP 场景数 S=10；
  * 全部结果只写 results/v5idc/（冻结区零改动）。

子命令
------
    wp1_main     14 窗口 × 3 种子 × 3 档 NRMSE × 4 策略（A/B-Linear/B-AC/C-Rolling）
    wp1_oracle   C-perfect 完美预测（14 窗口，窗口级）
    wp1_robust   10% 子集 6 组合（3 tie × 2 solver）B-AC/C-Rolling
    wp1_ramp     10% 子集非高斯爬坡误差 A/B-AC/C-Rolling
    wp1_ssp      10% 子集 B-SSP（S=10）+ A/B-AC/C-Rolling
    ees_topup    A 160/220 MWh、B-Linear 140 MWh 补测
    merge_*      合并分片并生成统计（mean/CI/median/IQR/zero-share/Wilcoxon/AC 失败）
    all          = 以上全部（不含分片并行；单进程串行，仅供小规模复跑）
"""
import argparse
import copy
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_inputs as bi  # noqa: E402
import case14_5idc as C5  # noqa: E402
import common  # noqa: E402
import qaware as qa  # noqa: E402
import rolling  # noqa: E402
import round3 as R  # noqa: E402
import round4 as R4  # noqa: E402
import round4_models as R4M  # noqa: E402

ROOT = common.ROOT
V5 = "results/v5idc"
TIE = "min_migration"
TOL = 1e-4
LEVELS = (0.05, 0.10, 0.15)
SEEDS = (42, 43, 44)
STRATS = ("A", "B-Linear", "B-AC", "C-Rolling")
WP1 = ("A", "B-AC", "C-Rolling")
COMBOS = (("none", "default_guard120s", None),
          ("none", "barrier", {"method": 2, "seed": 42}),
          ("min_migration", "default_guard120s", None),
          ("min_migration", "barrier", {"method": 2, "seed": 42}),
          ("max_migration", "default_guard120s", None),
          ("max_migration", "barrier", {"method": 2, "seed": 42}))


def v5(*parts):
    return common.path(V5, *parts)


def ensure(*parts):
    return common.ensure_dir(v5(*parts))


def fmt(v, nd=4, dash="—"):
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return dash
    return dash if f != f else ("%%.%df" % nd) % f


# ==================================================================== 基础设施
def cfg_wp1(threads=4):
    """WP1 物理基线（base_load=0、迁移成本 0）+ 锁定参数 default_guard120s。"""
    c = C5._wp1_cfg(C5.load_cfg())
    c["runtime"] = dict(c["runtime"])
    c["runtime"]["threads"] = int(threads)
    c["runtime"]["time_limit_s"] = 120
    c.pop("solver", None)
    return c


def _cfg_variant(cfg, solver_sec):
    c = copy.deepcopy(cfg)
    if solver_sec:
        c["solver"] = dict(solver_sec)
    else:
        c.pop("solver", None)
    return c


def filter_windows(wins, spec):
    if not spec:
        return wins
    want = {x.strip() for x in str(spec).split(",") if x.strip()}
    return [w for w in wins if str(w["window_id"]) in want]


def windows5(cfg):
    net = bi.build_network(cfg)
    seed_site = int(cfg["five_idc"]["site_assignment_seed"])
    wins = []
    for w, tasks in C5._wp1_windows(cfg, cfg, seed_site):
        w2 = dict(w)
        w2["tasks"] = tasks
        wins.append(w2)
    return net, wins


def shard_windows(wins, shard):
    if not shard:
        return wins
    i, n = [int(x) for x in str(shard).split("/")]
    return wins[i::n]


def _scen(cfg, net, w):
    base, _, _ = R._scenario_from_window(cfg, net, w["tasks"], w["re_date"],
                                         w["window_id"])
    return base


def _caps(a_ref, margin):
    return R._caps(a_ref, margin)


def _row(w, nrmse, seed, strategy, res, **extra):
    row = dict(window_id=w["window_id"], re_date=w["re_date"],
               nrmse_pct=round(100.0 * float(nrmse)),
               seed=int(seed), strategy=strategy,
               curtail_mwh=R._r(res.get("curtail_mwh")),
               curtail_rate_pct=R._r(100.0 * (res.get("curtail_rate") or 0.0), 4),
               cost_usd=R._r(res.get("cost"), 3),
               emissions_tco2=R._r(res.get("emissions_tco2")),
               ac_ok=bool(res.get("ac_ok")), status=res.get("status"),
               rounds=int(res.get("n_rounds") or 0),
               wall_s=R._r(res.get("wall_s"), 3),
               da_curtail_mwh=R._r(res.get("da_curtail_mwh"), 4))
    row.update(extra)
    return row


def append(path, rows, keys):
    if rows:
        R._append_rows(path, rows, keys)


def _done(path, keys):
    return R._done_keys(path, keys)[0] if os.path.exists(path) else set()


def write_meta(path, **kw):
    kw.setdefault("created", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    kw.setdefault("grid", "ieee14_5idc")
    kw.setdefault("tie_break", TIE)
    kw.setdefault("solver", "default_guard120s (default Gurobi + TimeLimit=120 s)")
    kw.setdefault("forbidden", "BarHomogeneous=1（Phase-1 诊断确认病态慢路径）")
    common.dump_json(kw, path)


# ==================================================================== WP1 主线
def run_wp1_main(cfg, args):
    root = ensure("wp1_main")
    shard = getattr(args, "shard", None)
    path = os.path.join(root, "pairs_shard%s.csv" %
                        (str(shard).replace("/", "_") if shard else "all"))
    keys = ["nrmse_pct", "seed", "window_id", "strategy"]
    done = _done(path, keys)
    net, wins = windows5(cfg)
    wins = shard_windows(wins, shard)
    if args.limit_windows:
        wins = wins[:int(args.limit_windows)]
    print("[v5-p2] wp1_main shard=%s windows=%s" % (shard,
                                                    [w["window_id"] for w in wins]))
    t_all = time.time()
    for w in wins:
        wid = w["window_id"]
        base = _scen(cfg, net, w)
        a_rt = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "fixed",
                               tie_break=TIE)
        caps_rt = _caps(a_rt, float(cfg["objective"]["cap_margin"]))
        for nrmse in LEVELS:
            for seed in SEEDS:
                pending = [s for s in STRATS
                           if (round(100.0 * nrmse), int(seed), wid, s) not in done]
                if not pending:
                    continue
                t0 = time.time()
                fcast = rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                               base["wind_capacity"], base["pv_capacity"],
                                               float(nrmse),
                                               rho=float(cfg["forecast"]["rho"]),
                                               seed=int(seed),
                                               pv_night_floor=bool(cfg["forecast"]["pv_night_floor"]))
                scen_da = rolling.scenario_with_avail(base, fcast["wind_avail"],
                                                      fcast["pv_avail"],
                                                      name="%s_da" % wid)
                lim = qa.add_qaware_limits(cfg, scen_da)
                if lim:
                    scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
                a_da = rolling.ac_loop(scen_da, cfg, rolling._rates(scen_da, "naive"),
                                       "fixed", tie_break=TIE)
                caps_da = _caps(a_da, float(cfg["objective"]["cap_margin"]))
                out = rolling.run_sample(base, scen_da, cfg, caps_da=caps_da,
                                         caps_rt=caps_rt, tie_break=TIE,
                                         strategies=STRATS)
                rows = []
                for s, res in out.items():
                    res["wall_s"] = round(time.time() - t0, 3)
                    rows.append(_row(w, nrmse, seed, s, res,
                                     error_model="gaussian_ar1",
                                     sigma=R._r(fcast.get("sigma"), 6),
                                     nrmse_actual=R._r(100.0 * fcast["nrmse_actual"], 4)))
                append(path, rows, keys)
                print("[v5-p2] %s nrmse=%2d%% seed=%d | A=%s B-L=%s B-AC=%s C=%s (%.0fs)"
                      % (wid, round(100 * nrmse), seed,
                         fmt(out["A"].get("curtail_mwh"), 2),
                         fmt(out["B-Linear"].get("curtail_mwh"), 2),
                         fmt(out["B-AC"].get("curtail_mwh"), 2),
                         fmt(out["C-Rolling"].get("curtail_mwh"), 2),
                         time.time() - t0))
    print("[v5-p2] wp1_main 分片完成（%.1f 分钟）-> %s"
          % ((time.time() - t_all) / 60.0, common.relpath(path)))


def run_wp1_oracle(cfg, args):
    root = ensure("wp1_main")
    shard = getattr(args, "shard", None)
    path = os.path.join(root, "oracle_shard%s.csv" %
                        (str(shard).replace("/", "_") if shard else "all"))
    keys = ["window_id"]
    done = _done(path, keys)
    net, wins = windows5(cfg)
    wins = shard_windows(wins, shard)
    if args.limit_windows:
        wins = wins[:int(args.limit_windows)]
    rows = []
    for w in wins:
        if w["window_id"] in done:
            continue
        base = _scen(cfg, net, w)
        res = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "flex",
                              tie_break=TIE)
        rows.append(dict(window_id=w["window_id"], re_date=w["re_date"],
                         curtail_mwh=R._r(res.get("curtail_mwh")),
                         cost_usd=R._r(res.get("cost"), 3),
                         emissions_tco2=R._r(res.get("emissions_tco2")),
                         ac_ok=bool(res.get("ac_ok")), status=res.get("status"),
                         rounds=int(res.get("n_rounds") or 0)))
        append(path, rows[-1:], keys)
        print("[v5-p2] C-perfect %s curt=%s ac=%s"
              % (w["window_id"], fmt(res.get("curtail_mwh"), 2), res.get("ac_ok")))
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
    print("[v5-p2] wp1_oracle 分片完成 -> %s" % common.relpath(path))


def run_wp1_robust(cfg, args):
    root = ensure("wp1_robust")
    shard = getattr(args, "shard", None)
    path = os.path.join(root, "pairs_shard%s.csv" %
                        (str(shard).replace("/", "_") if shard else "all"))
    keys = ["combo", "window_id", "seed", "strategy"]
    done = _done(path, keys)
    net, wins = windows5(cfg)
    if getattr(args, "windows", None):
        wins = filter_windows(wins, args.windows)
    else:
        wins = shard_windows(wins, shard)
    if args.limit_windows:
        wins = wins[:int(args.limit_windows)]
    for w in wins:
        wid = w["window_id"]
        base = _scen(cfg, net, w)
        a_rt = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "fixed",
                               tie_break=TIE)
        caps_rt = _caps(a_rt, float(cfg["objective"]["cap_margin"]))
        for tie, solver_name, solver_sec in COMBOS:
            c_cfg = _cfg_variant(cfg, solver_sec)
            for seed in SEEDS:
                pending = [s for s in WP1
                           if ("%s|%s" % (tie, solver_name), wid, int(seed), s) not in done]
                if not pending:
                    continue
                t0 = time.time()
                fcast = rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                               base["wind_capacity"], base["pv_capacity"],
                                               0.10, rho=float(cfg["forecast"]["rho"]),
                                               seed=int(seed),
                                               pv_night_floor=bool(cfg["forecast"]["pv_night_floor"]))
                scen_da = rolling.scenario_with_avail(base, fcast["wind_avail"],
                                                      fcast["pv_avail"],
                                                      name="%s_da" % wid)
                lim = qa.add_qaware_limits(c_cfg, scen_da)
                if lim:
                    scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
                a_da = rolling.ac_loop(scen_da, c_cfg, rolling._rates(scen_da, "naive"),
                                       "fixed", tie_break=tie)
                caps_da = _caps(a_da, float(cfg["objective"]["cap_margin"]))
                out = rolling.run_sample(base, scen_da, c_cfg, caps_da=caps_da,
                                         caps_rt=caps_rt, tie_break=tie,
                                         strategies=WP1)
                rows = []
                for s, res in out.items():
                    res["wall_s"] = round(time.time() - t0, 3)
                    rows.append(_row(w, 0.10, seed, s, res, combo="%s|%s" % (tie, solver_name),
                                     tie_break=tie, solver=solver_name,
                                     solver_params=json.dumps(solver_sec, ensure_ascii=False)))
                append(path, rows, keys)
                print("[v5-p2] robust %-25s %s seed=%d B-AC=%s C=%s (%.0fs)"
                      % ("%s|%s" % (tie, solver_name), wid, seed,
                         fmt(out["B-AC"].get("curtail_mwh"), 2),
                         fmt(out["C-Rolling"].get("curtail_mwh"), 2),
                         time.time() - t0))
    print("[v5-p2] wp1_robust 分片完成 -> %s" % common.relpath(path))


def _sample_pipeline(cfg, base, caps_rt, fcast, strategies):
    scen_da = rolling.scenario_with_avail(base, fcast["wind_avail"],
                                          fcast["pv_avail"],
                                          name=base["name"] + "_da")
    lim = qa.add_qaware_limits(cfg, scen_da)
    if lim:
        scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
    a_da = rolling.ac_loop(scen_da, cfg, rolling._rates(scen_da, "naive"), "fixed",
                           tie_break=TIE)
    caps_da = _caps(a_da, float(cfg["objective"]["cap_margin"]))
    out = rolling.run_sample(base, scen_da, cfg, caps_da=caps_da, caps_rt=caps_rt,
                             tie_break=TIE, strategies=strategies)
    return scen_da, caps_da, out


def run_wp1_ramp(cfg, args):
    root = ensure("wp1_ramp")
    shard = getattr(args, "shard", None)
    path = os.path.join(root, "pairs_shard%s.csv" %
                        (str(shard).replace("/", "_") if shard else "all"))
    keys = ["window_id", "seed", "strategy"]
    done = _done(path, keys)
    net, wins = windows5(cfg)
    wins = shard_windows(wins, shard)
    if args.limit_windows:
        wins = wins[:int(args.limit_windows)]
    for w in wins:
        base = _scen(cfg, net, w)
        a_rt = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "fixed",
                               tie_break=TIE)
        caps_rt = _caps(a_rt, float(cfg["objective"]["cap_margin"]))
        for seed in SEEDS:
            pending = [s for s in WP1
                       if (w["window_id"], int(seed), s) not in done]
            if not pending:
                continue
            t0 = time.time()
            fcast = R4M.ramp_forecast(base["wind_avail"], base["pv_avail"],
                                      base["wind_capacity"], base["pv_capacity"],
                                      0.10, rho=float(cfg["forecast"]["rho"]),
                                      seed=int(seed),
                                      pv_night_floor=bool(cfg["forecast"]["pv_night_floor"]))
            scen_da, caps_da, out = _sample_pipeline(cfg, base, caps_rt, fcast, WP1)
            rows = []
            for s, res in out.items():
                res["wall_s"] = round(time.time() - t0, 3)
                rows.append(_row(w, 0.10, seed, s, res,
                                 error_model="heavy_tail_ramp_ar1",
                                 sigma=R._r(fcast.get("sigma"), 6),
                                 nrmse_actual=R._r(100.0 * fcast["nrmse_actual"], 4),
                                 ramp_lag=float(fcast.get("lag")),
                                 student_t_df=float(fcast.get("df"))))
            append(path, rows, keys)
            print("[v5-p2] ramp %s seed=%d A=%s B-AC=%s C=%s (%.0fs)"
                  % (w["window_id"], seed, fmt(out["A"].get("curtail_mwh"), 2),
                     fmt(out["B-AC"].get("curtail_mwh"), 2),
                     fmt(out["C-Rolling"].get("curtail_mwh"), 2),
                     time.time() - t0))
    print("[v5-p2] wp1_ramp 分片完成 -> %s" % common.relpath(path))


def run_wp1_ssp(cfg, args):
    root = ensure("wp1_ssp")
    shard = getattr(args, "shard", None)
    path = os.path.join(root, "pairs_shard%s.csv" %
                        (str(shard).replace("/", "_") if shard else "all"))
    keys = ["window_id", "seed", "strategy"]
    done = _done(path, keys)
    net, wins = windows5(cfg)
    wins = shard_windows(wins, shard)
    if args.limit_windows:
        wins = wins[:int(args.limit_windows)]
    S = int(getattr(args, "ssp_scenarios", 10) or 10)
    for w in wins:
        base = _scen(cfg, net, w)
        a_rt = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "fixed",
                               tie_break=TIE)
        caps_rt = _caps(a_rt, float(cfg["objective"]["cap_margin"]))
        for seed in SEEDS:
            need = [s for s in WP1 + ("B-SSP",)
                    if (w["window_id"], int(seed), s) not in done]
            if not need:
                continue
            t0 = time.time()
            fcast = rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                           base["wind_capacity"], base["pv_capacity"],
                                           0.10, rho=float(cfg["forecast"]["rho"]),
                                           seed=int(seed),
                                           pv_night_floor=bool(cfg["forecast"]["pv_night_floor"]))
            scen_da, caps_da, out = _sample_pipeline(cfg, base, caps_rt, fcast, WP1)
            rows = []
            for s, res in out.items():
                if s not in need:
                    continue
                res["wall_s"] = round(time.time() - t0, 3)
                rows.append(_row(w, 0.10, seed, s, res,
                                 error_model="gaussian_ar1",
                                 sigma=R._r(fcast.get("sigma"), 6)))
            if "B-SSP" in need:
                scens = R4._ssp_scenarios(cfg, scen_da, S)
                rate_q = rolling._rates(scen_da, "qaware")
                t_plan = time.time()
                plan = R4.TwoStagePlan(cfg, scen_da, scens, caps=caps_da,
                                       rate_plan=rate_q, tie_break=TIE,
                                       name="bssp_%s_s%d" % (w["window_id"], seed)).solve()
                plan_wall = time.time() - t_plan
                if plan.get("solve_status") == "OPTIMAL":
                    res = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"),
                                          "flex", x_fix=np.asarray(plan["x"], dtype=float),
                                          caps=caps_rt, tie_break=TIE)
                    res["wall_s"] = round(plan_wall, 3)
                    rows.append(_row(w, 0.10, seed, "B-SSP", res,
                                     error_model="gaussian_ar1",
                                     da_curtail_mwh=R._r(plan.get("curtail_expected_mwh"), 4),
                                     plan_cost_usd=R._r(plan.get("cost_expected_usd"), 3),
                                     plan_emissions_tco2=R._r(plan.get("emissions_expected_tco2"), 3),
                                     ssp_solve_s=round(plan_wall, 3), ssp_S=int(S),
                                     cap_relaxed=bool(plan.get("cap_relaxed", False))))
                else:
                    rows.append(_row(w, 0.10, seed, "B-SSP",
                                     dict(status="PLAN_%s" % plan.get("solve_status"),
                                          curtail_mwh=None, ac_ok=False),
                                     error_model="gaussian_ar1",
                                     ssp_solve_s=round(plan_wall, 3), ssp_S=int(S)))
            append(path, rows, keys)
            print("[v5-p2] ssp %s seed=%d B-AC=%s C=%s B-SSP=%s (%.0fs)"
                  % (w["window_id"], seed,
                     fmt(next((r["curtail_mwh"] for r in rows if r["strategy"] == "B-AC"), None), 2),
                     fmt(next((r["curtail_mwh"] for r in rows if r["strategy"] == "C-Rolling"), None), 2),
                     fmt(next((r["curtail_mwh"] for r in rows if r["strategy"] == "B-SSP"), None), 2),
                     time.time() - t0))
    print("[v5-p2] wp1_ssp 分片完成 -> %s" % common.relpath(path))


# ==================================================================== 统计与合并
def _dist(x):
    arr = [v for v in x if v is not None and not (isinstance(v, float) and np.isnan(v))]
    return R._dist_stats(arr)


def _paired(a, b):
    return R4._paired_stats(a, b)


METRICS = ("curtail_mwh", "cost_usd", "emissions_tco2")
PAIRS = (("B-Linear", "A"), ("B-AC", "A"), ("C-Rolling", "A"),
         ("B-AC", "B-Linear"), ("C-Rolling", "B-Linear"),
         ("B-AC", "C-Rolling"))


def _stats_block(df, strategies, extra_ac=True):
    out = {}
    for s in strategies:
        sub = df[df["strategy"] == s]
        rec = {}
        for m in METRICS:
            rec[m] = _dist(sub[m].values)
            if extra_ac:
                rec[m]["n_ac_fail"] = int((~sub["ac_ok"].astype(bool)).sum())
                rec[m]["n_rows"] = int(len(sub))
        out[s] = rec
    return out


def _paired_block(df, strategies, pairs=PAIRS):
    piv = {m: df.pivot_table(index=["window_id", "seed"], columns="strategy",
                             values=m, aggfunc="first") for m in METRICS}
    out = {}
    for a, b in pairs:
        if a not in df["strategy"].values or b not in df["strategy"].values:
            continue
        for m in METRICS:
            p = piv[m]
            if a not in p.columns or b not in p.columns:
                continue
            out["%s_minus_%s_%s" % (a, b, m)] = _paired(p[a].values, p[b].values)
    return out


def _zero_share(vals):
    return _dist(vals)["zero_share"] if len(vals) else None


def merge_wp1_main(cfg):
    root = ensure("wp1_main")
    frames, orc = [], []
    for f in sorted(os.listdir(root)):
        if f.startswith("pairs_shard") and f.endswith(".csv"):
            frames.append(pd.read_csv(os.path.join(root, f), encoding="utf-8-sig"))
    if not frames:
        if os.path.exists(os.path.join(root, "pairs.csv")):
            df = pd.read_csv(os.path.join(root, "pairs.csv"), encoding="utf-8-sig")
        else:
            print("[v5-p2][merge] 无 wp1_main 分片")
            return None
    else:
        df = pd.concat(frames, ignore_index=True)
        df = df.drop_duplicates(subset=["nrmse_pct", "seed", "window_id", "strategy"],
                                keep="last")
        df = df.sort_values(["nrmse_pct", "window_id", "seed", "strategy"])
        df.to_csv(os.path.join(root, "pairs.csv"), index=False, encoding="utf-8-sig")
        for f in sorted(os.listdir(root)):
            if f.startswith("pairs_shard"):
                os.remove(os.path.join(root, f))
    for f in sorted(os.listdir(root)):
        if f.startswith("oracle_shard") and f.endswith(".csv"):
            orc.append(pd.read_csv(os.path.join(root, f), encoding="utf-8-sig"))
    if orc:
        odf = pd.concat(orc, ignore_index=True).drop_duplicates(subset=["window_id"])
        odf = odf.sort_values("window_id")
        odf.to_csv(os.path.join(root, "oracle.csv"), index=False, encoding="utf-8-sig")
        for f in sorted(os.listdir(root)):
            if f.startswith("oracle_shard"):
                os.remove(os.path.join(root, f))
    else:
        op = os.path.join(root, "oracle.csv")
        odf = pd.read_csv(op, encoding="utf-8-sig") if os.path.exists(op) else None
    # 统计：三个指标 × 四策略 + 配对 + 分解
    summary = dict(
        scope="5-IDC WP1 14 窗口 × 3 种子 × 3 档 NRMSE（5/10/15%）",
        solver="default_guard120s + min_migration",
        n_samples=int(len(df[df["strategy"] == "C-Rolling"])),
        n_windows=int(df["window_id"].nunique()),
        stats=_stats_block(df, STRATS),
        paired=_paired_block(df, STRATS),
        by_nrmse={},
    )
    for lv in LEVELS:
        sub = df[df["nrmse_pct"] == round(100.0 * lv)]
        summary["by_nrmse"][str(round(100 * lv))] = dict(
            n=int(len(sub[sub["strategy"] == "C-Rolling"])),
            stats=_stats_block(sub, STRATS),
            paired=_paired_block(sub, STRATS))
    # C-perfect 与信息×灵活性分解
    if odf is not None and len(odf):
        summary["c_perfect"] = dict(
            n=int(len(odf)),
            stats={m: _dist(odf[m].values) for m in METRICS},
            ac_fail=int((~odf["ac_ok"].astype(bool)).sum()),
        )
        dec = []
        for lv in list(LEVELS) + [None]:
            sub = df if lv is None else df[df["nrmse_pct"] == round(100.0 * lv)]
            tag = "all" if lv is None else str(round(100 * lv))
            for m, unit in (("curtail_mwh", "MWh"), ("cost_usd", "USD"),
                            ("emissions_tco2", "tCO2")):
                def _mean(strat):
                    v = sub[sub["strategy"] == strat][m].dropna()
                    return float(v.mean()) if len(v) else None
                a, b, c = _mean("A"), _mean("B-AC"), _mean("C-Rolling")
                cp = float(odf[m].dropna().mean())
                dec.append(dict(nrmse_pct=tag, metric=m, unit=unit,
                                A_err=a, B_err=b, C_err=c, C_perfect=cp,
                                evpi=None if c is None else c - cp,
                                frozen=None if (b is None or c is None) else b - c,
                                total=None if b is None else b - cp,
                                n_level=int(len(sub[sub["strategy"] == "C-Rolling"]))))
        pd.DataFrame(dec).to_csv(os.path.join(root, "decomposition.csv"),
                                 index=False, encoding="utf-8-sig")
        summary["decomposition"] = dec
        # 逐窗口反常诊断：C_err(跨种子均值) 不应显著低于 C_perfect
        perf = odf.set_index("window_id")["curtail_mwh"].to_dict()
        p10 = df[(df["nrmse_pct"] == 10) & (df["strategy"] == "C-Rolling")]
        diag = []
        for wid, g in p10.groupby("window_id"):
            c_err = float(g["curtail_mwh"].mean())
            cp = perf.get(wid)
            if cp is None:
                continue
            diag.append(dict(window_id=wid, c_err_mean=R._r(c_err),
                             c_perfect=R._r(cp), gap=R._r(c_err - cp),
                             anomaly=bool(c_err < cp - 1e-6)))
        pd.DataFrame(diag).to_csv(os.path.join(root, "oracle_diag.csv"),
                                  index=False, encoding="utf-8-sig")
        summary["oracle_diag"] = diag
    common.dump_json(summary, os.path.join(root, "summary.json"))
    # 扁平 CSV 便于报告
    rows = []
    for s in STRATS:
        for m in METRICS:
            st = summary["stats"][s][m]
            rows.append(dict(strategy=s, metric=m, **{k: st.get(k) for k in
                                                      ("n", "mean", "median", "iqr",
                                                       "ci_lo", "ci_hi", "zero_share",
                                                       "n_ac_fail")}))
    pd.DataFrame(rows).to_csv(os.path.join(root, "summary.csv"), index=False,
                              encoding="utf-8-sig")
    write_meta(os.path.join(root, "meta.json"), scope=summary["scope"],
               n_samples=summary["n_samples"], oracle_windows=len(odf) if odf is not None else 0,
               levels=[round(100 * v) for v in LEVELS], seeds=list(SEEDS))
    print("[v5-p2][merge] wp1_main：%d 样本 -> %s" % (len(df), common.relpath(root)))
    return df


def merge_wp1_oracle(cfg):
    # 由 merge_wp1_main 统一处理 oracle；此处独立调用时调用同逻辑
    return merge_wp1_main(cfg)


def merge_wp1_robust(cfg):
    root = ensure("wp1_robust")
    frames = [pd.read_csv(os.path.join(root, f), encoding="utf-8-sig")
              for f in sorted(os.listdir(root))
              if f.startswith("pairs_shard") and f.endswith(".csv")]
    if frames:
        df = pd.concat(frames, ignore_index=True).drop_duplicates(
            subset=["combo", "window_id", "seed", "strategy"], keep="last")
        df.to_csv(os.path.join(root, "pairs.csv"), index=False, encoding="utf-8-sig")
        for f in sorted(os.listdir(root)):
            if f.startswith("pairs_shard"):
                os.remove(os.path.join(root, f))
    else:
        df = pd.read_csv(os.path.join(root, "pairs.csv"), encoding="utf-8-sig")
    combos = sorted(df["combo"].unique())
    out = dict(scope="5-IDC WP1 10% NRMSE 42 样本 × 6 组合（3 tie × 2 solver）",
               solver="default_guard120s / barrier", n_samples=int(
                   len(df[(df["combo"] == combos[0]) & (df["strategy"] == "C-Rolling")])),
               combos={})
    for cb in combos:
        sub = df[df["combo"] == cb]
        rec = dict(stats=_stats_block(sub, WP1), paired={})
        for m in METRICS:
            piv = sub.pivot_table(index=["window_id", "seed"], columns="strategy",
                                  values=m, aggfunc="first")
            if "B-AC" in piv.columns and "C-Rolling" in piv.columns:
                rec["paired"][m] = _paired(piv["B-AC"].values, piv["C-Rolling"].values)
        out["combos"][cb] = rec
    # 论文措辞边界：6 组合中 B-AC−C 的符号/显著性一致性
    signs, ps = [], []
    for cb in combos:
        p = out["combos"][cb]["paired"].get("curtail_mwh") or {}
        signs.append(p.get("mean"))
        ps.append(p.get("p_two"))
    robust_sign = all(v is not None and v > 0 for v in signs)
    robust_sig = all(v is not None and v < 0.05 for v in ps)
    out["wording_boundary"] = dict(
        sign_positive_all=bool(robust_sign),
        p_lt_005_all=bool(robust_sig),
        max_abs_diff_across_combos=float(np.max([abs(v) for v in signs
                                                 if v is not None])) if signs else None,
        message=("6 组合下 B-AC−C 弃电差均 >0 且 p<0.05：结论对 tie-break/求解器稳健"
                 if (robust_sign and robust_sig) else
                 "B-AC−C 弃电差在部分组合下方向/显著性不稳定：论文措辞需限定为"
                 "“默认口径（min_migration+default_guard120s）下的显著差异”"))
    common.dump_json(out, os.path.join(root, "summary.json"))
    rows = []
    for cb in combos:
        for s in WP1:
            for m in METRICS:
                st = out["combos"][cb]["stats"][s][m]
                rows.append(dict(combo=cb, strategy=s, metric=m,
                                 mean=st.get("mean"), median=st.get("median"),
                                 iqr=st.get("iqr"), ci_lo=st.get("ci_lo"),
                                 ci_hi=st.get("ci_hi"),
                                 zero_share=st.get("zero_share"),
                                 n_ac_fail=st.get("n_ac_fail")))
    pd.DataFrame(rows).to_csv(os.path.join(root, "summary.csv"), index=False,
                              encoding="utf-8-sig")
    write_meta(os.path.join(root, "meta.json"), **out["wording_boundary"])
    print("[v5-p2][merge] wp1_robust：%d 组合 × %d 样本" % (len(combos), out["n_samples"]))
    return out


def merge_wp1_ramp(cfg):
    root = ensure("wp1_ramp")
    frames = [pd.read_csv(os.path.join(root, f), encoding="utf-8-sig")
              for f in sorted(os.listdir(root))
              if f.startswith("pairs_shard") and f.endswith(".csv")]
    if frames:
        df = pd.concat(frames, ignore_index=True).drop_duplicates(
            subset=["window_id", "seed", "strategy"], keep="last")
        df.to_csv(os.path.join(root, "pairs.csv"), index=False, encoding="utf-8-sig")
        for f in sorted(os.listdir(root)):
            if f.startswith("pairs_shard"):
                os.remove(os.path.join(root, f))
    else:
        df = pd.read_csv(os.path.join(root, "pairs.csv"), encoding="utf-8-sig")
    out = dict(scope="5-IDC WP1 10% NRMSE 42 样本 · 非高斯厚尾+爬坡滞后误差",
               error_model="heavy_tail_ramp_ar1",
               solver="default_guard120s + min_migration",
               n_samples=int(len(df[df["strategy"] == "C-Rolling"])),
               stats=_stats_block(df, WP1), paired=_paired_block(df, WP1))
    # 与主表 10% 高斯结果对照（只读结果文件）
    gauss = None
    mp = os.path.join(common.path(V5), "wp1_main", "pairs.csv")
    if os.path.exists(mp):
        g = pd.read_csv(mp, encoding="utf-8-sig")
        g10 = g[(g["nrmse_pct"] == 10) & (g["strategy"].isin(["B-AC", "C-Rolling"]))]
        piv = g10.pivot_table(index=["window_id", "seed"], columns="strategy",
                              values="curtail_mwh", aggfunc="first")
        if {"B-AC", "C-Rolling"}.issubset(piv.columns):
            gauss = _paired(piv["B-AC"].values, piv["C-Rolling"].values)
    out["gaussian_reference_10pct"] = gauss
    common.dump_json(out, os.path.join(root, "summary.json"))
    rows = []
    for s in WP1:
        for m in METRICS:
            st = out["stats"][s][m]
            rows.append(dict(strategy=s, metric=m,
                             mean=st.get("mean"), median=st.get("median"),
                             iqr=st.get("iqr"), ci_lo=st.get("ci_lo"),
                             ci_hi=st.get("ci_hi"), zero_share=st.get("zero_share"),
                             n_ac_fail=st.get("n_ac_fail")))
    pd.DataFrame(rows).to_csv(os.path.join(root, "summary.csv"), index=False,
                              encoding="utf-8-sig")
    write_meta(os.path.join(root, "meta.json"), scope=out["scope"],
               n_samples=out["n_samples"])
    print("[v5-p2][merge] wp1_ramp：%d 样本" % out["n_samples"])
    return out


def merge_wp1_ssp(cfg):
    root = ensure("wp1_ssp")
    frames = [pd.read_csv(os.path.join(root, f), encoding="utf-8-sig")
              for f in sorted(os.listdir(root))
              if f.startswith("pairs_shard") and f.endswith(".csv")]
    if frames:
        df = pd.concat(frames, ignore_index=True).drop_duplicates(
            subset=["window_id", "seed", "strategy"], keep="last")
        df.to_csv(os.path.join(root, "pairs.csv"), index=False, encoding="utf-8-sig")
        for f in sorted(os.listdir(root)):
            if f.startswith("pairs_shard"):
                os.remove(os.path.join(root, f))
    else:
        df = pd.read_csv(os.path.join(root, "pairs.csv"), encoding="utf-8-sig")
    strategies = ("A", "B-AC", "C-Rolling", "B-SSP")
    out = dict(scope="5-IDC WP1 10% NRMSE 42 样本 · B-SSP S=10（gaussian AR(1) 场景）",
               solver="default_guard120s + min_migration", S=10,
               n_samples=int(len(df[df["strategy"] == "C-Rolling"])),
               stats=_stats_block(df, strategies),
               paired=_paired_block(df, strategies, pairs=(
                   ("B-SSP", "B-AC"), ("B-SSP", "C-Rolling"),
                   ("B-AC", "C-Rolling"))))
    ssp_df = df[df["strategy"] == "B-SSP"]
    ss = ssp_df["ssp_solve_s"].dropna().values.astype(float)
    out["ssp_solve_s"] = dict(mean=R._r(ss.mean(), 3) if ss.size else None,
                              median=R._r(np.median(ss), 3) if ss.size else None,
                              max=R._r(ss.max(), 3) if ss.size else None)
    out["ac_fail"] = {s: int((~df[df["strategy"] == s]["ac_ok"].astype(bool)).sum())
                      for s in strategies}
    common.dump_json(out, os.path.join(root, "summary.json"))
    rows = []
    for s in strategies:
        for m in METRICS:
            st = out["stats"][s][m]
            rows.append(dict(strategy=s, metric=m,
                             mean=st.get("mean"), median=st.get("median"),
                             iqr=st.get("iqr"), ci_lo=st.get("ci_lo"),
                             ci_hi=st.get("ci_hi"), zero_share=st.get("zero_share"),
                             n_ac_fail=st.get("n_ac_fail")))
    pd.DataFrame(rows).to_csv(os.path.join(root, "summary.csv"), index=False,
                              encoding="utf-8-sig")
    write_meta(os.path.join(root, "meta.json"), scope=out["scope"],
               n_samples=out["n_samples"], S=10)
    print("[v5-p2][merge] wp1_ssp：%d 样本，SSP 求解均值 %s s"
          % (out["n_samples"], fmt((out["ssp_solve_s"] or {}).get("mean"), 2)))
    return out


# ==================================================================== 储能补测
def run_ees_topup(cfg, args):
    import v5idc_phase1 as P1
    root = common.path(V5, "ees_and_cost")
    adir = common.ensure_dir(os.path.join(root, "artifacts"))
    scen = C5.load_scenarios(cfg)["main"]
    a0, caps = P1.caps_from_a(scen, cfg)
    ndc = len(scen["dc_buses"])
    specs = [("A", 160.0), ("A", 220.0), ("B-Linear", 140.0)]
    import time as _t
    rows = []
    for strat_label, total in specs:
        ees = dict(e_max_mwh=[round(total / ndc, 6)] * ndc,
                   p_max_mw=[round(0.5 * total / ndc, 6)] * ndc,
                   eta=float(cfg["ees"]["eta"]),
                   soc_min=float(cfg["ees"]["soc_min"]),
                   soc_max=float(cfg["ees"]["soc_max"]),
                   soc_init=float(cfg["ees"]["soc_init"]))
        strat = "A" if strat_label == "A" else "B"
        t0 = _t.time()
        res = R._static_run(scen, strat, cfg, caps=caps, planner="naive",
                            tie_break=TIE, ees_cfg=ees, keep_sol=True)
        row = P1.record(adir, scen, "ees_%03d" % int(total), strat_label, res, caps,
                        "ees_cost", _t.time() - t0, ees_mwh=total,
                        extra=dict(ees_per_site_mwh=round(total / ndc, 6)))
        rows.append(row)
        print("[v5-p2] ees_topup %s %5.1f MWh curt=%s ac=%s"
              % (strat_label, total, fmt(res.get("curtail_mwh"), 3),
                 res.get("ac_ok")))
    path = os.path.join(root, "ees_scan.csv")
    old = pd.read_csv(path, encoding="utf-8-sig")
    new = pd.DataFrame(rows)
    df = pd.concat([old, new], ignore_index=True)
    df = df.drop_duplicates(subset=["scenario", "strategy", "ees_mwh_total"],
                            keep="last")
    df = df.sort_values(["strategy", "ees_mwh_total"])
    df.to_csv(path, index=False, encoding="utf-8-sig")
    # 重算精确等效容量（线性插值；可达零弃电）
    meta = json.load(open(os.path.join(root, "ees_and_cost_meta.json"),
                          encoding="utf-8"))
    # “零弃电”按残差 <= 1e-4 MWh 判定（与产物级容差一致）
    target = 1e-4
    eq = {}
    for st in ("A", "B-Linear"):
        sub = df[(df["strategy"] == st) & df["curtail_mwh"].notna()]
        sub = sub.sort_values("ees_mwh_total")
        xs = [float(v) for v in sub["ees_mwh_total"]]
        ys = [float(v) for v in sub["curtail_mwh"]]
        if ys and ys[-1] <= target + 1e-9:
            for i in range(1, len(xs)):
                if ys[i] <= target + 1e-9:
                    if abs(ys[i] - ys[i - 1]) < 1e-12:
                        eq[st] = xs[i]
                    else:
                        eq[st] = xs[i - 1] + (ys[i - 1] - target) * (
                            xs[i] - xs[i - 1]) / (ys[i - 1] - ys[i])
                    break
        else:
            eq[st] = None
    meta["equivalent_ees_mwh"] = {k: (None if v is None else round(float(v), 2))
                                  for k, v in eq.items()}
    meta["equivalent_ees_note"] = "Phase-2 补测 160/220/140 MWh 后按末段线性插值"
    meta["created"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    common.dump_json(meta, os.path.join(root, "ees_and_cost_meta.json"))
    print("[v5-p2] ees_topup：等效容量 %s" % json.dumps(eq, ensure_ascii=False))


# ==================================================================== 入口
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all",
                    help="wp1_main,wp1_oracle,wp1_robust,wp1_ramp,wp1_ssp,"
                         "ees_topup,merge_wp1_main,merge_wp1_robust,merge_wp1_ramp,"
                         "merge_wp1_ssp,merge_all,all")
    ap.add_argument("--shard", default=None, help="i/n")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--limit-windows", type=int, default=0)
    ap.add_argument("--ssp-scenarios", type=int, default=10)
    ap.add_argument("--windows", default=None,
                    help="仅处理指定窗口（逗号分隔，用于长尾窗口拆分）")
    args = ap.parse_args(argv)
    cfg = cfg_wp1(threads=args.threads)
    t0 = time.time()
    todo = [x.strip() for x in args.what.split(",") if x.strip()]
    if "all" in todo:
        todo = ["wp1_main", "wp1_oracle", "wp1_robust", "wp1_ramp", "wp1_ssp",
                "ees_topup", "merge_all"]
    for what in todo:
        if what == "wp1_main":
            run_wp1_main(cfg, args)
        elif what == "wp1_oracle":
            run_wp1_oracle(cfg, args)
        elif what == "wp1_robust":
            run_wp1_robust(cfg, args)
        elif what == "wp1_ramp":
            run_wp1_ramp(cfg, args)
        elif what == "wp1_ssp":
            run_wp1_ssp(cfg, args)
        elif what == "ees_topup":
            run_ees_topup(cfg, args)
        elif what == "merge_wp1_main":
            merge_wp1_main(cfg)
        elif what == "merge_wp1_robust":
            merge_wp1_robust(cfg)
        elif what == "merge_wp1_ramp":
            merge_wp1_ramp(cfg)
        elif what == "merge_wp1_ssp":
            merge_wp1_ssp(cfg)
        elif what == "merge_all":
            for fn in (merge_wp1_main, merge_wp1_robust, merge_wp1_ramp,
                       merge_wp1_ssp):
                try:
                    fn(cfg)
                except Exception as exc:  # noqa: BLE001
                    print("[v5-p2][warn] %s 失败：%s" % (fn.__name__, exc))
        else:
            raise SystemExit("未知子命令：%s" % what)
    print("[v5-p2] %s 完成（%.1f 分钟）" % (args.what, (time.time() - t0) / 60.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
