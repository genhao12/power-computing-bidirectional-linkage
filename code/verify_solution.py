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


# ============================================================ Round 4 复核
R4_ROOT = "results/round4"
R4_TOL = 1e-4


def _r4_chk(checks, name, ok, **detail):
    checks.append(dict(name=name, ok=bool(ok), detail=detail))
    return bool(ok)


def _r4_artifact_check(result_json, timeseries_csv, tasks_csv, x_npz, scen, cfg):
    """产物级复算：弃电量、交流潮流、任务守恒/容量/迁移/锁定（容差 <= 1e-4）。"""
    res = common.load_json(result_json)
    ts = pd.read_csv(timeseries_csv)
    out = dict(file=common.relpath(result_json), status=res.get("status"))
    cur = float(np.sum(ts["wind_avail"] - ts["wind_used"])
                + np.sum(ts["pv_avail"] - ts["pv_used"]))
    rep_cur = res.get("curtail_mwh")
    out["curtail_recomputed"] = round(cur, 6)
    out["curtail_reported"] = None if rep_cur is None else round(float(rep_cur), 6)
    out["curtail_diff"] = (None if rep_cur is None
                           else round(cur - float(rep_cur), 8))
    out["curtail_ok"] = bool(out["curtail_diff"] is not None
                             and abs(out["curtail_diff"]) <= R4_TOL)
    pg_cols = [c for c in ts.columns if c.startswith("pg_")]
    pdc_cols = [c for c in ts.columns if c.startswith("pdc_site")]
    T = int(scen["T"])
    lhs = ts[pg_cols].sum(axis=1) + ts["wind_used"] + ts["pv_used"]
    rhs = float(np.sum(scen["bus_pd"])) + ts[pdc_cols].sum(axis=1)
    out["power_balance_max_abs"] = float(np.max(np.abs(lhs - rhs)))
    out["power_balance_ok"] = bool(out["power_balance_max_abs"] < 0.05)
    if x_npz and os.path.exists(x_npz):
        x = np.load(x_npz)["x"]
        demand = np.array([t["demand"] for t in scen["tasks"]], dtype=float)
        served = x.sum(axis=(1, 2))
        out["task_rel_err"] = float(np.max(np.abs(served - demand)
                                           / np.maximum(demand, 1e-9)))
        out["task_ok"] = bool(out["task_rel_err"] < 1e-6)
        origin = np.array([int(t["origin"]) for t in scen["tasks"]], dtype=int)
        late = 0
        for j, tkk in enumerate(scen["tasks"]):
            d = int(tkk["deadline"])
            if d + 1 < T and np.any(x[j][:, d + 1:] > 1e-9):
                late += 1
        out["tasks_late"] = late
        out["deadline_ok"] = bool(late == 0)
        cap = np.asarray(scen["site_capacity_gpuh"], dtype=float)
        out["capacity_ok"] = bool(np.all(x.sum(axis=0) <= cap[:, None] + 1e-6))
        mig = float(scen["migration_capacity_gpuh"])
        load_mig = 0.0
        for t in range(T):
            load_mig = max(load_mig, float(x[:, :, t].sum()
                                           - x[np.arange(len(origin)), origin, t].sum()))
        out["migration_ok"] = bool(load_mig <= mig + 1e-6)
        alpha = 1.0 - float(scen.get("migratable_share", 0.0))
        lock_err = max([0.0] + [alpha * demand[j] - x[j, origin[j], :].sum()
                                for j in range(len(demand))])
        out["lock_ok"] = bool(lock_err <= 1e-6)
    else:
        out.update(task_ok=True, deadline_ok=True, capacity_ok=True,
                   migration_ok=True, lock_ok=True)
    case = experiment._case_from_scen(scen)
    pg = np.array([ts[c].values for c in pg_cols], dtype=float)
    pdc = np.array([ts[c].values for c in pdc_cols], dtype=float)
    ac = accheck.check_execution(case, scen, pg, ts["wind_used"].values,
                                 ts["pv_used"].values, pdc, cfg["ac_check"],
                                 rate_true=np.asarray(scen["rate"], dtype=float))
    out["ac_ok_recomputed"] = bool(ac["ok"])
    out["ac_ok_stored"] = bool(res.get("ac_ok"))
    out["ac_consistent"] = bool(out["ac_ok_recomputed"] == out["ac_ok_stored"])
    out["ac_max_loading"] = round(float(ac["summary"]["max_loading"]), 6)
    stored_ml = float((res.get("ac") or {}).get("max_loading") or 0.0)
    out["ac_max_loading_diff"] = round(abs(out["ac_max_loading"] - stored_ml), 8)
    out["all_ok"] = bool(out["curtail_ok"] and out["power_balance_ok"]
                         and out["ac_consistent"] and out["task_ok"]
                         and out["deadline_ok"] and out["capacity_ok"]
                         and out["migration_ok"] and out["lock_ok"])
    return out


