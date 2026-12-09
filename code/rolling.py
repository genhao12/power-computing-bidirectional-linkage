# -*- coding: utf-8 -*-
"""Round 3 WP1：日前预测误差构造 + 日内滚动双向闭环执行。

科学口径
--------
* 误差模型：AR(1) 时间自相关误差 ε_t = ρ·ε_{t-1} + sqrt(1-ρ²)·η_t，η ~ N(0, σ²)；
  通过二分 σ 使"按装机容量归一化的 RMSE"精确落在指定档位（5% / 10% / 15%）。
* 物理裁剪：风电截断到 [0,1]；光伏在实时出力为 0 的夜间时段强制为 0。
* 四组策略：A（固定任务）、B-Linear（朴素日前计划冻结）、B-AC（AC 感知日前计划冻结）、
  C-Rolling（逐时揭示真实风光后闭环重调度）。

对外接口
--------
    build_forecast(...)        构造满足给定 NRMSE 的日前预测
    perturb_task_demand(...)   算力到达量 ±10% 扰动
    run_sample(...)            跑一个"窗口 × 种子"的四组对照
"""
import copy
import time

import numpy as np

import accheck
import common
import experiment
import model as model_mod

TIE_BREAK = "min_migration"


# ---------------------------------------------------------------- 误差模型
def _ar1_unit(T, rho, seed):
    """生成单位方差的平稳 AR(1) 序列（首元素取平稳初值）。"""
    rng = np.random.RandomState(int(seed))
    eta = rng.normal(0.0, 1.0, size=int(T))
    eps = np.zeros(int(T))
    eps[0] = eta[0]
    c = float(np.sqrt(max(1.0 - rho * rho, 1e-12)))
    for t in range(1, int(T)):
        eps[t] = rho * eps[t - 1] + c * eta[t]
    return eps


def build_forecast(wind_rt_mw, pv_rt_mw, wind_cap_mw, pv_cap_mw, nrmse,
                   rho=0.7, seed=42, pv_night_floor=True):
    """构造日前预测，使按装机容量归一化的合并 NRMSE 精确等于 nrmse。"""
    wind_rt = np.asarray(wind_rt_mw, dtype=float)
    pv_rt = np.asarray(pv_rt_mw, dtype=float)
    T = len(wind_rt)
    cf_w = wind_rt / float(wind_cap_mw)
    cf_p = pv_rt / float(pv_cap_mw)
    ew = _ar1_unit(T, rho, seed)
    ep = _ar1_unit(T, rho, seed + 1000)

    def make(sigma):
        dw = np.clip(cf_w + sigma * ew, 0.0, 1.0)
        dp = np.clip(cf_p + sigma * ep, 0.0, 1.0)
        if pv_night_floor:
            dp = np.where(cf_p <= 1e-12, 0.0, dp)
        return dw, dp

    def nrmse_of(sigma):
        dw, dp = make(sigma)
        err = np.concatenate([dw - cf_w, dp - cf_p])
        return float(np.sqrt(np.mean(err ** 2)))

    lo, hi = 1e-7, 0.02
    guard = 0
    while nrmse_of(hi) < float(nrmse) and guard < 40:
        hi *= 2.0
        guard += 1
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if nrmse_of(mid) < float(nrmse):
            lo = mid
        else:
            hi = mid
    sigma = 0.5 * (lo + hi)
    dw, dp = make(sigma)
    return dict(wind_avail=(dw * float(wind_cap_mw)).tolist(),
                pv_avail=(dp * float(pv_cap_mw)).tolist(),
                cf_wind=dw.tolist(), cf_pv=dp.tolist(),
                sigma=float(sigma), nrmse_actual=nrmse_of(sigma),
                nrmse_target=float(nrmse), rho=float(rho), seed=int(seed))


def perturb_task_demand(scen, amp=0.10, seed=42):
    """算力到达量 ±amp 扰动：逐任务乘 U(1-amp, 1+amp)，释放/截止规则不变。"""
    s = copy.deepcopy(scen)
    rng = np.random.RandomState(int(seed) + 7000)
    f = rng.uniform(1.0 - float(amp), 1.0 + float(amp), size=len(s["tasks"]))
    for tk, k in zip(s["tasks"], f):
        tk["demand"] = float(tk["demand"] * k)
    s["dc_demand_scale"] = f.tolist()
    s["name"] = s["name"] + "_dcnoise"
    return s


