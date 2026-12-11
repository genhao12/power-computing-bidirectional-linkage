# -*- coding: utf-8 -*-
"""Round 4 数值模型库：动态 PUE 曲线、非高斯爬坡误差生成器、边际碳因子经济调度、
两阶段随机规划（B-SSP）模型。

设计约束
--------
* 不改变 Round 1-3 的任何文件；本模块只被 code/round4.py 与 verify_solution --round4 使用。
* 主口径：默认 Gurobi 参数（不锁 Method/Seed）+ min_migration 并列规则。
* 所有随机性都由显式 seed 控制，可逐位复现。
"""
import copy
import time

import gurobipy as gp
import numpy as np
from gurobipy import GRB

import common


# ==================================================================== 动态 PUE
def pue_curve(T=24, t_peak=15.0, lo=1.15, hi=1.38, mean_target=1.25):
    """昼夜温度驱动的时变 PUE(t)。

    公式（写入元数据，可逐位复现）：
        g0(t) = 0.5 + 0.5 * cos(2*pi*(t - t_peak)/T)        # t_peak 时取 1，反相时取 0
        g(t)  = g0(t)^p / mean(g0^p) * m                     # 精确归一化 mean(g)=m
        PUE(t)= lo + (hi-lo) * g(t)                          # mean = mean_target
    其中 m = (mean_target-lo)/(hi-lo)，p 由 mean(g0^p)=m 数值二分求得（200 次）。
    结果：PUE(t) ∈ [lo, hi]，24 小时算术均值精确等于 mean_target。
    """
    t = np.arange(int(T), dtype=float)
    g0 = 0.5 + 0.5 * np.cos(2.0 * np.pi * (t - float(t_peak)) / float(T))
    g0 = np.clip(g0, 0.0, 1.0)
    m = (float(mean_target) - float(lo)) / (float(hi) - float(lo))
    a, b = 0.05, 30.0
    for _ in range(200):
        mid = 0.5 * (a + b)
        if float(np.mean(np.power(g0, mid))) > m:
            a = mid
        else:
            b = mid
    p = 0.5 * (a + b)
    g = np.power(g0, p)
    g = g / float(np.mean(g)) * m
    pue = float(lo) + (float(hi) - float(lo)) * g
    pue = pue / float(np.mean(pue)) * float(mean_target)   # 消除浮点残差
    return pue, dict(
        formula=("g0(t)=0.5+0.5*cos(2*pi*(t-15)/24); g(t)=g0(t)^p/mean(g0^p)*m; "
                 "PUE(t)=1.15+0.23*g(t); m=(1.25-1.15)/(1.38-1.15); "
                 "p 由 mean(g0^p)=m 数值二分求得"),
        t_peak_h=float(t_peak), p=round(float(p), 10),
        pue_min=float(pue.min()), pue_max=float(pue.max()),
        pue_mean=float(pue.mean()), mean_target=float(mean_target),
        pue_values=[round(float(v), 8) for v in pue],
    )


def scenario_with_pue(scen, cfg=None, pue=None):
    """把时变 PUE 折算为 scenario.kappa_t = kappa * PUE(t)/1.25（IT 功率时变）。"""
    s = copy.deepcopy(scen)
    if pue is None:
        pue, _ = pue_curve(int(s["T"]))
    kappa = float(s["kappa"])
    s["kappa_t"] = [round(kappa * float(v) / 1.25, 10) for v in np.asarray(pue, float)]
    s.pop("rate_mw_qaware", None)
    s.pop("qaware_stats", None)
    return s


def scenario_with_base_ratio(scen, ratio):
    """按 25% 口径的基准峰值重设静态基础负荷占比（ratio = 0.15 / 0.25 / 0.35）。"""
    s = copy.deepcopy(scen)
    peak = np.asarray(s["site_peak_fixed_gpuh"], dtype=float)
    kappa = float(s["kappa"])
    s["dc_base_load"] = [round(float(ratio) * kappa * float(p), 4) for p in peak]
    s.pop("rate_mw_qaware", None)
    s.pop("qaware_stats", None)
    return s


