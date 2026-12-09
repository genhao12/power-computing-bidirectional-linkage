import requests, json
S=requests.Session()
Q = '("data center" OR "data centre" OR "data centers" OR "data centres" OR "computing power" OR "compute power" OR "workload migration" OR "power-computing" OR "computing-power" OR "computing and power" OR "AI data center" OR "datacenter")'
flt = "primary_location.source.issn:1949-3053,from_publication_date:2023-09-01,title_and_abstract.search:" + Q
r = S.get("https://api.openalex.org/works", params={"filter":flt,"per-page":100,"select":"doi,title,publication_year,cited_by_count"}, timeout=40)
print(r.status_code, len(r.text))
print(r.text[:600])
