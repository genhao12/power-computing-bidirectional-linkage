import io
p="code/indicators.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace("rel.loc[t, \"综合改善率\"])", "100 * rel.loc[t, \"综合改善率\"])")
t=t.replace("C 在 7 项指标中 6 项占优（除 DC 峰值/负荷率，这两项未入指数，Week 4 作为代价单列）。",
            "C 在 7 项指标中全部占优（DC 峰值/负荷率未入指数，Week 4 作为代价单列）。min-max 综合指数是相对指数（A=0、C=1），绝对差距看“相对 A 改善率”。")
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