# ---------------------------------------------------------------- 场景工具
def scenario_with_avail(scen, wind_mw, pv_mw, name=None):
    s = copy.deepcopy(scen)
    s["wind_avail"] = [float(v) for v in wind_mw]
    s["pv_avail"] = [float(v) for v in pv_mw]
    if name:
        s["name"] = name
    return s


def _hybrid_scenario(scen_rt, scen_da, t):
    """第 t 小时：t 时隙用真实风光，t+1..T-1 沿用日前预测。"""
    s = copy.deepcopy(scen_rt)
    T = int(scen_rt["T"])
    wind = list(scen_rt["wind_avail"])
    pv = list(scen_rt["pv_avail"])
    for tau in range(t + 1, T):
        wind[tau] = float(scen_da["wind_avail"][tau])
        pv[tau] = float(scen_da["pv_avail"][tau])
    s["wind_avail"], s["pv_avail"] = wind, pv
    s["name"] = "%s_h%02d" % (scen_rt["name"], t)
    return s


def _rates(scen, planner):
    T = int(scen["T"])
    rate_true = np.asarray(scen["rate"], dtype=float)
    if planner == "qaware" and scen.get("rate_mw_qaware"):
        return np.asarray(scen["rate_mw_qaware"], dtype=float)
    return np.tile(rate_true[:, None], (1, T))


def _ac_hour(case, scen, pg, wind_used, pv_used, pdc, ac_cfg, t, rate_true, rate_used):
    """只校核第 t 小时：把该时隙切片成 T = 1 的迷你场景交给 accheck。"""
    nl = len(rate_true)
    mini = {
        "T": 1, "dt_h": scen["dt_h"],
        "wind_bus": scen["wind_bus"], "pv_bus": scen["pv_bus"],
        "dc_buses": scen["dc_buses"],
        "rate": [float(rate_true[l]) for l in range(nl)],
        "gen_pmin": scen["gen_pmin"], "gen_pmax": scen["gen_pmax"],
    }
    pg_h = np.asarray(pg, dtype=float).reshape(len(scen["gen_pmin"]), -1)[:, t:t + 1]
    w_h = np.asarray(wind_used, dtype=float)[t:t + 1]
    p_h = np.asarray(pv_used, dtype=float)[t:t + 1]
    d_h = np.asarray(pdc, dtype=float).reshape(len(scen["dc_buses"]), -1)[:, t:t + 1]
    return accheck.check_execution(case, mini, pg_h, w_h, p_h, d_h, ac_cfg,
                                   rate_true=np.asarray(mini["rate"], dtype=float),
                                   rate_used=None)


def _build_and_solve(scen, rate, task_mode, x_fix, mask, cfg, caps, tie_break,
                     migration_cost=0.0, ees_cfg=None, name="m", verbose=False):
    """构建并求解；带成本/碳上限不可行时去掉上限重解，数值退化时收紧屏障容差再解。

    求解器路径由配置的 `solver` 节锁定（默认 Method=2 Barrier、Seed=42），
    保证整批滚动实验在退化 LP 上不因算法切换而漂移。
    """
    attempts = [(caps, False)]
    if caps is not None:
        attempts.append((None, True))
    locked = model_mod.resolve_solver_params(cfg)
    param_tiers = (None,
                   {"BarConvTol": 1e-9, "BarIterLimit": 2000})
    last = None
    for caps_i, relaxed in attempts:
        for sparams in param_tiers:
            merged = dict(locked or {})
            if sparams:
                merged.update(sparams)
            jm = model_mod.JointModel(scen, rate, task_mode=task_mode, x_fix=x_fix,
                                      x_lock_mask=mask, name=name,
                                      time_limit=cfg["runtime"]["time_limit_s"],
                                      threads=cfg["runtime"]["threads"], verbose=verbose,
                                      migration_cost=migration_cost, ees_cfg=ees_cfg,
                                      solver_params=merged or None)
            sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                         tol_emis=cfg["objective"]["tol_emissions_tco2"],
                                         caps=caps_i, tie_break=tie_break)
            sol["solver_params_used"] = merged or None
            last = sol
            if sol.get("solve_status") == "OPTIMAL":
                sol["cap_relaxed"] = bool(relaxed)
                return sol
        if last is not None and last.get("solve_status") == "SUBOPTIMAL":
            last["cap_relaxed"] = bool(relaxed)
            return last
    return last


