# -*- coding: utf-8 -*-
import re, csv, io
p = r"report/文献综述_电力算力双向联动_2023-2026.md"
txt = io.open(p, encoding="utf-8").read()
refs = {}
for m in re.finditer(r"^\[(\d+)\]\s+(.+?)\.\s+DOI:\s*(\S+)\.?\s*$", txt, re.M):
    refs[int(m.group(1))] = (m.group(2).strip(), m.group(3).strip().rstrip("."))
rows=[]; cluster=""
for line in txt.splitlines():
    hm = re.match(r"^### ([A-Z])\.\s*(.+?)（", line)
    if hm: cluster = hm.group(1) + "-" + hm.group(2).strip()
    tm = re.match(r"^\|\s*([A-Z]\d+)\s*★?\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
    if tm: rows.append((tm.group(1), tm.group(2), tm.group(3), tm.group(4), tm.group(5), cluster))
out = io.open("results/lit/key_papers.csv","w",encoding="utf-8-sig",newline="")
w = csv.writer(out)
w.writerow(["id","cluster","citation","doi","core_method","coupling_mode","limitation"])
for i,(pid,cit,method,coupling,lim,clus) in enumerate(rows, start=1):
    full, doi = refs.get(i,(cit,""))
    w.writerow([pid,clus,full,doi,method,coupling,lim])
out.close()
print("ok", len(rows))
