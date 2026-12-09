# -*- coding: utf-8 -*-
"""Harvest power-computing coordination papers per journal from OpenAlex."""
import json, time, os, sys
import requests

OUT = os.path.join("results", "lit")
os.makedirs(OUT, exist_ok=True)
S = requests.Session()

Q = ('("data center" OR "data centre" OR "data centers" OR "data centres" '
     'OR "computing power" OR "compute power" OR "workload migration" '
     'OR "power-computing" OR "computing-power" OR "computing and power" '
     'OR "AI data center" OR "datacenter")')

JOURNALS = [
    ("IEEE TPS", "0885-8950"),
    ("IEEE TSG", "1949-3053"),
    ("IEEE TSE", "1949-3029"),
    ("Applied Energy", "0306-2619"),
    ("Energy", "0360-5442"),
    ("Renewable Energy", "0960-1481"),
    ("RSER", "1364-0321"),
    ("Adv Appl Energy", "2666-7924"),
    ("Cell Rep Sustain", "2949-7906"),
    ("Nature Energy", "2058-7546"),
    ("Joule", "2542-4351"),
    ("Nature Communications", "2041-1723"),
    ("IEEE TPDS", "1045-9219"),
    ("IEEE TCC", "2168-7161"),
    ("IEEE TSUSC", "2377-3782"),
    ("Energy Conv Manag", "0196-8904"),
    ("IEEE TII", "1551-3203"),
    ("Proc. CSEE", "0258-8013"),
    ("Autom. Electr. Power Syst.", "1000-1026"),
    ("Power Syst. Technol.", "1000-3673"),
]

rows = []
for name, issn in JOURNALS:
    flt = ("primary_location.source.issn:%s,from_publication_date:2023-09-01,"
           "title_and_abstract.search:%s") % (issn, Q)
    params = {"filter": flt, "per-page": 100, "sort": "cited_by_count:desc",
              "select": "doi,title,publication_year,cited_by_count"}
    try:
        r = S.get("https://api.openalex.org/works", params=params, timeout=40)
        d = r.json()
    except Exception as e:
        print("FAIL", name, repr(e)[:100], flush=True)
        continue
    cnt = d.get("meta", {}).get("count")
    got = 0
    for w in d.get("results", []):
        t = (w.get("title") or "").strip()
        doi = (w.get("doi") or "").replace("https://doi.org/", "")
        if not t:
            continue
        rows.append({"journal": name, "year": w.get("publication_year"),
                     "cites": w.get("cited_by_count"), "doi": doi, "title": t})
        got += 1
    print("%-28s count=%-5s got=%s" % (name, cnt, got), flush=True)
    time.sleep(0.3)

with open(os.path.join(OUT, "openalex_by_journal.json"), "w", encoding="utf-8") as f:
    json.dump(rows, f, ensure_ascii=False, indent=1)

for j, _ in JOURNALS:
    sub = [r for r in rows if r["journal"] == j]
    if not sub:
        continue
    print("\n###", j, len(sub))
    for r in sub:
        print("%s|%3s|%s|%s" % (r["year"], r["cites"], r["doi"], r["title"]))
