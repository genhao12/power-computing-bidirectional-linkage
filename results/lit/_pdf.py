# -*- coding: utf-8 -*-
import glob, fitz, io, os
out = io.open("results/lit/pdf_heads.txt","w",encoding="utf-8")
for p in sorted(glob.glob(os.path.join("论文","*.pdf"))):
    try:
        doc = fitz.open(p)
        t = " ".join(doc[0].get_text().split())
        out.write("="*20 + " " + os.path.basename(p) + "\n" + t[:1600] + "\n\n")
    except Exception as e:
        out.write("ERR %s %s\n" % (p, e))
out.close()
print("done")
