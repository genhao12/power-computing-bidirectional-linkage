# -*- coding: utf-8 -*-
"""把 600 个 Alibaba 任务映射到 IEEE 118 的 6 个站点，并缩放到 8% 系统电量。"""
import json
import os

import pandas as pd

import common

KAPPA = 0.00075
TOTAL_LOAD_MW = 4242.0
TARGET_SHARE = 0.04
N_SITE = 6


def main():
    src = common.path("data", "processed", "tasks.csv")
    df = pd.read_csv(src)
    target_energy = TARGET_SHARE * TOTAL_LOAD_MW * 24.0
    target_gpuh = target_energy / KAPPA
    scale = target_gpuh / float(df["demand_gpuh"].sum())

    df["demand_gpuh"] = df["demand_gpuh"] * scale
    df["origin_site"] = [(int(o) * 2 + (i % 2)) % N_SITE
                         for i, o in enumerate(df["origin_site"])]

    out_csv = common.path("data", "processed", "tasks118.csv")
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    meta = common.load_json(common.path("data", "processed", "tasks_meta.json"))
    meta.update(dict(
        n_tasks=int(len(df)),
        scale=round(scale, 6),
        target_dc_share=TARGET_SHARE,
        target_dc_energy_mwh=round(target_energy, 3),
        realized_dc_energy_mwh=round(float(df["demand_gpuh"].sum()) * KAPPA, 3),
        n_site=N_SITE,
        source="tasks.csv 按 IEEE 118 系统电量 8% 重新缩放，origin_site 0-2 -> 0-5",
    ))
    out_meta = common.path("data", "processed", "tasks118_meta.json")
    common.dump_json(meta, out_meta)
    print("[tasks118] scale=%.6f  demand=%.1f GPU·h  energy=%.1f MWh"
          % (scale, df["demand_gpuh"].sum(), df["demand_gpuh"].sum() * KAPPA))
    print("[tasks118] ->", common.relpath(out_csv), common.relpath(out_meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
