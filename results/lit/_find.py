# -*- coding: utf-8 -*-
import glob, io, re, os, sys
terms = ["upper-level", "Upper-level", "lower-level", "bilevel", "bi-level", "objective function", "s.t.", "subject to"]
for p in glob.glob("results/lit/txt/*.txt"):
    t = io.open(p, encoding="utf-8").read()
    hits = {k: [m.start() for m in re.finditer(re.escape(k), t)][:3] for k in terms}
    n = {k: len(v) for k,v in hits.items() if v}
    if n:
        print(os.path.basename(p)[:50], n)
