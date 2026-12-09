# -*- coding: utf-8 -*-
import requests, json, io, time
S=requests.Session()
QS = {
 "bidirectional": '("bidirectional" OR "two-way" OR "bi-directional") AND ("data center" OR "computing power" OR "datacenter")',
 "reactive_ac": '("reactive power" OR "AC power flow" OR "voltage constraint") AND ("data center" OR "computing power")',
 "curtailment": '("curtailment" OR "curtail") AND ("data center" OR "computing power" OR "workload")',
 "feedback": '("feedback" OR "closed-loop" OR "closed loop") AND ("computing power" OR "data center") AND (power OR grid)',
 "commitment": '("deliverability" OR "implementability" OR "solution multiplicity" OR "tie-breaking") AND ("data center" OR "computing power")',
}
out=io.open("results/lit/gap_probe.md","w",encoding="utf-8")
for k,q in QS.items():
    flt='from_publication_date:2023-09-01,title_and_abstract.search:'+q
    r=S.get("https://api.openalex.org/works",params={"filter":flt,"per-page":25,"sort":"cited_by_count:desc",
        "select":"doi,title,publication_year,cited_by_count,primary_location"},timeout=60)
    d=r.json(); out.write("\n## %s (count=%s)\n"%(k,d.get("meta",{}).get("count")))
    for w in d.get("results",[]):
        src=((w.get("primary_location") or {}).get("source") or {}).get("display_name")
        out.write("- %s | %s | %s | %s | %s\n"%(w.get("publication_year"),w.get("cited_by_count"),src,w.get("doi"),w.get("title")))
    print(k,d.get("meta",{}).get("count"))
    time.sleep(1)
out.close()