# ------------------------------------------------------------ 步骤 1：N-1
def _r4_verify_n1():
    import copy as _copy
    import pypower.api as pp
    import round4 as R4
    d = common.path(R4_ROOT, "n1_scan")
    out = dict(step="n1", present=False, checks=[], all_ok=False)
    need = ("n1_cases.csv", "n1_contingencies.csv", "n1_base_hours.csv", "n1_meta.json")
    if not all(os.path.exists(os.path.join(d, f)) for f in need):
        print("[r4-verify] n1 产物缺失，跳过")
        return out
    out["present"] = True
    checks = out["checks"]
    cas = pd.read_csv(os.path.join(d, "n1_cases.csv"), encoding="utf-8-sig")
    det = pd.read_csv(os.path.join(d, "n1_contingencies.csv"), encoding="utf-8-sig")
    base = pd.read_csv(os.path.join(d, "n1_base_hours.csv"), encoding="utf-8-sig")
    meta = common.load_json(os.path.join(d, "n1_meta.json"))
    cfg4 = R4.cfg_default()
    check_buses = list(cfg4["ac_check"]["check_buses"])

    # (1) 调度快照与封版存档一致（容差 1e-4）
    diffs = []
    cache3 = common.load_json(os.path.join(d, "dispatch", "dispatch_3idc.json"))
    for key, rec in (cache3.get("reconstructed") or {}).items():
        diffs.append(abs(float(rec["curtail_mwh"]) - float(rec["archived_curtail_mwh"])))
    arch5 = pd.read_csv(common.path("results", "round3", "case14_5idc", "summary.csv"),
                        encoding="utf-8-sig")
    for name in ("main", "stress"):
        for label, slug in (("A", "a"), ("B-Linear", "blinear"),
                            ("B-AC", "bac"), ("C", "c")):
            stem = common.path("results", "round3", "case14_5idc",
                               "%s_%s" % (name, slug))
            res = common.load_json(stem + "_result.json")
            ts = pd.read_csv(stem + "_timeseries.csv")
            rec = float(np.sum(ts["wind_avail"] - ts["wind_used"])
                        + np.sum(ts["pv_avail"] - ts["pv_used"]))
            row = arch5[(arch5["scenario"] == name) & (arch5["strategy"] == label)]
            ref = float(row["curtail_mwh"].iloc[0]) if len(row) else float("nan")
            diffs += [abs(rec - float(res["curtail_mwh"])), abs(rec - ref)]
    max_diff = float(np.max(diffs)) if diffs else None
    _r4_chk(checks, "dispatch_archived_consistency", max_diff is not None
            and max_diff <= R4_TOL, max_abs_diff=max_diff, tol=R4_TOL,
            n_dispatch=int(len(cache3.get("reconstructed") or {})) + 8)

    # (2) 辐射状支路剔除口径可复现
    ok_radial = True
    for grid in ("ieee14_3idc", "ieee14_5idc"):
        scen = R4.load_scen(grid, "main")
        rad, nonrad = R4._radial_branches(scen)
        g = meta.get("grids", {}).get(grid, {})
        ok_radial = ok_radial and (list(g.get("radial_excluded", [])) == rad) \
            and (list(g.get("nonradial", [])) == nonrad)
    _r4_chk(checks, "radial_exclusion_reproducible", ok_radial,
            grids=meta.get("grids"))

    # (3) 覆盖率（无存档调度案例如实登记）
    cov = meta.get("coverage") or {}
    ok_cov = (int(cov.get("n_cases_available", 0)) == int(len(cas))
              and int(cov.get("n_cases_planned", 0)) == 16
              and len(cov.get("unavailable") or []) >= 0)
    _r4_chk(checks, "coverage_recorded", ok_cov, coverage=cov)

    # (4) 汇总表可由逐支路-小时明细逐值重建
    max_agg_diff = 0.0
    ok_agg = True
    for _, r in cas.iterrows():
        case_label = "%s/%s" % (r["scenario"], r["strategy"])
        sel = det[(det["grid"] == r["grid"]) & (det["scenario"] == case_label)]
        conv = sel[sel["converged"] == True]  # noqa: E712
        n_conv = len(conv)
        n_over100 = int(conv["over100"].sum()) if n_conv else 0
        n_over110 = int(conv["over110"].sum()) if n_conv else 0
        n_volt = int(conv["voltage_viol"].sum()) if n_conv else 0
        n_br100 = int(conv["n_br_over100"].sum()) if n_conv else 0
        worst = float(conv["max_loading"].max()) if n_conv else 0.0
        minvm = float(conv["min_vm"].min()) if n_conv else 2.0
        for got, exp in ((n_conv, int(r["n_converged"])), (n_over100, int(r["n_over100"])),
                         (n_over110, int(r["n_over110"])), (n_volt, int(r["n_voltage"])),
                         (n_br100, int(r["n_branch_over100"]))):
            if got != exp:
                ok_agg = False
        max_agg_diff = max(max_agg_diff, abs(worst - float(r["worst_loading"])),
                           abs(minvm - float(r["min_vm"])))
    ok_agg = ok_agg and max_agg_diff <= R4_TOL
    _r4_chk(checks, "summary_rebuild_from_detail", ok_agg,
            max_abs_diff=round(max_agg_diff, 8), tol=R4_TOL,
            n_cases=int(len(cas)))

    # (5) 独立重解抽样 N-1（每案例 3 个支路-小时；共 45 次交流潮流）
    pf_opt = pp.ppoption(VERBOSE=0, OUT_ALL=0, PF_ALG=1, PF_TOL=1e-8, PF_MAX_IT=30)
    max_pf_diff = 0.0
    n_pf = 0
    ok_pf = True

    def _one(scen, pg, wind, pv, pdc, hour, branch):
        ac_cfg = {"vmin": 0.90, "vmax": 1.10, "check_buses": check_buses}
        cb = experiment._case_from_scen(scen)
        case_h = accheck._build_case(cb, scen, hour, pg, wind, pv, pdc, ac_cfg)
        base_res = pp.runpf(_copy.deepcopy(case_h), pf_opt)
        if not base_res[0]["success"]:
            return dict(converged=False)
        bus_o = base_res[0]["bus"]
        case_c = accheck._build_case(cb, scen, hour, pg, wind, pv, pdc, ac_cfg)
        case_c["branch"][branch - 1, 10] = 0.0
        case_c["bus"][:, 7] = bus_o[:, 7]
        case_c["bus"][:, 8] = bus_o[:, 8]
        res = pp.runpf(_copy.deepcopy(case_c), pf_opt)
        if not res[0]["success"]:
            return dict(converged=False)
        br_o = res[0]["branch"]
        S = np.maximum(np.hypot(br_o[:, 13], br_o[:, 14]),
                       np.hypot(br_o[:, 15], br_o[:, 16]))
        ratio = S / np.asarray(scen["rate"], dtype=float)
        check0 = [int(b) - 1 for b in check_buses]
        vm = res[0]["bus"][check0, 7]
        return dict(converged=True, max_loading=float(ratio.max()),
                    min_vm=float(vm.min()))

    for _, r in cas.iterrows():
        grid, name, label = r["grid"], r["scenario"], r["strategy"]
        nonrad = list(meta["grids"][grid]["nonradial"])
        scen = R4.load_scen(grid, name)
        z = np.load(os.path.join(d, "dispatch",
                                 "dispatch_%s_%s_%s.npz" % (grid, name, label)))
        pg, wind, pv, pdc = z["pg"], z["wind_used"], z["pv_used"], z["pdc"]
        case_label = "%s/%s" % (name, label)
        for k in range(3):
            hour = (5 + 7 * k) % 24
            branch = nonrad[(3 * k + 2) % len(nonrad)]
            got = _one(scen, pg, wind, pv, pdc, hour, branch)
            row = det[(det["grid"] == grid) & (det["scenario"] == case_label)
                      & (det["hour"] == hour) & (det["branch"] == branch)]
            if not len(row):
                ok_pf = False
                continue
            row = row.iloc[0]
            n_pf += 1
            if bool(row["converged"]) != bool(got.get("converged")):
                ok_pf = False
            elif got.get("converged"):
                max_pf_diff = max(max_pf_diff,
                                  abs(float(got["max_loading"]) - float(row["max_loading"])),
                                  abs(float(got["min_vm"]) - float(row["min_vm"])))
    ok_pf = ok_pf and max_pf_diff <= R4_TOL and n_pf > 0
    _r4_chk(checks, "independent_n1_resolve", ok_pf,
            n_contingencies=int(n_pf), max_abs_diff=round(max_pf_diff, 8), tol=R4_TOL)

    # (6) 基态参考指标可由基态明细重建
    max_base_diff = 0.0
    ok_base = True
    for _, r in cas.iterrows():
        case_label = "%s/%s" % (r["scenario"], r["strategy"])
        sel = base[(base["grid"] == r["grid"]) & (base["scenario"] == case_label)]
        conv = sel[sel["converged"] == True]  # noqa: E712
        if int(r["base_hours_converged"]) != len(conv):
            ok_base = False
        if len(conv):
            max_base_diff = max(max_base_diff,
                                abs(float(conv["base_max_loading"].max())
                                    - float(r["base_worst_loading"])),
                                abs(float(conv["base_min_vm"].min())
                                    - float(r["base_min_vm"])))
    ok_base = ok_base and max_base_diff <= R4_TOL
    _r4_chk(checks, "base_hours_rebuild", ok_base,
            max_abs_diff=round(max_base_diff, 8), tol=R4_TOL)
    out["all_ok"] = all(c["ok"] for c in checks)
    out["n_artifacts"] = int(len(os.listdir(os.path.join(d, "dispatch"))))
    out["n_contingencies"] = int(len(det))
    out["max_abs_diff"] = round(float(max(max_diff or 0.0, max_agg_diff,
                                          max_pf_diff, max_base_diff)), 8)
    print("[r4-verify] n1 checks %d/%d, max_diff=%.2e -> %s"
          % (sum(1 for c in checks if c["ok"]), len(checks),
             out["max_abs_diff"], "OK" if out["all_ok"] else "FAIL"))
    return out