# ---------------------------------------------------------------- 求解与闭环
def solve_plan(scen, cfg, planner="naive", caps=None, tie_break=TIE_BREAK,
               migration_cost=0.0, ees_cfg=None, name="da"):
    """日前计划：按给定（预测）风光求一次联合规划，返回 sol 字典。"""
    rate0 = _rates(scen, planner)
    return _build_and_solve(scen, rate0, "flex", None, None, cfg, caps, tie_break,
                            migration_cost=migration_cost, ees_cfg=ees_cfg, name=name)


def _tighten_hour(rate, violations, rate_true, safety, t):
    """只收紧第 t 小时的限额（复用 experiment._tighten 的口径）。"""
    sub = [dict(v) for v in violations if v.get("type") == "branch"]
    if not sub:
        return rate, []
    rate_t = np.asarray(rate, dtype=float).copy()
    # experiment._tighten 期望 (nl, T) 且按 v["hour"] 索引；这里传入单列视图
    view = rate_t[:, t:t + 1].copy()
    new_view, changes = experiment._tighten(view, sub, np.asarray(rate_true, dtype=float), safety)
    rate_t[:, t] = new_view[:, 0]
    return rate_t, changes


def ac_loop(scen, cfg, rate0, task_mode, x_fix=None, x_lock_mask=None, caps=None,
            tie_break=TIE_BREAK, migration_cost=0.0, ees_cfg=None, max_rounds=None,
            tighten_fn=None, verbose=False):
    """全时段"求解 -> 交流校核 -> 收紧限额 -> 重解"闭环（RT 执行用）。

    与 experiment.run_group 的差别：任务侧已冻结（B）或由调用方锁定（C），
    这里只负责电网侧的重调度与交流反馈，不做任务解冻。
    tighten_fn 允许调用方替换收紧规则（IEEE 118 用单调收紧，见 round3）。
    """
    exp = cfg["experiment"]
    max_rounds = int(exp["max_rounds"]) if max_rounds is None else int(max_rounds)
    safety = float(exp["rate_tighten_safety"])
    rollback_scale = float(exp.get("rollback_rate_scale", 0.90))
    tighten = tighten_fn or experiment._tighten
    ac_cfg = cfg["ac_check"]
    case = experiment._case_from_scen(scen)
    rate_true = np.asarray(scen["rate"], dtype=float)
    rate = np.asarray(rate0, dtype=float).copy()
    rounds, status, final = [], "NOT_RUN", None
    for r in range(max_rounds + 1):
        sol = _build_and_solve(scen, rate, task_mode, x_fix, x_lock_mask, cfg, caps,
                               tie_break, migration_cost, ees_cfg,
                               name="%s_rt_r%d" % (scen["name"], r))
        rec = dict(round=r, solve_status=sol.get("solve_status"), elapsed_s=sol.get("elapsed_s"))
        if sol.get("cap_relaxed"):
            rec["cap_relaxed"] = True
        rounds.append(rec)
        if sol.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
            status = "RT_SOLVE_%s" % sol.get("solve_status")
            break
        if sol.get("solve_status") == "SUBOPTIMAL":
            rec["suboptimal"] = True
        ac = accheck.check_execution(case, scen, sol["pg"], sol["wind_used"], sol["pv_used"],
                                     sol["pdc"], ac_cfg, rate_true=rate_true, rate_used=rate)
        rec.update(curtail_mwh=round(sol["curtail_mwh"], 6), ac=ac["summary"])
        final = dict(sol=sol, ac=ac, rate=rate.copy(), round=r)
        if ac["ok"]:
            status = "AC_PASS"
            break
        branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
        if not branch_v:
            status = "AC_FAIL_NONBRANCH"
            break
        new_rate, changes = tighten(rate, branch_v, rate_true, safety)
        rec["rate_changes"] = changes
        if r >= max_rounds:
            # 共同回退规则（与 experiment.run_group 一致）：再乘一次回退系数后重解
            rb_rate = np.minimum(new_rate, rate * rollback_scale)
            sol_rb = _build_and_solve(scen, rb_rate, task_mode, x_fix, x_lock_mask, cfg,
                                      caps, tie_break, migration_cost, ees_cfg,
                                      name="%s_rb" % scen["name"])
            rec_rb = dict(round=r, rollback=True,
                          solve_status=sol_rb.get("solve_status"),
                          elapsed_s=sol_rb.get("elapsed_s"),
                          rate=np.round(rb_rate, 4).tolist())
            rounds.append(rec_rb)
            if sol_rb.get("solve_status") in ("OPTIMAL", "SUBOPTIMAL"):
                ac_rb = accheck.check_execution(case, scen, sol_rb["pg"], sol_rb["wind_used"],
                                                sol_rb["pv_used"], sol_rb["pdc"], ac_cfg,
                                                rate_true=rate_true, rate_used=rb_rate)
                rec_rb.update(curtail_mwh=round(sol_rb["curtail_mwh"], 6),
                              ac=ac_rb["summary"])
                final = dict(sol=sol_rb, ac=ac_rb, rate=rb_rate, round=r, rollback=True)
                status = "AC_PASS_AFTER_ROLLBACK" if ac_rb["ok"] else "AC_FAIL_AFTER_ROLLBACK"
            else:
                status = "ROLLBACK_SOLVE_%s" % sol_rb.get("solve_status")
            break
        rate = new_rate
    out = dict(status=status, rounds=rounds, n_rounds=len(rounds),
               rate_final=np.round(rate, 4).tolist())
    if final is not None:
        sol, ac = final["sol"], final["ac"]
        out.update(curtail_mwh=sol["curtail_mwh"], curtail_rate=sol["curtail_rate"],
                   curtail_wind_mwh=sol["curtail_wind_mwh"], curtail_pv_mwh=sol["curtail_pv_mwh"],
                   avail_mwh=sol["avail_mwh"], emissions_tco2=sol["emissions_tco2"],
                   cost=sol["cost"], ac=ac["summary"], ac_ok=ac["ok"],
                   task_delivered_ratio=sol["task_delivered_ratio"],
                   tasks_completed=sol["tasks_completed"], n_tasks=sol["n_tasks"],
                   migrated_gpuh=sol.get("migrated_gpuh"),
                   migration_cost_usd=sol.get("migration_cost_usd"),
                   final_round=final["round"], sol=sol, rate_used=final["rate"])
    else:
        out.update(curtail_mwh=None, ac_ok=False)
    return out


