# -*- coding: utf-8 -*-
"""Alibaba GPU v2020 轨迹 -> 可迁移批任务表。

口径（方案第 2.1 节 / 任务书第 2 节）：
    * 需求按 GPU·h 计量：E_j = inst_num × plan_gpu/100 × 执行时长(h) × 机队缩放 S
      （plan_gpu 为每实例申请的 GPU 百分比，100 表示整卡）
    * 释放时点 = 任务实际启动时刻；固定窗口 [启动, 启动+向上取整时长]（A 组用）
    * 截止时点 = 释放 + 向上取整时长 + 统一等待裕度（默认 4 h）
    * 全时窗内必须完成；跨越窗口基准日之外的任务剔除
    * 站点归属：实例表 machine 的 md5 对站点数取模；缺失时退化为任务标识取模
校验项（任务书要求）：关联键、重复记录、GPU 申请量单位。
"""
import hashlib
import math

import numpy as np
import pandas as pd

import common

JOB_COLS = ["job_name", "inst_id", "user", "status", "start_time", "end_time"]
TASK_COLS = ["job_name", "task_name", "inst_num", "status", "start_time", "end_time",
             "plan_cpu", "plan_mem", "plan_gpu", "gpu_type"]
INST_COLS = ["job_name", "task_name", "inst_name", "worker_name", "inst_id",
             "status", "start_time", "end_time", "machine"]


def _site_of_machine(machine, n_site):
    h = hashlib.md5(str(machine).encode("utf-8")).hexdigest()
    return int(h[:8], 16) % n_site


def load_tables(raw_dir):
    job = pd.read_csv(common.path(raw_dir, "pai_job_table.csv"), names=JOB_COLS)
    task = pd.read_csv(common.path(raw_dir, "pai_task_table.csv"), names=TASK_COLS)
    return job, task


def eligible_tasks(task, min_gpu_pct=10.0, max_inst=32, min_dur=300.0, max_dur=21600.0):
    """按公开可核验的规则筛出批任务候选，并统计筛选影响。"""
    n0 = len(task)
    d = (task["end_time"] - task["start_time"])
    stats = dict(total=n0)

    m = task["status"].eq("Terminated")
    stats["status_terminated"] = int(m.sum())
    m &= task["plan_gpu"].notna() & (task["plan_gpu"] >= min_gpu_pct)
    stats["plan_gpu>=%.0f" % min_gpu_pct] = int(m.sum())
    m &= task["inst_num"].between(1, max_inst)
    stats["inst_num<=%d" % max_inst] = int(m.sum())
    m &= d.between(min_dur, max_dur)
    stats["duration_%d-%ds" % (min_dur, max_dur)] = int(m.sum())
    m &= task["start_time"].notna() & task["end_time"].notna()
    stats["valid_times"] = int(m.sum())

    sel = task[m].copy()
    sel["duration_s"] = (sel["end_time"] - sel["start_time"]).astype(float)
    sel["duration_h"] = sel["duration_s"] / 3600.0
    sel["dur_slots"] = np.ceil(sel["duration_h"]).astype(int).clip(1, 24)
    sel["gpuh"] = sel["inst_num"] * sel["plan_gpu"] / 100.0 * sel["duration_h"]
    stats["duplicated_keys"] = int(sel.duplicated(["job_name", "task_name"]).sum())
    stats["gpu_pct_unit_note"] = ("plan_gpu 为每实例 GPU 百分比(0-100)，"
                                  "unique=%d, min=%.0f, max=%.0f"
                                  % (sel["plan_gpu"].nunique(), sel["plan_gpu"].min(), sel["plan_gpu"].max()))
    return sel, stats


