# -*- coding: utf-8 -*-
import io
files = {
 "C3": "results/lit/txt/Harvesting spatial-temporal load migration flexibility of da.txt",
 "B3": "results/lit/txt/Distributionally robust optimization scheduling model for el.txt",
 "B4": "results/lit/txt/Bi-timescale distributionally robust optimization for power-.txt",
 "D4": "results/lit/txt/1-s2.0-S0960148125022906-main.txt",
 "A4": "results/lit/txt/1-s2.0-S0960148125007359-main.txt",
}
out = io.open("results/lit/excerpts.txt", "w", encoding="utf-8")
for k,p in files.items():
    t = io.open(p, encoding="utf-8").read()
    i = t.find("objective function")
    if i < 0: i = t.find("Objective function")
    if i < 0: i = t.find("mathematical model")
    out.write("\n" + "="*30 + " " + k + " at " + str(i) + "\n")
    out.write(" ".join(t[max(0,i-1500):i+3000].split()))
out.close()
print("done")
