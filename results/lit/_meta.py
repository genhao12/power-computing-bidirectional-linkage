# -*- coding: utf-8 -*-
import json, urllib.parse, urllib.request, time
titles = [
 "AI data centres as grid-interactive assets",
 "Bi-timescale distributionally robust optimization for power-computing-carbon coordination in multi-microgrids with data centers",
 "Distributionally robust optimization scheduling model for electric power and computing power coordination considering spatiotemporal response",
 "Harvesting spatial-temporal load migration flexibility of data centers chance-constrained bi-level optimization model risk-reflective locational prices",
]
for t in titles:
    url = "https://api.crossref.org/works?query.bibliographic=%s&rows=3&select=DOI,title,container-title,published,author" % urllib.parse.quote_plus(t)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            d = json.load(r)
    except Exception as e:
        print("ERR", t[:40], e); continue
    print("="*10, t[:60])
    for it in d["message"]["items"]:
        au = it.get("author") or []
        names = "; ".join((a.get("family","")+" "+a.get("given","")).strip() for a in au[:3])
        print(" ", (it.get("published",{}).get("date-parts") or [[None]])[0][0],
              "|", (it.get("container-title") or [""])[0], "|", it["DOI"], "|", " ".join(it.get("title") or [""]))
        print("    ", names)
    time.sleep(1)
