# -*- coding: utf-8 -*-
"""电力—算力联合调度模型（Gurobi 10）。

模型要素（方案 2.1 / 2.2 节）:
    任务状态:  q_{j,t+1} = q_{j,t} + a_{j,t} - sum_d x_{j,d,t}
               首轮以"允许时段 + 总量守恒"的等价形式实现：
               sum_{d,t in [r_j, d_j]} x_{j,d,t} = E_j
    站点功率:  P^DC_{d,t} = P^base_d + kappa * sum_j x_{j,d,t} / dt
    网络:      flow_{l,t} = sum_b PTDF[l,b] * P_inj[b,t],  |flow| <= rate_l
    目标:      词典序 min 弃电量 -> min 系统运行排放 -> min 系统运行成本
A/B/C 的差别只体现在任务变量的可行域（固定窗口 / 全部可调 / 冻结到上一轮解），
目标、碳与成本上限、电网约束、最终交流校核完全共用。
"""
import time

import gurobipy as gp
import numpy as np
from gurobipy import GRB


def _status_name(code):
    return {GRB.OPTIMAL: "OPTIMAL", GRB.INFEASIBLE: "INFEASIBLE",
            GRB.UNBOUNDED: "UNBOUNDED", GRB.TIME_LIMIT: "TIME_LIMIT",
            GRB.SUBOPTIMAL: "SUBOPTIMAL", GRB.INTERRUPTED: "INTERRUPTED"}.get(code, "STATUS_%d" % code)


# ------------------------------------------------------------------ 求解器路径锁定
# Round 3 起显式锁定求解路径：默认 Method=2（Barrier）+ Seed=42，避免退化 LP 在
# 不同算法/随机扰动之间切换导致同一策略在同批次内漂移。该锁定只在配置文件显式
# 给出 `solver` 节时生效（config/case14_round3.yaml）；Round 1/2 的配置没有该节，
# 因此沿用 Gurobi 默认，冻结结果逐位不变（见 code/check_backward_compat.py）。
LOCKED_SOLVER_DEFAULTS = {"Method": 2, "Seed": 42}


def resolve_solver_params(cfg=None):
    """从配置解析求解器参数；cfg 无 `solver` 节时返回 None（保持历史默认）。

    `solver` 节可用键：method/seed（默认 2/42）+ 任意 Gurobi 参数名（如
    Threads、NumericFocus、BarConvTol、Crossover），按原名透传。
    """
    if not isinstance(cfg, dict):
        return None
    sec = cfg.get("solver")
    if not sec:
        return None
    params = dict(LOCKED_SOLVER_DEFAULTS)
    if "method" in sec:
        params["Method"] = int(sec["method"])
    if "seed" in sec:
        params["Seed"] = int(sec["seed"])
    for key, val in sec.items():
        if key in ("method", "seed"):
            continue
        name = {"threads": "Threads", "numerics": "NumericFocus"}.get(key, key)
        params[name] = val
    return params



