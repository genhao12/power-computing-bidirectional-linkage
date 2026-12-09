# -*- coding: utf-8 -*-
import glob, os, fitz, io, re
outdir = "results/lit/txt"
os.makedirs(outdir, exist_ok=True)
for p in sorted(glob.glob(os.path.join("论文","*.pdf"))):
    base = os.path.splitext(os.path.basename(p))[0][:60]
    doc = fitz.open(p)
    buf = io.open(os.path.join(outdir, base + ".txt"), "w", encoding="utf-8")
    for i, page in enumerate(doc):
        buf.write("\n\n=== PAGE %d ===\n" % (i+1))
        buf.write(page.get_text())
    buf.close()
    print(base, len(doc))