# ==================================================================== 非高斯爬坡误差
def _student_t_unit(df, n, rng):
    """标准化 Student-t 残差（均值 0、方差 1）。"""
    from scipy.stats import t as tdist
    z = tdist.rvs(df=float(df), size=int(n), random_state=rng)
    z = np.asarray(z, dtype=float)
    sd = float(np.sqrt(df / (df - 2.0)))
    return z / sd


def _ar1_unit(T, rho, seed, df=4.0):
    """厚尾 AR(1) 单位方差序列：e_t = rho e_{t-1} + sqrt(1-rho^2) * eta_t。"""
    rng = np.random.RandomState(int(seed))
    eta = _student_t_unit(df, T, rng)
    eps = np.zeros(int(T))
    eps[0] = eta[0]
    c = float(np.sqrt(max(1.0 - rho * rho, 1e-12)))
    for t in range(1, int(T)):
        eps[t] = rho * eps[t - 1] + c * eta[t]
    return eps


def ramp_forecast(wind_rt_mw, pv_rt_mw, wind_cap_mw, pv_cap_mw, nrmse,
                  rho=0.7, df=4.0, lag=0.40, ramp_thresh=0.05, seed=42,
                  pv_night_floor=True):
    """非高斯 / 爬坡预测误差生成器（第二类误差模型）。

    与 WP1 的对称零均值高斯 AR(1) 相比，叠加两项结构：
      (1) 爬坡相位滞后 / 系统性偏差：对 |Δcf| >= ramp_thresh 的爬坡时段，预测
          只跟上涨落的 (1-lag)，即 forecast = true - lag*Δcf；
      (2) 厚尾残差：AR(1) 驱动项为标准化 Student-t(df)（df=4，峰度 6），
          时间自相关 rho=0.7。
    通过二分 sigma 使"按装机容量归一化的合并 NRMSE"精确等于目标值（容差 1e-9）。
    """
    wind_rt = np.asarray(wind_rt_mw, dtype=float)
    pv_rt = np.asarray(pv_rt_mw, dtype=float)
    T = len(wind_rt)
    cf_w = wind_rt / float(wind_cap_mw)
    cf_p = pv_rt / float(pv_cap_mw)

    def _ramp_bias(cf):
        d = np.zeros_like(cf)
        d[1:] = cf[1:] - cf[:-1]
        mask = np.abs(d) >= float(ramp_thresh)
        return -float(lag) * d * mask, mask

    bw, mw = _ramp_bias(cf_w)
    bp, mp = _ramp_bias(cf_p)

    def make(sigma):
        ew = _ar1_unit(T, float(rho), int(seed), float(df))
        ep = _ar1_unit(T, float(rho), int(seed) + 1000, float(df))
        dw = np.clip(cf_w + bw + float(sigma) * ew, 0.0, 1.0)
        dp = np.clip(cf_p + bp + float(sigma) * ep, 0.0, 1.0)
        if pv_night_floor:
            dp = np.where(cf_p <= 1e-12, 0.0, dp)
        return dw, dp

    def nrmse_of(sigma):
        dw, dp = make(sigma)
        err = np.concatenate([dw - cf_w, dp - cf_p])
        return float(np.sqrt(np.mean(err ** 2)))

    lo, hi = 1e-9, 0.02
    guard = 0
    while nrmse_of(hi) < float(nrmse) and guard < 40:
        hi *= 2.0
        guard += 1
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if nrmse_of(mid) < float(nrmse):
            lo = mid
        else:
            hi = mid
    sigma = 0.5 * (lo + hi)
    dw, dp = make(sigma)
    ew = _ar1_unit(T, float(rho), int(seed), float(df))
    ep = _ar1_unit(T, float(rho), int(seed) + 1000, float(df))
    return dict(
        wind_avail=(dw * float(wind_cap_mw)).tolist(),
        pv_avail=(dp * float(pv_cap_mw)).tolist(),
        cf_wind=dw.tolist(), cf_pv=dp.tolist(),
        sigma=float(sigma), nrmse_actual=nrmse_of(sigma),
        nrmse_target=float(nrmse), rho=float(rho), df=float(df),
        lag=float(lag), ramp_thresh=float(ramp_thresh), seed=int(seed),
        generator="heavy_tail_ramp_lag_ar1",
        n_ramp_hours_wind=int(mw.sum()), n_ramp_hours_pv=int(mp.sum()),
        # 厚尾诊断（标准化残差的样本峰度；高斯约 0）
        ew=ew.tolist(), ep=ep.tolist(),
    )


