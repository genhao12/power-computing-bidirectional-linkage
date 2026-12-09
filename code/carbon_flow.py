# -*- coding: utf-8 -*-
"""碳排放流（CEF）：由节点注入与支路潮流计算节点碳强度。

按比例共享：
    P_C w = r_G,  P_C = diag(P_in) - P_B
    P_in[i] = 本地发电 + 受端输入
    P_B[r,s] = 支路 s->r 的受端功率
    r_G[i] = 节点发电碳排放率
本实现为无损 DC 潮流版本（与项目规划层一致）。
"""
import numpy as np


def nodal_intensity(scen, pg, wind, pv, pdc):
    """返回 (nbus, T) 节点碳强度 tCO2/MWh。"""
    T = int(scen["T"])
    nb = len(scen["bus_pd"])
    nl = len(scen["rate"])
    ptdf = np.asarray(scen["ptdf"], dtype=float)
    bus_pd = np.asarray(scen["bus_pd"], dtype=float)
    gen_bus = [int(b) for b in scen["gen_bus"]]
    gen_ef = np.asarray(scen["gen_ef"], dtype=float)
    wb, pb = int(scen["wind_bus"]), int(scen["pv_bus"])
    dcs = [int(b) for b in scen["dc_buses"]]
    fb = [int(b) - 1 for b in scen["branch_from"]]
    tb = [int(b) - 1 for b in scen["branch_to"]]

    w = np.zeros((nb, T))
    for t in range(T):
        inj = -bus_pd.copy()
        gen = np.zeros(nb)
        r_g = np.zeros(nb)
        for g, b in enumerate(gen_bus):
            p = float(pg[g][t])
            inj[b] += p
            gen[b] += p
            r_g[b] += gen_ef[g] * p
        inj[wb] += float(wind[t])
        gen[wb] += float(wind[t])
        inj[pb] += float(pv[t])
        gen[pb] += float(pv[t])
        for d, b in enumerate(dcs):
            inj[b] -= float(pdc[d][t])

        flow = ptdf @ inj
        p_in = gen.copy()
        p_b = np.zeros((nb, nb))
        for l in range(nl):
            f = float(flow[l])
            if f >= 0:
                s, r, p_recv = fb[l], tb[l], f
            else:
                s, r, p_recv = tb[l], fb[l], -f
            if p_recv > 1e-9:
                p_in[r] += p_recv
                p_b[r, s] += p_recv

        p_c = np.diag(p_in) - p_b
        rhs = r_g.copy()
        zero = p_in < 1e-9
        p_c[zero, :] = 0.0
        p_c[zero, zero] = 1.0
        rhs[zero] = 0.0
        try:
            w[:, t] = np.linalg.solve(p_c, rhs)
        except np.linalg.LinAlgError:
            w[:, t] = np.linalg.lstsq(p_c, rhs, rcond=None)[0]
    return w


def dc_carbon(scen, w, pdc):
    """数据中心负荷的碳责任（tCO2），按节点碳强度分摊。"""
    dt = float(scen["dt_h"])
    dcs = [int(b) for b in scen["dc_buses"]]
    total = 0.0
    for d, b in enumerate(dcs):
        for t in range(int(scen["T"])):
            total += float(w[b, t]) * float(pdc[d][t]) * dt
    return total


def mean_intensity(w):
    """按节点取时间平均，返回 (nbus, T) 的静态碳强度。"""
    m = np.asarray(w, dtype=float).mean(axis=1, keepdims=True)
    return np.repeat(m, w.shape[1], axis=1)
