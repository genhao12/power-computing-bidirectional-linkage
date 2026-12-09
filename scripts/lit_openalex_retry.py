# -*- coding: utf-8 -*-
"""Retry missing journals from OpenAlex and merge into openalex_by_journal.json."""
import json, time, os
import requests

OUT = os.path.join("results", "lit")
S = requests.Session()
Q = ('("data center" OR "data centre" OR "data centers" OR "data centres" '
     'OR "computing power" OR "compute power" OR "workload migration" '
     'OR "power-computing" OR "computing-power" OR "computing and power" '
     'OR "AI data center" OR "datacenter")')

TODO = [
    ("IEEE TSG", "1949-3053"),
    ("Applied Energy", "0306-2619"),
    ("Energy", "0360-5442"),
    ("RSER", "1364-0321"),
    ("Cell Rep Sustain", "2949-7906"),
    ("Joule", "2542-4351"),
    ("IEEE TPDS", "1045-9219"),
    ("IEEE TSUSC", "2377-3782"),
    ("IEEE TII", "1551-3203"),
]

path = os.path.join(OUT, "openalex_by_journal.json")
rows = json.load(open(path, encoding="utf-8"))
have = {(r["journal"], r["doi"]) for r in rows}

for name, issn in TODO:
    flt = ("primary_location.source.issn:%s,from_publication_date:2023-09-01,"
           "title_and_abstract.search:%s") % (issn, Q)
    ok = False
    for attempt in range(4):
        try:
            r = S.get("https://api.openalex.org/works",
                      params={"filter": flt, "per-page": 100,
                              "sort": "cited_by_count:desc",
                              "select": "doi,title,publication_year,cited_by_count"},
                      timeout=60)
            d = r.json()
            if "meta" in d and d["meta"].get("count") is not None:
                ok = True
                break
            print("  retry(meta)", name, r.status_code, str(d)[:120], flush=True)
        except Exception as e:
            print("  retry(exc)", name, repr(e)[:100], flush=True)
        time.sleep(3 + 3 * attempt)
    if not ok:
        print("FAIL", name, flush=True)
        continue
    n = 0
    for w in d["results"]:
        t = (w.get("title") or "").strip()
        doi = (w.get("doi") or "").replace("https://doi.org/", "")
        if not t or (name, doi) in have:
            continue
        rows.append({"journal": name, "year": w.get("publication_year"),
                     "cites": w.get("cited_by_count"), "doi": doi, "title": t})
        have.add((name, doi)); n += 1
    print("%-20s count=%-4s new=%s" % (name, d["meta"]["count"], n), flush=True)
    time.sleep(1.5)

json.dump(rows, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

for name, _ in TODO:
    sub = [r for r in rows if r["journal"] == name]
    print("\n###", name, len(sub))
    for r in sub:
        print("%s|%3s|%s|%s" % (r["year"], r["cites"], r["doi"], r["title"]))