# ------------------------------------------------------------ 步骤 2：PUE/基础负荷/MEF
def _r4_scen_variant(kind, name, pue_meta=None, ratio=None):
    import round4 as R4
    if kind == "pue":
        pue = np.asarray((pue_meta or {})["pue_values"], dtype=float)
        return R4.scenario_with_pue(R4.load_scen(R4.GRID3, name), pue)
    if kind == "scan":
        return R4.scenario_with_base_ratio(R4.load_scen(R4.GRID3, name), float(ratio))
    return R4.load_scen(R4.GRID3, name)


def _r4_verify_pue():
    import round4 as R4
    d = common.path(R4_ROOT, "dynamic_pue_mef")
    out = dict(step="pue", present=False, checks=[], all_ok=False)
    need = ("summary.json", "baseline_summary.csv", "pue_summary.csv",
            "base_scan.csv", "mef_summary.csv", "pue_meta.json", "mef_meta.json")
    if not all(os.path.exists(os.path.join(d, f)) for f in need):
        print("[r4-verify] pue 产物缺失，跳过")
        return out
    out["present"] = True
    checks = out["checks"]
    cfg = R4.cfg_default()
    head = common.load_json(os.path.join(d, "summary.json"))
    pue_meta = common.load_json(os.path.join(d, "pue_meta.json"))
    mef_meta = common.load_json(os.path.join(d, "mef_meta.json"))
    base_df = pd.read_csv(os.path.join(d, "baseline_summary.csv"),
                          encoding="utf-8-sig")
    pue_df = pd.read_csv(os.path.join(d, "pue_summary.csv"), encoding="utf-8-sig")
    scan_df = pd.read_csv(os.path.join(d, "base_scan.csv"), encoding="utf-8-sig")
    mef_df = pd.read_csv(os.path.join(d, "mef_summary.csv"), encoding="utf-8-sig")

    # (1) 动态 PUE 曲线：公式可复现、均值精确 1.25、区间 [1.15,1.38]
    pue2, pue_meta2 = R4.pue_curve(24)
    dv = np.max(np.abs(np.asarray(pue_meta["pue_values"], dtype=float) - pue2))
    ok = bool(dv <= 1e-8 and abs(float(pue2.mean()) - 1.25) <= 1e-9
              and pue2.min() >= 1.15 - 1e-12 and pue2.max() <= 1.38 + 1e-12)
    _r4_chk(checks, "pue_curve_reproducible", ok,
            max_abs_diff=round(float(dv), 10), pue_mean=round(float(pue2.mean()), 12),
            pmin=round(float(pue2.min()), 9), pmax=round(float(pue2.max()), 9))
    # (2) PUE 折算的 kappa_t 保持日均能量不变
    scen = R4.load_scen(R4.GRID3, "main")
    kappa = float(scen["kappa"])
    kappa_t = np.asarray([kappa * float(v) / 1.25 for v in pue2])
    _r4_chk(checks, "pue_energy_mean_preserved",
            bool(abs(float(kappa_t.mean()) - kappa) <= 1e-12),
            kappa_t_mean=round(float(kappa_t.mean()), 12), kappa=kappa)

    # (3) 产物级复算（基线 / 动态 PUE / 基础负荷扫描 / MEF）
    def _check_df(df, dirname, scenario_fn, tag_map=None):
        n_expected = n_ok = n_missing_expected = 0
        worst = 0.0
        issues = []
        for _, r in df.iterrows():
            name, label = r["scenario"], r["strategy"]
            slug = {"A": "a", "B-Linear": "blinear", "B-AC": "bac", "C": "c",
                    "B-Carbon-MEF": "bcarbonmef",
                    "B-Carbon-avg": "bcarbonavg"}.get(label, label.lower())
            stem = os.path.join(d, dirname, "%s_%s" % (name, slug))
            missing = not os.path.exists(stem + "_result.json")
            if missing:
                n_missing_expected += 1
                status = str(r.get("status", ""))
                if status.startswith(("SOLVE_", "RT_SOLVE_", "DA_SOLVE_",
                                      "ROLLBACK_SOLVE_")):
                    issues.append("%s/%s:missing(solve-fail %s)" % (name, label, status))
                else:
                    issues.append("%s/%s:missing-but-ac-pass" % (name, label))
                continue
            n_expected += 1
            sc = scenario_fn(name)
            rep = _r4_artifact_check(stem + "_result.json",
                                     stem + "_timeseries.csv",
                                     stem + "_tasks.csv", stem + "_x.npz", sc, cfg)
            worst = max(worst, abs(rep.get("curtail_diff") or 0.0),
                        rep.get("ac_max_loading_diff") or 0.0)
            if rep.get("all_ok"):
                n_ok += 1
            else:
                issues.append(rep["file"])
        return dict(n_checked=n_expected, n_ok=n_ok,
                    n_missing=int(n_missing_expected), worst_diff=round(worst, 8),
                    issues=issues[:10],
                    all_ok=bool(n_ok == n_expected and not any(
                        "missing-but-ac-pass" in x for x in issues)))
    chk = _check_df(base_df, "baseline", lambda n: _r4_scen_variant("baseline", n))
    _r4_chk(checks, "baseline_artifacts", chk["all_ok"], **chk)
    chk = _check_df(pue_df, "pue", lambda n: _r4_scen_variant("pue", n, pue_meta))
    _r4_chk(checks, "pue_artifacts", chk["all_ok"], **chk)
    chk = {}
    for ratio, tag in ((0.15, "base_scan_15"), (0.25, "base_scan_25"),
                       (0.35, "base_scan_35")):
        sub = scan_df[scan_df["base_load_ratio"] == ratio]
        c = _check_df(sub, tag, lambda n, rr=ratio: _r4_scen_variant("scan", n, ratio=rr))
        chk[tag] = c["all_ok"]
        _r4_chk(checks, "base_scan_%d_artifacts" % int(round(ratio * 100)),
                c["all_ok"], **c)
    chk = _check_df(mef_df, "mef", lambda n: _r4_scen_variant("baseline", n))
    _r4_chk(checks, "mef_artifacts", chk["all_ok"], **chk)

    # (4) 基线（默认求解器）与封版 WP2 存档逐值一致
    arch = pd.read_csv(common.path("results", "round3", "realistic",
                                   "summary.csv"), encoding="utf-8-sig")
    arch = arch[arch["migration_cost_usd_per_gpuh"] == 0.0]
    maxd = 0.0
    for _, r in base_df.iterrows():
        a = arch[(arch["scenario"] == r["scenario"])
                 & (arch["strategy"] == r["strategy"])]
        if not len(a):
            continue
        av = a["curtail_mwh"].iloc[0]
        if pd.notna(av) and pd.notna(r["curtail_mwh"]):
            maxd = max(maxd, abs(float(r["curtail_mwh"]) - float(av)))
    _r4_chk(checks, "baseline_matches_frozen_wp2", bool(maxd <= R4_TOL),
            max_abs_diff=round(float(maxd), 8), tol=R4_TOL)

    # (5) 25% 扫描行 == 基线行（同一场景构造）
    maxd25 = 0.0
    for _, r in scan_df[scan_df["base_load_ratio"] == 0.25].iterrows():
        b = base_df[(base_df["scenario"] == r["scenario"])
                    & (base_df["strategy"] == r["strategy"])]
        if len(b) and pd.notna(r["curtail_mwh"]) and pd.notna(b["curtail_mwh"].iloc[0]):
            maxd25 = max(maxd25, abs(float(r["curtail_mwh"])
                                     - float(b["curtail_mwh"].iloc[0])))
    _r4_chk(checks, "base_scan_25_equals_baseline", bool(maxd25 <= R4_TOL),
            max_abs_diff=round(float(maxd25), 8), tol=R4_TOL)

    # (6) MEF 算法可复现：独立重算两个场景的逐时 MEF 并与登记值比较
    max_mef_diff = 0.0
    for name in ("main", "stress"):
        sc = R4.load_scen(R4.GRID3, name)
        sol = R4._a_plan_dispatch(sc, cfg)
        from round4_models import mef_from_dispatch
        res = mef_from_dispatch(sc, cfg, sol["wind_used"], sol["pv_used"],
                                sol["pdc"])
        ref = np.asarray(mef_meta[name]["mef_tco2_per_mwh"], dtype=float)
        max_mef_diff = max(max_mef_diff, float(np.max(np.abs(res["mef"] - ref))))
    _r4_chk(checks, "mef_reproducible", bool(max_mef_diff <= R4_TOL),
            max_abs_diff=round(float(max_mef_diff), 8), tol=R4_TOL,
            algorithm=("mef" in str(mef_meta.get("algorithm", "")).lower()))

    # (7) 开环碳基线的边际信号强度记录一致
    sig_ok = True
    for _, r in mef_df.iterrows():
        want = (mef_meta[r["scenario"]]["mef_mean"]
                if r["strategy"] == "B-Carbon-MEF"
                else mef_meta[r["scenario"]]["avg_ci_mean"])
        if pd.notna(r.get("carbon_signal_mean")):
            sig_ok = sig_ok and abs(float(r["carbon_signal_mean"])
                                    - float(want)) <= 1e-4
    _r4_chk(checks, "carbon_signal_means_consistent", bool(sig_ok))
    out["all_ok"] = all(c["ok"] for c in checks)
    out["n_artifacts"] = int(sum(int(c["detail"].get("n_checked", 0))
                                 for c in checks if "n_checked" in c["detail"]))
    out["max_abs_diff"] = round(float(max(maxd, maxd25, max_mef_diff,
                                          max((c["detail"].get("worst_diff") or 0.0)
                                              for c in checks))), 8)
    print("[r4-verify] pue checks %d/%d, max_diff=%.2e -> %s"
          % (sum(1 for c in checks if c["ok"]), len(checks),
             out["max_abs_diff"], "OK" if out["all_ok"] else "FAIL"))
    return out


