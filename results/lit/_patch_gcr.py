import io
p="code/run_gcr.py"; t=io.open(p,encoding="utf-8").read()
old='''def execute(actual, x_plan, cfg, tag):
    rate = np.asarray(actual["rate"], float)
    jm = model_mod.JointModel(actual, rate, task_mode="flex", x_fix=x_plan,
                             name="exec_%s" % tag,
                             time_limit=cfg["runtime"]["time_limit_s"],
                             threads=cfg["runtime"]["threads"])
    sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                 tol_emis=cfg["objective"]["tol_emissions_tco2"])
    if sol.get("solve_status") != "OPTIMAL":
        return None, sol.get("solve_status"), None
    case = experiment._case_from_scen(actual)
    ac = accheck.check_execution(case, actual, sol["pg"], sol["wind_used"],
                                 sol["pv_used"], sol["pdc"], cfg["ac_check"],
                                 rate_true=rate, rate_used=np.tile(rate[:, None], (1, int(actual["T"]))))
    return sol, sol.get("solve_status"), ac'''
new='''def execute(actual, x_plan, cfg, tag):
    T = int(actual["T"])
    rate_true = np.asarray(actual["rate"], float)
    rate_t = np.tile(rate_true[:, None], (1, T))
    safety = float(cfg["experiment"]["rate_tighten_safety"])
    case = experiment._case_from_scen(actual)
    sol = ac = None
    for _ in range(13):
        jm = model_mod.JointModel(actual, rate_t, task_mode="flex", x_fix=x_plan,
                                 name="exec_%s" % tag,
                                 time_limit=cfg["runtime"]["time_limit_s"],
                                 threads=cfg["runtime"]["threads"])
        sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                     tol_emis=cfg["objective"]["tol_emissions_tco2"])
        if sol.get("solve_status") != "OPTIMAL":
            return None, sol.get("solve_status"), None
        ac = accheck.check_execution(case, actual, sol["pg"], sol["wind_used"],
                                     sol["pv_used"], sol["pdc"], cfg["ac_check"],
                                     rate_true=rate_true, rate_used=rate_t)
        if ac["ok"]:
            return sol, "AC_PASS", ac
        branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
        if not branch_v:
            return sol, "AC_FAIL_NONBRANCH", ac
        rate_t, _ = experiment._tighten(rate_t, branch_v, rate_true, safety)
    return sol, "AC_FAIL_MAX", ac'''
assert old in t
t=t.replace(old,new)
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