def choose_window(sel, horizon_h=24, target_tasks=None, offset_h=12):
    """在轨迹时间轴上按"当地 offset_h 时起算的 24 小时窗口"扫描。

    起点偏移的意义：公开轨迹的时间戳已脱敏，但保留了当地时刻。生产集群的 GPU
    批作业集中在白天提交，若以午夜为界，模型日的后半天没有任务可达。把窗口起点
    平移到当地 12:00，任务释放时刻覆盖 0-23 时隙，日晚间与次日凌晨都可由延期任务
    到达；风光序列按同一当地时刻对齐（见 build_inputs.build_re）。
    """
    t_min = float(sel["start_time"].min())
    t_max = float(sel["start_time"].max())
    day0 = int(math.floor(t_min / 86400.0))
    day1 = int(math.floor(t_max / 86400.0))
    rows = []
    for d in range(day0, day1 + 1):
        w0 = d * 86400.0 + offset_h * 3600.0
        w1 = w0 + horizon_h * 3600.0
        k = int(((sel["start_time"] >= w0) & (sel["start_time"] < w1)).sum())
        rows.append((d, w0, k))
    counts = sorted(r[2] for r in rows)
    med = counts[len(counts) // 2]
    if target_tasks is None:
        # 取任务量中等的"代表性日"，避免落入轨迹数据空洞
        target_tasks = float(med)
    rows.sort(key=lambda r: abs(r[2] - target_tasks))
    best = rows[0]
    return dict(day_index=best[0], window_start_s=best[1], window_offset_h=offset_h,
                n_eligible=int(best[2]), target_count=float(target_tasks), n_days_scanned=len(rows),
                counts_summary=dict(min=int(min(r[2] for r in rows)),
                                    median=int(sorted(r[2] for r in rows)[len(rows) // 2]),
                                    max=int(max(r[2] for r in rows))))


def window_counts(sel, horizon_h=24, offset_h=12):
    """返回每个自然日窗口（当地 offset_h 时起算）内的合格任务数。"""
    t_min = float(sel["start_time"].min())
    t_max = float(sel["start_time"].max())
    day0 = int(math.floor(t_min / 86400.0))
    day1 = int(math.floor(t_max / 86400.0))
    out = []
    for d in range(day0, day1 + 1):
        w0 = d * 86400.0 + offset_h * 3600.0
        w1 = w0 + horizon_h * 3600.0
        k = int(((sel["start_time"] >= w0) & (sel["start_time"] < w1)).sum())
        out.append(dict(day_index=d, window_start_s=w0, count=k))
    return out


def machine_lookup(inst_csv, keys, chunk=2_000_000):
    """分块扫描实例表，取每个 (job,task) 的首条机器号，避免整表入内存。"""
    keyset = set(keys)
    jobset = {k[0] for k in keyset}
    found = {}
    for chunk_df in pd.read_csv(inst_csv, names=INST_COLS, usecols=[0, 1, 8],
                                chunksize=chunk, dtype=str):
        sub = chunk_df[chunk_df["job_name"].isin(jobset)]
        for job, tname, mach in zip(sub["job_name"], sub["task_name"], sub["machine"]):
            k = (job, tname)
            if k in keyset and k not in found and isinstance(mach, str):
                found[k] = mach
        if len(found) >= len(keyset):
            break
    return found


def window_tasks(sel, window_start_s, n_tasks=0, seed=42, horizon_h=24, wait_margin_h=8):
    """从合格任务集中切出某个 24 小时窗口的任务，并生成释放/截止/固定窗口时隙。"""
    w0 = float(window_start_s)
    w1 = w0 + horizon_h * 3600.0
    in_w = sel[(sel["start_time"] >= w0) & (sel["start_time"] < w1)].copy()
    in_w["release_slot"] = np.floor((in_w["start_time"] - w0) / 3600.0).astype(int)
    in_w = in_w[(in_w["release_slot"] + in_w["dur_slots"]) <= horizon_h]
    in_w = in_w.sort_values(["start_time", "job_name", "task_name"]).reset_index(drop=True)
    if n_tasks and len(in_w) > n_tasks:
        rng = np.random.RandomState(seed)
        pick = np.sort(rng.choice(len(in_w), size=n_tasks, replace=False))
        in_w = in_w.iloc[pick].reset_index(drop=True)
    in_w["deadline_slot"] = np.minimum(
        horizon_h - 1,
        in_w["release_slot"] + in_w["dur_slots"] + int(wait_margin_h))
    in_w["fixed_start_slot"] = in_w["release_slot"]
    in_w["fixed_end_slot"] = np.minimum(horizon_h - 1, in_w["release_slot"] + in_w["dur_slots"] - 1)
    return in_w


def build_tasks(raw_extract_dir, window_start_s, n_tasks=0, seed=42, n_site=3,
                wait_margin_h=8, horizon_h=24, kappa_mwh_per_gpuh=0.00075,
                target_dc_energy_share=0.08, system_load_mw=259.0, inst_csv=None,
                machine_map=None, sel=None):
    if sel is None:
        task = pd.read_csv(common.path(raw_extract_dir, "pai_task_table.csv"), names=TASK_COLS)
        sel, stats = eligible_tasks(task)
    else:
        stats = dict(total=int(len(sel)))
    in_w = window_tasks(sel, window_start_s, n_tasks=n_tasks, seed=seed,
                        horizon_h=horizon_h, wait_margin_h=wait_margin_h)
    stats["in_window"] = int(len(in_w))

    # 站点归属
    keys = list(zip(in_w["job_name"], in_w["task_name"]))
    if machine_map is not None:
        mach = {k: machine_map[k] for k in keys if k in machine_map}
    else:
        mach = machine_lookup(inst_csv, keys) if inst_csv else {}
    sites, sources = [], []
    for job, tname in keys:
        m = mach.get((job, tname))
        if m:
            sites.append(_site_of_machine(m, n_site))
            sources.append("instance.machine")
        else:
            sites.append(_site_of_machine("%s|%s" % (job, tname), n_site))
            sources.append("hash_fallback")
    in_w["origin_site"] = sites
    in_w["site_source"] = sources

    w0 = float(window_start_s)
    # 机队缩放：使窗口内数据中心用电占系统用电的 target 份额
    trace_energy = float((in_w["gpuh"] * kappa_mwh_per_gpuh).sum())
    system_energy = system_load_mw * horizon_h
    target_energy = target_dc_energy_share * system_energy
    scale = target_energy / trace_energy
    in_w["demand_gpuh"] = in_w["gpuh"] * scale

    meta = dict(
        n_tasks=int(len(in_w)), seed=seed, wait_margin_h=wait_margin_h,
        horizon_h=horizon_h, window_start_s=w0,
        window_start_human="epoch+%d s (轨迹时间已脱敏，仅保留时刻与星期)" % int(w0),
        kappa_mwh_per_gpuh=kappa_mwh_per_gpuh,
        target_dc_energy_share=target_dc_energy_share,
        system_load_mw=system_load_mw, system_energy_mwh=system_energy,
        trace_energy_mwh=round(trace_energy, 6),
        scale_factor=round(float(scale), 6),
        realized_dc_energy_mwh=round(float(in_w["demand_gpuh"].sum() * kappa_mwh_per_gpuh), 3),
        realized_share=round(float(in_w["demand_gpuh"].sum() * kappa_mwh_per_gpuh / system_energy), 4),
        site_source_counts=in_w["site_source"].value_counts().to_dict(),
        filters=stats,
        note=("demand_gpuh 为机队口径的 GPU·h；scale 表示被采样轨迹对整体机队的代表倍数，"
              "站点容量按同一倍数核定"),
    )
    cols = ["job_name", "task_name", "inst_num", "plan_gpu", "gpu_type", "start_time", "end_time",
            "duration_h", "dur_slots", "release_slot", "deadline_slot", "fixed_start_slot",
            "fixed_end_slot", "origin_site", "site_source", "gpuh", "demand_gpuh"]
    return in_w[cols].reset_index(drop=True), meta


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample-tasks", type=int, default=600)
    ap.add_argument("--window-offset-h", type=int, default=12)
    ap.add_argument("--wait-margin-h", type=float, default=8)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--share", type=float, default=0.08)
    ap.add_argument("--kappa", type=float, default=0.00075)
    args = ap.parse_args()

    ext = "data/raw/alibaba/extracted"
    task = pd.read_csv(common.path(ext, "pai_task_table.csv"), names=TASK_COLS)
    sel, stats = eligible_tasks(task)
    win = choose_window(sel, offset_h=args.window_offset_h)
    print("[win] 第 %d 个自然日, 候选任务 %d 个" % (win["day_index"], win["n_eligible"]))

    df, meta = build_tasks(ext, win["window_start_s"], n_tasks=int(args.sample_tasks),
                           seed=args.seed, wait_margin_h=args.wait_margin_h,
                           kappa_mwh_per_gpuh=args.kappa,
                           target_dc_energy_share=args.share,
                           inst_csv=common.path(ext, "pai_instance_table.csv"))
    meta["window"] = win
    df.to_csv(common.path("data", "processed", "tasks.csv"), index=False)
    common.dump_json(meta, common.path("data", "processed", "tasks_meta.json"))
    print("[tasks] %d 个任务, 需求 %.1f GPU·h, 数据中心电量 %.1f MWh (占系统 %.2f%%)"
          % (meta["n_tasks"], df["demand_gpuh"].sum(), meta["realized_dc_energy_mwh"],
             100 * meta["realized_share"]))
    print("[tasks] 站点分布:", df.groupby("origin_site")["demand_gpuh"].sum().round(1).to_dict())
    print("[tasks] 站点来源:", meta["site_source_counts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
