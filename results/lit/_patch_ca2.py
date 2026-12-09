import io
p="code/compute_analysis.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace("| 弃电 | {b.curtail-c.curtail:+.2f} MWh |","| 弃电 | {c.curtail-b.curtail:+.2f} MWh |")
t=t.replace("| 单位算力弃电 | {b.unit_curtail-c.unit_curtail:+.4f} MWh/MWh |","| 单位算力弃电 | {c.unit_curtail-b.unit_curtail:+.4f} MWh/MWh |")
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
