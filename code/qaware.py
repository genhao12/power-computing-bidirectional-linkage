# -*- coding: utf-8 -*-
"""AC 感知的规划限额（对照实验用）。

线性规划只限制有功，而最终校核看的是视在功率 S=sqrt(P^2+Q^2)。本模块用
"A 组候选计划 + 风光按可用出力"的交流潮流估计各支路各时隙的无功，折算成
有功限额 rate_mw = sqrt(rate^2 - Q^2) * safety，作为第二轮对照实验的
"AC 感知规划"初始化。真实额定值不变，交流校核口径不变。
"""
import numpy as np

import accheck
import experiment
from model import JointModel


def add_qaware_limits(cfg, scen, safety=0.98):
    T = int(scen["T"])
    rate = np.asarray(scen["rate"], dtype=float)
    jm = JointModel(scen, rate, task_mode="fixed", name="qaware_%s" % scen["name"],
                    time_limit=cfg["runtime"]["time_limit_s"],
                    threads=cfg["runtime"]["threads"], verbose=False)
    sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                 tol_emis=cfg["objective"]["tol_emissions_tco2"])
    if sol.get("solve_status") != "OPTIMAL":
        return None
    case = experiment._case_from_scen(scen)
    ac = accheck.check_execution(case, scen, sol["pg"], sol["wind_used"], sol["pv_used"],
                                 sol["pdc"], cfg["ac_check"], rate_true=rate)
    Q = np.zeros((len(rate), T))
    for t, bf in enumerate(ac["ac_flows"]):
        if bf is None:
            continue
        Q[:, t] = np.maximum(np.abs(bf["Qf"]), np.abs(bf["Qt"]))
    lim = np.sqrt(np.maximum(rate[:, None] ** 2 - Q ** 2, (0.3 * rate[:, None]) ** 2)) * safety
    return dict(rate_mw_qaware=np.round(lim, 4).tolist(),
                q_stats=dict(mean_q_mva=round(float(Q.mean()), 4), max_q_mva=round(float(Q.max()), 4),
                             mean_ratio_mw_over_mva=round(float((lim / rate[:, None]).mean()), 4)),
                candidate_curtail_mwh=round(float(sol["curtail_mwh"]), 4),
                candidate_ac=ac["summary"])
