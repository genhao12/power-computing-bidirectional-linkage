#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""5-IDC WP1 退化 LP 长尾诊断（第一阶段任务 B，为第二阶段全量跑批铺路）。

复现 `e4c4ba6` 试跑 5-IDC WP1 时 ``ho_00 / seed=44`` 样本的退化 LP 长尾
（`results/round3/case14_5idc/wp1_10pct_skipped.json` 记录：第 3 个样本 >20 min），
并对比 3-4 组 Gurobi 参数在退化样本上的耗时与解一致性；再给出推荐参数下 6 样本
平均耗时与第二阶段（WP1 126 + C-perfect 42 + 爬坡 42 + B-SSP 42）的并行墙钟预估。

所有输出独立写入 ``results/v5idc/``（仅本文件之外不写结果目录）；子进程日志
（events.jsonl / stdout）同样落在 ``results/v5idc/wp1_diag_logs/``。

用法
----
    python code/v5idc_wp1_diag.py --what reproduce,params,six,project
    python code/v5idc_wp1_diag.py --what all
"""
import argparse
import copy
import json
import os
import subprocess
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
DIAG = os.path.join(V5, "wp1_diag.json")
LOGDIR = os.path.join(V5, "wp1_diag_logs")
SCRIPT = os.path.abspath(__file__)

# 候选求解器参数（第一阶段任务 B：3-4 组 + 默认参照）
PARAM_GROUPS = [
    ("default", None),
    ("barrier", {"Method": 2, "Seed": 42}),
    ("barrier_homogeneous", {"Method": 2, "Seed": 42, "BarHomogeneous": 1}),
    ("barrier_numericfocus1", {"Method": 2, "Seed": 42, "NumericFocus": 1}),
    ("dual_simplex", {"Method": 1, "Seed": 42}),
    ("default_guard120s", "GUARD120"),   # 单步超时保护：time_limit_s=120
]


# ==================================================================== 子进程 worker
def _ev(fh, **kw):
    kw["ts"] = round(time.time(), 3)
    fh.write(json.dumps(kw, ensure_ascii=False) + "\n")
    fh.flush()


def _base_cfg(payload):
    cfg = C5._wp1_cfg(C5.load_cfg())
    if payload.get("solver"):
        cfg["solver"] = copy.deepcopy(payload["solver"])
    else:
        cfg.pop("solver", None)
    if payload.get("threads"):
        cfg["runtime"]["threads"] = int(payload["threads"])
    if payload.get("guard_time_limit_s"):
        cfg["runtime"]["time_limit_s"] = int(payload["guard_time_limit_s"])
    return cfg


def _one_sample(cfg, base, scen_da, caps_da, caps_rt, fh, tag):
    """复刻 rolling.run_sample 的 A / B-AC / C-Rolling，逐步记录耗时。"""
    out = {}
    t = time.time()
    _ev(fh, phase="A_start", tag=tag)
    out["A"] = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"), "fixed",
                               caps=caps_rt, tie_break=TIE)
    tA = time.time() - t
    _ev(fh, phase="A_done", tag=tag, elapsed=round(tA, 3),
        curt=R._r(out["A"].get("curtail_mwh")), status=out["A"].get("status"))
    t = time.time()
    _ev(fh, phase="B-AC_plan_start", tag=tag)
    da = rolling.solve_plan(scen_da, cfg, planner="qaware", caps=caps_da,
                            tie_break=TIE, name="diag_da_qaware")
    tPlan = time.time() - t
    _ev(fh, phase="B-AC_plan_done", tag=tag, elapsed=round(tPlan, 3),
        status=da.get("solve_status"), da_curt=R._r(da.get("curtail_mwh")))
    if da.get("solve_status") == "OPTIMAL":
        t = time.time()
        _ev(fh, phase="B-AC_rt_start", tag=tag)
        x_da = np.asarray(da["x"], dtype=float)
        out["B-AC"] = rolling.ac_loop(base, cfg, rolling._rates(base, "naive"),
                                      "flex", x_fix=x_da, caps=caps_rt,
                                      tie_break=TIE)
        out["B-AC"]["da_curtail_mwh"] = float(da["curtail_mwh"])
        tB = time.time() - t
        _ev(fh, phase="B-AC_rt_done", tag=tag, elapsed=round(tB, 3),
            curt=R._r(out["B-AC"].get("curtail_mwh")),
            status=out["B-AC"].get("status"))
    else:
        tB = 0.0
        out["B-AC"] = dict(status="DA_SOLVE_%s" % da.get("solve_status"),
                           curtail_mwh=None, ac_ok=False, n_rounds=0)
    t = time.time()
    _ev(fh, phase="C_start", tag=tag)
    out["C-Rolling"] = rolling.rolling_execute(base, scen_da, cfg, caps=caps_rt,
                                               tie_break=TIE)
    tC = time.time() - t
    _ev(fh, phase="C_done", tag=tag, elapsed=round(tC, 3),
        curt=R._r(out["C-Rolling"].get("curtail_mwh")),
        status=out["C-Rolling"].get("status"))
    return out, dict(t_A=tA, t_Bplan=tPlan, t_B=tB, t_C=tC)


def worker(payload):
    os.makedirs(common.path(LOGDIR), exist_ok=True)
    wid_tag = payload.get("tag", "worker")
    evpath = common.path(LOGDIR, "%s_events.jsonl" % wid_tag)
    outpath = common.path(LOGDIR, "%s_result.json" % wid_tag)
    cfg = _base_cfg(payload)
    t0 = time.time()
    with open(evpath, "w", encoding="utf-8") as fh:
        _ev(fh, phase="start", tag=wid_tag, cfg_solver=cfg.get("solver"),
            threads=cfg["runtime"]["threads"],
            time_limit_s=cfg["runtime"]["time_limit_s"])
        net = bi.build_network(cfg)
        c5 = cfg
        seed_site = int(cfg["five_idc"]["site_assignment_seed"])
        wins = C5._wp1_windows(cfg, c5, seed_site)
        results = []
        for widx in payload["windows"]:
            w, tasks5 = wins[int(widx)]
            wid = w["window_id"]
            _ev(fh, phase="window_start", window=wid, window_index=int(widx))
            t = time.time()
            base, _, _ = R._scenario_from_window(c5, net, tasks5, w["re_date"], wid)
            _ev(fh, phase="scenario_done", window=wid,
                elapsed=round(time.time() - t, 3))
            t = time.time()
            _ev(fh, phase="a_rt_start", window=wid)
            a_rt = rolling.ac_loop(base, c5, rolling._rates(base, "naive"),
                                   "fixed", tie_break=TIE)
            caps_rt = R._caps(a_rt, float(cfg["objective"]["cap_margin"]))
            _ev(fh, phase="a_rt_done", window=wid, elapsed=round(time.time() - t, 3),
                curt=R._r(a_rt.get("curtail_mwh")), status=a_rt.get("status"))
            for seed in payload["seeds"]:
                tag = "%s_seed%d" % (wid, int(seed))
                _ev(fh, phase="sample_start", tag=tag)
                t_sample_start = time.time()
                t = time.time()
                if payload.get("perfect"):
                    fcast = dict(wind_avail=np.asarray(base["wind_avail"], float),
                                 pv_avail=np.asarray(base["pv_avail"], float))
                else:
                    fcast = rolling.build_forecast(
                        base["wind_avail"], base["pv_avail"],
                        base["wind_capacity"], base["pv_capacity"],
                        float(payload.get("nrmse", 0.10)),
                        rho=float(cfg["forecast"]["rho"]), seed=int(seed),
                        pv_night_floor=True)
                scen_da = rolling.scenario_with_avail(base, fcast["wind_avail"],
                                                      fcast["pv_avail"],
                                                      name="%s_da" % wid)
                lim = qa.add_qaware_limits(c5, scen_da)
                if lim:
                    scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
                _ev(fh, phase="da_ready", tag=tag,
                    elapsed=round(time.time() - t, 3))
                t = time.time()
                a_da = rolling.ac_loop(scen_da, c5, rolling._rates(scen_da, "naive"),
                                       "fixed", tie_break=TIE)
                caps_da = R._caps(a_da, float(cfg["objective"]["cap_margin"]))
                _ev(fh, phase="a_da_done", tag=tag, elapsed=round(time.time() - t, 3),
                    curt=R._r(a_da.get("curtail_mwh")))
                rec = dict(window=wid, window_index=int(widx), seed=int(seed),
                           t_prep=round(time.time() - t, 3),
                           a_da_curtail=R._r(a_da.get("curtail_mwh")),
                           caps_da=caps_da, caps_rt=caps_rt)
                t = time.time()
                if payload.get("ssp_S"):
                    S = int(payload["ssp_S"])
                    scens = R4._ssp_scenarios(c5, scen_da, S)
                    rate_q = rolling._rates(scen_da, "qaware")
                    plan = R4M.TwoStagePlan(
                        c5, scen_da, scens, caps=caps_da, rate_plan=rate_q,
                        tie_break=TIE, name="diag_bssp_%s_s%d" % (wid, S)).solve()
                    rec.update(t_ssp_solve=round(time.time() - t, 3),
                               ssp_status=plan.get("solve_status") or plan.get("status"),
                               ssp_curtail=R._r(plan.get("curtail_mwh")),
                               ssp_S=S, t_stage2=len(plan.get("scenario_solutions") or []))
                    _ev(fh, phase="ssp_done", tag=tag, elapsed=rec["t_ssp_solve"],
                        status=plan.get("status"))
                else:
                    strategies = payload.get("strategies") or ["A", "B-AC", "C-Rolling"]
                    if strategies == ["C-Rolling"]:
                        t = time.time()
                        _ev(fh, phase="C_perfect_start", tag=tag)
                        res = rolling.rolling_execute(base, scen_da, c5,
                                                      caps=caps_rt, tie_break=TIE)
                        rec["t_C_perfect"] = round(time.time() - t, 3)
                        rec["perfect_curtail"] = R._r(res.get("curtail_mwh"))
                        _ev(fh, phase="C_perfect_done", tag=tag,
                            elapsed=rec["t_C_perfect"],
                            curt=rec["perfect_curtail"])
                    else:
                        out, times = _one_sample(c5, base, scen_da, caps_da,
                                                 caps_rt, fh, tag)
                        rec.update(times)
                        for s, r in out.items():
                            rec["%s_curtail" % s] = R._r(r.get("curtail_mwh"))
                            rec["%s_status" % s] = r.get("status")
                            rec["%s_ac_ok" % s] = bool(r.get("ac_ok"))
                            rec["%s_cost" % s] = R._r(r.get("cost"), 3)
                            rec["%s_emissions" % s] = R._r(r.get("emissions_tco2"))
                rec["t_sample_total"] = round(time.time() - t_sample_start, 3)
                _ev(fh, phase="sample_done", tag=tag, **{
                    k: rec[k] for k in rec
                    if k in ("t_A", "t_Bplan", "t_B", "t_C", "t_C_perfect",
                             "t_ssp_solve", "t_sample_total")})
                results.append(rec)
                # 每个样本后增量落盘，父进程超时也能读到已完成样本
                common.dump_json(dict(tag=wid_tag, results=results,
                                      wall_s=round(time.time() - t0, 3),
                                      completed=True), outpath)
        _ev(fh, phase="end", tag=wid_tag, wall_s=round(time.time() - t0, 3))
    common.dump_json(dict(tag=wid_tag, results=results,
                          wall_s=round(time.time() - t0, 3), completed=True),
                     outpath)
    return 0


# ==================================================================== 父进程调度
def ensure_dirs():
    common.ensure_dir(common.path(V5))
    common.ensure_dir(common.path(LOGDIR))


def run_worker(tag, payload, timeout_s, threads=None):
    """启动子进程并在 timeout 后终止；返回 (结果 dict|None, 日志事件列表, wall, timed_out)。"""
    ensure_dirs()
    payload = dict(payload)
    payload["tag"] = tag
    if threads:
        payload["threads"] = int(threads)
    pfile = common.path(LOGDIR, "%s_payload.json" % tag)
    common.dump_json(payload, pfile)
    evpath = common.path(LOGDIR, "%s_events.jsonl" % tag)
    outpath = common.path(LOGDIR, "%s_result.json" % tag)
    for p in (evpath, outpath):
        if os.path.exists(p):
            os.remove(p)
    stdout = common.path(LOGDIR, "%s_stdout.log" % tag)
    stderr = common.path(LOGDIR, "%s_stderr.log" % tag)
    t0 = time.time()
    timed_out = False
    with open(stdout, "w", encoding="utf-8") as fo, \
            open(stderr, "w", encoding="utf-8") as fe:
        try:
            subprocess.run([sys.executable, SCRIPT, "--worker", pfile],
                           cwd=ROOT, stdout=fo, stderr=fe, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
    wall = round(time.time() - t0, 3)
    res = common.load_json(outpath) if os.path.exists(outpath) else None
    events = []
    if os.path.exists(evpath):
        with open(evpath, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        events.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return res, events, wall, timed_out


def _tail_phase(events, n=3):
    return [e for e in events[-int(n):]] if events else []


def _solver_tag(name):
    for n, p in PARAM_GROUPS:
        if n == name:
            if p == "GUARD120":
                return None, 120
            return p, None
    return None, None


def _metrics_of(rec):
    return dict(curtail_A=rec.get("A_curtail"), curtail_BAC=rec.get("B-AC_curtail"),
                curtail_C=rec.get("C-Rolling_curtail"),
                cost_A=rec.get("A_cost"), cost_C=rec.get("C-Rolling_cost"),
                emissions_C=rec.get("C-Rolling_emissions"),
                ac_A=rec.get("A_ac_ok"), ac_BAC=rec.get("B-AC_ac_ok"),
                ac_C=rec.get("C-Rolling_ac_ok"))


def _diff_metrics(a, b):
    """与默认解的逐指标差：弃电 MWh 绝对差、排放/成本相对差（成本量级 1e5，用相对）。"""
    a = a or {}
    b = b or {}
    cur = [abs(float(a[k]) - float(b[k])) for k in
           ("curtail_A", "curtail_BAC", "curtail_C")
           if a.get(k) is not None and b.get(k) is not None]
    curt = max(cur) if cur else None
    em = (abs(float(a["emissions_C"]) - float(b["emissions_C"]))
          / max(abs(float(b["emissions_C"])), 1.0)
          if a.get("emissions_C") is not None and b.get("emissions_C") is not None
          else None)
    costs = []
    for k in ("cost_A", "cost_C"):
        if a.get(k) is not None and b.get(k) is not None:
            costs.append(abs(float(a[k]) - float(b[k]))
                         / max(abs(float(b[k])), 1.0))
    cost = max(costs) if costs else None
    cons = (curt is not None and em is not None and cost is not None
            and curt <= 1e-4 and em <= 1e-4 and cost <= 1e-4)
    return dict(curtail_maxdiff_mwh=curt, emissions_reldiff=em,
                cost_reldiff=cost, consistent=bool(cons)), ["curtail", "emissions", "cost"]


# ==================================================================== 主流程
def stage_reproduce():
    """复现 ho_00 三个种子（重点 seed=44）默认求解器长尾。"""
    print("[diag] 复现 ho_00 seeds 42/43/44（默认求解器，600 s 上限）")
    res, ev, wall, timed_out = run_worker(
        "repro_default", dict(windows=[0], seeds=[42, 43, 44]),
        timeout_s=600)
    recs = (res or {}).get("results") or []
    out = dict(
        mode="reproduce", default_solver=True,
        timed_out=bool(timed_out), wall_s=wall,
        n_completed_samples=len(recs),
        samples=[dict(window=r["window"], seed=r["seed"],
                      t_sample_total=r.get("t_sample_total"),
                      t_A=r.get("t_A"), t_Bplan=r.get("t_Bplan"),
                      t_B=r.get("t_B"), t_C=r.get("t_C"),
                      curtail_A=r.get("A_curtail"),
                      curtail_BAC=r.get("B-AC_curtail"),
                      curtail_C=r.get("C-Rolling_curtail"),
                      statuses=dict(A=r.get("A_status"), BAC=r.get("B-AC_status"),
                                    C=r.get("C-Rolling_status")))
                 for r in recs],
        tail_events=_tail_phase(ev, 4),
    )
    print("[diag] 完成 %d/%d 样本，wall=%.1fs，超时=%s"
          % (len(recs), 3, wall, timed_out))
    return out


def stage_params():
    """在退化样本 ho_00/seed=44 上对比 3-4 组 Gurobi 参数（+默认参照）。"""
    print("[diag] 参数对比：ho_00 / seed=44")
    rows = []
    for name, params in PARAM_GROUPS:
        sp, guard = _solver_tag(name)
        payload = dict(windows=[0], seeds=[44])
        if sp:
            payload["solver"] = sp
        if guard:
            payload["guard_time_limit_s"] = guard
        res, ev, wall, timed_out = run_worker(
            "param_%s" % name, payload, timeout_s=300)
        recs = (res or {}).get("results") or []
        row = dict(name=name, solver_params=sp,
                   guard_time_limit_s=guard,
                   timed_out=bool(timed_out), wall_s=wall,
                   completed=bool(recs))
        if recs:
            r = recs[0]
            row.update(dict(t_sample_total=r.get("t_sample_total"),
                            t_A=r.get("t_A"), t_Bplan=r.get("t_Bplan"),
                            t_B=r.get("t_B"), t_C=r.get("t_C"),
                            curtail_A=r.get("A_curtail"),
                            curtail_BAC=r.get("B-AC_curtail"),
                            curtail_C=r.get("C-Rolling_curtail"),
                            cost_A=r.get("A_cost"),
                            cost_C=r.get("C-Rolling_cost"),
                            emissions_C=r.get("C-Rolling_emissions"),
                            status_A=r.get("A_status"),
                            status_BAC=r.get("B-AC_status"),
                            status_C=r.get("C-Rolling_status"),
                            ac_A=r.get("A_ac_ok"), ac_BAC=r.get("B-AC_ac_ok"),
                            ac_C=r.get("C-Rolling_ac_ok"),
                            metrics=_metrics_of(r)))
        else:
            row["tail_events"] = _tail_phase(ev, 3)
        rows.append(row)
        print("[diag] %-24s 完成=%s wall=%.1fs 超时=%s"
              % (name, row["completed"], wall, timed_out))
    # 解一致性：以 default 为参照（任务书要求与默认求解器差异 <= 1e-4）
    ref = next((r for r in rows if r["name"] == "default"), None)
    for row in rows:
        if not row["completed"]:
            row["consistent_within_1e-4"] = False
            continue
        if ref is not None:
            diff, keys = _diff_metrics(row["metrics"], ref["metrics"])
            for _k, _v in diff.items():
                row[_k] = _v
            row["diff_keys"] = keys if row is not ref else []
            row["max_abs_diff_vs_%s" % ref["name"]] = (
                0.0 if row is ref else diff.get("curtail_maxdiff_mwh"))
            row["consistent_within_1e-4"] = bool(diff.get("consistent"))
        normal = not any(t in str(row.get("status_C"))
                         for t in ("STATUS_", "NO_FALLBACK", "INFEASIBLE",
                                   "SUBOPTIMAL"))
        row["normal_solution"] = bool(normal)
    # 推荐组：完成且解与 default 一致（<=1e-4）且状态正常者中耗时最短；
    # 若无一致组，则保留 default（宁可慢也不接受 >1e-4 的数值漂移）
    cand = [r for r in rows if r["completed"] and r.get("normal_solution")
            and r.get("consistent_within_1e-4")]
    recommended = None
    if cand:
        recommended = min(cand, key=lambda r: float(r.get("t_sample_total") or 1e9))["name"]
    else:
        recommended = "default"
    return dict(mode="params", sample="ho_00/seed=44",
                groups=[n for n, _ in PARAM_GROUPS], rows=rows,
                reference=ref["name"] if ref else None,
                recommended=recommended,
                max_consistent_diff=1e-4)


def stage_six(rec_group):
    """推荐参数下 6 样本平均单样本耗时。"""
    name = rec_group or "barrier_homogeneous"
    sp, guard = _solver_tag(name)
    # 若推荐组来自默认（未设置）则直接使用空 payload
    payload = dict(windows=[0, 1], seeds=[42, 43, 44])
    if sp:
        payload["solver"] = sp
    if guard:
        payload["guard_time_limit_s"] = guard
    print("[diag] 6 样本平均耗时：%s" % name)
    res, ev, wall, timed_out = run_worker("six_%s" % name, payload,
                                          timeout_s=900)
    recs = (res or {}).get("results") or []
    rows = [dict(window=r["window"], seed=r["seed"],
                 t_sample_total=r.get("t_sample_total"),
                 t_A=r.get("t_A"), t_Bplan=r.get("t_Bplan"),
                 t_B=r.get("t_B"), t_C=r.get("t_C"),
                 curtail_A=r.get("A_curtail"),
                 curtail_BAC=r.get("B-AC_curtail"),
                 curtail_C=r.get("C-Rolling_curtail"),
                 status_C=r.get("C-Rolling_status"))
            for r in recs]
    ts = [float(r["t_sample_total"]) for r in rows if r.get("t_sample_total")]
    mean_s = float(np.mean(ts)) if ts else None
    print("[diag] 完成 %d 样本，平均 %.1fs/样本（wall %.1fs，超时=%s）"
          % (len(rows), mean_s or -1, wall, timed_out))
    return dict(mode="six", solver_group=name, solver_params=sp,
                guard_time_limit_s=guard, n_completed=len(rows),
                timed_out=bool(timed_out), wall_s=wall,
                mean_sample_s=R._r(mean_s), samples=rows)


def stage_project(six, ssp10, ssp5, cperf):
    """第二阶段串行/并行墙钟与 B-SSP 场景数建议。"""
    T_wp1 = float(six["mean_sample_s"] or 0.0)
    T_perfect = float(cperf.get("t_C_perfect") or T_wp1 / 3.0)
    T_ssp10_solve = float((ssp10 or {}).get("t_ssp_solve") or 0.0)
    T_ssp5_solve = float((ssp5 or {}).get("t_ssp_solve") or 0.0)
    N_wp1, N_perfect, N_ramp, N_ssp = 126, 42, 42, 42
    serial10 = (N_wp1 * T_wp1 + N_perfect * T_perfect + N_ramp * T_wp1
                + N_ssp * (T_wp1 + T_ssp10_solve))
    serial5 = (N_wp1 * T_wp1 + N_perfect * T_perfect + N_ramp * T_wp1
               + N_ssp * (T_wp1 + T_ssp5_solve))
    plans = {}
    for shards, threads in ((6, 4), (8, 3)):
        eff = 0.85
        plans["%dx%d" % (shards, threads)] = dict(
            shards=shards, threads=threads, efficiency=eff,
            wall_h_S10=round(serial10 / (shards * eff) / 3600.0, 2),
            wall_h_S5=round(serial5 / (shards * eff) / 3600.0, 2))
    target_h = 8.0
    rec_S = 10 if plans["6x4"]["wall_h_S10"] <= target_h else 5
    return dict(mode="project", T_wp1_s=R._r(T_wp1, 2),
                T_perfect_s=R._r(T_perfect, 2),
                T_ssp_solve_S10_s=R._r(T_ssp10_solve, 2),
                T_ssp_solve_S5_s=R._r(T_ssp5_solve, 2),
                samples=dict(wp1=N_wp1, c_perfect=N_perfect, ramp=N_ramp,
                             b_ssp=N_ssp),
                serial_h_S10=round(serial10 / 3600.0, 2),
                serial_h_S5=round(serial5 / 3600.0, 2),
                parallel_plans=plans, target_wall_h=target_h,
                recommended_S=rec_S,
                note=("墙钟 = 串行预估 / (shards × 0.85 并行效率)；C-perfect 以"
                      "单次完美预测 C-Rolling 实测近似；B-SSP 样本成本 = WP1 样本成本"
                      " + 两阶段规划求解实测耗时。"))


def stage_cperf(rec_group):
    name = rec_group or "barrier_homogeneous"
    sp, guard = _solver_tag(name)
    payload = dict(windows=[0], seeds=[42], perfect=True,
                   strategies=["C-Rolling"])
    if sp:
        payload["solver"] = sp
    if guard:
        payload["guard_time_limit_s"] = guard
    print("[diag] C-perfect 单样本计时（%s）" % name)
    res, ev, wall, timed_out = run_worker("cperf_%s" % name, payload,
                                          timeout_s=300)
    r = ((res or {}).get("results") or [{}])[0]
    return dict(perfect=True, t_C_perfect=r.get("t_C_perfect"),
                curtail=r.get("perfect_curtail"), wall_s=wall,
                timed_out=timed_out)


def stage_ssp(rec_group, S):
    name = rec_group or "barrier_homogeneous"
    sp, guard = _solver_tag(name)
    payload = dict(windows=[0], seeds=[42], ssp_S=int(S))
    if sp:
        payload["solver"] = sp
    if guard:
        payload["guard_time_limit_s"] = guard
    print("[diag] B-SSP 单样本计时：S=%d（%s）" % (S, name))
    res, ev, wall, timed_out = run_worker("ssp_S%d_%s" % (S, name), payload,
                                          timeout_s=600)
    r = ((res or {}).get("results") or [{}])[0]
    return dict(mode="ssp", S=int(S), solver_group=name,
                t_ssp_solve=r.get("t_ssp_solve"),
                ssp_status=r.get("ssp_status"),
                ssp_curtail=r.get("ssp_curtail"),
                wall_s=wall, timed_out=timed_out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all",
                    help="逗号分隔: reproduce,params,six,project 或 all")
    ap.add_argument("--worker", default=None, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.worker:
        with open(args.worker, "r", encoding="utf-8-sig") as fh:
            payload = json.load(fh)
        return worker(payload)
    wanted = [x.strip() for x in args.what.split(",") if x.strip()]
    if "all" in wanted:
        wanted = ["reproduce", "params", "six", "project"]
    ensure_dirs()
    diag = {}
    if os.path.exists(common.path(DIAG)):
        diag = common.load_json(common.path(DIAG)) or {}
    t_all = time.time()
    print("[diag] 输出 -> %s" % DIAG)
    if "reproduce" in wanted:
        diag["reproduce"] = stage_reproduce()
        common.dump_json(diag, common.path(DIAG))
    if "params" in wanted:
        diag["params"] = stage_params()
        common.dump_json(diag, common.path(DIAG))
    par = diag.get("params") or {}
    if par and "recommended" not in par:
        # 兼容旧版 diag：就地重算一致性/推荐组
        rows = par.get("rows") or []
        ref = next((r for r in rows if r["name"] == "default"), None)
        for row in rows:
            if not row.get("completed"):
                row["consistent_within_1e-4"] = False
                continue
            if ref is not None:
                diff, _keys = _diff_metrics(row.get("metrics") or {},
                                            ref.get("metrics") or {})
                for _k, _v in diff.items():
                    row[_k] = _v
                row["max_abs_diff_vs_%s" % ref["name"]] = (
                    0.0 if row is ref else diff.get("curtail_maxdiff_mwh"))
                row["consistent_within_1e-4"] = bool(diff.get("consistent"))
            row["normal_solution"] = not any(
                t in str(row.get("status_C")) for t in
                ("STATUS_", "NO_FALLBACK", "INFEASIBLE", "SUBOPTIMAL"))
        cand = [r for r in rows if r.get("completed") and r.get("normal_solution")
                and r.get("consistent_within_1e-4")]
        par["recommended"] = (min(cand, key=lambda r: float(r.get("t_sample_total") or 1e9))["name"]
                               if cand else "default")
        diag["params"] = par
    rec_group = par.get("recommended") or "default"
    if "six" in wanted or "project" in wanted:
        diag["six"] = stage_six(rec_group)
        common.dump_json(diag, common.path(DIAG))
    if "project" in wanted:
        diag["c_perfect"] = stage_cperf(rec_group)
        diag["ssp_S10"] = stage_ssp(rec_group, 10)
        diag["ssp_S5"] = stage_ssp(rec_group, 5)
        diag["project"] = stage_project(diag["six"], diag["ssp_S10"],
                                        diag["ssp_S5"], diag["c_perfect"])
    diag["meta"] = dict(
        created=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        script="code/v5idc_wp1_diag.py",
        grid="ieee14_5idc", tie_break=TIE,
        wp1_baseline="base_load=0, migration_cost=0, default solver",
        skipped_record="results/round3/case14_5idc/wp1_10pct_skipped.json",
        param_groups=[n for n, _ in PARAM_GROUPS],
        elapsed_s=round(time.time() - t_all, 1),
    )
    common.dump_json(diag, common.path(DIAG))
    print("[diag] 完成（%.1f 分钟）" % ((time.time() - t_all) / 60.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
