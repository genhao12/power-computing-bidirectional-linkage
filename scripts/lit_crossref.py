# -*- coding: utf-8 -*-
"""Harvest candidate papers on power-computing coordination from top journals via Crossref (v2)."""
import json, time, re, os, sys
import requests

OUT = os.path.join("results", "lit")
os.makedirs(OUT, exist_ok=True)
S = requests.Session()
S.headers.update({"User-Agent": "lit-review/1.0 (mailto:research@example.org)"})

JOURNALS = [
    ("IEEE Trans. Power Systems", "0885-8950"),
    ("IEEE Trans. Smart Grid", "1949-3053"),
    ("IEEE Trans. Sustainable Energy", "1949-3029"),
    ("Applied Energy", "0306-2619"),
    ("Energy", "0360-5442"),
    ("Renewable Energy", "0960-1481"),
    ("Renew. Sustain. Energy Rev.", "1364-0321"),
    ("Advances in Applied Energy", "2666-7924"),
    ("Cell Reports Sustainability", "2949-7906"),
    ("Nature Energy", "2058-7546"),
    ("Joule", "2542-4351"),
    ("Nature Communications", "2041-1723"),
    ("IEEE Trans. Parallel Distrib. Syst.", "1045-9219"),
    ("IEEE Trans. Cloud Computing", "2168-7161"),
    ("IEEE Trans. Sustainable Computing", "2377-3782"),
    ("Energy Conversion and Management", "0196-8904"),
]
QUERIES = ["data center", "computing power", "workload migration"]

KEY = re.compile(
    r"data[\s-]?cent|computing power|power[- ]computing|workload|server|gpu|"
    r"carbon[- ]aware|curtail|migrat|large language model|"
    r"flexib|demand response|renewable|cloud", re.I)

rows, seen = [], set()
for name, issn in JOURNALS:
    n0 = len(rows)
    for q in QUERIES:
        url = "https://api.crossref.org/journals/%s/works" % issn
        params = {"query.bibliographic": q, "filter": "from-pub-date:2023-09-01",
                  "rows": 100, "select": "DOI,title,published"}
        try:
            r = S.get(url, params=params, timeout=25)
            items = r.json()["message"]["items"]
        except Exception as e:
            print("FAIL", name, q, repr(e)[:80], flush=True)
            continue
        for it in items:
            doi = (it.get("DOI") or "").lower()
            title = re.sub(r"\s+", " ", " ".join(it.get("title") or [""])).strip()
            if not title or doi in seen or not KEY.search(title):
                continue
            dp = (it.get("published") or {}).get("date-parts") or [[None]]
            seen.add(doi)
            rows.append((dp[0][0] or 0, name, doi, title))
        time.sleep(0.4)
    print("%-38s +%d" % (name, len(rows) - n0), flush=True)

rows.sort(key=lambda r: (-r[0], r[1], r[3].lower()))
with open(os.path.join(OUT, "crossref_candidates.tsv"), "w", encoding="utf-8") as f:
    f.write("year\tjournal\tdoi\ttitle\n")
    for r in rows:
        f.write("%s\t%s\t%s\t%s\n" % r)
print("TOTAL", len(rows))
for r in rows:
    print("%s|%s|%s" % (r[0], r[1], r[3]))
