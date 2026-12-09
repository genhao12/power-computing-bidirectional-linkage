# -*- coding: utf-8 -*-
"""Week 2 安全指标：N-1 通过率、电压稳定裕度、过电压/反送。"""
import copy
import math

import numpy as np
import pandas as pd
import pypower.api as pp

import accheck as ac


def _load_dispatch(tag):
    ts = pd.read_csv("results/run_p0_check/main_%s_timeseries.csv" % tag)
    pdc_cols = [c for c in ts.columns if c.startswith("pdc_site")]
    pg_cols = [c for c in ts.columns if c.startswith("pg_g")]
    pg = np.array([ts[c].values for c in pg_cols])
    pdc = np.array([ts[c].values for c in pdc_cols])
    return pg, ts["wind_used"].values, ts["pv_used"].values, pdc


def n1_pass(case_base, scen, pg, wind, pv, pdc, ac_cfg, rate, tol=0.005):
    T = int(scen["T"])
    nl = len(rate)
    check_buses = [int(b) - 1 for b in ac_cfg["check_buses"]]
    vmin, vmax = float(ac_cfg["vmin"]), float(ac_cfg["vmax"])
    total = ok = 0
    fails = []
    for t in range(T):
        for l in range(nl):
            case = ac._build_case(case_base, scen, t, pg, wind, pv, pdc, ac_cfg)
            case["branch"][l, 10] = 0  # BR_STATUS
            try:
                res = ac._pf(case)
            except Exception:
                total += 1
                fails.append((t, l, "exception"))
                continue
            total += 1
            if not res[0]["success"]:
                fails.append((t, l, "pf"))
                continue
            br, bus, gen = res[0]["branch"], res[0]["bus"], res[0]["gen"]
            s = np.maximum(np.hypot(br[:, ac.PF], br[:, ac.QF]),
                           np.hypot(br[:, ac.PT], br[:, ac.QT]))
            if np.any(s > rate * (1 + tol)):
                fails.append((t, l, "branch"))
                continue
            vm = bus[check_buses, ac.VM]
            if np.any(vm < vmin) or np.any(vm > vmax):
                fails.append((t, l, "voltage"))
                continue
            if np.any(gen[:, ac.PG] > gen[:, ac.PMAX] + 1e-3) or \
               np.any(gen[:, ac.PG] < gen[:, ac.PMIN] - 1e-3):
                fails.append((t, l, "gen"))
                continue
            ok += 1
    return ok / max(total, 1), fails


def voltage_margin(case_base, scen, pg, wind, pv, pdc, ac_cfg, lam_max=3.0, step=0.02):
    T = int(scen["T"])
    margins = []
    for t in range(T):
        base = ac._build_case(case_base, scen, t, pg, wind, pv, pdc, ac_cfg)
        pd0 = base["bus"][:, ac.PD].copy()
        qd0 = base["bus"][:, ac.QD].copy()
        last_ok = 1.0
        lam = 1.0 + step
        while lam <= lam_max + 1e-9:
            case = copy.deepcopy(base)
            case["bus"][:, ac.PD] = pd0 * lam
            case["bus"][:, ac.QD] = qd0 * lam
            try:
                res = ac._pf(case)
                ok = res[0]["success"]
            except Exception:
                ok = False
            if ok:
                last_ok = lam
                lam += step
            else:
                break
        margins.append(last_ok - 1.0)
    return margins


def overvoltage(case_base, scen, pg, wind, pv, pdc, ac_cfg):
    T = int(scen["T"])
    vmax = float(ac_cfg["vmax"])
    n_bus_hours = 0
    max_v = 0.0
    for t in range(T):
        case = ac._build_case(case_base, scen, t, pg, wind, pv, pdc, ac_cfg)
        try:
            res = ac._pf(case)
        except Exception:
            continue
        if not res[0]["success"]:
            continue
        vm = res[0]["bus"][:, ac.VM]
        n_bus_hours += int(np.sum(vm > vmax + 1e-4))
        max_v = max(max_v, float(vm.max()))
    return n_bus_hours, max_v


def main():
    import build_inputs, common, experiment
    cfg = build_inputs.load_config()
    scen = common.load_json(common.path("data", "processed", "scenario_main.json"))
    case_base = experiment._case_from_scen(scen)
    rate = np.asarray(scen["rate"], dtype=float)
    ac_cfg = cfg["ac_check"]
    rows = []
    for tag in ("A", "B", "C"):
        pg, wind, pv, pdc = _load_dispatch(tag)
        n1, fails = n1_pass(case_base, scen, pg, wind, pv, pdc, ac_cfg, rate)
        marg = voltage_margin(case_base, scen, pg, wind, pv, pdc, ac_cfg)
        ov, maxv = overvoltage(case_base, scen, pg, wind, pv, pdc, ac_cfg)
        rows.append(dict(strategy=tag, n1_pass_rate=n1, n1_fails=len(fails),
                         voltage_margin_min=min(marg), voltage_margin_mean=float(np.mean(marg)),
                         overvoltage_bus_hours=ov, max_voltage=maxv))
        print(tag, "N-1 %.3f  Vmargin min %.3f  overV %d" % (n1, min(marg), ov))
    pd.DataFrame(rows).to_csv("results/safety_summary.csv", index=False, encoding="utf-8-sig")
    print("[done] results/safety_summary.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
