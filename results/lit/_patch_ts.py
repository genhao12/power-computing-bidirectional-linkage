import io
p="code/two_stage_carbon.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace("def run_case(scen0, cfg, name, carbon=False, static=False, price=100.0,\n             no_spatial=False, max_iter=10):",
            "def run_case(scen0, cfg, name, carbon=False, static=False, price=100.0,\n             no_spatial=False, max_iter=12, tol=0.1):")
old="""            for k in range(1, max_iter + 1):
                sol = jm.solve_cost(tou=tou, carbon_ci=ci, carbon_price=price)
                if sol.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
                    break
                ci_new = carbon_flow.nodal_intensity(scen, sol["pg"], sol["wind_used"],
                                                     sol["pv_used"], sol["pdc"])
                diff = float(np.max(np.abs(ci_new - ci)))
                diffs.append(diff)
                ci = ci_new
                iters = k + 1
                if diff < 1e-4:
                    break"""
new="""            for k in range(1, max_iter + 1):
                sol = jm.solve_cost(tou=tou, carbon_ci=ci, carbon_price=price)
                if sol.get("solve_status") not in ("OPTIMAL", "SUBOPTIMAL"):
                    break
                ci_new = carbon_flow.nodal_intensity(scen, sol["pg"], sol["wind_used"],
                                                     sol["pv_used"], sol["pdc"])
                diff = float(np.max(np.abs(ci_new - ci)))
                diffs.append(diff)
                ci = 0.5 * ci + 0.5 * ci_new   # 阻尼固定点，抑制 2-cycle
                iters = k + 1
                if diff < tol:
                    break"""
assert old in t
t=t.replace(old,new)
t=t.replace('dict(name="S2_动态碳高价", carbon=True, static=False, price=300.0),',
            'dict(name="S2_动态碳300", carbon=True, static=False, price=300.0),\n        dict(name="S2_动态碳1000", carbon=True, static=False, price=1000.0),')
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
