import json, requests
dois = ["10.1016/j.rser.2024.114793","10.1016/j.renene.2025.122466","10.1016/j.apenergy.2024.124360",
"10.1016/j.apenergy.2024.124697","10.1016/j.apenergy.2025.126895","10.1016/j.apenergy.2026.128602",
"10.1016/j.apenergy.2026.127495","10.1016/j.energy.2026.140267","10.1016/j.apenergy.2025.126971",
"10.1016/j.renene.2026.125201","10.1016/j.renene.2025.124626","10.1038/s41560-025-01927-1",
"10.1016/j.rser.2025.116097","10.1016/j.apenergy.2026.128842"]
ids = ["DOI:"+d for d in dois]
url = "https://api.semanticscholar.org/graph/v1/paper/batch?fields=title,abstract,venue,year"
try:
    r = requests.post(url, json={"ids": ids}, timeout=90)
    print(r.status_code)
    data = r.json()
    for d in data:
        if not d: print("NONE"); continue
        ab = (d.get("abstract") or "").replace("\n"," ")
        print("##", d.get("title"), "|", d.get("venue"), d.get("year"))
        print("   ", ab[:900])
except Exception as e:
    print("ERR", e)
