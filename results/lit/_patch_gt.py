import io
p="code/run_green_target.py"; t=io.open(p,encoding="utf-8").read()
old='''        a = experiment.run_group(scen, "A", cfg, caps=None, run_id="green_A_%.2f" % rho)
        if a.get("status") not in ("AC_PASS", "AC_PASS_AFTER_ROLLBACK"):
            rows.append(dict(rho=rho, strategy="A", status=a.get("status")))
            print("rho %.2f A %s" % (rho, a.get("status")))
            continue
        caps = dict(cost=a["cost"] * 1.2, emissions=a["emissions_tco2"] * 1.2)
        for s in ("A", "B", "C"):
            r = a if s == "A" else experiment.run_group(
                scen, s, cfg, caps=caps, run_id="green_%s_%.2f" % (s, rho))
            rows.append(dict(
                rho=rho, strategy=s, status=r.get("status"),
                curtail=r.get("curtail_mwh"), cost=r.get("cost"),
                emissions=r.get("emissions_tco2"),
                ren_share=(r.get("avail_mwh", 0) - r.get("curtail_mwh", 0))
                / max(r.get("avail_mwh", 1), 1e-9) if r.get("avail_mwh") else None,
                ac=r.get("ac_ok"), rounds=r.get("n_rounds"),
            ))
            print("rho %.2f %s %s curt=%.2f" % (rho, s, r.get("status"), r.get("curtail_mwh") or -1))'''
new='''        c = experiment.run_group(scen, "C", cfg, caps=None, run_id="green_C_%.2f" % rho)
        if c.get("status") in ("AC_PASS", "AC_PASS_AFTER_ROLLBACK"):
            caps = dict(cost=c["cost"] * 1.2, emissions=c["emissions_tco2"] * 1.2)
        else:
            caps = None
        for s, r in (("C", c),
                     ("B", experiment.run_group(scen, "B", cfg, caps=caps,
                                                run_id="green_B_%.2f" % rho)),
                     ("A", experiment.run_group(scen, "A", cfg, caps=caps,
                                                run_id="green_A_%.2f" % rho))):
            rows.append(dict(
                rho=rho, strategy=s, status=r.get("status"),
                curtail=r.get("curtail_mwh"), cost=r.get("cost"),
                emissions=r.get("emissions_tco2"),
                ren_share=(r.get("avail_mwh", 0) - r.get("curtail_mwh", 0))
                / max(r.get("avail_mwh", 1), 1e-9) if r.get("avail_mwh") else None,
                ac=r.get("ac_ok"), rounds=r.get("n_rounds"),
            ))
            print("rho %.2f %s %s curt=%s" % (rho, s, r.get("status"),
                  None if r.get("curtail_mwh") is None else round(r["curtail_mwh"], 2)))'''
assert old in t
t=t.replace(old,new)
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
