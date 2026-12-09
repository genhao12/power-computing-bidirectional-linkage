import requests, json
dois=["10.1038/s41560-026-02163-x","10.1016/j.crsus.2026.100788"]
flt="doi:"+"|".join(dois)
r=requests.get("https://api.openalex.org/works",params={"filter":flt,"select":"doi,title,publication_year,primary_location,biblio,authorships,cited_by_count"},timeout=60)
for w in r.json()["results"]:
    src=((w.get("primary_location") or {}).get("source") or {}).get("display_name")
    b=w.get("biblio") or {}
    au=[(a.get("author") or {}).get("display_name") for a in (w.get("authorships") or [])[:5]]
    print(w.get("title"),"|",src,w.get("publication_year"),"|",b.get("volume"),b.get("issue"),b.get("first_page"),b.get("last_page"),"|",w.get("cited_by_count"),"|","; ".join([a for a in au if a]))
