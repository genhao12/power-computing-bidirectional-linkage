# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import numpy as np
import common, network, matpower_io
import pypower.api as pp

mpc, case = network.build_case(os.path.join(common.RAW, "matpower", "case14.m"))
print("validate:", matpower_io.validate_against_pypower(mpc))
base = network.base_ac_flow(case)
print("base AC success:", base["success"])
print("S_base top:", np.round(np.sort(base["S_base"])[::-1][:6], 2))

PTDF, ref = network.ptdf_matrix(case)
print("PTDF shape", PTDF.shape, "ref bus", ref + 1)
# 与 rundcpf 对照
res = pp.rundcpf(case, pp.ppoption(VERBOSE=0, OUT_ALL=0))
Pbus = res[0]["bus"][:, 2]
Pgen = np.zeros(case["bus"].shape[0]); 
for g in res[0]["gen"]:
    Pgen[int(g[0]) - 1] += g[1]
inj = Pgen - Pbus
flow = PTDF @ inj
flow_ref = res[0]["branch"][:, 13]
print("max |flow - rundcpf| =", np.max(np.abs(flow - flow_ref)))
print("flow sample", np.round(flow[:5], 2), "ref", np.round(flow_ref[:5], 2))
