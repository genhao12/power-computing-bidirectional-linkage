# -*- coding: utf-8 -*-
"""复跑检查：从冻结配置重跑一组，比较输入哈希、求解状态与指标差值。

用法:
    python code/rerun_check.py --ref results/run_round1c --scenario main --strategy B
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_inputs
import common
import experiment


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True, help="参考运行目录（含 <工况>_<策略>_result.json）")
    ap.add_argument("--scenario", default="main")
    ap.add_argument("--strategy", default="B")
    ap.add_argument("--outdir", default=None)
    args = ap.parse_args()

    refdir = args.ref if os.path.isabs(args.ref) else common.path(args.ref)
    outdir = args.outdir or common.path("results", "rerun_check")
    common.ensure_dir(outdir)
    cfg = build_inputs.load_config()
    scen = common.load_json(common.path("data", "processed", "scenario_%s.json" % args.scenario))
    ref = common.load_json(os.path.join(refdir, "%s_%s_result.json" % (args.scenario, args.strategy)))

    caps = ref.get("caps")
    res = experiment.run_group(scen, args.strategy, cfg, caps=caps, run_id="rerun", out_dir=outdir)

    fp_now = common.load_json(common.path("data", "processed", "input_fingerprint.json"))
    fp_ref = common.load_json(os.path.join(refdir, "run_meta.json")).get("input_fingerprint", {})

    def cmp(key):
        a, b = ref.get(key), res.get(key)
        if a is None or b is None:
            return dict(ref=a, rerun=b, diff=None)
        return dict(ref=a, rerun=b, diff=float(b) - float(a))

    report = dict(
        scenario=args.scenario, strategy=args.strategy, ref_dir=common.relpath(refdir),
        input_fingerprint_match=bool(fp_now == fp_ref),
        status=dict(ref=ref.get("status"), rerun=res.get("status")),
        metrics=dict(curtail_mwh=cmp("curtail_mwh"), cost=cmp("cost"),
                     emissions_tco2=cmp("emissions_tco2"), n_rounds=cmp("n_rounds")),
        ac_ok=dict(ref=ref.get("ac_ok"), rerun=res.get("ac_ok")),
    )
    report["passed"] = bool(report["input_fingerprint_match"]
                            and report["status"]["ref"] == report["status"]["rerun"]
                            and abs(report["metrics"]["curtail_mwh"]["diff"] or 0.0) < 1e-3)
    common.dump_json(report, os.path.join(outdir, "rerun_report.json"))
    print("输入指纹一致 :", report["input_fingerprint_match"])
    print("状态          : ref=%s rerun=%s" % (report["status"]["ref"], report["status"]["rerun"]))
    for k, v in report["metrics"].items():
        print("  %-14s ref=%-18s rerun=%-18s diff=%s" % (k, v["ref"], v["rerun"], v["diff"]))
    print("复跑通过      :", report["passed"])
    print("[rerun] -> %s" % common.relpath(os.path.join(outdir, "rerun_report.json")))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
