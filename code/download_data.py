# -*- coding: utf-8 -*-
"""公开数据下载与来源登记。

用法:
    python code/download_data.py            # 下载全部（已存在且校验通过则跳过）
    python code/download_data.py --only matpower,alibaba_task
    python code/download_data.py --list

输出:
    data/raw/...             原始文件
    data/manifest.json       来源清单（发布方、URL、版本/提交号、许可证、SHA256、字节数、下载时间）
    data/manifest.csv        同上的表格版

说明:
    * 全部来源均为公开可下载资源；脚本不处理任何账号凭据。
    * ERA5 需要 CDS 账号（cdsapi .cdsapirc），本脚本只登记其入口与阻塞状态，
      不发起下载；14 节点首轮的风光输入见 build_inputs.py 的替代来源说明。
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
MANIFEST_JSON = os.path.join(ROOT, "data", "manifest.json")
MANIFEST_CSV = os.path.join(ROOT, "data", "manifest.csv")

UA = {"User-Agent": "Mozilla/5.0 (research-data-fetch; contact: local)"}

# ---------------------------------------------------------------- 来源登记
SOURCES = [
    dict(
        key="matpower_case14",
        url="https://raw.githubusercontent.com/MATPOWER/matpower/master/data/case14.m",
        dest="matpower/case14.m",
        publisher="MATPOWER (Cornell University)",
        license="BSD-3-Clause",
        license_url="https://github.com/MATPOWER/matpower/blob/master/LICENSE",
        version_kind="git",
        repo="MATPOWER/matpower",
        fields="MATPOWER m-file：baseMVA, bus, gen, branch, gencost",
        units="bus: MW/MVAr/kV/deg；branch: 标幺阻抗、MVA 额定",
        role="IEEE 14 节点网架、基础负荷、机组与成本系数",
        timezone="n/a",
        notes="RATE_A 全为 0，支路限额按方案第 3 节规则由基准潮流标定（见 config/case14.yaml）",
    ),
    dict(
        key="rts_pv_real_time",
        url="https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/RTS_Data/timeseries_data_files/PV/REAL_TIME_pv.csv",
        dest="rts_gmlc/PV/REAL_TIME_pv.csv",
        publisher="GridMod / NREL RTS-GMLC",
        license="未声明（仓库无 LICENSE 文件，README 未提及；使用前需确认）",
        license_url=None,
        version_kind="git",
        repo="GridMod/RTS-GMLC",
        fields="datetime_utc + 各光伏电站 5 分钟可用出力 (MW，按装机容量给出)",
        units="MW；时间为 UTC",
        role="14 节点 PV 可用出力形状（ERA5 不可得时的替代来源，已标注）",
        timezone="UTC",
        notes="替代来源：方案指定 ERA5，但本机无 CDS 凭据；替代口径见 config/assumptions.md",
    ),
    dict(
        key="rts_wind_real_time",
        url="https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/RTS_Data/timeseries_data_files/WIND/REAL_TIME_wind.csv",
        dest="rts_gmlc/WIND/REAL_TIME_wind.csv",
        publisher="GridMod / NREL RTS-GMLC",
        license="未声明（仓库无 LICENSE 文件，README 未提及；使用前需确认）",
        license_url=None,
        version_kind="git",
        repo="GridMod/RTS-GMLC",
        fields="datetime_utc + 各风电场 5 分钟可用出力 (MW)",
        units="MW；时间为 UTC",
        role="14 节点风电可用出力形状（ERA5 不可得时的替代来源，已标注）",
        timezone="UTC",
        notes="同上",
    ),
    dict(
        key="readme_rts_gmlc",
        url="https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/README.md",
        dest="rts_gmlc/README.md",
        publisher="GridMod / NREL RTS-GMLC",
        license="仓库未放置 LICENSE 文件；README 未给出明确许可证，登记为待确认",
        license_url=None,
        version_kind="git",
        repo="GridMod/RTS-GMLC",
        fields="README 全文（含数据说明与引用要求）",
        units="n/a",
        role="来源说明与许可证状态留档",
        timezone="n/a",
        notes="仓库根目录无 LICENSE 文件（已核）；公开发布，仅用于本研究复现",
    ),
    dict(
        key="license_matpower",
        url="https://raw.githubusercontent.com/MATPOWER/matpower/master/LICENSE",
        dest="matpower/LICENSE",
        publisher="MATPOWER",
        license="license text",
        license_url=None,
        version_kind="git",
        repo="MATPOWER/matpower",
        fields="LICENSE 全文",
        units="n/a",
        role="许可证留档",
        timezone="n/a",
        notes="",
    ),
    dict(
        key="alibaba_job",
        url="https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/pai_job_table.tar.gz",
        dest="alibaba/pai_job_table.tar.gz",
        publisher="Alibaba PAI (clusterdata v2020 GPU traces)",
        license="CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE）",
        license_url="https://github.com/alibaba/clusterdata/blob/master/cluster-trace-gpu-v2020/LICENSE",
        version_kind="oss",
        repo="alibaba/clusterdata",
        fields="job_name, user, status, start_time, end_time",
        units="时间戳为秒（相对 2020-07-01 00:00:00）",
        role="作业表：作业标识与起止",
        timezone="CST(UTC+8)",
        notes="Alibaba PAI 2020 年 7-8 月生产集群轨迹",
    ),
    dict(
        key="alibaba_task",
        url="https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/pai_task_table.tar.gz",
        dest="alibaba/pai_task_table.tar.gz",
        publisher="Alibaba PAI (clusterdata v2020 GPU traces)",
        license="CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE）",
        license_url=None,
        version_kind="oss",
        repo="alibaba/clusterdata",
        fields="job_name, task_name, inst_num, plan_cpu, plan_gpu, status",
        units="plan_gpu 为百分比(0-100)，plan_cpu 为百分比(100=1 核)",
        role="任务表：GPU 申请量、实例数",
        timezone="CST(UTC+8)",
        notes="",
    ),
    dict(
        key="alibaba_instance",
        url="https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/pai_instance_table.tar.gz",
        dest="alibaba/pai_instance_table.tar.gz",
        publisher="Alibaba PAI (clusterdata v2020 GPU traces)",
        license="CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE）",
        license_url=None,
        version_kind="oss",
        repo="alibaba/clusterdata",
        fields="job_name, task_name, inst_name, machine, start_time, end_time, status",
        units="时间戳为秒；machine 为机器标识",
        role="实例表：机器归属与实际起止（用于 A 组固定窗口与站点映射）",
        timezone="CST(UTC+8)",
        notes="约 700 MB，下载耗时较长",
    ),
    dict(
        key="license_alibaba_clusterdata",
        url="https://raw.githubusercontent.com/alibaba/clusterdata/master/cluster-trace-gpu-v2020/LICENSE",
        dest="alibaba/LICENSE_clusterdata",
        publisher="alibaba/clusterdata",
        license="license text",
        license_url=None,
        version_kind="git",
        repo="alibaba/clusterdata",
        fields="LICENSE 全文",
        units="n/a",
        role="许可证留档",
        timezone="n/a",
        notes="",
    ),
]

# ERA5 不可下载：只登记，不执行
ERA5_ENTRY = dict(
    key="era5_cds",
    url="https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download",
    dest="era5/ (未下载)",
    publisher="Copernicus CDS (ECMWF)",
    license="Copernicus Licence / ERA5 terms",
    fields="100m u/v wind, surface net solar radiation, 2m temperature",
    units="m/s, J/m2, K",
    role="方案指定的 14 节点小时级风光输入",
    status="blocked: 需要 CDS 账号与 API token（本机无 ~/.cdsapirc，环境变量无 CDSAPI_* 凭据）",
    notes="凭据可用时执行: python code/download_data.py --only era5（本脚本目前只登记入口）",
)


def _sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _resolve_commit(repo, retries=3):
    """记录仓库 master 分支提交号，用于版本固定。"""
    api = "https://api.github.com/repos/%s/commits/master" % repo
    for i in range(retries):
        try:
            req = urllib.request.Request(api, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            return data["sha"], data["commit"]["committer"]["date"]
        except Exception as e:  # noqa: BLE001
            if i == retries - 1:
                return None, "unresolved: %s" % e
            time.sleep(2)


def _download(url, dest, retries=4):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as fh:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                t0 = time.time()
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    fh.write(b)
                    done += len(b)
                    if total and done % (64 << 20) < (1 << 20):
                        print("      %5.1f%%  %6.1f MB  %5.1f MB/s" % (
                            100.0 * done / total, done / 1e6,
                            done / 1e6 / max(time.time() - t0, 1e-6)), flush=True)
            os.replace(tmp, dest)
            return True
        except Exception as e:  # noqa: BLE001
            print("      attempt %d failed: %s" % (attempt, e), flush=True)
            time.sleep(3 * attempt)
    if os.path.exists(tmp):
        os.remove(tmp)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="逗号分隔的 key 子串过滤")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        for s in SOURCES:
            print("%-28s %-10s %s" % (s["key"], s["version_kind"], s["url"]))
        print("%-28s %-10s %s" % (ERA5_ENTRY["key"], "blocked", ERA5_ENTRY["url"]))
        return 0

    wanted = None
    if args.only:
        wanted = [w.strip() for w in args.only.split(",") if w.strip()]

    os.makedirs(RAW, exist_ok=True)
    manifest = {}
    if os.path.exists(MANIFEST_JSON):
        with open(MANIFEST_JSON, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)

    commit_cache = {}
    for s in SOURCES:
        if wanted and not any(w in s["key"] for w in wanted):
            continue
        dest = os.path.join(RAW, s["dest"].replace("/", os.sep))
        version = ""
        if s["version_kind"] == "git" and s.get("repo"):
            if s["repo"] not in commit_cache:
                commit_cache[s["repo"]] = _resolve_commit(s["repo"])
            sha, when = commit_cache[s["repo"]]
            version = "commit %s (%s)" % (sha, when)
        elif s.get("repo"):
            if s["repo"] not in commit_cache:
                commit_cache[s["repo"]] = _resolve_commit(s["repo"])
            sha, when = commit_cache[s["repo"]]
            version = "snapshot of %s @ %s" % (s["repo"], sha)

        if os.path.exists(dest):
            print("[skip] %s 已存在 (%d bytes)" % (s["key"], os.path.getsize(dest)), flush=True)
        else:
            print("[get ] %s -> %s" % (s["key"], dest), flush=True)
            if not _download(s["url"], dest):
                print("[FAIL] %s 下载失败，保留在清单中并标记为失败" % s["key"], flush=True)
                manifest[s["key"]] = dict(key=s["key"], url=s["url"], dest=os.path.relpath(dest, ROOT),
                                          status="download_failed", accessed=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
                continue

        entry = dict(
            key=s["key"], url=s["url"], dest=os.path.relpath(dest, ROOT),
            publisher=s["publisher"], version=version, license=s["license"],
            license_url=s.get("license_url"), fields=s["fields"], units=s["units"],
            role=s["role"], timezone=s["timezone"], notes=s["notes"],
            bytes=os.path.getsize(dest), sha256=_sha256(dest),
            accessed=time.strftime("%Y-%m-%dT%H:%M:%S%z"), status="ok",
        )
        manifest[s["key"]] = entry
        print("        %d bytes  sha256=%s" % (entry["bytes"], entry["sha256"][:16] + "..."), flush=True)

    manifest[ERA5_ENTRY["key"]] = dict(
        key=ERA5_ENTRY["key"], url=ERA5_ENTRY["url"], dest=ERA5_ENTRY["dest"],
        publisher=ERA5_ENTRY["publisher"], version="ERA5 (CDS)",
        license=ERA5_ENTRY["license"], license_url=None,
        fields=ERA5_ENTRY["fields"], units=ERA5_ENTRY["units"],
        role=ERA5_ENTRY["role"], timezone="UTC", bytes=0, sha256="",
        accessed="", status=ERA5_ENTRY["status"], notes=ERA5_ENTRY["notes"],
    )

    # 清理已废弃条目（例如早期登记失败、后被替代的来源）
    keep = {s["key"] for s in SOURCES} | {ERA5_ENTRY["key"]}
    for k in list(manifest.keys()):
        if k not in keep:
            manifest.pop(k)
    with open(MANIFEST_JSON, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2, sort_keys=True)
    with open(MANIFEST_CSV, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["key", "status", "publisher", "url", "version", "license", "bytes", "sha256",
                    "fields", "units", "timezone", "dest", "role", "accessed"])
        for k in sorted(manifest):
            e = manifest[k]
            w.writerow([e.get("key"), e.get("status"), e.get("publisher"), e.get("url"), e.get("version"),
                        e.get("license"), e.get("bytes"), e.get("sha256"), e.get("fields"), e.get("units"),
                        e.get("timezone"), e.get("dest"), e.get("role"), e.get("accessed")])
    print("\n[done] 清单写入 data/manifest.json 与 data/manifest.csv（%d 条）" % len(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