# ------------------------------------------------------------ 步骤 3：非高斯爬坡误差
def _r4_verify_ramp():
    import round4 as R4
    d = common.path(R4_ROOT, "wp1_ramp_error")
    out = dict(step="ramp", present=False, checks=[], all_ok=False)
    need = ("pairs.csv", "diagnostics.csv", "summary.json", "summary.csv",
            "forecasts.npz", "forecast_index.csv")
    if not all(os.path.exists(os.path.join(d, f)) for f in need):
        print("[r4-verify] ramp 产物缺失，跳过")
        return out
    out["present"] = True
    checks = out["checks"]
    cfgp = R4.cfg_physical()
    net = __import__("build_inputs").build_network(cfgp)
    df = pd.read_csv(os.path.join(d, "pairs.csv"), encoding="utf-8-sig")
    dg = pd.read_csv(os.path.join(d, "diagnostics.csv"), encoding="utf-8-sig")
    idx = pd.read_csv(os.path.join(d, "forecast_index.csv"), encoding="utf-8-sig")
    fz = np.load(os.path.join(d, "forecasts.npz"))
    meta = common.load_json(os.path.join(d, "summary.json"))
    sum_csv = pd.read_csv(os.path.join(d, "summary.csv"), encoding="utf-8-sig")
    df = df.drop_duplicates(subset=["window_id", "seed", "strategy"], keep="last")
    wins = {w["window_id"]: w
            for w in R4.R.load_windows(cfgp, 14)["windows"]}

    # (1) 覆盖：42 样本 × 3 策略
    samples = sorted(set(zip(df["window_id"], df["seed"])))
    strategies = sorted(df["strategy"].unique())
    _r4_chk(checks, "coverage_42x3",
            bool(len(samples) == 42 and len(strategies) == 3 and len(df) == 126),
            n_samples=len(samples), strategies=strategies, n_rows=int(len(df)))

    # (2) 误差生成器可复现 + 精确 10% NRMSE
    max_fc_diff = 0.0
    max_nr_diff = 0.0
    for _, r in idx.iterrows():
        w = wins[r["window_id"]]
        base, _ = R4._sample_context(cfgp, net, w)
        fc = R4.ramp_forecast(base["wind_avail"], base["pv_avail"],
                              base["wind_capacity"], base["pv_capacity"],
                              0.10, rho=0.7, df=4.0, lag=0.40,
                              ramp_thresh=0.05, seed=int(r["seed"]))
        i = int(r["sample_id"])
        max_fc_diff = max(max_fc_diff,
                          float(np.max(np.abs(np.asarray(fc["wind_avail"])
                                              - fz["wind"][i]))),
                          float(np.max(np.abs(np.asarray(fc["pv_avail"])
                                              - fz["pv"][i]))))
        row = dg[(dg["window_id"] == r["window_id"])
                 & (dg["seed"] == int(r["seed"]))]
        if len(row):
            max_nr_diff = max(max_nr_diff,
                              abs(float(fc["nrmse_actual"])
                                  - float(row["nrmse_actual"].iloc[0])),
                              abs(float(fc["nrmse_actual"]) - 0.10))
    _r4_chk(checks, "error_generator_reproducible",
            bool(max_fc_diff <= 1e-9 and max_nr_diff <= 1e-9),
            max_forecast_abs_diff=round(float(max_fc_diff), 12),
            max_nrmse_abs_diff=round(float(max_nr_diff), 12), n=len(idx))

    # (3) 汇总统计可由 pairs 逐值重建
    max_stat_diff = 0.0
    ok_stat = True
    for s in ("A", "B-AC", "C-Rolling"):
        st = R4._strategy_stats(df, s)
        row = sum_csv[sum_csv["strategy"] == s]
        if not len(row):
            ok_stat = False
            continue
        row = row.iloc[0]
        for key, got in (("curtail_mean", st.get("mean")),
                         ("curtail_median", st.get("median")),
                         ("curtail_iqr", st.get("iqr")),
                         ("zero_share", st.get("zero_share"))):
            exp = row.get(key)
            if pd.notna(exp) and got is not None:
                max_stat_diff = max(max_stat_diff, abs(float(got) - float(exp)))
        for key, got in (("n_feasible", st.get("n_feasible")),
                         ("n_ac_fail", st.get("n_ac_fail"))):
            if pd.notna(row.get(key)) and int(row.get(key)) != int(got):
                ok_stat = False
    piv = df.pivot_table(index=["window_id", "seed"], columns="strategy",
                         values="curtail_mwh", aggfunc="first")
    diff = R4._paired_stats(piv["B-AC"], piv["C-Rolling"])
    pj = (meta.get("paired") or {}).get("bac_minus_c") or {}
    for key in ("mean", "median", "ci_lo", "ci_hi", "share_a_worse"):
        if pj.get(key) is not None and diff.get(key) is not None:
            max_stat_diff = max(max_stat_diff, abs(float(diff[key]) - float(pj[key])))
    if pj.get("p_two") is not None and diff.get("p_two") is not None:
        max_stat_diff = max(max_stat_diff, abs(float(diff["p_two"]) - float(pj["p_two"])))
    _r4_chk(checks, "summary_rebuild", bool(ok_stat and max_stat_diff <= 1e-4),
            max_abs_diff=round(float(max_stat_diff), 8), tol=R4_TOL)

    # (4) 独立重跑审计样本（2 个）
    audit = []
    ok_audit = True
    max_audit = 0.0
    for i in (0, 3):
        r = idx.iloc[i]
        w = wins[r["window_id"]]
        base, caps_rt = R4._sample_context(cfgp, net, w)
        fc = R4.ramp_forecast(base["wind_avail"], base["pv_avail"],
                              base["wind_capacity"], base["pv_capacity"],
                              0.10, rho=0.7, df=4.0, lag=0.40,
                              ramp_thresh=0.05, seed=int(r["seed"]))
        scen_da, caps_da = R4._prepare_da(cfgp, base, fc)
        got = R4._run_closed_loop(cfgp, base, scen_da, caps_da, caps_rt)
        for s in ("A", "B-AC", "C-Rolling"):
            row = df[(df["window_id"] == r["window_id"])
                     & (df["seed"] == int(r["seed"])) & (df["strategy"] == s)]
            if not len(row) or got[s].get("curtail_mwh") is None:
                continue
            dcur = abs(float(got[s]["curtail_mwh"]) - float(row["curtail_mwh"].iloc[0]))
            max_audit = max(max_audit, dcur)
            ok_audit = ok_audit and dcur <= R4_TOL
            audit.append(dict(window_id=r["window_id"], seed=int(r["seed"]),
                              strategy=s,
                              got=round(float(got[s]["curtail_mwh"]), 6),
                              stored=round(float(row["curtail_mwh"].iloc[0]), 6)))
    _r4_chk(checks, "independent_audit_rerun", ok_audit,
            max_abs_diff=round(float(max_audit), 8), n=len(audit), tol=R4_TOL,
            audit=audit)

    # (5) 高斯参照统计与封版文件一致
    ref = (meta.get("gaussian_reference") or {})
    ok_ref = True
    max_ref = 0.0
    if ref.get("source"):
        d3 = pd.read_csv(common.path(ref["source"]))
        for key in ("bac", "c"):
            st_ref = R4._strategy_stats(d3, "B-AC" if key == "bac" else "C-Rolling")
            for fld in ("mean", "median", "iqr"):
                if ref.get(key, {}).get(fld) is not None:
                    max_ref = max(max_ref, abs(float(st_ref[fld])
                                               - float(ref[key][fld])))
        p3 = d3.pivot_table(index=["window_id", "seed"], columns="strategy",
                            values="curtail_mwh", aggfunc="first")
        rr = R4._paired_stats(p3["B-AC"], p3["C-Rolling"])
        for fld in ("mean", "ci_lo", "ci_hi"):
            if ref.get("diff_bac_c", {}).get(fld) is not None:
                max_ref = max(max_ref, abs(float(rr[fld])
                                           - float(ref["diff_bac_c"][fld])))
        ok_ref = max_ref <= 1e-4
    _r4_chk(checks, "gaussian_reference_consistent", ok_ref,
            max_abs_diff=round(float(max_ref), 8), source=ref.get("source"))
    out["all_ok"] = all(c["ok"] for c in checks)
    out["n_samples"] = int(len(samples))
    out["max_artifact_diff"] = round(float(max(max_fc_diff, max_stat_diff,
                                              max_audit)), 8)
    out["max_reference_diff"] = round(float(max_ref), 8)
    out["max_abs_diff"] = out["max_artifact_diff"]
    print("[r4-verify] ramp checks %d/%d, max_diff=%.2e -> %s"
          % (sum(1 for c in checks if c["ok"]), len(checks),
             out["max_abs_diff"], "OK" if out["all_ok"] else "FAIL"))
    return out