# ---------------------------------------------------------------- 滚动执行
def rolling_execute(scen_rt, scen_da, cfg, caps=None, tie_break=TIE_BREAK,
                    migration_cost=0.0, ees_cfg=None, stride=1, verbose=False):
    """C-Rolling：逐时揭示真实风光，锁定已执行轨迹，对剩余时段联合重调度。"""
    T = int(scen_rt["T"])
    ntask = len(scen_rt["tasks"])
    ndc = len(scen_rt["dc_buses"])
    ngen = len(scen_rt["gen_pmin"])
    ac_cfg = cfg["ac_check"]
    exp = cfg["experiment"]
    max_rounds = int(exp["max_rounds"])
    safety = float(exp["rate_tighten_safety"])
    case = experiment._case_from_scen(scen_rt)
    rate_true = np.asarray(scen_rt["rate"], dtype=float)
    rate = np.tile(rate_true[:, None], (1, T))

    x_exec = np.zeros((ntask, ndc, T))
    pg_exec = np.zeros((ngen, T))
    wind_exec = np.zeros(T)
    pv_exec = np.zeros(T)
    pdc_exec = np.zeros((ndc, T))
    hour_log = []
    subopt_hours = []
    cap_relaxed_hours = []
    fallback_hours = []
    prev_sol = None
    status = "ROLLING_OK"
    t0 = time.time()

    for t in range(0, T, int(stride)):
        scen_t = _hybrid_scenario(scen_rt, scen_da, t)
        mask = np.zeros((ntask, ndc, T), dtype=bool)
        if t > 0:
            mask[:, :, :t] = True
        solved = None
        n_rounds = 0
        for r in range(max_rounds + 1):
            sol = _build_and_solve(scen_t, rate, "flex", x_exec, mask, cfg, caps,
                                   tie_break, migration_cost, ees_cfg,
                                   name="c_roll_h%02d_r%d" % (t, r))
            n_rounds += 1
            if sol.get("cap_relaxed"):
                cap_relaxed_hours.append(t)
            if verbose:
                print("[roll] h%02d r%d status=%-10s curt=%.4f viol=%d"
                      % (t, r, sol.get("solve_status"), sol.get("curtail_mwh", -1.0),
                         0 if r == 0 else len(ac["violations"])))
            if sol.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
                status = "ROLL_H%02d_SOLVE_%s" % (t, sol.get("solve_status"))
                break
            if sol.get("solve_status") == "SUBOPTIMAL":
                subopt_hours.append(t)
            ac = _ac_hour(case, scen_rt, sol["pg"], sol["wind_used"], sol["pv_used"],
                          sol["pdc"], ac_cfg, t, rate_true, rate[:, t])
            solved = dict(sol=sol, ac=ac, round=r)
            if ac["ok"]:
                break
            branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
            if not branch_v:
                status = "ROLL_H%02d_AC_NONBRANCH" % t
                break
            rate, changes = _tighten_hour(rate, branch_v, rate_true, safety, t)
            if r >= max_rounds:
                status = "ROLL_H%02d_AC_MAX_ROUNDS" % t
                break
        if solved is None:
            # 兜底：本小时重规划不可行时，沿用上一小时已接受计划的该时隙执行，
            # 保证任务仍可完成；最终全时段交流校核会如实反映该轨迹是否可行。
            if prev_sol is None:
                status = "ROLL_H%02d_NO_FALLBACK" % t
                break
            x_exec[:, :, t] = np.asarray(prev_sol["x"], dtype=float)[:, :, t]
            pg_exec[:, t] = [prev_sol["pg"][g][t] for g in range(ngen)]
            wind_exec[t] = prev_sol["wind_used"][t]
            pv_exec[t] = prev_sol["pv_used"][t]
            pdc_exec[:, t] = [prev_sol["pdc"][d][t] for d in range(ndc)]
            fallback_hours.append(t)
            hour_log.append(dict(hour=t, rounds=n_rounds, ac_ok=None, fallback=True,
                                 curtail_mwh=round((scen_rt["wind_avail"][t] - wind_exec[t])
                                                   + (scen_rt["pv_avail"][t] - pv_exec[t]), 6)))
            continue
        sol = solved["sol"]
        x_exec[:, :, t] = np.asarray(sol["x"], dtype=float)[:, :, t]
        pg_exec[:, t] = [sol["pg"][g][t] for g in range(ngen)]
        wind_exec[t] = sol["wind_used"][t]
        pv_exec[t] = sol["pv_used"][t]
        pdc_exec[:, t] = [sol["pdc"][d][t] for d in range(ndc)]
        prev_sol = sol
        hour_log.append(dict(
            hour=t, rounds=n_rounds,
            ac_ok=bool(solved["ac"]["ok"]),
            curtail_mwh=round((scen_rt["wind_avail"][t] - wind_exec[t])
                              + (scen_rt["pv_avail"][t] - pv_exec[t]), 6),
            max_loading=solved["ac"]["summary"]["max_loading"],
            n_branch_violations=solved["ac"]["summary"]["n_branch_violations"],
            elapsed_s=round(sol["elapsed_s"], 3)))

    # 全时段最终校核（用真实风光拼装 24 小时执行轨迹）
    ac_final = accheck.check_execution(case, scen_rt, pg_exec, wind_exec, pv_exec, pdc_exec,
                                       ac_cfg, rate_true=rate_true, rate_used=rate)
    wind_avail = np.asarray(scen_rt["wind_avail"], dtype=float)
    pv_avail = np.asarray(scen_rt["pv_avail"], dtype=float)
    dt = float(scen_rt["dt_h"])
    curtail = float(np.sum(wind_avail - wind_exec) * dt + np.sum(pv_avail - pv_exec) * dt)
    avail = float((wind_avail.sum() + pv_avail.sum()) * dt)
    gen_ef = np.asarray(scen_rt["gen_ef"], dtype=float)
    gc = np.asarray(scen_rt["gen_cost"], dtype=float)
    demand = np.array([tk["demand"] for tk in scen_rt["tasks"]], dtype=float)
    served = x_exec.sum(axis=(1, 2))
    out = dict(
        status=status if ac_final["ok"] else (status + "|FINAL_AC_FAIL"),
        curtail_mwh=curtail, curtail_rate=(curtail / avail if avail > 0 else 0.0),
        avail_mwh=avail,
        curtail_wind_mwh=float(np.sum(wind_avail - wind_exec) * dt),
        curtail_pv_mwh=float(np.sum(pv_avail - pv_exec) * dt),
        emissions_tco2=float(np.sum(gen_ef[:, None] * pg_exec * dt)),
        cost=float(np.sum(gc[:, 0][:, None] * pg_exec ** 2 + gc[:, 1][:, None] * pg_exec
                          + gc[:, 2][:, None])),
        ac=ac_final["summary"], ac_ok=ac_final["ok"],
        task_delivered_ratio=float(np.min(served / np.maximum(demand, 1e-9))),
        tasks_completed=int(np.sum(np.abs(served - demand) < 1e-6 * np.maximum(demand, 1.0))),
        n_tasks=int(len(demand)),
        n_rounds=sum(h["rounds"] for h in hour_log),
        rolling_hours=hour_log,
        suboptimal_hours=subopt_hours,
        cap_relaxed_hours=cap_relaxed_hours,
        fallback_hours=fallback_hours,
        migrated_gpuh=None,
        total_wall_s=round(time.time() - t0, 3),
        pg=pg_exec.tolist(), wind_used=wind_exec.tolist(), pv_used=pv_exec.tolist(),
        pdc=pdc_exec.tolist(), x=x_exec.tolist(),
        rate_used=np.round(rate, 4).tolist(),
    )
    origin = np.array([int(tk["origin"]) for tk in scen_rt["tasks"]], dtype=int)
    on_site = float(x_exec[np.arange(len(origin)), origin, :].sum())
    out["migrated_gpuh"] = float(x_exec.sum() - on_site)
    out["migration_cost_usd"] = float(out["migrated_gpuh"] * dt * float(migration_cost or 0.0))
    return out


