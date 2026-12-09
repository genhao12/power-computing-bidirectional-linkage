# -*- coding: utf-8 -*-
"""Fetch metadata + abstracts for the shortlisted DOIs from OpenAlex; write a readable digest."""
import json, os, requests, textwrap

DOIS = [
 # A. green-power absorption / curtailment
 "10.1016/j.rser.2024.114793", "10.1016/j.crsus.2026.100755", "10.1016/j.apenergy.2025.126020",
 "10.1016/j.renene.2025.123073", "10.1109/tste.2023.3321591", "10.1016/j.renene.2025.122466",
 "10.1016/j.apenergy.2024.124360",
 # B. coupled modeling / joint dispatch
 "10.1109/tsg.2023.3321376", "10.1016/j.apenergy.2024.124697", "10.1016/j.apenergy.2025.126895",
 "10.1016/j.apenergy.2026.128602", "10.1109/tii.2026.3687574", "10.1016/j.apenergy.2025.127320",
 "10.1016/j.apenergy.2026.127495", "10.1016/j.energy.2026.140267",
 # C. market / game
 "10.1109/tpwrs.2025.3532208", "10.1109/tsg.2025.3648617", "10.1016/j.apenergy.2025.126971",
 "10.1109/tsg.2025.3612048", "10.1109/tsg.2026.3737507", "10.1109/tsg.2026.3674957",
 # D. carbon
 "10.1109/tpwrs.2025.3630499", "10.1109/tcc.2024.3396476", "10.1016/j.renene.2026.125201",
 "10.1016/j.renene.2025.124626",
 # E. AI / LLM workloads
 "10.1038/s41560-025-01927-1", "10.1016/j.adapen.2025.100232", "10.1109/tsg.2026.3757191",
 "10.1016/j.adapen.2026.100322", "10.1109/tpwrs.2026.3685506",
 # F. planning / siting
 "10.1109/tpwrs.2023.3296101", "10.1038/s41467-026-72324-9", "10.1016/j.apenergy.2026.128351",
 "10.1016/j.crsus.2026.100823",
 # G. grid interaction / stability
 "10.1109/tsg.2025.3623107", "10.1109/tsg.2025.3573211", "10.1109/tpwrs.2026.3729445",
 "10.1109/tpwrs.2025.3639163",
 # H. reviews
 "10.1016/j.rser.2025.116097", "10.1016/j.apenergy.2026.128842",
]

S = requests.Session()
base = "https://api.openalex.org/works"
flt = "doi:" + "|".join(d.lower() for d in DOIS)
params = {"filter": flt, "per-page": 100,
          "select": "doi,title,publication_year,primary_location,biblio,authorships,"
                    "abstract_inverted_index,cited_by_count"}
r = S.get(base, params=params, timeout=90)
d = r.json()
found = {((w.get("doi") or "").replace("https://doi.org/", "")).lower(): w for w in d.get("results", [])}
print("requested", len(DOIS), "found", len(found))

def abstract(w):
    inv = w.get("abstract_inverted_index")
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))

out = []
for doi in DOIS:
    w = found.get(doi.lower())
    if not w:
        out.append("### MISSING %s\n" % doi)
        continue
    src = ((w.get("primary_location") or {}).get("source") or {})
    jn = src.get("display_name") or ""
    b = w.get("biblio") or {}
    au = []
    for a in (w.get("authorships") or [])[:4]:
        nm = (a.get("author") or {}).get("display_name") or ""
        if nm:
            au.append(nm)
    ab = abstract(w)
    out.append("## %s | %s | %s\n- DOI: %s | %s %s(%s):%s-%s | cites=%s\n- Authors: %s\n- Abstract: %s\n" % (
        w.get("title"), jn, w.get("publication_year"), doi,
        jn, b.get("volume") or "", b.get("issue") or "", b.get("first_page") or "", b.get("last_page") or "",
        w.get("cited_by_count"), "; ".join(au),
        (ab[:1100] + "...") if len(ab) > 1100 else ab))

os.makedirs("results/lit", exist_ok=True)
open("results/lit/selected_digest.md", "w", encoding="utf-8").write("\n".join(out))
print("wrote", sum(len(x) for x in out), "chars")
