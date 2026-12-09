# -*- coding: utf-8 -*-
"""生成可读的交付文档：公开数据清单与首轮结果表。

用法:
    python code/gen_docs.py
输出:
    docs/data_manifest.md
    docs/round1_results.md
"""
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common


def data_manifest():
    m = common.load_json(common.path("data", "manifest.json"))
    lines = ["# 公开数据清单", "",
             "由 code/download_data.py 自动生成 data/manifest.json，本文件是同一清单的可读版本。",
             "所有条目都记录了发布方、下载入口、版本/提交号、许可证、字节数、SHA256 与用途。", "",
             "| 键 | 状态 | 发布方 | 版本 | 许可证 | 大小 | SHA256(前16) | 用途 |",
             "|---|---|---|---|---|---|---|---|"]
    for k in sorted(m):
        e = m[k]
        size = e.get("bytes") or 0
        size_s = "%.1f MB" % (size / 1e6) if size > 1e5 else "%d B" % size
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            k, e.get("status"), (e.get("publisher") or "")[:40], (e.get("version") or "")[:60],
            (e.get("license") or "")[:50], size_s, (e.get("sha256") or "")[:16],
            (e.get("role") or "")[:40]))
    lines += ["", "## 逐项说明", ""]
    for k in sorted(m):
        e = m[k]
        lines += ["### %s" % k, "",
                  "- 下载入口：%s" % e.get("url"),
                  "- 本地路径：%s" % e.get("dest"),
                  "- 版本：%s" % e.get("version"),
                  "- 许可证：%s" % e.get("license"),
                  "- 字段：%s" % e.get("fields"),
                  "- 单位：%s" % e.get("units"),
                  "- 时区：%s" % e.get("timezone"),
                  "- 用途：%s" % e.get("role"),
                  "- 备注：%s" % (e.get("notes") or "-"), ""]
    os.makedirs(common.path("docs"), exist_ok=True)
    p = common.path("docs", "data_manifest.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return p


def round1_results(rundir=None):
    rundir = rundir or common.path("results", "run_round1c")
    s = common.load_json(os.path.join(rundir, "summary.json"))
    lines = ["# 首轮六组结果（自动生成）", "",
             "- 运行目录：%s" % common.relpath(rundir),
             "- 生成时间：%s" % s["meta"]["created"],
             "- 配置哈希：%s" % s["meta"]["config_sha256"], "",
             "## 逐组指标", "",
             "| 工况 | 策略 | 状态 | 交流合格 | 轮数 | 弃电 MWh | 弃电率 | 成本 | 排放 tCO2 | 按期完成率 | 最大负载率 | 最小/最大负荷母线电压 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for g in s["groups"]:
        lines.append("| %s | %s | %s | %s | %s | %.4f | %.2f%% | %.1f | %.2f | %.4f | %.5f | %.4f / %.4f |" % (
            g["scenario"], g["strategy"], g["status"], g["ac_pass"], g["rounds"],
            g["curtail_mwh"] or 0, 100 * (g["curtail_rate"] or 0), g["cost"] or 0,
            g["emissions_tco2"] or 0, g["task_completion_rate"] or 0, g["ac_max_loading"] or 0,
            g["ac_min_loadbus_vm"] or 0, g["ac_max_loadbus_vm"] or 0))
    lines += ["", "## 配对", "",
              "| 工况 | A 弃电 | B 弃电 | C 弃电 | A-B | B-C | 线性候选 A/B/C | 成本上限 | 排放上限 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for p in s["pairs"]:
        c = p["caps"]
        lines.append("| %s | %.4f | %.4f | %.4f | %.4f | %.4f | %.4f / %.4f / %.4f | %.1f | %.2f |" % (
            p["scenario"], p["A_curtail"], p["B_curtail"], p["C_curtail"],
            p["A_minus_B_MWh"], p["B_minus_C_MWh"],
            p["A_candidate"] or 0, p["B_candidate"] or 0, p["C_candidate"] or 0,
            c["cost"] or 0, c["emissions"] or 0))
    lines += ["", "说明：线性候选值为未做交流校核的线性模型解，仅用于诊断模型偏差，不参与比较。", ""]
    p = common.path("docs", "round1_results.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return p


if __name__ == "__main__":
    print(data_manifest())
    print(round1_results())
