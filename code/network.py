# -*- coding: utf-8 -*-
"""IEEE 14 节点网架：解析、基准潮流、支路限额标定、PTDF。

限额规则（方案第 3 节）：
    以公开基准负荷下的交流潮流为基础，取支路两端视在功率较大者 S_base 为基值，
    乘以统一裕度 margin，并设正的最小限额 floor_mva：
        rate = max(margin * S_base, floor_mva)
对 MATPOWER case14 中 RATE_A 全为 0 的支路统一适用该规则；裕度与最小限额
由校准阶段确定并冻结（见 config/case14.yaml 的 branch_rating 小节）。
"""
import numpy as np

import matpower_io


def build_case(path_case14):
    mpc = matpower_io.parse_matpower_m(path_case14)
    case = matpower_io.to_pypower_case(mpc)
    return mpc, case


def base_ac_flow(case):
    """在公开基准负荷下跑一次交流潮流，返回每条支路两端视在功率。"""
    import pypower.api as pp
    opt = pp.ppoption(VERBOSE=0, OUT_ALL=0, PF_ALG=1)
    res = pp.runpf(case, opt)
    success = bool(res[0]["success"])
    bus, branch = res[0]["bus"], res[0]["branch"]
    Sf = np.hypot(branch[:, 13], branch[:, 14])
    St = np.hypot(branch[:, 15], branch[:, 16])
    return dict(success=success, Sf=Sf, St=St, S_base=np.maximum(Sf, St),
                bus=bus, branch=branch, case=res[0])


def branch_ratings(S_base, margin, floor_mva):
    rate = np.maximum(margin * np.asarray(S_base, dtype=float), float(floor_mva))
    return rate


def dc_matrices(bus, branch):
    """自行构造直流潮流矩阵，避免 makeBdc 对母线编号的隐含要求。

    Bf[l, f] = +b_l, Bf[l, t] = -b_l, b_l = 1/(x_l * tap_l)（在运支路）。
    Bbus = Cft^T @ Bf。
    """
    nb = bus.shape[0]
    nl = branch.shape[0]
    # 母线号按 1..nb 一一对应，转成 0-based 下标
    idx = {int(b): i for i, b in enumerate(bus[:, 0])}
    f = np.array([idx[int(x)] for x in branch[:, 0]])
    t = np.array([idx[int(x)] for x in branch[:, 1]])
    x = branch[:, 3].astype(float)
    stat = branch[:, 10].astype(float)
    tap = branch[:, 8].astype(float)
    tap[tap == 0] = 1.0
    b = stat / (x * tap)

    Bf = np.zeros((nl, nb))
    Bf[np.arange(nl), f] += b
    Bf[np.arange(nl), t] -= b

    Cft = np.zeros((nl, nb))
    Cft[np.arange(nl), f] += 1.0
    Cft[np.arange(nl), t] -= 1.0
    Bbus = Cft.T @ Bf
    return Bbus, Bf, f, t


def ptdf_matrix(case):
    """生成 PTDF（nl x nb），潮流 flow_l = sum_b PTDF[l,b] * P_inj[b]（MW）。

    P_inj 为各节点净注入（MW）；平衡节点列置 0（其注入由其余节点决定）。
    """
    bus, branch = case["bus"], case["branch"]
    Bbus, Bf, f, t = dc_matrices(bus, branch)
    nbus = bus.shape[0]
    ref = int(np.flatnonzero(bus[:, 1] == 3)[0])  # type 3 = slack
    keep = [i for i in range(nbus) if i != ref]
    Bred = Bbus[np.ix_(keep, keep)]
    Binv = np.linalg.inv(Bred)
    PTDF = np.zeros((Bf.shape[0], nbus))
    PTDF[:, keep] = Bf[:, keep] @ Binv
    return PTDF, ref