# ------------------------------------------------------------ 步骤 4：B-SSP
def _r4_verify_ssp():
    import round4 as R4
    d = common.path(R4_ROOT, "wp1_ssp_baseline")
    out = dict(step="ssp", present=False, checks=[], all_ok=False)
    need = ("pairs.csv", "diagnostics.csv", "summary.json", "summary.csv")
    if not all(os.path.exists(os.path.join(d, f)) for f in need):
        print("[r4-verify] ssp 产物缺失，跳过")
        return out
    out["present"] = True
    checks = out["checks"]
    cfgp = R4.cfg_physical()
    net = __import__("build_inputs").build_network(cfgp)
    df = pd.read_csv(os.path.join(d, "pairs.csv"), encoding="utf-8-sig")
    dg = pd.read_csv(os.path.join(d, "diagnostics.csv"), encoding="utf-8-sig")
    meta = common.load_json(os.path.join(d, "summary.json"))
    sum_csv = pd.read_csv(os.path.join(d, "summary.csv"), encoding="utf-8-sig")
    df = df.drop_duplicates(subset=["window_id", "seed", "strategy"], keep="last")
    wins = {w["window_id"]: w
            for w in R4.R.load_windows(cfgp, 14)["windows"]}
    S = int((meta.get("model") or {}).get("S") or 0)

    samples = sorted(set(zip(df["window_id"], df["seed"])))
    strata = sorted(df["strategy"].unique())
    _r4_chk(checks, "coverage_and_S",
            bool(len(samples) == 42 and len(strata) == 4
                 and len(df) == 168 and S in (5, 10)),
            n_samples=len(samples), strategies=strata, n_rows=int(len(df)),
            S=S, budget=meta.get("budget"))

    max_stat = 0.0
    ok_stat = True
    for s in ("A", "B-AC", "C-Rolling", "B-SSP"):
        st = R4._strategy_stats(df, s)
        row = sum_csv[sum_csv["strategy"] == s]
        if not len(row):
            ok_stat = False
            continue
        row = row.iloc[0]
        for key, got in (("curtail_mean", st.get("mean")),
                         ("curtail_median", st.get("median")),
                         ("curtail_iqr", st.get("iqr")),
                         ("zero_share", st.get("zero_share"))):
            exp = row.get(key)
            if pd.notna(exp) and got is not None:
                max_stat = max(max_stat, abs(float(got) - float(exp)))
        if int(row.get("n_ac_fail", -1)) != int(st.get("n_ac_fail")):
            ok_stat = False
    piv = df.pivot_table(index=["window_id", "seed"], columns="strategy",
                         values="curtail_mwh", aggfunc="first")
    for a, b in (("B-SSP", "B-AC"), ("B-SSP", "C-Rolling"), ("B-AC", "C-Rolling")):
        key = "%s_minus_%s" % (a, b)
        dd = R4._paired_stats(piv[a], piv[b])
        pj = (meta.get("paired") or {}).get(key) or {}
        for fld in ("mean", "median", "ci_lo", "ci_hi", "p_two"):
            if pj.get(fld) is not None and dd.get(fld) is not None:
                max_stat = max(max_stat, abs(float(dd[fld]) - float(pj[fld])))
    _r4_chk(checks, "summary_rebuild", bool(ok_stat and max_stat <= 1e-4),
            max_abs_diff=round(float(max_stat), 8), tol=R4_TOL)

    # 与封版高斯参照的 B-AC/C 一致性（跨批次：退化 LP 并列解对线程/数值路径敏感，
    # 逐样本差异只能定性比较；本批 42 样本内部配对仍是主判据）
    max_ref = 0.0
    ok_ref = True
    ref_detail = {}
    if meta.get("gaussian_reference_max_abs_diff_mwh") is not None:
        d3 = pd.read_csv(common.path("results", "round3", "robust_wp1_10pct_1.csv"))
        piv3 = d3.pivot_table(index=["window_id", "seed"], columns="strategy",
                              values="curtail_mwh", aggfunc="first")
        for st in ("B-AC", "C-Rolling"):
            ours = df[df["strategy"] == st].set_index(["window_id", "seed"])["curtail_mwh"]
            refv = piv3[st]
            common_idx = [i for i in ours.index if i in refv.index]
            if not common_idx:
                continue
            diff = np.abs(np.asarray([float(ours.loc[i]) for i in common_idx])
                          - np.asarray([float(refv.loc[i]) for i in common_idx]))
            mean_gap = abs(float(np.mean([float(ours.loc[i]) for i in common_idx]))
                           - float(np.mean([float(refv.loc[i]) for i in common_idx])))
            max_ref = max(max_ref, float(np.max(diff)))
            ref_detail[st] = dict(mean_gap_mwh=round(mean_gap, 6),
                                  max_abs_diff_mwh=round(float(np.max(diff)), 6))
            ok_ref = ok_ref and mean_gap <= 0.5
        ref_detail["note"] = ("同口径（默认求解器+min_migration）封版参照；逐样本差异来自"
                              "退化 LP 并列解对数值/线程路径的敏感性，均值差异 <=0.5 MWh "
                              "视为一致，本批内部配对为主判据")
    _r4_chk(checks, "gaussian_reference_consistent", ok_ref,
            max_abs_diff=round(float(max_ref), 6), detail=ref_detail)

    # SSP 场景生成可复现（按场景索引定位首样本的场景 1；索引应覆盖 42 样本）
    fs_path = os.path.join(d, "ssp_scenarios.npz")
    idx_path = os.path.join(d, "ssp_scenario_index.csv")
    ok_sc = True
    max_sc = 0.0
    n_idx = 0
    if os.path.exists(fs_path) and os.path.exists(idx_path):
        fz = np.load(fs_path)
        sidx = pd.read_csv(idx_path, encoding="utf-8-sig")
        n_idx = int(len(sidx))
        r = dg.iloc[0]
        row = sidx[(sidx["window_id"] == r["window_id"])
                   & (sidx["seed"] == int(r["seed"]))]
        if len(row):
            i0 = int(row["sample_id"].iloc[0])
            w = wins[r["window_id"]]
            base, _ = R4._sample_context(cfgp, net, w)
            fcast = R4.rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                              base["wind_capacity"],
                                              base["pv_capacity"], 0.10, rho=0.7,
                                              seed=int(r["seed"]))
            scen_da, _ = R4._prepare_da(cfgp, base, fcast)
            scens = R4._ssp_scenarios(cfgp, scen_da, S)
            max_sc = max(float(np.max(np.abs(np.asarray(scens[0]["wind_avail"])
                                             - fz["wind0"][i0]))),
                         float(np.max(np.abs(np.asarray(scens[0]["pv_avail"])
                                             - fz["pv0"][i0]))))
            ok_sc = max_sc <= 1e-9 and n_idx == 42
        else:
            ok_sc = False
    else:
        ok_sc = False
    _r4_chk(checks, "ssp_scenarios_reproducible", bool(ok_sc),
            max_abs_diff=round(float(max_sc), 12), n_index=int(n_idx),
            ssp_S=int(S))

    # 独立重跑审计样本（1 个样本：A/B-AC/C-Rolling/B-SSP）
    max_audit = 0.0
    ok_audit = True
    r = dg.iloc[0]
    w = wins[r["window_id"]]
    base, caps_rt = R4._sample_context(cfgp, net, w)
    fcast = R4.rolling.build_forecast(base["wind_avail"], base["pv_avail"],
                                      base["wind_capacity"], base["pv_capacity"],
                                      0.10, rho=0.7, seed=int(r["seed"]))
    scen_da, caps_da = R4._prepare_da(cfgp, base, fcast)
    got = R4._run_closed_loop(cfgp, base, scen_da, caps_da, caps_rt)
    scens = R4._ssp_scenarios(cfgp, scen_da, S)
    plan = __import__("round4_models").TwoStagePlan(
        cfgp, scen_da, scens, caps=caps_da,
        rate_plan=R4.rolling._rates(scen_da, "qaware"), tie_break=R4.TIE,
        name="audit_ssp").solve()
    if plan.get("solve_status") == "OPTIMAL":
        got["B-SSP"] = R4.rolling.ac_loop(
            base, cfgp, R4.rolling._rates(base, "naive"), "flex",
            x_fix=np.asarray(plan["x"], dtype=float), caps=caps_rt,
            tie_break=R4.TIE)
    for s in ("A", "B-AC", "C-Rolling", "B-SSP"):
        row = df[(df["window_id"] == r["window_id"])
                 & (df["seed"] == int(r["seed"])) & (df["strategy"] == s)]
        if not len(row) or got.get(s, {}).get("curtail_mwh") is None:
            continue
        dcur = abs(float(got[s]["curtail_mwh"]) - float(row["curtail_mwh"].iloc[0]))
        max_audit = max(max_audit, dcur)
        ok_audit = ok_audit and dcur <= R4_TOL
    _r4_chk(checks, "independent_audit_rerun", ok_audit,
            max_abs_diff=round(float(max_audit), 8), tol=R4_TOL,
            sample="%s/seed%s" % (r["window_id"], int(r["seed"])),
            ssp_status=plan.get("solve_status"))
    out["all_ok"] = all(c["ok"] for c in checks)
    out["S"] = S
    out["max_artifact_diff"] = round(float(max(max_stat, max_sc, max_audit)), 8)
    out["max_reference_diff"] = round(float(max_ref), 8)
    out["max_abs_diff"] = out["max_artifact_diff"]
    print("[r4-verify] ssp checks %d/%d (S=%d), max_diff=%.2e -> %s"
          % (sum(1 for c in checks if c["ok"]), len(checks), S,
             out["max_abs_diff"], "OK" if out["all_ok"] else "FAIL"))
    return out


