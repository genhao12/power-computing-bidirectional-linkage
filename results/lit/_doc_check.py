import os, glob
from docx import Document
p = os.path.join("report", "ERA5风光数据下载说明.docx")
print("exists:", os.path.exists(p), "size:", os.path.getsize(p) if os.path.exists(p) else None)
d = Document(p)
paras = [x.text for x in d.paragraphs]
print("paragraphs:", len(paras), "tables:", len(d.tables))
heads = [x.text for x in d.paragraphs if x.style.name.startswith("Heading")]
print("headings:", len(heads))
for h in heads: print("  ", h)
alltext = "\n".join(paras + [c.text for t in d.tables for r in t.rows for c in r.cells])
for k in ["403", "required licences", "reanalysis-era5-single-levels", "10.24381", "接受许可", "张北", "ssrd"]:
    print("contains %-35s %s" % (k, k in alltext))
print("key leaked:", "fde713d2" in alltext or "e06151233c16" in alltext)
