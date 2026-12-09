import re, io
p = "config/case118.yaml"
t = io.open(p, encoding="utf-8").read()
t = t.replace("margin: 1.30", "margin: 1.50").replace("floor_mva: 50.0", "floor_mva: 150.0")
t = t.replace("wind_capacity_mw: 800.0", "wind_capacity_mw: 400.0")
t = t.replace("pv_capacity_mw: 800.0", "pv_capacity_mw: 400.0")
io.open(p, "w", encoding="utf-8").write(t)
p2 = "code/make_tasks118.py"
t2 = io.open(p2, encoding="utf-8").read().replace("TARGET_SHARE = 0.08", "TARGET_SHARE = 0.04")
io.open(p2, "w", encoding="utf-8").write(t2)
print("patched")