# ---------------------------------------------------------------- 单个样本
def run_sample(scen_rt, scen_da, cfg, caps_da=None, caps_rt=None,
               strategies=("A", "B-Linear", "B-AC", "C-Rolling"),
               tie_break=TIE_BREAK, migration_cost=0.0, ees_cfg=None):
    """跑一个窗口-种子的四组策略，返回 {strategy: result}。"""
    out = {}
    for s in strategies:
        if s == "A":
            out[s] = ac_loop(scen_rt, cfg, _rates(scen_rt, "naive"), "fixed",
                             caps=caps_rt, tie_break=tie_break,
                             migration_cost=migration_cost, ees_cfg=ees_cfg)
            # A 的任务固定，日前计划即为固定窗口；结果可与 Round 2 的 A 直接对照
        elif s in ("B-Linear", "B-AC"):
            planner = "naive" if s == "B-Linear" else "qaware"
            da = solve_plan(scen_da, cfg, planner=planner, caps=caps_da,
                            tie_break=tie_break, migration_cost=migration_cost,
                            ees_cfg=ees_cfg, name="da_%s" % planner)
            if da.get("solve_status") != "OPTIMAL":
                out[s] = dict(status="DA_SOLVE_%s" % da.get("solve_status"),
                              curtail_mwh=None, ac_ok=False, n_rounds=0,
                              da_curtail_mwh=None)
                continue
            x_da = np.asarray(da["x"], dtype=float)
            rt = ac_loop(scen_rt, cfg, _rates(scen_rt, "naive"), "flex", x_fix=x_da,
                         caps=caps_rt, tie_break=tie_break,
                         migration_cost=migration_cost, ees_cfg=ees_cfg)
            rt["da_curtail_mwh"] = float(da["curtail_mwh"])
            rt["da_status"] = da.get("solve_status")
            rt["frozen_task_gpuh"] = float(x_da.sum())
            out[s] = rt
        elif s == "C-Rolling":
            out[s] = rolling_execute(scen_rt, scen_da, cfg, caps=caps_rt,
                                     tie_break=tie_break,
                                     migration_cost=migration_cost, ees_cfg=ees_cfg)
        else:
            raise ValueError("unknown strategy: %s" % s)
    return out
