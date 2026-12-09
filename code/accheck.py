# -*- coding: utf-8 -*-
"""最终执行点的交流潮流校核（pypower runpf）。

对每个时隙把联合优化给出的执行点（机组有功、风光实际消纳、各站算力负荷）
代回完整的交流潮流模型，记录：
    * 支路两端视在功率与额定值之比
    * 负荷母线电压
    * 机组有功是否越限（平衡机吸收网损后可能越限）
    * 潮流是否收敛
越限信息同时被实验循环用于把候选越限反馈回联合调度。
"""
import copy
import math

import numpy as np
import pypower.api as pp

# MATPOWER / pypower 列号
BUS_I, BUS_TYPE, PD, QD, VM, VA = 0, 1, 2, 3, 7, 8
GEN_BUS, PG, QG, QMAX, QMIN, VG, MBASE, GEN_STATUS, PMAX, PMIN = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9
F_BUS, T_BUS, RATE_A, PF, QF, PT, QT = 0, 1, 5, 13, 14, 15, 16


def _pf(case):
    opt = pp.ppoption(VERBOSE=0, OUT_ALL=0, PF_ALG=1, PF_TOL=1e-8, PF_MAX_IT=30)
    return pp.runpf(case, opt)


def _build_case(case_base, scen, t, pg, wind_used, pv_used, pdc, ac_cfg):
    """按 check_execution 的口径构造第 t 小时 pypower case。"""
    case = copy.deepcopy(case_base)
    bus, gen = case["bus"], case["gen"]
    wind_bus, pv_bus = int(scen["wind_bus"]), int(scen["pv_bus"])
    pf = float(ac_cfg.get("dc_power_factor", 0.98))
    tanphi = math.tan(math.acos(pf))
    bus[wind_bus, PD] -= float(wind_used[t])
    bus[pv_bus, PD] -= float(pv_used[t])
    for d, b in enumerate([int(x) for x in scen["dc_buses"]]):
        p = float(pdc[d][t])
        bus[b, PD] += p
        bus[b, QD] += p * tanphi
    for g in range(gen.shape[0]):
        gen[g, PG] = float(pg[g][t])
    return case


def check_execution(case_base, scen, pg, wind_used, pv_used, pdc, ac_cfg,
                    rate_true=None, rate_used=None, verbose=False):
    """逐时隙交流潮流校核。

    返回 dict(ok, n_hours, by_hour=[...], violations=[...], summary={...})
    """
    T = int(scen["T"])
    dc_buses = [int(b) for b in scen["dc_buses"]]
    wind_bus, pv_bus = int(scen["wind_bus"]), int(scen["pv_bus"])
    bus_r = np.asarray(scen["rate"] if rate_true is None else rate_true, dtype=float)
    rate_used = np.asarray(scen["rate"] if rate_used is None else rate_used, dtype=float)
    pf = float(ac_cfg.get("dc_power_factor", 0.98))
    tanphi = math.tan(math.acos(pf))
    vmin, vmax = float(ac_cfg["vmin"]), float(ac_cfg["vmax"])
    check_buses = [int(b) - 1 for b in ac_cfg["check_buses"]]
    branch_tol = float(ac_cfg.get("branch_ratio_tol", 0.0))
    volt_tol = float(ac_cfg.get("voltage_tol_pu", 1e-3))

    by_hour, violations = [], []
    bus_flows = []
    for t in range(T):
        case = _build_case(case_base, scen, t, pg, wind_used, pv_used, pdc, ac_cfg)
        bus, gen, br = case["bus"], case["gen"], case["branch"]

        rec = dict(hour=t, converged=False, max_loading=0.0, max_loading_branch=None,
                   vmin=float("nan"), vmax=float("nan"), worst_vbus=None, gen_violation=None)
        try:
            res = _pf(case)
        except Exception as e:  # noqa: BLE001
            rec["error"] = str(e)
            violations.append(dict(type="pf_exception", hour=t, detail=str(e)))
            by_hour.append(rec)
            bus_flows.append(None)
            continue
        if not res[0]["success"]:
            rec["error"] = "not converged"
            violations.append(dict(type="pf_not_converged", hour=t))
            by_hour.append(rec)
            bus_flows.append(None)
            continue

        bus_o, br_o, gen_o = res[0]["bus"], res[0]["branch"], res[0]["gen"]
        rec["converged"] = True

        Sf = np.hypot(br_o[:, PF], br_o[:, QF])
        St = np.hypot(br_o[:, PT], br_o[:, QT])
        S = np.maximum(Sf, St)
        k = int(np.argmax(S / bus_r))
        rec["max_loading"] = float(S[k] / bus_r[k])
        rec["max_loading_branch"] = k + 1
        Qmax_b = np.maximum(np.abs(br_o[:, QF]), np.abs(br_o[:, QT]))
        for l in range(len(S)):
            ratio = float(S[l] / bus_r[l])
            if ratio > 1.0 + branch_tol:
                violations.append(dict(type="branch", hour=t, branch=l + 1,
                                       flow_mva=round(float(S[l]), 4),
                                       q_mva=round(float(Qmax_b[l]), 4),
                                       p_mw=round(float(max(abs(br_o[l, PF]), abs(br_o[l, PT]))), 4),
                                       rate_mva=round(float(bus_r[l]), 4),
                                       ratio=round(ratio, 5)))
        rec["vm"] = bus_o[:, VM].tolist()
        rec["load_bus_vm"] = {int(b) + 1: float(bus_o[b, VM]) for b in check_buses}
        vm_vals = bus_o[check_buses, VM]
        rec["vmin"] = float(np.min(vm_vals))
        rec["vmax"] = float(np.max(vm_vals))
        j = int(np.argmin(vm_vals))
        rec["worst_vbus"] = int(check_buses[j]) + 1
        rec["loss_mw"] = float(gen_o[:, PG].sum() - bus_o[:, PD].sum())
        rec["gen_p"] = gen_o[:, PG].tolist()
        for b in check_buses:
            v = float(bus_o[b, VM])
            if v < vmin - volt_tol or v > vmax + volt_tol:
                violations.append(dict(type="voltage", hour=t, bus=int(b) + 1,
                                       vm=round(v, 5), lo=vmin, hi=vmax))
        # 机组有功越限（平衡机吸收网损）
        for g in range(gen_o.shape[0]):
            p = float(gen_o[g, PG])
            lo, hi = float(scen["gen_pmin"][g]), float(scen["gen_pmax"][g])
            if p > hi + 0.05 or p < lo - 0.05:
                violations.append(dict(type="gen_p", hour=t, gen=g + 1,
                                       p_mw=round(p, 4), pmin=lo, pmax=hi))
                rec["gen_violation"] = dict(gen=g + 1, p_mw=round(p, 4), pmin=lo, pmax=hi)
        by_hour.append(rec)
        bus_flows.append(dict(t=t, Sf=Sf.tolist(), St=St.tolist(), rate=bus_r.tolist(),
                              Qf=br_o[:, QF].tolist(), Qt=br_o[:, QT].tolist(),
                              vm=bus_o[:, VM].tolist(), va=bus_o[:, VA].tolist()))

    n_branch = sum(1 for v in violations if v["type"] == "branch")
    n_volt = sum(1 for v in violations if v["type"] == "voltage")
    n_gen = sum(1 for v in violations if v["type"] == "gen_p")
    summary = dict(
        ok=len(violations) == 0,
        n_hours=len(by_hour),
        converged_hours=int(sum(1 for r in by_hour if r["converged"])),
        n_branch_violations=n_branch,
        n_voltage_violations=n_volt,
        n_gen_violations=n_gen,
        max_loading=float(max((r["max_loading"] for r in by_hour), default=0.0)),
        worst_hour=int(max(by_hour, key=lambda r: r["max_loading"])["hour"]) if by_hour else None,
        min_load_bus_vm=float(min((r["vmin"] for r in by_hour if r["converged"]), default=float("nan"))),
        max_load_bus_vm=float(max((r["vmax"] for r in by_hour if r["converged"]), default=float("nan"))),
        avg_loss_mw=float(np.mean([r["loss_mw"] for r in by_hour if r.get("loss_mw") is not None])
                          if any(r.get("loss_mw") is not None for r in by_hour) else 0.0),
    )
    summary["hours_nonconverged"] = int(sum(1 for r in by_hour if not r["converged"]))
    return dict(ok=summary["ok"], summary=summary, by_hour=by_hour,
                violations=violations, ac_flows=bus_flows)


