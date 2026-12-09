# -*- coding: utf-8 -*-
"""MATPOWER .m 文件解析与网架构建。

只依赖 numpy；解析结果与 pypower 内置 case14 交叉校验（见 validate_against_pypower）。
"""
import io
import os
import re
import sys

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def parse_matpower_m(path):
    """解析 MATPOWER 的 m 文件，返回 {name: ndarray} + 标量 baseMVA/version。"""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()

    out = {}
    scalars = {}
    # 标量: mpc.xxx = value;
    for m in re.finditer(r"mpc\.(\w+)\s*=\s*([^;\[]+);", text):
        key, val = m.group(1), m.group(2).strip()
        if key in ("bus", "gen", "branch", "gencost"):
            continue
        try:
            scalars[key] = float(val)
        except ValueError:
            scalars[key] = val.strip().strip("'")

    # 矩阵: mpc.xxx = [ ... ];
    for m in re.finditer(r"mpc\.(\w+)\s*=\s*\[(.*?)\]\s*;", text, re.S):
        key, body = m.group(1), m.group(2)
        rows = []
        for line in body.split(";"):
            line = line.split("%")[0].strip()
            if not line:
                continue
            vals = [v.strip() for v in line.replace("\t", " ").split() if v.strip()]
            rows.append([float(v) for v in vals])
        if rows:
            width = max(len(r) for r in rows)
            arr = np.full((len(rows), width), np.nan)
            for i, r in enumerate(rows):
                arr[i, :len(r)] = r
            out[key] = arr
    out["_scalars"] = scalars
    return out


# MATPOWER 列定义（0-based）
BUS_COLS = dict(bus_i=0, type=1, Pd=2, Qd=3, Gs=4, Bs=5, area=6, Vm=7, Va=8,
                baseKV=9, zone=10, Vmax=11, Vmin=12)
GEN_COLS = dict(bus=0, Pg=1, Qg=2, Qmax=3, Qmin=4, Vg=5, mBase=6, status=7,
                Pmax=8, Pmin=9, Pc1=10, Pc2=11, Qc1min=12, Qc1max=13, Qc2min=14, Qc2max=15,
                ramp_agc=16, ramp_10=17, ramp_30=18, ramp_q=19, apf=20)
BRANCH_COLS = dict(fbus=0, tbus=1, r=2, x=3, b=4, rateA=5, rateB=6, rateC=7, ratio=8,
                   angle=9, status=10, angmin=11, angmax=12)


def to_pypower_case(mpc):
    """转成 pypower/ MATPOWER 标准 case 字典，供 runpf 使用。"""
    baseMVA = float(mpc["_scalars"].get("baseMVA", 100.0))
    case = {
        "version": str(mpc["_scalars"].get("version", "2")),
        "baseMVA": baseMVA,
        "bus": np.array(mpc["bus"], dtype=float),
        "gen": np.array(mpc["gen"], dtype=float),
        "branch": np.array(mpc["branch"], dtype=float),
        "gencost": np.array(mpc.get("gencost", np.zeros((0, 0))), dtype=float),
    }
    return case


def validate_against_pypower(mpc, verbose=True):
    """与 pypower.api.case14() 交叉校验，确认解析没有错列。"""
    try:
        import pypower.api as pp
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "pypower 不可用: %s" % e}
    ref = pp.case14()
    mine = to_pypower_case(mpc)
    res = {}
    ok = True
    # MATPOWER master 的 case14.m 与 pypower 内置 case14 的支路 rateA 不同
    # （前者为 0，即"未给定额定值"，后者为 9900），因此 branch 只比拓扑与阻抗 0..4 列。
    compare_cols = {"bus": None, "gen": None, "branch": 5}
    for key in ("bus", "gen", "branch"):
        a, b = mine[key], ref[key]
        same_shape = a.shape == b.shape
        ncol = a.shape[1] if compare_cols[key] is None else min(compare_cols[key], a.shape[1])
        diff = float(np.nanmax(np.abs(a[:, :ncol] - b[:, :ncol]))) if same_shape else float("nan")
        good = bool(same_shape and diff < 1e-9)
        ok = ok and good
        res[key] = dict(same_shape=same_shape, shape=list(a.shape), ref_shape=list(b.shape),
                        compared_columns=("all" if compare_cols[key] is None else "0..%d" % (ncol - 1)),
                        max_abs_diff=diff, ok=good)
    res["branch_rateA"] = dict(mine_positive=int(np.sum(mine["branch"][:, 5] > 0)),
                               ref_positive=int(np.sum(ref["branch"][:, 5] > 0)),
                               note="MATPOWER master case14.m 的 RATE_A 为 0（缺额定值），由标定规则补全")
    res["baseMVA"] = dict(mine=mine["baseMVA"], ref=ref["baseMVA"],
                          ok=abs(mine["baseMVA"] - ref["baseMVA"]) < 1e-9)
    ok = ok and res["baseMVA"]["ok"]
    res["ok"] = ok
    if verbose:
        print("[validate] 与 pypower.case14 交叉校验: %s" % ("通过" if ok else "不通过"))
        for k in ("bus", "gen", "branch"):
            print("   %-7s shape=%s max|diff|=%.3e %s" % (k, res[k]["shape"], res[k]["max_abs_diff"],
                                                          "OK" if res[k]["ok"] else "MISMATCH"))
    return res


def summarize_network(mpc):
    baseMVA = float(mpc["_scalars"].get("baseMVA", 100.0))
    bus = mpc["bus"]
    return {
        "baseMVA": baseMVA,
        "n_bus": int(bus.shape[0]),
        "n_branch": int(mpc["branch"].shape[0]),
        "n_gen": int(mpc["gen"].shape[0]),
        "total_load_mw": float(bus[:, BUS_COLS["Pd"]].sum()),
        "total_gen_pmax": float(mpc["gen"][:, GEN_COLS["Pmax"]].sum()),
        "rated_branches_missing": int(np.sum(mpc["branch"][:, BRANCH_COLS["rateA"]] <= 0)),
    }


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw", "matpower", "case14.m")
    mpc = parse_matpower_m(path)
    print("parsed:", {k: (v.shape if hasattr(v, "shape") else v) for k, v in mpc.items() if k != "_scalars"})
    print("scalars:", mpc["_scalars"])
    validate_against_pypower(mpc)
    print("summary:", summarize_network(mpc))
