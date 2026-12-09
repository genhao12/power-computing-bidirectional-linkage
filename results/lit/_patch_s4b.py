import io
p="code/make_section4.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace('"| %s | %s | %.2f | %.2f | %.0f | %.1f | ✓ | %d |" % (\n            r.scenario, r.strategy,',
            '"| %s | %s | %.2f | %.2f | %.0f | %.1f | ✓ | %d |" % (\n            ("主" if r.scenario == "main" else r.scenario), r.strategy,')
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