class JointModel(object):
    def __init__(self, scen, rate, task_mode="flex", x_fix=None, name="joint",
                 time_limit=300.0, threads=8, verbose=False,
                 cuts=None, pdc_ref=None, pdc_delta=None,
                 migration_cost=0.0, ees_cfg=None, x_lock_mask=None,
                 solver_params=None):
        self.scen = scen
        rate_arr = np.asarray(rate, dtype=float)
        if rate_arr.ndim == 1:
            rate_arr = np.tile(rate_arr[:, None], (1, int(scen["T"])))
        self.rate = rate_arr
        self.task_mode = task_mode
        self.x_fix = x_fix
        # AC 反馈割（列表，元素为 dict(const, terms, rhs, name)）与信任域参考点。
        # 默认 None 时与旧行为完全一致，run_all.py / round2.py 可原样复跑。
        self.cuts = cuts or []
        self.pdc_ref = pdc_ref
        self.pdc_delta = pdc_delta
        # Round 3 新增，默认关闭/为零，保证 Round 1/2 复跑结果零变化：
        #   migration_cost  异站执行代价（美元 / GPU·h），进入第三级系统成本
        #   ees_cfg         站内电储能配置（None 表示无储能）
        #   x_lock_mask     与 x_fix 配合的"仅冻结这些元素"掩码（滚动执行用）
        self.migration_cost = float(migration_cost or 0.0)
        self.ees_cfg = ees_cfg
        self.x_lock_mask = x_lock_mask
        # 数值兜底：某些退化 LP（如大容量储能配置）默认参数会返回 SUBOPTIMAL，
        # 这里允许调用方指定一组备用 Gurobi 参数重解。默认 None 不影响原有行为。
        self.solver_params = solver_params
        self.T = int(scen["T"])
        self.ndc = len(scen["dc_buses"])
        self.ngen = len(scen["gen_bus"])
        self.ptdf = np.asarray(scen["ptdf"], dtype=float)
        self.kappa = float(scen["kappa"])
        self.dt = float(scen["dt_h"])
        self.wind_avail = np.asarray(scen["wind_avail"], dtype=float)
        self.pv_avail = np.asarray(scen["pv_avail"], dtype=float)
        self.tasks = scen["tasks"]
        self.build(name, time_limit, threads, verbose)

    # ------------------------------------------------------------ 建模
    def build(self, name, time_limit, threads, verbose):
        s = self.scen
        T, ndc, ngen = self.T, self.ndc, self.ngen
        m = gp.Model(name)
        m.Params.OutputFlag = 1 if verbose else 0
        m.Params.TimeLimit = float(time_limit)
        m.Params.Threads = int(threads)
        m.Params.NumericFocus = 2
        if self.solver_params:
            for _k, _v in self.solver_params.items():
                m.setParam(str(_k), _v)
        self.m = m

        self.pg = m.addVars(ngen, T, lb=0.0, ub=GRB.INFINITY, name="pg")
        self.wind = m.addVars(T, lb=0.0, ub=self.wind_avail.tolist(), name="wind_used")
        self.pv = m.addVars(T, lb=0.0, ub=self.pv_avail.tolist(), name="pv_used")
        self.pdc = m.addVars(ndc, T, lb=0.0, ub=GRB.INFINITY, name="p_dc")

        # ---------------------------------------------------------- 站内电储能
        # 能量状态: E_{s,t+1} = E_{s,t} + eta*P_ch*dt - P_dis*dt/eta
        # 首末一致: E_{s,T} = E_{s,0} = soc_init * E_max
        # 站点净用电: P_net = P_base + P_IT + P_ch - P_dis（见下方 site_power 约束）
        self.ees = None
        if self.ees_cfg:
            e_cfg = self.ees_cfg
            emax = np.asarray(e_cfg["e_max_mwh"], dtype=float)
            pmax = np.asarray(e_cfg["p_max_mw"], dtype=float)
            eta = float(e_cfg.get("eta", 0.95))
            s_lo = float(e_cfg.get("soc_min", 0.2))
            s_hi = float(e_cfg.get("soc_max", 0.9))
            s_ini = float(e_cfg.get("soc_init", 0.5))
            if emax.shape[0] != ndc or pmax.shape[0] != ndc:
                raise ValueError("ees_cfg 的长度必须等于站点数 %d" % ndc)
            if float(emax.sum()) > 1e-9:
                self.E = m.addVars(ndc, T + 1, lb=0.0, ub=GRB.INFINITY, name="ees_E")
                self.chg = m.addVars(ndc, T, lb=0.0, ub=GRB.INFINITY, name="ees_ch")
                self.dis = m.addVars(ndc, T, lb=0.0, ub=GRB.INFINITY, name="ees_dis")
                for s_ in range(ndc):
                    for k in range(T + 1):
                        self.E[s_, k].setAttr("LB", s_lo * float(emax[s_]))
                        self.E[s_, k].setAttr("UB", s_hi * float(emax[s_]))
                    for k in (0, T):
                        self.E[s_, k].setAttr("LB", s_ini * float(emax[s_]))
                        self.E[s_, k].setAttr("UB", s_ini * float(emax[s_]))
                    for t in range(T):
                        self.chg[s_, t].setAttr("UB", float(pmax[s_]))
                        self.dis[s_, t].setAttr("UB", float(pmax[s_]))
                        m.addConstr(
                            self.E[s_, t + 1] == self.E[s_, t]
                            + eta * self.chg[s_, t] * self.dt
                            - self.dis[s_, t] * self.dt / eta,
                            name="ees_soc[%d,%d]" % (s_, t))
                self.ees = dict(e_max_mwh=emax.tolist(), p_max_mw=pmax.tolist(),
                                eta=eta, soc_min=s_lo, soc_max=s_hi, soc_init=s_ini)

        # 机组出力上下限（平衡机预留交流网损）
        gen_pmax = np.asarray(s["gen_pmax"], dtype=float).copy()
        gen_pmin = np.asarray(s["gen_pmin"], dtype=float)
        reserve = float(s.get("slack_loss_reserve_mw", 0.0))
        # 机组 0 为 MATPOWER 的平衡机
        for g in range(ngen):
            ub = gen_pmax[g] - (reserve if g == 0 else 0.0)
            for t in range(T):
                self.pg[g, t].setAttr("UB", max(ub, gen_pmin[g]))
                self.pg[g, t].setAttr("LB", gen_pmin[g])

        # 任务变量：只在实际可行时段/站点上建立
        self.x = {}
        for j, tk in enumerate(self.tasks):
            release, deadline = int(tk["release"]), int(tk["deadline"])
            allowed_slots = range(release, deadline + 1)
            if self.task_mode == "fixed":
                allowed = [(int(tk["origin"]), t) for t in
                           range(int(tk["fixed_start"]), int(tk["fixed_end"]) + 1)]
            else:
                allowed = [(d, t) for d in range(ndc) for t in allowed_slots]
            for d, t in allowed:
                v = m.addVar(lb=0.0, ub=float(tk["demand"]),
                             name="x[%d,%d,%d]" % (j, d, t))
                self.x[(j, d, t)] = v

        # 预先索引，避免 O(n^2) 的 Python 循环
        by_task = [[] for _ in self.tasks]
        by_slot = {(d, t): [] for d in range(ndc) for t in range(T)}
        locked_vars = [[] for _ in self.tasks]
        migrated_vars = {t: [] for t in range(T)}
        for (j, d, t), v in self.x.items():
            by_task[j].append(v)
            by_slot[(d, t)].append(v)
            if d == int(self.tasks[j]["origin"]):
                locked_vars[j].append(v)
            else:
                migrated_vars[t].append(v)

        # 任务总量守恒
        for j, tk in enumerate(self.tasks):
            m.addConstr(gp.quicksum(by_task[j]) == float(tk["demand"]),
                        name="task_demand[%d]" % j)

        # 冻结解（B 组反馈轮）已由构造满足下列任务侧约束；此时只保留总量守恒，
        # 避免 1e-7 量级的归一化修正触发伪不可行（详见 experiment._snap_frozen）。
        # 滚动执行时只冻结已执行时隙（x_lock_mask），其余时隙仍受全部约束约束。
        frozen = self.x_fix is not None and self.x_lock_mask is None

        # 锁定原站份额（A 组天然满足）
        if self.task_mode != "fixed" and not frozen:
            # migratable_share 为"可迁移份额"，锁定在原站的份额为 1 - 可迁移份额
            alpha = 1.0 - float(s["migratable_share"])
            for j, tk in enumerate(self.tasks):
                m.addConstr(gp.quicksum(locked_vars[j]) >= alpha * float(tk["demand"]),
                            name="task_locked[%d]" % j)

        # 站点功率与算力完成量的链接（含可选 EES：净用电 = 基础 + IT + 充电 - 放电）
        # Round 4 新增可选项 kappa_t（长度 T）：逐时变 kappa（动态 PUE 实验用）。
        # 缺省 None 时使用标量 self.kappa，与 Round 1-3 完全一致（逐位不变）。
        kappa_t = s.get("kappa_t")
        if kappa_t is not None:
            kappa_t = np.asarray(kappa_t, dtype=float)
            if kappa_t.shape != (T,):
                raise ValueError("scenario.kappa_t 必须是长度 T 的数组")
        ees_on = self.ees is not None
        for d in range(ndc):
            for t in range(T):
                coef = float(kappa_t[t]) if kappa_t is not None else self.kappa
                site_expr = (coef * gp.quicksum(by_slot[(d, t)]) / self.dt
                             + float(s["dc_base_load"][d]))
                if ees_on:
                    site_expr = site_expr + self.chg[d, t] - self.dis[d, t]
                m.addConstr(self.pdc[d, t] == site_expr, name="site_power[%d,%d]" % (d, t))

        # 站点算力容量
        cap = np.asarray(s["site_capacity_gpuh"], dtype=float)
        if not frozen:
            for d in range(ndc):
                for t in range(T):
                    m.addConstr(gp.quicksum(by_slot[(d, t)]) <= float(cap[d]),
                                name="site_cap[%d,%d]" % (d, t))

        # 跨站迁移能力
        if self.task_mode != "fixed" and not frozen:
            mig = float(s["migration_capacity_gpuh"])
            for t in range(T):
                m.addConstr(gp.quicksum(migrated_vars[t]) <= mig, name="mig_cap[%d]" % t)

        # 逐时有功平衡：发电 + 风光实际消纳 = 基础负荷 + 数据中心负荷
        # （直流潮流为无损模型；平衡机的出力由该式确定，不会出现"无源供电"）
        bus_pd = np.asarray(s["bus_pd"], dtype=float)
        total_pd = float(bus_pd.sum())
        for t in range(T):
            expr = gp.LinExpr(total_pd)
            for g in range(ngen):
                expr -= self.pg[g, t]
            for d in range(ndc):
                expr += self.pdc[d, t]
            expr -= self.wind[t]
            expr -= self.pv[t]
            m.addConstr(expr == 0.0, name="p_balance[%d]" % t)

        # 绿电消纳率约束（可选）：全天风光实际消纳 >= target * 可用量
        green_target = float(s.get("green_target", 0.0))
        if green_target > 0.0:
            avail = float(self.wind_avail.sum() + self.pv_avail.sum())
            m.addConstr(gp.quicksum(self.wind[t] + self.pv[t] for t in range(T))
                        >= green_target * avail, name="green_target")

        # 电网：直流潮流支路限额
        gen_bus = s["gen_bus"]
        dc_buses = s["dc_buses"]
        wb, pb = int(s["wind_bus"]), int(s["pv_bus"])
        for l in range(self.ptdf.shape[0]):
            row = self.ptdf[l]
            const = float(-np.dot(row, bus_pd))
            gcoef = [float(row[gen_bus[g]]) for g in range(ngen)]
            dcoef = [float(-row[dc_buses[d]]) for d in range(ndc)]
            for t in range(T):
                expr = gp.LinExpr(const)
                for g in range(ngen):
                    if gcoef[g] != 0.0:
                        expr += gcoef[g] * self.pg[g, t]
                for d in range(ndc):
                    if dcoef[d] != 0.0:
                        expr += dcoef[d] * self.pdc[d, t]
                if row[wb] != 0.0:
                    expr += float(row[wb]) * self.wind[t]
                if row[pb] != 0.0:
                    expr += float(row[pb]) * self.pv[t]
                m.addConstr(expr <= float(self.rate[l, t]), name="flow_hi[%d,%d]" % (l, t))
                m.addConstr(expr >= -float(self.rate[l, t]), name="flow_lo[%d,%d]" % (l, t))

        # AC 反馈割：把 S_l(x) 的线性化或电压割统一写成
        #   const + sum(coef * var) <= rhs
        # 变量支持 pg / pdc / wind / pv；默认空列表，不影响旧结果。
        for ci, cut in enumerate(self.cuts):
            expr = gp.LinExpr(float(cut.get("const", 0.0)))
            for term in cut["terms"]:
                kind = term[0]
                if kind == "pg":
                    expr += float(term[3]) * self.pg[int(term[1]), int(term[2])]
                elif kind == "pdc":
                    expr += float(term[3]) * self.pdc[int(term[1]), int(term[2])]
                elif kind == "wind":
                    expr += float(term[2]) * self.wind[int(term[1])]
                elif kind == "pv":
                    expr += float(term[2]) * self.pv[int(term[1])]
                else:
                    raise ValueError("unknown cut term: %r" % (term,))
            m.addConstr(expr <= float(cut["rhs"]),
                        name=cut.get("name", "ac_cut[%d]" % ci))

        # 信任域：限制本轮数据中心功率相对上一轮参考点的偏移（绝对 MW）
        if self.pdc_ref is not None and self.pdc_delta is not None:
            delta = float(self.pdc_delta)
            ref = np.asarray(self.pdc_ref, dtype=float)
            for d in range(ndc):
                for t in range(T):
                    m.addConstr(self.pdc[d, t] <= float(ref[d, t]) + delta,
                                name="tr_hi[%d,%d]" % (d, t))
                    m.addConstr(self.pdc[d, t] >= float(ref[d, t]) - delta,
                                name="tr_lo[%d,%d]" % (d, t))

        # 冻结任务（B 组反馈轮）：直接收紧变量上下界。
        # 给了 x_lock_mask 时只冻结掩码为真的元素（滚动执行已发生的历史时隙）。
        if self.x_fix is not None:
            mask = self.x_lock_mask
            for (j, d, t), v in self.x.items():
                if mask is not None and not bool(mask[j, d, t]):
                    continue
                val = float(self.x_fix[j, d, t])
                v.setAttr("LB", val)
                v.setAttr("UB", val)

        # 目标表达式
        self.expr_curtail = gp.LinExpr()
        for t in range(T):
            self.expr_curtail += (self.wind_avail[t] - self.wind[t])
            self.expr_curtail += (self.pv_avail[t] - self.pv[t])
        self.expr_curtail *= self.dt

        gen_ef = np.asarray(s["gen_ef"], dtype=float)
        self.expr_emis = gp.QuadExpr()
        for g in range(ngen):
            for t in range(T):
                if gen_ef[g] != 0.0:
                    self.expr_emis += gen_ef[g] * self.dt * self.pg[g, t]

        gc = np.asarray(s["gen_cost"], dtype=float)
        self.expr_cost = gp.QuadExpr()
        # 成本上限用线性上界实现：a*P^2 <= a*Pmax*P（a>=0, 0<=P<=Pmax），
        # 因此该式是真实二次成本的保守上界，避免引入非必要 QCP 造成的数值问题。
        self.expr_cost_ub = gp.LinExpr()
        for g in range(ngen):
            a, b, c = gc[g]
            for t in range(T):
                self.expr_cost += a * self.pg[g, t] * self.pg[g, t] + b * self.pg[g, t] + c
                self.expr_cost_ub += (a * float(gen_pmax[g]) + b) * self.pg[g, t] + c

        # 迁移代价（Round 3 新增）：c_mig × 异站执行的 GPU·h，进入第三级系统成本。
        # 默认 c_mig = 0 时表达式恒为 0，不改变 Round 1/2 的任何结果。
        self.expr_migrated = gp.LinExpr()
        if self.migration_cost:
            for (j, d, t), v in self.x.items():
                if d != int(self.tasks[j]["origin"]):
                    self.expr_migrated += v * self.dt
            self.expr_cost += self.migration_cost * self.expr_migrated
            self.expr_cost_ub += self.migration_cost * self.expr_migrated

        # 第四级（并列解选择规则）：在同等弃电/排放/成本下，偏好"总发电量最少、
        # 迁移量最少"的执行计划。权重 1e-6 只用于在严格并列的最优解之间挑选，
        # 不会改变前三级的指标（对应容差量级远大于该权重的影响）。
        self.expr_migration = gp.LinExpr()
        for (j, d, t), v in self.x.items():
            if d != int(self.tasks[j]["origin"]):
                self.expr_migration += v * 1e-6
        for g in range(ngen):
            for t in range(T):
                self.expr_migration += self.pg[g, t] * 1e-6

        self.stage_obj = {}

    # ------------------------------------------------------------ 求解
    def solve_lexicographic(self, tol_curt=1e-4, tol_emis=1e-4, caps=None, tie_break=None):
        """词典序三阶段求解。caps = dict(cost=..., emissions=...) 为共享上限。"""
        t0 = time.time()
        m = self.m
        out = dict(stages=[], solve_status=None, threads=m.Params.Threads)

        if caps:
            if caps.get("emissions") is not None:
                m.addConstr(self.expr_emis <= float(caps["emissions"]), name="cap_emissions")
            if caps.get("cost") is not None:
                m.addConstr(self.expr_cost_ub <= float(caps["cost"]), name="cap_cost_ub")

        # 阶段 1：最小弃电
        m.setObjective(self.expr_curtail, GRB.MINIMIZE)
        m.optimize()
        out["stage1_status"] = _status_name(m.Status)
        if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["solve_status"] = out["stage1_status"]
            out["elapsed_s"] = round(time.time() - t0, 3)
            return out
        curt = m.ObjVal
        out["curtail_mwh"] = float(curt)
        out["stages"].append(dict(stage=1, objective="curtailment", value=float(curt),
                                  status=out["stage1_status"], runtime_s=round(m.Runtime, 3)))
        m.addConstr(self.expr_curtail <= curt + tol_curt, name="fix_curtail")

        # 阶段 2：最小排放
        m.setObjective(self.expr_emis, GRB.MINIMIZE)
        m.optimize()
        out["stage2_status"] = _status_name(m.Status)
        if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["solve_status"] = out["stage2_status"]
            out["elapsed_s"] = round(time.time() - t0, 3)
            return out
        emis = m.ObjVal
        out["emissions_tco2"] = float(emis)
        out["stages"].append(dict(stage=2, objective="emissions", value=float(emis),
                                  status=out["stage2_status"], runtime_s=round(m.Runtime, 3)))
        m.addConstr(self.expr_emis <= emis + tol_emis, name="fix_emissions")

        # 阶段 3：最小成本
        m.setObjective(self.expr_cost, GRB.MINIMIZE)
        m.optimize()
        out["stage3_status"] = _status_name(m.Status)
        if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            out["solve_status"] = out["stage3_status"]
            out["elapsed_s"] = round(time.time() - t0, 3)
            return out
        cost = m.ObjVal
        out["cost"] = float(cost)
        out["stages"].append(dict(stage=3, objective="cost", value=float(cost),
                                  status=out["stage3_status"], runtime_s=round(m.Runtime, 3)))

        # 阶段 4（可选）：并列最优解中的迁移量选择
        if tie_break is not None:
            if tie_break == "max_migration":
                m.setObjective(-1.0 * self.expr_migration, GRB.MINIMIZE)
            else:
                m.setObjective(self.expr_migration, GRB.MINIMIZE)
            m.optimize()
            out["tie_break"] = tie_break
            out["tie_break_status"] = _status_name(m.Status)
            if m.Status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
                out["solve_status"] = out["tie_break_status"]
                out["elapsed_s"] = round(time.time() - t0, 3)
                return out
            out["tie_break_value"] = float(self.expr_migration.getValue())

        out["solve_status"] = out["stage3_status"]
        out["elapsed_s"] = round(time.time() - t0, 3)
        self.extract(out)
        return out

    def solve_cost(self, carbon_ci=None, carbon_price=0.0, tou=None,
                   time_limit=None):
        """成本最小模式（用于动态碳强度两阶段框架）。

        carbon_ci: (nbus, T) 节点碳强度，tCO2/MWh；carbon_price: CNY/t；
        tou: 长度 T 的分时电价，CNY/MWh（作用于数据中心购电）。
        """
        t0 = time.time()
        m = self.m
        if time_limit is not None:
            m.Params.TimeLimit = float(time_limit)
        obj = gp.QuadExpr(self.expr_cost)  # 复制，避免 += 改写原成本表达式
        tou_expr = gp.LinExpr()
        if tou is not None:
            for t in range(self.T):
                for d in range(self.ndc):
                    tou_expr += float(tou[t]) * self.pdc[d, t] * self.dt
            obj += tou_expr
        carb_expr = gp.LinExpr()
        if carbon_ci is not None and carbon_price:
            for t in range(self.T):
                for d in range(self.ndc):
                    b = int(self.scen["dc_buses"][d])
                    carb_expr += float(carbon_ci[b, t]) * self.pdc[d, t] * self.dt
            obj += float(carbon_price) * carb_expr
        m.setObjective(obj, GRB.MINIMIZE)
        m.optimize()
        out = dict(solve_status=_status_name(m.Status),
                   elapsed_s=round(time.time() - t0, 3))
        if m.Status in (GRB.OPTIMAL, GRB.SUBOPTIMAL):
            self.extract(out)
            out["objective"] = float(m.ObjVal)
            out["gen_cost"] = float(self.expr_cost.getValue())
            out["tou_cost"] = float(tou_expr.getValue()) if tou is not None else 0.0
            out["carbon_cost"] = (float(carbon_price) * float(carb_expr.getValue())
                                  if carbon_ci is not None and carbon_price else 0.0)
        return out

    def extract(self, out):
        s = self.scen
        T, ndc, ngen = self.T, self.ndc, self.ngen
        pg = np.array([[self.pg[g, t].X for t in range(T)] for g in range(ngen)])
        wind = np.array([self.wind[t].X for t in range(T)])
        pv = np.array([self.pv[t].X for t in range(T)])
        pdc = np.array([[self.pdc[d, t].X for t in range(T)] for d in range(ndc)])
        xarr = np.zeros((len(self.tasks), ndc, T))
        for (j, d, t), v in self.x.items():
            xarr[j, d, t] = v.X

        wind_avail = np.asarray(s["wind_avail"], dtype=float)
        pv_avail = np.asarray(s["pv_avail"], dtype=float)
        dt = self.dt
        curtail = float(np.sum(wind_avail - wind) * dt + np.sum(pv_avail - pv) * dt)
        gen_ef = np.asarray(s["gen_ef"], dtype=float)
        gc = np.asarray(s["gen_cost"], dtype=float)
        out.update(
            curtail_mwh=curtail,
            curtail_wind_mwh=float(np.sum(wind_avail - wind) * dt),
            curtail_pv_mwh=float(np.sum(pv_avail - pv) * dt),
            avail_mwh=float((np.sum(wind_avail) + np.sum(pv_avail)) * dt),
            emissions_tco2=float(np.sum(gen_ef[:, None] * pg * dt)),
            cost=float(np.sum(gc[:, 0][:, None] * pg ** 2 + gc[:, 1][:, None] * pg
                              + gc[:, 2][:, None])),
            pg=pg.tolist(), wind_used=wind.tolist(), pv_used=pv.tolist(),
            pdc=pdc.tolist(), x=xarr.tolist(),
            dc_energy_by_site_mwh=(pdc.sum(axis=1) * dt).tolist(),
            gen_energy_mwh=(pg.sum(axis=1) * dt).tolist(),
        )
        out["curtail_rate"] = out["curtail_mwh"] / out["avail_mwh"] if out["avail_mwh"] > 0 else 0.0
        # 迁移量（GPU·h）与迁移代价（Round 3；c_mig 默认 0 时恒为 0）
        origin = np.array([int(tk["origin"]) for tk in s["tasks"]], dtype=int)
        on_site = float(xarr[np.arange(len(origin)), origin, :].sum())
        out["migrated_gpuh"] = float(xarr.sum() - on_site)
        out["migration_cost_usd"] = float(out["migrated_gpuh"] * self.dt * self.migration_cost)
        # 站内储能轨迹（仅启用时输出）
        if self.ees is not None:
            out["ees_soc_mwh"] = [[float(self.E[d, k].X) for k in range(T + 1)]
                                  for d in range(ndc)]
            out["ees_charge_mw"] = [[float(self.chg[d, t].X) for t in range(T)]
                                    for d in range(ndc)]
            out["ees_discharge_mw"] = [[float(self.dis[d, t].X) for t in range(T)]
                                       for d in range(ndc)]
        # 任务完成情况（首版所有组都要求全部完成）
        demand = xarr.sum(axis=(1, 2))
        want = np.array([t["demand"] for t in s["tasks"]])
        out["task_delivered_ratio"] = float(np.min(demand / np.maximum(want, 1e-9)))
        out["tasks_completed"] = int(np.sum(np.abs(demand - want) < 1e-6 * np.maximum(want, 1.0)))
        out["n_tasks"] = int(len(want))