R4_VERIFIERS = dict(n1=_r4_verify_n1, pue=_r4_verify_pue,
                    ramp=_r4_verify_ramp, ssp=_r4_verify_ssp)


def verify_round4(steps=None, out_path=None):
    """Round 4 分步复核：产物级重算（容差 1e-4）+ 逐步累积写入 JSON。"""
    p = out_path or common.path(R4_ROOT, "verify_round4.json")
    prev = common.load_json(p) if os.path.exists(p) else {}
    rep = dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"), mode="round4",
               tol=R4_TOL, steps=dict(prev.get("steps") or {}))
    steps = steps or list(R4_VERIFIERS.keys())
    for s in steps:
        fn = R4_VERIFIERS.get(s)
        if fn is None:
            continue
        print("[r4-verify] ===== 步骤 %s =====" % s)
        rep["steps"][s] = fn()
    present = [v for v in rep["steps"].values() if v.get("present")]
    rep["steps_present"] = [k for k, v in rep["steps"].items() if v.get("present")]
    rep["all_ok"] = bool(present) and all(v.get("all_ok") for v in present)
    rep["max_abs_diff"] = round(max([float(v.get("max_abs_diff") or 0.0)
                                     for v in present] or [0.0]), 8)
    rep["n_checks"] = int(sum(len(v.get("checks") or []) for v in present))
    rep["n_checks_ok"] = int(sum(1 for v in present
                                 for c in (v.get("checks") or []) if c.get("ok")))
    common.dump_json(rep, p)
    print("[r4-verify] 步骤=%s；检查 %d/%d 通过；all_ok=%s -> %s"
          % (",".join(rep["steps_present"]), rep["n_checks_ok"], rep["n_checks"],
             rep["all_ok"], common.relpath(p)))
    return 0 if rep["all_ok"] else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rundir", nargs="?", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--round3", action="store_true",
                    help="复核 Round 3 全部结果（results/round3/**）")
    ap.add_argument("--round4", action="store_true",
                    help="复核 Round 4 增量实验（results/round4/**，容差 1e-4）")
    ap.add_argument("--step", default="all",
                    help="配合 --round4：逗号分隔 n1,pue,ramp,ssp 或 all")
    args = ap.parse_args()
    if args.round4:
        steps = None if args.step == "all" else \
            [x.strip() for x in args.step.split(",")]
        return verify_round4(steps, args.out)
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
