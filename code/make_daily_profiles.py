# -*- coding: utf-8 -*-
"""把 RTS-GMLC 风光序列展开成全年逐日小时容量因子表（供留出验证使用）。"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd
import common, profiles

def main():
    pv = pd.read_csv(common.path("data", "raw", "rts_gmlc", "PV", "REAL_TIME_pv.csv"))
    wind = pd.read_csv(common.path("data", "raw", "rts_gmlc", "WIND", "REAL_TIME_wind.csv"))
    pv_cols = [c for c in pv.columns if c not in ("Year", "Month", "Day", "Period") and pv[c].max() >= 1.0]
    wind_cols = [c for c in wind.columns if c not in ("Year", "Month", "Day", "Period") and wind[c].max() >= 1.0]
    pv_h = profiles._hourly_cf(pv, pv_cols).rename(columns={"cf": "pv_cf"})
    wind_h = profiles._hourly_cf(wind, wind_cols).rename(columns={"cf": "wind_cf"})
    m = pv_h.merge(wind_h, on=["date", "hour"], how="inner").sort_values(["date", "hour"])
    out = common.path("data", "processed", "re_profiles_daily.csv")
    m.to_csv(out, index=False)
    print("days", m["date"].nunique(), "rows", len(m), "->", common.relpath(out))

if __name__ == "__main__":
    main()
