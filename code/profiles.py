# -*- coding: utf-8 -*-
"""风光可用出力形状：RTS-GMLC 公开 5 分钟时序 -> 小时容量因子。

方案第 3 节对 IEEE 14 节点指定 ERA5；本机无 CDS 凭据（见 data/manifest.json 的
era5_cds 条目），因此首轮以 RTS-GMLC 公开实时出力作为替代来源，逐字段登记：
    * 每列 = 一座电站的 5 分钟可用出力（MW，已按装机给定）
    * 归一化到列最大值得到容量因子 CF，再对同类电站取均值，得到系统级风光 CF
    * 5 分钟 -> 小时：同一小时内 12 个时段取算术平均
校准日规则（运行前冻结）：
    在 3-5 月中，取"日平均 (wind_cf + pv_cf)/2"最接近春季 90 分位的日期。
替代来源与方案口径的差异写入 config/assumptions.md，不影响 A/B/C 的配对比较
（三组使用同一份风光序列）。
"""
import numpy as np
import pandas as pd

import common


def _hourly_cf(df, cols):
    cf = np.zeros((len(df), len(cols)))
    for k, c in enumerate(cols):
        v = df[c].values.astype(float)
        mx = np.nanmax(v)
        cf[:, k] = v / mx if mx > 0 else 0.0
    df = df.copy()
    df["cf"] = np.nanmean(cf, axis=1)
    df["date"] = pd.to_datetime(df[["Year", "Month", "Day"]].rename(
        columns={"Year": "year", "Month": "month", "Day": "day"}))
    df["hour"] = (df["Period"].astype(int) - 1) // 12
    hourly = df.groupby(["date", "hour"])["cf"].mean().reset_index()
    return hourly


def build_re_profile(pv_csv, wind_csv, day_rule=None):
    pv = pd.read_csv(pv_csv)
    wind = pd.read_csv(wind_csv)
    pv_cols = [c for c in pv.columns if c not in ("Year", "Month", "Day", "Period")
               and pv[c].max() >= 1.0]
    wind_cols = [c for c in wind.columns if c not in ("Year", "Month", "Day", "Period")
                 and wind[c].max() >= 1.0]

    pv_h = _hourly_cf(pv, pv_cols).rename(columns={"cf": "pv_cf"})
    wind_h = _hourly_cf(wind, wind_cols).rename(columns={"cf": "wind_cf"})
    m = pv_h.merge(wind_h, on=["date", "hour"], how="inner")
    m["mix"] = 0.5 * (m["pv_cf"] + m["wind_cf"])

    daily = m.groupby("date")["mix"].mean()
    spring = daily[(daily.index.month >= 3) & (daily.index.month <= 5)]
    target = float(np.percentile(spring.values, 90))
    day = spring.index[np.argmin(np.abs(spring.values - target))]

    day_df = m[m["date"] == day].sort_values("hour")
    if len(day_df) != 24:
        raise RuntimeError("校准日 %s 的小时数不为 24: %d" % (day, len(day_df)))

    meta = dict(
        source_pv=common.relpath(pv_csv), source_wind=common.relpath(wind_csv),
        pv_plants=len(pv_cols), wind_plants=len(wind_cols),
        pv_columns=pv_cols, wind_columns=wind_cols,
        day_rule=day_rule or "春季(3-5月)日平均 (wind_cf+pv_cf)/2 最接近春季 90 分位的日期",
        selected_day=str(day.date()),
        spring_days=int(len(spring)),
        spring_p90=target,
        daily_mix_selected=float(day_df["mix"].mean()),
        top5_days=[(str(d.date()), round(float(v), 4)) for d, v in
                   spring.sort_values(ascending=False).head(5).items()],
        note="替代来源：ERA5 需 CDS 凭据，未获取；三组使用同一序列",
    )
    out = pd.DataFrame({
        "hour": np.arange(24),
        "wind_cf": np.round(day_df["wind_cf"].values, 6),
        "pv_cf": np.round(day_df["pv_cf"].values, 6),
    })
    return out, meta


def main():
    out, meta = build_re_profile(
        common.path("data", "raw", "rts_gmlc", "PV", "REAL_TIME_pv.csv"),
        common.path("data", "raw", "rts_gmlc", "WIND", "REAL_TIME_wind.csv"),
    )
    p_csv = common.path("data", "processed", "re_profile.csv")
    out.to_csv(p_csv, index=False)
    common.dump_json(meta, common.path("data", "processed", "re_profile_meta.json"))
    print("[re] 校准日 %s  wind_cf均值=%.4f  pv_cf均值=%.4f"
          % (meta["selected_day"], out["wind_cf"].mean(), out["pv_cf"].mean()))
    print("[re] wind_cf 峰值=%.4f@%02d   pv_cf 峰值=%.4f@%02d"
          % (out["wind_cf"].max(), int(out["wind_cf"].idxmax()),
             out["pv_cf"].max(), int(out["pv_cf"].idxmax())))
    print("[re] ->", common.relpath(p_csv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
