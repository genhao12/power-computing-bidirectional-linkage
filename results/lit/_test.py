import requests
s = requests.Session()
s.headers.update({"User-Agent":"Mozilla/5.0 (research; mailto:test@example.com) requests/2.28"})
for url in ["https://api.crossref.org/journals/1949-3053/works?rows=2&select=DOI,title",
            "https://api.openalex.org/works?filter=primary_location.source.issn:1949-3053,from_publication_date:2023-09-01,title_and_abstract.search:%22data%20center%22&per-page=5&select=doi,title,publication_year"]:
    try:
        r = s.get(url, timeout=20)
        print(r.status_code, r.headers.get("content-type"), len(r.text))
        print(r.text[:300].replace("\n"," "))
    except Exception as e:
        print("ERR", e)
    print("-"*40)
