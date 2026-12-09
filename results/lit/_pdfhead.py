import glob, os
try:
    from PyPDF2 import PdfReader
except Exception as e:
    print("no PyPDF2", e); raise SystemExit
for p in sorted(glob.glob("论文/*.pdf")):
    try:
        r = PdfReader(p)
        t = (r.pages[0].extract_text() or "")[:900]
        print("="*20, os.path.basename(p))
        print(" ".join(t.split()))
    except Exception as e:
        print("ERR", p, e)
