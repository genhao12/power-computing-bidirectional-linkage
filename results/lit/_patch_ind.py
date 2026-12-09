import io
p="code/indicators.py"; t=io.open(p,encoding="utf-8").read()
old='''    raw["综合指数"] = (norm * w).sum(axis=1)
    norm["综合指数"] = (norm * w).sum(axis=1)

    out = pd.concat([raw.add_suffix("_raw"), norm.add_suffix("_norm")], axis=1)'''
new='''    raw["综合指数"] = (norm * w).sum(axis=1)
    norm["综合指数"] = (norm * w).sum(axis=1)

    rel = pd.DataFrame(index=df.index)
    for name in names:
        a = float(raw.loc["A", name])
        x = raw[name].astype(float)
        if spec[name]["direction"] == "up":
            rel[name] = (x - a) / abs(a) if abs(a) > 1e-12 else 0.0
        else:
            rel[name] = (a - x) / abs(a) if abs(a) > 1e-12 else 0.0
    rel["综合改善率"] = (rel[names] * w).sum(axis=1)

    out = pd.concat([raw.add_suffix("_raw"), norm.add_suffix("_norm"),
                     rel.add_suffix("_relA")], axis=1)'''
assert old in t
t=t.replace(old,new)
t=t.replace('''| 策略 | 系统成本 CNY | 单位算力成本 CNY/MWh | 弃电率 | 单位排放 t/MWh | DC 碳责任 t | 绿电匹配率 | 单位算力弃电 MWh/MWh | 综合指数 |
|---|---|---|---|---|---|---|---|---|
{lines}''','''| 策略 | 系统成本 CNY | 单位算力成本 CNY/MWh | 弃电率 | 单位排放 t/MWh | DC 碳责任 t | 绿电匹配率 | 单位算力弃电 MWh/MWh | 综合指数（min-max） | 相对 A 改善率 |
|---|---|---|---|---|---|---|---|---|---|
{lines}''')
t=t.replace('''            raw.loc[t, "单位算力弃电"], raw.loc[t, "综合指数"])''','''            raw.loc[t, "单位算力弃电"], raw.loc[t, "综合指数"],
            rel.loc[t, "综合改善率"])''')
t=t.replace('''"| %s | %.0f | %.0f | %.2f%% | %.3f | %.1f | %.1f%% | %.4f | %.4f |" % (''','''"| %s | %.0f | %.0f | %.2f%% | %.3f | %.1f | %.1f%% | %.4f | %.4f | %+.1f%% |" % (''')
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
