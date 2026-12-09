import requests, urllib.parse
s = requests.Session()
base = "https://api.openalex.org/works"
q = '("data center" OR "data centres" OR "computing power" OR "workload migration" OR "power-computing")'
flt = "primary_location.source.issn:1949-3053,from_publication_date:2023-09-01,title_and_abstract.search:" + q
r = s.get(base, params={"filter":flt,"per-page":100,"sort":"cited_by_count:desc",
                        "select":"doi,title,publication_year,cited_by_count"}, timeout=30)
print(r.status_code)
d = r.json()
print("count", d["meta"]["count"])
for w in d["results"][:15]:
    print(w["publication_year"], "|", w["cited_by_count"], "|", w["title"], "|", w["doi"])