# ==================================================================== 边际碳因子
def _ed_solve(scen, hour, pg_fixed_wind, pg_fixed_pv, mef_extra, rate_true,
              site_load, cfg):
    """单小时网络约束经济调度（二次成本最小），返回 (emissions, cost, pg)。

    site_load: (ndc,) 各站点算力负荷 MW（A 组执行点）。
    mef_extra: (ndc,) 各站点额外负荷（用于边际扰动），单位 MW。
    """
    ptdf = np.asarray(scen["ptdf"], dtype=float)
    bus_pd = np.asarray(scen["bus_pd"], dtype=float)
    gen_bus = list(scen["gen_bus"])
    gen_pmin = np.asarray(scen["gen_pmin"], dtype=float)
    gen_pmax = np.asarray(scen["gen_pmax"], dtype=float)
    gen_cost = np.asarray(scen["gen_cost"], dtype=float)
    gen_ef = np.asarray(scen["gen_ef"], dtype=float)
    dc_buses = [int(b) for b in scen["dc_buses"]]
    wind_bus, pv_bus = int(scen["wind_bus"]), int(scen["pv_bus"])
    nl = ptdf.shape[0]
    ngen = len(gen_bus)
    T = 1

    load = bus_pd.copy()
    for d, b in enumerate(dc_buses):
        load[b] += float(site_load[d]) + float(mef_extra[d])
    inj_const = -load
    inj_const[wind_bus] += float(pg_fixed_wind)
    inj_const[pv_bus] += float(pg_fixed_pv)

    m = gp.Model("ed_h%d" % int(hour))
    m.Params.OutputFlag = 0
    m.Params.Threads = int(cfg["runtime"]["threads"])
    m.Params.TimeLimit = 30
    p = m.addVars(ngen, lb=gen_pmin.tolist(), ub=gen_pmax.tolist(), name="pg")
    # 功率平衡（全网）：Σpg + 风光 = 总负荷
    m.addConstr(gp.quicksum(p[g] for g in range(ngen))
                == float(np.sum(load) - pg_fixed_wind - pg_fixed_pv), name="balance")
    expr_cost = gp.QuadExpr()
    expr_emis = gp.LinExpr()
    for g in range(ngen):
        a, b, c = gen_cost[g]
        expr_cost += a * p[g] * p[g] + b * p[g] + c
        expr_emis += float(gen_ef[g]) * p[g]
    for l in range(nl):
        row = ptdf[l]
        const = float(np.dot(row, inj_const))
        expr = gp.LinExpr(const)
        for g in range(ngen):
            cg = float(row[gen_bus[g]])
            if cg != 0.0:
                expr += cg * p[g]
        m.addConstr(expr <= float(rate_true[l]), name="hi[%d]" % l)
        m.addConstr(expr >= -float(rate_true[l]), name="lo[%d]" % l)
    m.setObjective(expr_cost, GRB.MINIMIZE)
    m.optimize()
    if m.Status != GRB.OPTIMAL:
        return None
    pg = np.array([p[g].X for g in range(ngen)])
    return dict(emissions=float(expr_emis.getValue()),
                cost=float(expr_cost.getValue()), pg=pg.tolist(),
                status="OPTIMAL")


