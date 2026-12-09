# -*- coding: utf-8 -*-
"""ERA5 下载流水线（CDS 新版 API）。

用法:
    python code/era5_download.py --check                 # 检查凭据/配置，不发请求
    python code/era5_download.py --dry-run --test        # 只打印请求，不下载
    python code/era5_download.py --test                  # 1 天 4 变量，验证许可
    python code/era5_download.py --year 2024             # 全年，按月下载
    python code/era5_download.py --year 2024 --month 3   # 单月

前置:
    1) 注册 https://cds.climate.copernicus.eu
    2) 在数据集页接受 ERA5 licence:
       https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download#manage-licences
    3) %USERPROFILE%\\.cdsapirc 写入 url + key（新版 key 为个人访问令牌）

输出:
    data/raw/era5/era5_<year><month>_<area_tag>.nc
"""
import argparse
import calendar
import io
import os
import sys
import time

import yaml

VARIABLES = [
    "100m_u_component_of_wind",
    "100m_v_component_of_wind",
    "surface_solar_radiation_downwards",  # ssrd, J/m^2 accumulated
    "2m_temperature",
]

DEFAULT_AREA = [42.0, 114.0, 40.0, 116.0]   # N, W, S, E —— 张北附近
DEFAULT_YEAR = 2024
OUT_DIR = os.path.join("data", "raw", "era5")
CONFIG = os.path.join("config", "era5.yaml")


def load_cfg(path=CONFIG):
    cfg = dict(area=DEFAULT_AREA, year=DEFAULT_YEAR, variables=VARIABLES,
               out_dir=OUT_DIR)
    if os.path.exists(path):
        with io.open(path, "r", encoding="utf-8") as f:
            cfg.update(yaml.safe_load(f) or {})
    return cfg


def check_credentials():
    p = os.path.join(os.path.expanduser("~"), ".cdsapirc")
    if not os.path.exists(p):
        print("[ERR] 未找到 %s；请按 README 配置 CDS API token" % p)
        return False
    txt = io.open(p, encoding="utf-8").read()
    url = key = None
    for line in txt.splitlines():
        if line.startswith("url:"):
            url = line.split(":", 1)[1].strip()
        elif line.startswith("key:"):
            key = line.split(":", 1)[1].strip()
    if not url or not key:
        print("[ERR] .cdsapirc 缺少 url 或 key")
        return False
    masked = key[:6] + "..." + key[-4:] if len(key) > 12 else "***"
    print("[OK] .cdsapirc: url=%s key=%s" % (url, masked))
    if url.rstrip("/").endswith("/api/v2"):
        print("[WARN] 旧版 /api/v2 已停用，请改为 https://cds.climate.copernicus.eu/api")
    return True


def area_tag(area):
    return "%g_%g_%g_%g" % tuple(area)


def build_request(year, month, days, area, variables):
    return {
        "product_type": ["reanalysis"],
        "variable": list(variables),
        "year": ["%04d" % year],
        "month": ["%02d" % month],
        "day": ["%02d" % d for d in days],
        "time": ["%02d:00" % h for h in range(24)],
        "area": [float(x) for x in area],
        "data_format": "netcdf",
        "download_format": "unarchived",
    }


def retrieve(year, month, days, area, variables, out_dir, dry_run=False, max_retries=6):
    target = os.path.join(out_dir, "era5_%04d%02d_%s.nc" % (year, month, area_tag(area)))
    req = build_request(year, month, days, area, variables)
    print("[REQ] %s -> %s | %d days x 24 h x %d vars" % (
        "%04d-%02d" % (year, month), target, len(days), len(variables)))
    if dry_run:
        for k, v in req.items():
            print("      %-12s %s" % (k, v))
        return target
    if os.path.exists(target) and os.path.getsize(target) > 0:
        print("[SKIP] 已存在 %s" % target)
        return target
    os.makedirs(out_dir, exist_ok=True)
    import cdsapi
    client = cdsapi.Client()
    last_exc = None
    for attempt in range(1, max_retries + 1):
        t0 = time.time()
        try:
            client.retrieve("reanalysis-era5-single-levels", req, target)
            print("[OK] %.1f s, %.1f MB" % (time.time() - t0,
                                            os.path.getsize(target) / 1e6))
            return target
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            low = msg.lower()
            if "licence" in low or "licenses" in low:
                print("\n[BLOCKED] 尚未接受 ERA5 许可。请登录后打开：")
                print("  https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download#manage-licences")
                print("接受后重跑本命令。")
                raise SystemExit(2)
            if ("queued requests" in low or "too many requests" in low
                    or "429" in msg or "503" in msg):
                wait = min(900, 60 * (2 ** (attempt - 1)))
                print("[BUSY] CDS 队列已满（第 %d/%d 次）：%s"
                      % (attempt, max_retries, msg.splitlines()[0][:120]))
                print("       %d s 后重试；请确认没有另一个程序在用同一账号提交。" % wait)
                time.sleep(wait)
                last_exc = exc
                continue
            raise
    print("[FAIL] 重试 %d 次仍失败：%s" % (max_retries, str(last_exc)[:200]))
    raise SystemExit(3)


def main():
    cfg = load_cfg()
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true", help="1 天（2024-01-01 00:00）")
    ap.add_argument("--year", type=int, default=cfg["year"])
    ap.add_argument("--month", type=int, default=None)
    ap.add_argument("--area", default=None, help="N,W,S,E，默认取自 config/era5.yaml")
    ap.add_argument("--outdir", default=cfg["out_dir"])
    args = ap.parse_args()

    if args.check:
        return 0 if check_credentials() else 1

    area = [float(x) for x in args.area.split(",")] if args.area else cfg["area"]
    variables = cfg["variables"]
    out_dir = args.outdir

    if args.test:
        return 0 if retrieve(args.year, 1, [1], area, variables, out_dir,
                             dry_run=args.dry_run) else 1

    months = [args.month] if args.month else list(range(1, 13))
    for m in months:
        days = list(range(1, calendar.monthrange(args.year, m)[1] + 1))
        retrieve(args.year, m, days, area, variables, out_dir, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
