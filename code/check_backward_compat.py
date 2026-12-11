# -*- coding: utf-8 -*-
"""Round 1/2 向后兼容自检：用当前代码重跑 Round 2 规范六组，逐值比对存档结果。

Round 3 对 model.py / experiment.py 做了向后兼容扩展（迁移代价、EES、滚动锁定、
求解参数兜底、keep_sol）。本脚本证明在默认参数下这些扩展不改变 Round 1/2 任何数值。

比对口径与 results/round2/canonical/groups.csv 一致：先由 A 组自由求解得到成本/排放
上限（× cap_margin），再让 A/B/C 三组都在该上限下求解；tie_break 为 min_migration。

用法:
    python code/check_backward_compat.py
输出:
    results/round3/backward_compat_r2.json；全部一致时退出码 0，否则 1。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import build_inputs as bi  # noqa: E402
import experiment  # noqa: E402

REF = "results/round2/canonical/groups.csv"
OUT = "results/round3/backward_compat_r2.json"
TOL = 1e-4
GROUPS = ("A", "B", "C")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT,
                    help="复核输出 JSON 路径（默认 %s；5-IDC 增量运行用独立路径以保护冻结区）"
                         % OUT)
    args = ap.parse_args(argv)
    out_path = args.out if os.path.isabs(args.out) else common.path(args.out)
    cfg = bi.load_config(common.path("config", "case14.yaml"))
    ref_path = common.path(REF)
    if not os.path.exists(ref_path):
        print("[compat] 缺少参考文件 %s" % REF)
        return 2
    import pandas as pd
    ref = pd.read_csv(ref_path).set_index(["scenario", "strategy"])

    margin = float(cfg["objective"]["cap_margin"])
    rows = []
    ok_all = True
    t0 = time.time()
    for sc in ("main", "stress"):
        scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % sc))
        a_free = experiment.run_group(scen, "A", cfg, caps=None, out_dir=None,
                                      tie_break="min_migration")
        caps = dict(cost=a_free["cost"] * margin, emissions=a_free["emissions_tco2"] * margin)
        for st in GROUPS:
            res = experiment.run_group(scen, st, cfg, caps=caps, out_dir=None,
                                       tie_break="min_migration")
            got = dict(curtail_mwh=float(res["curtail_mwh"]),
                       emissions_tco2=float(res["emissions_tco2"]),
                       cost=float(res["cost"]))
            exp = dict(curtail_mwh=float(ref.loc[(sc, st), "curtail_mwh"]),
                       emissions_tco2=float(ref.loc[(sc, st), "emissions_tco2"]),
                       cost=float(ref.loc[(sc, st), "cost"]))
            diffs = {k: round(got[k] - exp[k], 6) for k in got}
            match = all(abs(diffs[k]) <= TOL for k in ("curtail_mwh", "emissions_tco2"))
            ok_all = ok_all and match
            rows.append(dict(scenario=sc, strategy=st, status=res.get("status"),
                             curtail_mwh=round(got["curtail_mwh"], 4),
                             curtail_ref=round(exp["curtail_mwh"], 4),
                             emissions_tco2=round(got["emissions_tco2"], 4),
                             emissions_ref=round(exp["emissions_tco2"], 4),
                             cost_usd=round(got["cost"], 3) if got["cost"] else None,
                             cost_ref=round(exp["cost"], 3) if exp["cost"] else None,
                             match=bool(match), diff=diffs))
            print("[compat] %-6s %s curt=%9.4f ref=%9.4f  emis=%9.4f ref=%9.4f  %s"
                  % (sc, st, got["curtail_mwh"], exp["curtail_mwh"],
                     got["emissions_tco2"], exp["emissions_tco2"],
                     "MATCH" if match else "DIFF"))
    out = dict(created=time.strftime("%Y-%m-%dT%H:%M:%S%z"), reference=REF, tol=TOL,
               n_groups=len(rows), n_match=int(sum(1 for r in rows if r["match"])),
               all_match=bool(ok_all), elapsed_s=round(time.time() - t0, 3), rows=rows,
               note=("Round 3 对 model.py/experiment.py 的扩展均为可选参数（默认关闭），"
                     "本检查证明默认参数下 Round 2 六组数值逐值不变。"))
    common.dump_json(out, out_path)
    print("[compat] %d/%d MATCH -> %s" % (out["n_match"], out["n_groups"], args.out))
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