def mef_from_dispatch(scen, cfg, wind_used, pv_used, pdc, delta_mw=1.0):
    """逐时边际碳因子（MEF）——基于单小时网络约束经济调度的负荷扰动法。

    算法（写入元数据）：
      1. 对每个小时 t，以 A 组执行点的风光消纳量与风光注入、母线负荷 + 算力负荷
         为固定量，求解二次成本最小的网络约束经济调度（DC-PTDF、支路限额取真实额定）；
      2. 对每个站点 d，在该站点母线额外增加 delta_mw=1 MW 负荷重解，
         MEF_{d,t} = (E_extra - E_base) / delta_mw；
      3. 标量 MEF_t = Σ_d pdc_{d,t} * MEF_{d,t} / Σ_d pdc_{d,t}（按站点功率加权）。
    扰动不可行的站点-小时回退为全网平均排放因子（计入 fallback 次数，元数据登记）。
    """
    T = int(scen["T"])
    ndc = len(scen["dc_buses"])
    rate_true = np.asarray(scen["rate"], dtype=float)
    gen_ef = np.asarray(scen["gen_ef"], dtype=float)
    mean_ef = float(gen_ef.mean())
    mef = np.zeros(T)
    mef_site = np.zeros((ndc, T))
    fallback = 0
    pdc = np.asarray(pdc, dtype=float)
    for t in range(T):
        base = _ed_solve(scen, t, float(wind_used[t]), float(pv_used[t]),
                         np.zeros(ndc), rate_true, pdc[:, t], cfg)
        if base is None:
            raise RuntimeError("MEF 基准经济调度在 t=%d 不可行" % t)
        for d in range(ndc):
            extra = np.zeros(ndc)
            extra[d] = float(delta_mw)
            pert = _ed_solve(scen, t, float(wind_used[t]), float(pv_used[t]),
                             extra, rate_true, pdc[:, t], cfg)
            if pert is None:
                mef_site[d, t] = mean_ef
                fallback += 1
            else:
                mef_site[d, t] = (pert["emissions"] - base["emissions"]) / float(delta_mw)
        w = pdc[:, t]
        if float(w.sum()) > 1e-9:
            mef[t] = float(np.dot(w, mef_site[:, t]) / w.sum())
        else:
            mef[t] = float(mef_site[:, t].mean())
    return dict(mef=mef, mef_site=mef_site, fallback=fallback,
                delta_mw=float(delta_mw), mean_ef=mean_ef)


