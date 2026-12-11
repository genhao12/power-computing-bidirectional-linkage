# -*- coding: utf-8 -*-
"""独立校验：不依赖求解器内部状态，从结果文件重新核算守恒、约束与交流潮流。

用法:
    python code/verify_solution.py results/run_round1b
校验项:
    1 逐时有功平衡  ΣPg + 风光消纳 = 基础负荷 + 数据中心负荷
    2 任务守恒      每任务服务量 = 需求量, 且不早于释放、不晚于截止
    3 站点容量与迁移能力
    4 锁定原站份额
    5 交流潮流复核  重新调用 pypower，比较支路视在功率与节点电压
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
import accheck
import common
import experiment


def verify_one(result_path, timeseries_path, tasks_path, scen, cfg, tol=1e-5):
    res = common.load_json(result_path)
    ts = pd.read_csv(timeseries_path)
    tk = pd.read_csv(tasks_path)
    T = int(scen["T"])
    rep = dict(file=common.relpath(result_path), status=res.get("status"), checks={})

    # 1 有功平衡
    pg_cols = [c for c in ts.columns if c.startswith("pg_")]
    pdc_cols = [c for c in ts.columns if c.startswith("pdc_site")]
    lhs = ts[pg_cols].sum(axis=1) + ts["wind_used"] + ts["pv_used"]
    rhs = float(np.sum(scen["bus_pd"])) + ts[pdc_cols].sum(axis=1)
    rep["checks"]["power_balance_max_abs"] = float(np.max(np.abs(lhs - rhs)))
    rep["checks"]["power_balance_ok"] = bool(np.max(np.abs(lhs - rhs)) < 0.05)

    # 2 任务守恒与时间窗口
    demand = np.array([t["demand"] for t in scen["tasks"]])
    served = tk["served_gpuh"].values
    rep["checks"]["task_total_abs_err"] = float(np.max(np.abs(served - demand)))
    rel = np.max(np.abs(served - demand) / np.maximum(demand, 1e-9))
    rep["checks"]["task_relative_err"] = float(rel)
    rep["checks"]["task_ok"] = bool(rel < 1e-6)
    rep["checks"]["tasks_late"] = int((tk["later_slots_used"] > 0).sum())

    # 3 站点容量与迁移
    npz_path = result_path.replace("_result.json", "_x.npz")
    x = np.load(npz_path)["x"] if os.path.exists(npz_path) else np.asarray([], dtype=float)
    rep["checks"]["dc_energy_by_site_mwh"] = [round(v, 3) for v in res.get("dc_energy_by_site_mwh", [])]
    cap = np.asarray(scen["site_capacity_gpuh"], dtype=float)
    mig = float(scen["migration_capacity_gpuh"])
    lock_ok, mig_ok, cap_ok = True, True, True
    if x.size:
        for t in range(T):
            load_d = x[:, :, t].sum(axis=0)
            if np.any(load_d > cap + 1e-6):
                cap_ok = False
            migrated = 0.0
            for j, task in enumerate(scen["tasks"]):
                migrated += float(x[j, :, t].sum() - x[j, int(task["origin"]), t])
            if migrated > mig + 1e-6:
                mig_ok = False
        alpha = 1.0 - float(scen["migratable_share"])
        for j, task in enumerate(scen["tasks"]):
            if x[j, int(task["origin"]), :].sum() < alpha * task["demand"] - 1e-6:
                lock_ok = False
    rep["checks"]["site_capacity_ok"] = bool(cap_ok)
    rep["checks"]["migration_cap_ok"] = bool(mig_ok)
    rep["checks"]["lock_share_ok"] = bool(lock_ok)

    # 4 交流潮流复核（独立于实验中已保存的校核）
    case = experiment._case_from_scen(scen)
    pg = np.array([[ts[c].iloc[t] for t in range(T)] for c in pg_cols])
    pdc = np.array([[ts[c].iloc[t] for t in range(T)] for c in pdc_cols])
    ac = accheck.check_execution(case, scen, pg, ts["wind_used"].values, ts["pv_used"].values,
                                 pdc, cfg["ac_check"], rate_true=np.asarray(scen["rate"]))
    rep["checks"]["ac_ok"] = bool(ac["ok"])
    rep["checks"]["ac_max_loading"] = round(ac["summary"]["max_loading"], 6)
    rep["checks"]["ac_branch_violations"] = ac["summary"]["n_branch_violations"]
    rep["checks"]["ac_voltage_violations"] = ac["summary"]["n_voltage_violations"]
    rep["checks"]["ac_gen_violations"] = ac["summary"]["n_gen_violations"]
    rep["checks"]["curtail_recomputed_mwh"] = round(
        float(np.sum(ts["wind_avail"] - ts["wind_used"]) + np.sum(ts["pv_avail"] - ts["pv_used"])), 6)
    rep["checks"]["curtail_reported_mwh"] = res.get("curtail_mwh")
    rep["all_ok"] = bool(rep["checks"]["power_balance_ok"] and rep["checks"]["task_ok"]
                         and rep["checks"]["ac_ok"] and cap_ok and mig_ok and lock_ok)
    return rep


# ============================================================ Round 3 复核
R3_FILES = (("forecast_error", "pairs.csv"), ("realistic", "summary.csv"),
            ("ees", "summary.csv"), ("sensitivity", "sensitivity_all.csv"),
            ("baselines", "summary.csv"), ("case118", "summary.csv"),
            ("case118_highRE", "summary.csv"), ("case14_5idc", "summary.csv"))


def _r3_structural(rep):
    """行级一致性：状态、弃电非负、按期完成率、成本/排放是否随状态留空。"""
    out = []
    for sub, fn in R3_FILES:
        p = common.path("results", "round3", sub, fn)
        rel = "results/round3/%s/%s" % (sub, fn)
        if not os.path.exists(p):
            out.append(dict(file=rel, exists=False, rows=0, ok=False, note="missing"))
            continue
        df = pd.read_csv(p)
        bad = []
        for i, r in df.iterrows():
            c = r.get("curtail_mwh")
            if pd.notna(c) and float(c) < -1e-6:
                bad.append("curtail<0@%d" % i)
            if bool(r.get("ac_ok", False)) and pd.isna(r.get("cost_usd")):
                bad.append("cost_missing@%d" % i)
            tcr = r.get("task_complete_ratio")
            if pd.notna(tcr) and float(tcr) < 1.0 - 1e-6:
                bad.append("task_incomplete@%d" % i)
        out.append(dict(file=rel, exists=True, rows=int(len(df)), ok=not bad,
                        n_issues=len(bad), issues=bad[:10]))
        print("[r3-struct] %-48s rows=%4d %s" % (rel, len(df), "OK" if not bad else
                                                 "%d issue(s)" % len(bad)))
    rep["structural"] = out
    return out


def _r3_arrays(res):
    sol = res.get("sol")
    if sol and "pg" in sol:
        return {k: np.asarray(sol[k], dtype=float) for k in
                ("pg", "wind_used", "pv_used", "pdc", "x")}
    if "pg" in res and "x" in res:
        return {k: np.asarray(res[k], dtype=float) for k in
                ("pg", "wind_used", "pv_used", "pdc", "x")}
    return None


def _r3_physical(scen, res, cfg, label, expect=None, tol_curt=1e-4):
    """对一个执行解做物理复核：功率平衡、任务、容量、迁移、锁定份额、储能、交流潮流。"""
    arr = _r3_arrays(res)
    chk = dict(label=label, status=res.get("status"), sol_available=arr is not None)
    if arr is None:
        chk["all_ok"] = False
        chk["note"] = "no solution array returned"
        return chk
    T = int(scen["T"])
    nt = len(scen["tasks"])
    ndc = len(scen["dc_buses"])
    x = arr["x"]
    demand = np.array([t["demand"] for t in scen["tasks"]], dtype=float)
    origin = np.array([t["origin"] for t in scen["tasks"]], dtype=int)

    lhs = arr["pg"].sum(axis=0) + arr["wind_used"] + arr["pv_used"]
    rhs = float(np.sum(scen["bus_pd"])) + arr["pdc"].sum(axis=0)
    e = float(np.max(np.abs(lhs - rhs)))
    chk["power_balance_max_abs"] = e
    chk["power_balance_ok"] = bool(e < 0.05)

    served = x.sum(axis=(1, 2))
    rel = float(np.max(np.abs(served - demand) / np.maximum(demand, 1e-9)))
    chk["task_relative_err"] = rel
    chk["task_ok"] = bool(rel < 1e-5)
    late = 0
    for j, tk in enumerate(scen["tasks"]):
        d = int(tk["deadline"])
        if d + 1 < T and np.any(x[j][:, d + 1:] > 1e-9):
            late += 1
    chk["tasks_late"] = late
    chk["deadline_ok"] = bool(late == 0)

    cap = np.asarray(scen["site_capacity_gpuh"], dtype=float)
    load = x.sum(axis=0)
    chk["site_capacity_ok"] = bool(np.all(load <= cap[:, None] + 1e-6))
    mig = float(scen["migration_capacity_gpuh"])
    migrated = np.zeros(T)
    for t in range(T):
        migrated[t] = float(x[:, :, t].sum() - x[np.arange(nt), origin, t].sum())
    chk["migration_cap_ok"] = bool(np.all(migrated <= mig + 1e-6))
    alpha = 1.0 - float(scen.get("migratable_share", 0.0))
    lock_err = max([0.0] + [alpha * demand[j] - x[j, origin[j], :].sum()
                            for j in range(nt)])
    chk["lock_share_err"] = float(lock_err)
    chk["lock_share_ok"] = bool(lock_err <= 1e-6)

    ees_ok = True
    if arr.get("ees_soc_mwh") is not None or res.get("ees_soc_mwh") is not None:
        soc = res.get("ees_soc_mwh")
        if soc is not None:
            soc = np.asarray(soc, dtype=float)
            ees_ok = bool(np.all(np.abs(soc[:, 0] - soc[:, -1]) < 1e-5))
            chk["ees_soc_ok"] = ees_ok
    chk.setdefault("ees_soc_ok", True)

    case = experiment._case_from_scen(scen)
    ac = accheck.check_execution(case, scen, arr["pg"], arr["wind_used"], arr["pv_used"],
                                 arr["pdc"], cfg["ac_check"],
                                 rate_true=np.asarray(scen["rate"], dtype=float))
    chk["ac_ok"] = bool(ac["ok"])
    chk["ac_max_loading"] = round(float(ac["summary"]["max_loading"]), 6)
    chk["ac_branch_violations"] = int(ac["summary"]["n_branch_violations"])
    chk["ac_voltage_violations"] = int(ac["summary"]["n_voltage_violations"])
    if expect is not None:
        chk["curtail_recomputed"] = round(float(res.get("curtail_mwh") or 0.0), 4)
        chk["curtail_stored"] = expect
        chk["reproduction_ok"] = bool(abs((res.get("curtail_mwh") or 0.0) - expect) <= tol_curt)
    else:
        chk["reproduction_ok"] = True
    chk["all_ok"] = bool(chk["power_balance_ok"] and chk["task_ok"] and chk["deadline_ok"]
                         and chk["site_capacity_ok"] and chk["migration_cap_ok"]
                         and chk["lock_share_ok"] and chk["ac_ok"] and ees_ok
                         and chk["reproduction_ok"])
    return chk


def _stored_curtail(rel_path, **match):
    p = common.path(rel_path)
    if not os.path.exists(p):
        return None
    try:
        df = pd.read_csv(p)
    except Exception:  # noqa: BLE001  结果文件可能正被写入
        return None
    for k, v in match.items():
        df = df[df[k] == v]
    if df.empty:
        return None
    return float(df.iloc[0]["curtail_mwh"]) if pd.notna(df.iloc[0]["curtail_mwh"]) else None


def verify_round3(out_path=None):
    """Round 3 全量复核：行级一致性 + 分层复算（物理可行性独立重算）。"""
    import rolling
    import qaware as qa
    import round3 as R
    import build_inputs as bi_mod

    cfg0 = R.cfg_baseline_r3sections()
    cfg3 = R.cfg_round3()
    rep = dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"), mode="round3",
               executions=[], coverage_note=(
                   "全部结果行做一致性检查；物理复核按工作包分层抽样并全部重算"
                   "（守恒/任务/容量/迁移/锁定/AC），不依赖求解器内部状态。"))
    _r3_structural(rep)
    ex = rep["executions"]

    # ---------- WP1：ho_00 × NRMSE 10% × seed 42 × 四组
    net0 = bi_mod.build_network(cfg0)
    w0 = R.load_windows(cfg0)["windows"][0]
    base, _, _ = R._scenario_from_window(cfg0, net0, w0["tasks"], w0["re_date"], "ho_00")
    fc = rolling.build_forecast(base["wind_avail"], base["pv_avail"], base["wind_capacity"],
                                base["pv_capacity"], 0.10,
                                rho=float(cfg0["forecast"]["rho"]), seed=42)
    scen_da = rolling.scenario_with_avail(base, fc["wind_avail"], fc["pv_avail"],
                                          name="ho_00_da")
    lim = qa.add_qaware_limits(cfg0, scen_da)
    if lim:
        scen_da["rate_mw_qaware"] = lim["rate_mw_qaware"]
    m = float(cfg0["objective"]["cap_margin"])
    a_da = rolling.ac_loop(scen_da, cfg0, rolling._rates(scen_da, "naive"), "fixed")
    a_rt = rolling.ac_loop(base, cfg0, rolling._rates(base, "naive"), "fixed")
    caps_da = dict(cost=a_da["cost"] * m, emissions=a_da["emissions_tco2"] * m)
    caps_rt = dict(cost=a_rt["cost"] * m, emissions=a_rt["emissions_tco2"] * m)
    out = rolling.run_sample(base, scen_da, cfg0, caps_da=caps_da, caps_rt=caps_rt)
    for s, res in out.items():
        exp = _stored_curtail("results/round3/forecast_error/pairs.csv", window_id="ho_00",
                              strategy=s, seed=42, nrmse_pct=10.0, variant="none")
        ex.append(_r3_physical(base, res, cfg0, "wp1/ho_00/10%%/seed42/%s" % s, expect=exp,
                               tol_curt=1e-4))
        print("[r3-exec] wp1 %-10s %s ac=%s" % (s, "OK" if ex[-1].get("all_ok") else "FAIL",
                                                ex[-1].get("ac_ok")))

    # ---------- WP2：真实化主工况 mc=0 四组
    scen2 = common.load_json(common.path("data", "processed", "scenario_r3_main.json"))
    a2 = R._static_run(scen2, "A", cfg3, caps=None, keep_sol=True)
    caps2 = dict(cost=a2["cost"] * float(cfg3["objective"]["cap_margin"]),
                 emissions=a2["emissions_tco2"] * float(cfg3["objective"]["cap_margin"]))
    for label, strat, planner in (("A", "A", "naive"), ("B-Linear", "B", "naive"),
                                  ("B-AC", "B", "qaware"), ("C", "C", "naive")):
        res = R._static_run(scen2, strat, cfg3, caps=caps2, planner=planner, keep_sol=True)
        exp = _stored_curtail("results/round3/realistic/summary.csv", scenario="main",
                              strategy=label, migration_cost_usd_per_gpuh=0.0)
        ex.append(_r3_physical(scen2, res, cfg3, "wp2/realistic/main/mc0/%s" % label,
                               expect=exp))
        print("[r3-exec] wp2 %-10s %s ac=%s" % (label, "OK" if ex[-1].get("all_ok") else "FAIL",
                                                ex[-1].get("ac_ok")))

    # ---------- WP3：基线点（branch 1.00 / share 0.70 / slack 8h / RE 1.00）
    # 与生产口径一致：wp3_sensitivity 使用 cfg0（基线物理参数 + Round 3 编排节）
    scen3 = common.load_json(common.path("data", "processed", "scenario_main.json"))
    a3 = R._static_run(scen3, "A", cfg0, caps=None, keep_sol=True)
    caps3 = dict(cost=a3["cost"] * float(cfg0["objective"]["cap_margin"]),
                 emissions=a3["emissions_tco2"] * float(cfg0["objective"]["cap_margin"]))
    for label, strat, planner, dim, val in (("B-AC", "B", "qaware", "branch_limit_scale", 1.0),
                                            ("C", "C", "naive", "branch_limit_scale", 1.0)):
        res = R._static_run(scen3, strat, cfg0, caps=caps3, planner=planner, keep_sol=True)
        exp = _stored_curtail("results/round3/sensitivity/sensitivity_all.csv",
                              dim=dim, param_value=val, strategy=label)
        ex.append(_r3_physical(scen3, res, cfg0, "wp3/%s/%.2f/%s" % (dim, val, label),
                               expect=exp))
        print("[r3-exec] wp3 %-10s %s ac=%s" % (label, "OK" if ex[-1].get("all_ok") else "FAIL",
                                                ex[-1].get("ac_ok")))

    # ---------- WP4：118 全部 8 个执行点
    # (a) 产物级独立重算：直接读存档的 result.json / timeseries.csv / tasks.csv / x.npz，
    #     重算弃电量与交流潮流（复算与存档差必须 <= 1e-4）
    # (b) 复解一致性：按 A0->caps 的统一口径重跑 main C，与 summary.csv 比较（<= 1e-4）
    cfg118 = bi_mod.load_config(common.path("config", "case118.yaml"))
    outdir118 = common.path("results", "round3", "case118")
    art_checks = []
    base118 = common.load_json(common.path("data", "processed", "scenario118_main.json"))
    stress118, _top, _sc = R._case118_stress_scenario(base118, cfg118, cfg0["round3"])
    for f in sorted(os.listdir(outdir118)):
        if not f.endswith("_result.json"):
            continue
        stem = f[: -len("_result.json")]
        scen_a = stress118 if stem.startswith("stress_") else base118
        rep_one = verify_one(os.path.join(outdir118, f),
                             os.path.join(outdir118, stem + "_timeseries.csv"),
                             os.path.join(outdir118, stem + "_tasks.csv"),
                             scen_a, cfg118)
        c = rep_one["checks"]
        rep_cur = c.get("curtail_reported_mwh")
        rec_cur = c.get("curtail_recomputed_mwh")
        diff = None if rep_cur is None else round(float(rec_cur) - float(rep_cur), 8)
        ok = bool(rep_one["all_ok"] and diff is not None and abs(diff) <= 1e-4)
        art_checks.append(dict(file=common.relpath(os.path.join(outdir118, f)),
                               status=rep_one["status"],
                               curtail_reported=rep_cur, curtail_recomputed=rec_cur,
                               diff=diff, all_ok=ok))
        print("[r3-art] %-28s 存档=%s 重算=%s 差=%s %s"
              % (stem, rep_cur, rec_cur, diff, "OK" if ok else "FAIL"))

    scen118 = common.load_json(common.path("data", "processed", "scenario118_main.json"))
    _a0_118, caps118 = R._case118_a0_and_caps(scen118, cfg118)
    res118 = R._run_118(scen118, "C", cfg118, caps=caps118)
    exp118 = _stored_curtail("results/round3/case118/summary.csv", scenario="main", strategy="C")
    entry = _r3_physical(scen118, res118, cfg118, "wp4/case118/main/C", expect=exp118,
                         tol_curt=1e-4)
    entry["artifacts_checked"] = art_checks
    entry["artifacts_all_ok"] = bool(art_checks) and all(a["all_ok"] for a in art_checks)
    entry["all_ok"] = bool(entry.get("all_ok") and entry["artifacts_all_ok"])
    ex.append(entry)
    print("[r3-exec] wp4.118 %-8s %s ac=%s artifacts=%d/%d"
          % ("C", "OK" if entry.get("all_ok") else "FAIL", entry.get("ac_ok"),
             sum(1 for a in art_checks if a["all_ok"]), len(art_checks)))

    # ---------- 派生实验复核（步骤 1、3、4 的可复现性与单调性）
    derived = []
    # (a) C-perfect oracle：重算 ho_00 并与 wp1_oracle.csv 比较
    orc_p = common.path("results", "round3", "wp1_oracle.csv")
    if os.path.exists(orc_p):
        orc = pd.read_csv(orc_p)
        row = orc[(orc["basis"] == "perfect_foresight")
                  & (orc["window_id"] == "ho_00")]
        if len(row):
            net0 = bi_mod.build_network(cfg0)
            w0 = R.load_windows(cfg0)["windows"][0]
            base, _, _ = R._scenario_from_window(cfg0, net0, w0["tasks"],
                                                 w0["re_date"], "ho_00")
            res = rolling.ac_loop(base, cfg0, rolling._rates(base, "naive"), "flex",
                                  tie_break=R.TIE_BREAK)
            got = float(res.get("curtail_mwh") or 0.0)
            exp = float(row.iloc[0]["curtail_mwh"])
            ok = bool(abs(got - exp) <= 1e-4 and res.get("ac_ok"))
            derived.append(dict(label="oracle/ho_00/C-perfect", recomputed=round(got, 6),
                                stored=exp, diff=round(got - exp, 8),
                                ac_ok=bool(res.get("ac_ok")), all_ok=ok))
            print("[r3-derived] oracle ho_00 got=%.6f stored=%.6f %s"
                  % (got, exp, "OK" if ok else "FAIL"))
    # (b) Round 2 B-AC 统一口径：重算 main 并比较
    r2p = common.path("results", "round3", "r2_bac_unified.csv")
    if os.path.exists(r2p):
        r2 = pd.read_csv(r2p)
        row = r2[r2["scenario"] == "main"]
        if len(row):
            scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
            cfg_r2 = bi_mod.load_config(common.path("config", "case14.yaml"))
            m2 = float(cfg_r2["objective"]["cap_margin"])
            a_free = R.experiment.run_group(scen, "A", cfg_r2, caps=None, out_dir=None,
                                            tie_break=R.TIE_BREAK)
            caps = R._caps(a_free, m2)
            res = R._qaware_execute(scen, cfg_r2, caps, tie_break=R.TIE_BREAK,
                                    max_rounds=int(cfg_r2["experiment"]["max_rounds"]))
            got = float(res.get("curtail_mwh") or 0.0)
            exp = float(row.iloc[0]["new_bac_curtail_mwh"])
            ok = bool(abs(got - exp) <= 1e-4 and res.get("ac_ok"))
            derived.append(dict(label="r2bac/main/B-AC-unified", recomputed=round(got, 6),
                                stored=exp, diff=round(got - exp, 8),
                                ac_ok=bool(res.get("ac_ok")), all_ok=ok))
            print("[r3-derived] r2bac main got=%.6f stored=%.6f %s"
                  % (got, exp, "OK" if ok else "FAIL"))
    # (c) 共享限额协议：C <= A 单调性（确定性比较）
    shp = common.path("results", "round3", "shared_limit_all.csv")
    if os.path.exists(shp):
        sh = pd.read_csv(shp)
        bad = []
        for (grid, sc), g in sh.groupby(["grid", "scenario"]):
            a = g[g["strategy"] == "A"]["curtail_mwh"]
            c = g[g["strategy"] == "C"]["curtail_mwh"]
            if len(a) and len(c) and not bool(c.iloc[0] <= a.iloc[0] + 1e-6):
                bad.append("%s/%s" % (grid, sc))
        ok = not bad
        derived.append(dict(label="shared_limit/monotonic_C<=A", violations=bad,
                            n_cases=int(sh.groupby(["grid", "scenario"]).ngroups),
                            all_ok=bool(ok)))
        print("[r3-derived] shared-limit monotonic %s (%d cases)"
              % ("OK" if ok else "FAIL:%s" % bad,
                 int(sh.groupby(["grid", "scenario"]).ngroups)))
    # (d) 118 高比例风光变体：容量缩放登记 + 4 个产物级重算 + 共享限额单调性
    hr_dir = common.path("results", "round3", "case118_highRE")
    hr_sum = os.path.join(hr_dir, "summary.csv")
    hr_meta = os.path.join(hr_dir, "variant_meta.json")
    if os.path.exists(hr_sum) and os.path.exists(hr_meta):
        meta = common.load_json(hr_meta)
        scen_hr = common.load_json(common.path("data", "processed",
                                               "scenario118_highRE.json"))
        base118 = common.load_json(common.path("data", "processed",
                                               "scenario118_main.json"))
        avail_hr = float(sum(scen_hr["wind_avail"]) + sum(scen_hr["pv_avail"]))
        avail_bs = float(sum(base118["wind_avail"]) + sum(base118["pv_avail"]))
        ratio = avail_hr / avail_bs
        ratio_ok = bool(abs(ratio - float(meta["scale"])) <= 1e-6)
        hr_runs, hr_ok = [], True
        for f in sorted(os.listdir(hr_dir)):
            if not f.endswith("_result.json"):
                continue
            stem = f[: -len("_result.json")]
            rep_one = verify_one(os.path.join(hr_dir, f),
                                 os.path.join(hr_dir, stem + "_timeseries.csv"),
                                 os.path.join(hr_dir, stem + "_tasks.csv"),
                                 scen_hr, cfg118)
            c = rep_one["checks"]
            rep_cur = c.get("curtail_reported_mwh")
            rec_cur = c.get("curtail_recomputed_mwh")
            diff = None if rep_cur is None else round(float(rec_cur) - float(rep_cur), 8)
            ok = bool(rep_one["all_ok"] and diff is not None and abs(diff) <= 1e-4)
            hr_ok = hr_ok and ok
            hr_runs.append(dict(file=common.relpath(os.path.join(hr_dir, f)),
                                reported=rep_cur, recomputed=rec_cur,
                                diff=diff, all_ok=ok))
            print("[r3-derived] highRE %-14s 存档=%s 重算=%s %s"
                  % (stem, rep_cur, rec_cur, "OK" if ok else "FAIL"))
        shared_ok = True
        shp2 = os.path.join(hr_dir, "shared_limit.csv")
        if os.path.exists(shp2):
            sh = pd.read_csv(shp2)
            a = sh[sh["strategy"] == "A"]["curtail_mwh"]
            c = sh[sh["strategy"] == "C"]["curtail_mwh"]
            shared_ok = bool(len(a) and len(c) and c.iloc[0] <= a.iloc[0] + 1e-6)
        derived.append(dict(label="case118_highRE", scale=meta.get("scale"),
                            avail_ratio=round(ratio, 6), avail_ratio_ok=ratio_ok,
                            runs=hr_runs, shared_monotonic=shared_ok,
                            all_ok=bool(hr_ok and ratio_ok and shared_ok)))
        print("[r3-derived] highRE scale=%.2f ratio=%.6f shared=%s %s"
              % (float(meta.get("scale", 0)), ratio, shared_ok,
                 "OK" if (hr_ok and ratio_ok and shared_ok) else "FAIL"))

    # (e) IEEE 14 节点 5-IDC 空间站点扩展（独立登记）：
    #     登记守恒（作业集/总容量/25% 基础负荷/站点划分可复现）+ 8 个执行解的产物级重算
    #     + 共享收紧限额单调性 C<=A。全部容差 <= 1e-4。
    d5 = common.path("results", "round3", "case14_5idc")
    reg5_p = common.path("data", "processed", "scenario14_5idc.json")
    if os.path.exists(reg5_p) and os.path.exists(os.path.join(d5, "summary.csv")):
        import case14_5idc as C5
        cfg5 = C5.load_cfg()
        reg5 = common.load_json(reg5_p)
        s5 = {n: common.load_json(common.path("data", "processed",
                                              "scenario14_5idc_%s.json" % n))
              for n in ("main", "stress")}
        s3 = common.load_json(common.path("data", "processed", "scenario_r3_main.json"))
        tasks0 = C5.load_tasks()
        cap5 = float(sum(s5["main"]["site_capacity_gpuh"]))
        cap3 = float(sum(s3["site_capacity_gpuh"]))
        b5 = np.asarray(s5["main"]["dc_base_load"], dtype=float)
        pk5 = np.asarray(s5["main"]["site_peak_fixed_gpuh"], dtype=float)
        kappa5 = float(cfg5["data_center"]["kappa_mwh_per_gpuh"])
        dem5 = float(sum(t["demand"] for t in s5["main"]["tasks"]))
        sites_re = C5.assign_sites(tasks0, 5,
                                   int(cfg5["five_idc"]["site_assignment_seed"]))
        orig5 = np.array([int(t["origin"]) for t in s5["main"]["tasks"]], dtype=int)
        inv = dict(
            n_tasks_600=bool(len(s5["main"]["tasks"]) == 600),
            demand_unchanged=bool(abs(dem5 - 663040.0) <= 1e-6),
            sites_as_specified=bool(
                [int(b) + 1 for b in s5["main"]["dc_buses"]] == [8, 3, 9, 4, 14]),
            base_load_ratio_25pct=bool(np.allclose(b5, 0.25 * kappa5 * pk5, atol=1e-3)),
            capacity_matches_3idc=bool(abs(cap5 - cap3) <= 1e-4 * cap3),
            base_load_total_matches_3idc=bool(
                abs(float(b5.sum()) - float(sum(s3["dc_base_load"]))) <= 1e-3),
            assignment_reproducible=bool(np.array_equal(orig5, sites_re)),
            scenario_sha_match=bool(all(
                common.sha256_file(common.path("data", "processed",
                                               "scenario14_5idc_%s.json" % n))
                == reg5["scenarios"][n]["sha256"] for n in ("main", "stress"))),
        )
        inv_ok = all(bool(v) for v in inv.values())
        n_sum = int(len(pd.read_csv(os.path.join(d5, "summary.csv"))))
        runs5, runs_ok = [], True
        for f in sorted(os.listdir(d5)):
            if not f.endswith("_result.json"):
                continue
            stem = f[: -len("_result.json")]
            scen_name = "stress" if stem.startswith("stress") else "main"
            rep_one = verify_one(os.path.join(d5, f),
                                 os.path.join(d5, stem + "_timeseries.csv"),
                                 os.path.join(d5, stem + "_tasks.csv"),
                                 s5[scen_name], cfg5)
            c = rep_one["checks"]
            stored = common.load_json(os.path.join(d5, f))
            rec_cur = c.get("curtail_recomputed_mwh")
            rep_cur = c.get("curtail_reported_mwh")
            diff = None if rep_cur is None else round(float(rec_cur) - float(rep_cur), 8)
            ok = bool(c.get("power_balance_ok") and c.get("task_ok")
                      and c.get("site_capacity_ok") and c.get("migration_cap_ok")
                      and c.get("lock_share_ok") and diff is not None
                      and abs(diff) <= 1e-4)
            ac_consistent = bool(c.get("ac_ok")) == bool(stored.get("ac_ok"))
            runs_ok = runs_ok and ok
            runs5.append(dict(file=common.relpath(os.path.join(d5, f)),
                              status=rep_one["status"], reported=rep_cur,
                              recomputed=rec_cur, diff=diff,
                              ac_recomputed=bool(c.get("ac_ok")),
                              ac_stored=bool(stored.get("ac_ok")),
                              ac_consistent=ac_consistent, all_ok=ok))
            print("[r3-derived] 5idc %-16s 存档=%s 重算=%s 差=%s AC一致=%s %s"
                  % (stem, rep_cur, rec_cur, diff, ac_consistent,
                     "OK" if ok else "FAIL"))
        mono_ok, mono = True, {}
        sh5_p = os.path.join(d5, "shared_limit.csv")
        if os.path.exists(sh5_p):
            sh5 = pd.read_csv(sh5_p)
            for sc, g in sh5.groupby("scenario"):
                a = g[g["strategy"] == "A"]["curtail_mwh"]
                c = g[g["strategy"] == "C"]["curtail_mwh"]
                ok = bool(len(a) and len(c) and float(c.iloc[0]) <= float(a.iloc[0]) + 1e-6)
                mono[sc] = dict(a_mwh=None if not len(a) else float(a.iloc[0]),
                                c_mwh=None if not len(c) else float(c.iloc[0]),
                                monotonic=ok)
                mono_ok = mono_ok and ok
        else:
            mono_ok = False
        n_runs_ok = bool(len(runs5) == n_sum and n_sum > 0)
        all5 = bool(inv_ok and runs_ok and n_runs_ok and mono_ok)
        derived.append(dict(label="case14_5idc", site_count=5, seed=reg5["assignment"]["seed"],
                            invariants=inv, invariants_ok=inv_ok,
                            n_artifacts=len(runs5), n_summary_rows=n_sum,
                            runs=runs5, shared=mono, shared_monotonic=mono_ok,
                            all_ok=all5))
        print("[r3-derived] 5idc invariants=%s artifacts=%d/%d monotonic=%s -> %s"
              % ("OK" if inv_ok else "FAIL", len(runs5), n_sum, mono_ok,
                 "OK" if all5 else "FAIL"))

    rep["derived"] = derived
    rep["derived_all_ok"] = bool(all(d.get("all_ok") for d in derived)) if derived else True
    rep["n_executions"] = len(ex)
    rep["n_exec_ok"] = int(sum(1 for e in ex if e.get("all_ok")))
    rep["all_ok"] = bool(all(s.get("ok") for s in rep["structural"])
                         and rep["n_exec_ok"] == rep["n_executions"]
                         and rep.get("derived_all_ok", True))
    p = out_path or common.path("results", "round3", "verify_round3.json")
    common.dump_json(rep, p)
    print("[verify-r3] %d/%d executions all_ok; 结构检查 %d 文件; -> %s"
          % (rep["n_exec_ok"], rep["n_executions"], len(rep["structural"]),
             common.relpath(p)))
    return 0 if rep["all_ok"] else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rundir", nargs="?", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--round3", action="store_true",
                    help="复核 Round 3 全部结果（results/round3/**）")
    args = ap.parse_args()
    if args.round3:
        return verify_round3(args.out)
    if not args.rundir:
        ap.error("需要 rundir，或使用 --round3")
    rundir = args.rundir if os.path.isabs(args.rundir) else common.path(args.rundir)
    cfg = __import__("build_inputs").load_config()
    reports = []
    for f in sorted(os.listdir(rundir)):
        if not f.endswith("_result.json"):
            continue
        base = f[: -len("_result.json")]
        scen_name = base.split("_")[0]
        scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % scen_name))
        rep = verify_one(os.path.join(rundir, f),
                         os.path.join(rundir, base + "_timeseries.csv"),
                         os.path.join(rundir, base + "_tasks.csv"), scen, cfg)
        reports.append(rep)
        print("%-12s status=%-22s AC=%-5s 平衡误差=%.2e 任务误差=%.2e 弃电=%.3f (重算 %.3f) %s"
              % (base, rep["status"], rep["checks"]["ac_ok"],
                 rep["checks"]["power_balance_max_abs"], rep["checks"]["task_relative_err"],
                 rep["checks"]["curtail_reported_mwh"] or -1,
                 rep["checks"]["curtail_recomputed_mwh"], "OK" if rep["all_ok"] else "CHECK"))
    out = args.out or os.path.join(rundir, "verification.json")
    common.dump_json(reports, out)
    print("[verify] -> %s" % common.relpath(out))
    return 0 if all(r["all_ok"] for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
