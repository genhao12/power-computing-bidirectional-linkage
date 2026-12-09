# -*- coding: utf-8 -*-
import re, io
txt = io.open(r"report/文献综述_电力算力双向联动_2023-2026.md", encoding="utf-8").read()
ids = re.findall(r"^\|\s*([A-Z]\d+)\s*\|", txt, re.M)
from collections import Counter
print(len(ids), ids)
print("missing:", [x for x in ["A%d"%i for i in range(1,8)]+["B%d"%i for i in range(1,9)]+["C%d"%i for i in range(1,7)]+["D%d"%i for i in range(1,5)]+["E%d"%i for i in range(1,6)]+["F%d"%i for i in range(1,5)]+["G%d"%i for i in range(1,5)]+["H1","H2","I1","I2"]+["Z%d"%i for i in range(1,6)] if x not in ids])
for line in txt.splitlines():
    if line.startswith("| ") and re.match(r"\| [A-Z]\d", line):
        parts = line.split("|")
        if len(parts) != 7:
            print(len(parts), line[:160])