# ==================================================================== 两阶段随机规划
class TwoStagePlan(object):
    """两阶段随机规划开环计划（B-SSP）。

    第一阶段：全场景共享的任务调度 x（qaware 限额、站容/迁移/锁定份额约束、
              成本/排放上限），词典序最小化"期望弃电 -> 期望排放 -> 期望成本"。
              并列解按 min_migration 选取。
    第二阶段：各场景的常规机组出力与风光消纳/弃电（逐场景功率平衡与支路限额）。
    """

    def __init__(self, cfg, scen_da, scenarios, caps=None, rate_plan=None,
                 tie_break="min_migration", name="bssp", time_limit=None,
                 threads=None):
        self.cfg = cfg
        self.scen = scen_da              # 日前预测场景（提供网架、任务、限额）
        self.scenarios = scenarios       # list[dict(wind_avail, pv_avail)]
        self.caps = caps
        self.tie_break = tie_break
        self.name = name
        self.T = int(scen_da["T"])
        self.ndc = len(scen_da["dc_buses"])
        self.ngen = len(scen_da["gen_bus"])
        self.S = len(scenarios)
        self.rate = (np.asarray(rate_plan, dtype=float) if rate_plan is not None
                     else np.tile(np.asarray(scen_da["rate"], dtype=float)[:, None],
                                  (1, self.T)))
        rt = cfg["runtime"]
        self.time_limit = float(time_limit or rt["time_limit_s"])
        self.threads = int(threads or rt["threads"])
        self.elapsed_s = None

    # ------------------------------------------------------------ 建模
    def _expr_lin_from_by_slot(self, by_slot, d, t, coef):
        return coef * gp.quicksum(by_slot[(d, t)])

    def build(self):
        s = self.scen
        T, ndc, ngen, S = self.T, self.ndc, self.ngen, self.S
        m = gp.Model(self.name)
        m.Params.OutputFlag = 0
        m.Params.TimeLimit = self.time_limit
        m.Params.Threads = self.threads
        self.m = m
        # ---------------- 第一阶段：共享任务调度 x
        tasks = s["tasks"]
        self.x = {}
        by_slot = {(d, t): [] for d in range(ndc) for t in range(T)}
        by_task = [[] for _ in tasks]
        locked_vars = [[] for _ in tasks]
        migrated_vars = {t: [] for t in range(T)}
        for j, tk in enumerate(tasks):
            release, deadline = int(tk["release"]), int(tk["deadline"])
            for d in range(ndc):
                for t in range(release, deadline + 1):
                    v = m.addVar(lb=0.0, ub=float(tk["demand"]),
                                 name="x[%d,%d,%d]" % (j, d, t))
                    self.x[(j, d, t)] = v
                    by_slot[(d, t)].append(v)
                    by_task[j].append(v)
                    if d == int(tk["origin"]):
                        locked_vars[j].append(v)
                    else:
                        migrated_vars[t].append(v)
        for j, tk in enumerate(tasks):
            m.addConstr(gp.quicksum(by_task[j]) == float(tk["demand"]),
                        name="task_demand[%d]" % j)
        alpha = 1.0 - float(s["migratable_share"])
        for j, tk in enumerate(tasks):
            m.addConstr(gp.quicksum(locked_vars[j]) >= alpha * float(tk["demand"]),
                        name="task_locked[%d]" % j)
        cap = np.asarray(s["site_capacity_gpuh"], dtype=float)
        for d in range(ndc):
            for t in range(T):
                m.addConstr(gp.quicksum(by_slot[(d, t)]) <= float(cap[d]),
                            name="site_cap[%d,%d]" % (d, t))
        mig = float(s["migration_capacity_gpuh"])
        for t in range(T):
            m.addConstr(gp.quicksum(migrated_vars[t]) <= mig, name="mig_cap[%d]" % t)

        # ---------------- 第二阶段：逐场景机组出力 / 风光消纳 / 站点功率
        self.pg = {}
        self.wind = {}
        self.pv = {}
        pdc_s = {}
        for si, sc in enumerate(self.scenarios):
            avail_w = np.asarray(sc["wind_avail"], dtype=float)
            avail_p = np.asarray(sc["pv_avail"], dtype=float)
            for g in range(ngen):
                self.pg[(si, g)] = m.addVars(T, lb=float(s["gen_pmin"][g]),
                                             ub=float(s["gen_pmax"][g]),
                                             name="pg[%d,%d]" % (si, g))
            self.wind[si] = m.addVars(T, lb=0.0, ub=avail_w.tolist(),
                                      name="wind[%d]" % si)
            self.pv[si] = m.addVars(T, lb=0.0, ub=avail_p.tolist(),
                                    name="pv[%d]" % si)
            for d in range(ndc):
                pdc_s[(si, d)] = m.addVars(T, lb=0.0, name="pdc[%d,%d]" % (si, d))
                for t in range(T):
                    m.addConstr(
                        pdc_s[(si, d)][t] == float(s["kappa"])
                        * gp.quicksum(by_slot[(d, t)]) / float(s["dt_h"])
                        + float(s["dc_base_load"][d]),
                        name="site_power[%d,%d,%d]" % (si, d, t))
        # 逐场景功率平衡与支路限额（qaware 限额作为规划初值/上限）
        bus_pd = np.asarray(s["bus_pd"], dtype=float)
        total_pd = float(bus_pd.sum())
        ptdf = np.asarray(s["ptdf"], dtype=float)
        gen_bus = list(s["gen_bus"])
        dc_buses = [int(b) for b in s["dc_buses"]]
        wb, pb = int(s["wind_bus"]), int(s["pv_bus"])
        for si in range(S):
            for t in range(T):
                expr = gp.LinExpr(total_pd)
                for g in range(ngen):
                    expr -= self.pg[(si, g)][t]
                for d in range(ndc):
                    expr += pdc_s[(si, d)][t]
                expr -= self.wind[si][t]
                expr -= self.pv[si][t]
                m.addConstr(expr == 0.0, name="balance[%d,%d]" % (si, t))
            for l in range(ptdf.shape[0]):
                row = ptdf[l]
                const = float(-np.dot(row, bus_pd))
                gcoef = [float(row[gen_bus[g]]) for g in range(ngen)]
                dcoef = [float(-row[dc_buses[d]]) for d in range(ndc)]
                for t in range(T):
                    base_expr = gp.LinExpr(const)
                    for g in range(ngen):
                        if gcoef[g] != 0.0:
                            base_expr += gcoef[g] * self.pg[(si, g)][t]
                    for d in range(ndc):
                        if dcoef[d] != 0.0:
                            base_expr += dcoef[d] * pdc_s[(si, d)][t]
                    if row[wb] != 0.0:
                        base_expr += float(row[wb]) * self.wind[si][t]
                    if row[pb] != 0.0:
                        base_expr += float(row[pb]) * self.pv[si][t]
                    rate = float(self.rate[l, t])
                    m.addConstr(base_expr <= rate, name="flow_hi[%d,%d,%d]" % (si, l, t))
                    m.addConstr(base_expr >= -rate, name="flow_lo[%d,%d,%d]" % (si, l, t))

        # ---------------- 期望目标
        dt = float(s["dt_h"])
        avail_w_all = np.array([np.asarray(sc["wind_avail"], float) for sc in self.scenarios])
        avail_p_all = np.array([np.asarray(sc["pv_avail"], float) for sc in self.scenarios])
        self.expr_curtail = gp.LinExpr()
        for si in range(S):
            for t in range(T):
                self.expr_curtail += (float(avail_w_all[si, t]) - self.wind[si][t])
                self.expr_curtail += (float(avail_p_all[si, t]) - self.pv[si][t])
        self.expr_curtail *= (dt / float(S))
        gen_ef = np.asarray(s["gen_ef"], dtype=float)
        gen_cost = np.asarray(s["gen_cost"], dtype=float)
        gen_pmax = np.asarray(s["gen_pmax"], dtype=float)
        self.expr_emis = gp.LinExpr()
        self.expr_cost = gp.QuadExpr()
        self.expr_cost_ub = gp.LinExpr()
        for si in range(S):
            for g in range(ngen):
                a, b, c = gen_cost[g]
                for t in range(T):
                    v = self.pg[(si, g)][t]
                    if gen_ef[g] != 0.0:
                        self.expr_emis += float(gen_ef[g]) * dt * v
                    self.expr_cost += (a * v * v + b * v + c) / float(S)
                    self.expr_cost_ub += ((a * float(gen_pmax[g]) + b) * v + c) / float(S)
        self.expr_emis *= (1.0 / float(S))
        self.expr_migration = gp.LinExpr()
        for (j, d, t), v in self.x.items():
            if d != int(tasks[j]["origin"]):
                self.expr_migration += v
        for si in range(S):
            for g in range(ngen):
                for t in range(T):
                    self.expr_migration += self.pg[(si, g)][t]
        self.expr_migration *= 1e-6

    # ------------------------------------------------------------ 求解
    def solve(self):
        out = self._solve_once()
        if str(out.get("solve_status", "")).startswith("INFEASIBLE") and self.caps is not None:
            # 成本/排放上限在随机场景下可能过紧：去掉上限重解并记录（不静默丢数）
            self.caps = None
            out = self._solve_once()
            out["cap_relaxed"] = True
        return out

    def _solve_once(self):
        self.build()
        m = self.m
        t0 = time.time()
        out = dict(S=self.S, stages=[], solve_status=None)
        if self.caps:
            if self.caps.get("emissions") is not None:
                m.addConstr(self.expr_emis <= float(self.caps["emissions"]),
                            name="cap_emissions")
            if self.caps.get("cost") is not None:
                m.addConstr(self.expr_cost_ub <= float(self.caps["cost"]),
                            name="cap_cost_ub")
        # 阶段 1：期望弃电
        m.setObjective(self.expr_curtail, GRB.MINIMIZE)
        m.optimize()
        out["stage1_status"] = _status_name(m.Status)
        if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["solve_status"] = out["stage1_status"]
            out["elapsed_s"] = round(time.time() - t0, 3)
            return out
        curt = float(m.ObjVal)
        out["curtail_expected_mwh"] = curt
        out["stages"].append(dict(stage=1, objective="expected_curtailment",
                                  value=curt, status=out["stage1_status"]))
        m.addConstr(self.expr_curtail <= curt + 1e-4, name="fix_curtail")
        # 阶段 2：期望排放
        m.setObjective(self.expr_emis, GRB.MINIMIZE)
        m.optimize()
        out["stage2_status"] = _status_name(m.Status)
        if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["solve_status"] = out["stage2_status"]
            out["elapsed_s"] = round(time.time() - t0, 3)
            return out
        emis = float(m.ObjVal)
        out["emissions_expected_tco2"] = emis
        out["stages"].append(dict(stage=2, objective="expected_emissions",
                                  value=emis, status=out["stage2_status"]))
        m.addConstr(self.expr_emis <= emis + 1e-4, name="fix_emissions")
        # 阶段 3：期望成本
        m.setObjective(self.expr_cost, GRB.MINIMIZE)
        m.optimize()
        out["stage3_status"] = _status_name(m.Status)
        if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["solve_status"] = out["stage3_status"]
            out["elapsed_s"] = round(time.time() - t0, 3)
            return out
        cost = float(m.ObjVal)
        out["cost_expected_usd"] = cost
        out["stages"].append(dict(stage=3, objective="expected_cost",
                                  value=cost, status=out["stage3_status"]))
        # 阶段 4：并列解 -> min_migration
        m.setObjective(self.expr_migration, GRB.MINIMIZE)
        m.optimize()
        out["tie_break_status"] = _status_name(m.Status)
        if m.Status in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["migration_value"] = float(self.expr_migration.getValue())
        # 提取共享调度 x
        x = np.zeros((len(self.scen["tasks"]), self.ndc, self.T))
        for (j, d, t), v in self.x.items():
            x[j, d, t] = float(v.X)
        out["x"] = x
        out["solve_status"] = "OPTIMAL" if out.get("stage3_status") == "OPTIMAL" else \
            out.get("stage3_status")
        out["elapsed_s"] = round(time.time() - t0, 3)
        self.elapsed_s = out["elapsed_s"]
        return out


def _status_name(code):
    return {GRB.OPTIMAL: "OPTIMAL", GRB.INFEASIBLE: "INFEASIBLE",
            GRB.UNBOUNDED: "UNBOUNDED", GRB.TIME_LIMIT: "TIME_LIMIT",
            GRB.SUBOPTIMAL: "SUBOPTIMAL",
            GRB.INTERRUPTED: "INTERRUPTED"}.get(code, "STATUS_%d" % code)