def sens_numeric(case_base, scen, pg, wind_used, pv_used, pdc, t, ac_cfg, eps=0.01):
    """第 t 小时支路视在功率对数据中心有功的灵敏度（中心差分）。

    返回 dict(S0=(nl,), dS=(nl, ndc), p0=(ndc,))；潮流不收敛时返回 None。
    dS[l, d] = ∂S_l / ∂p_dc[d,t]，单位 MVA/MW。
    """
    dc_buses = [int(b) for b in scen["dc_buses"]]
    pf = float(ac_cfg.get("dc_power_factor", 0.98))
    tanphi = math.tan(math.acos(pf))
    res = _pf(_build_case(case_base, scen, t, pg, wind_used, pv_used, pdc, ac_cfg))
    if not res[0]["success"]:
        return None
    br = res[0]["branch"]
    S0 = np.maximum(np.hypot(br[:, PF], br[:, QF]), np.hypot(br[:, PT], br[:, QT]))
    n, ndc = len(S0), len(dc_buses)
    dS = np.zeros((n, ndc))
    for k, b in enumerate(dc_buses):
        acc = np.zeros(n)
        for sign in (1.0, -1.0):
            c = _build_case(case_base, scen, t, pg, wind_used, pv_used, pdc, ac_cfg)
            c["bus"][b, PD] += sign * eps
            c["bus"][b, QD] += sign * eps * tanphi
            r = _pf(c)
            if not r[0]["success"]:
                return None
            b2 = r[0]["branch"]
            S = np.maximum(np.hypot(b2[:, PF], b2[:, QF]),
                           np.hypot(b2[:, PT], b2[:, QT]))
            acc += sign * S
        dS[:, k] = acc / (2.0 * eps)
    return dict(S0=S0, dS=dS, t=int(t), p0=np.asarray(pdc, dtype=float)[:, t].copy())


def branch_violation_level(violations, rate_used):
    """把交流校核的支路越限折算为下一轮限额的收紧比例。

    返回 {branch_index0: new_limit}：new = 0.98 * 当前功率 * (rate_true/当前功率) ...
    等价于 new = 0.98 * rate_true * rate_used / max(S) ，保守收紧。
    """
    out = {}
    for v in violations:
        if v["type"] != "branch":
            continue
        b = v["branch"] - 1
        out.setdefault(b, []).append(v["ratio"])
    return out
