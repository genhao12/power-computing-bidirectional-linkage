# -*- coding: utf-8 -*-
"""A/B/C 三组策略的闭环实验（首轮 IEEE 14 节点、小时级）。

A 固定任务：任务锁定在原站点原窗口，只有电网侧可调度。
B 单向灵活：任务可迁移可延期，按初始网络信号一次性排定；出现交流越限后
          任务计划冻结，只能重调度电力侧（这是"单向"的含义）。
C 双向联动：同样的初始信息与任务权限，出现越限后把越限支路的位置、时隙和
          程度反馈给任务与电力联合重调度（任务可再次移动）。
三组共用目标、碳与成本上限、电网约束和最终交流校核。
"""
import os

import numpy as np

import accheck
import common
import model as model_mod


def _tighten(rate, violations, rate_true, safety):
    """按交流校核观察到的越限位置、时隙和程度，逐时收紧线性支路限额。

    rate 为 (nl, T) 的逐时限额数组；只收紧实际发生越限的 (支路, 时隙)。
    """
    new_rate = rate.copy()
    changes = []
    seen = {}
    for v in violations:
        if v["type"] != "branch":
            continue
        key = (v["branch"] - 1, int(v["hour"]))
        seen[key] = max(seen.get(key, 0.0), float(v["ratio"]))
    for (b, t), ratio in sorted(seen.items()):
        # 交流越限的根因是视在功率 S=sqrt(P^2+Q^2) 超过视在额定。
        # 线性模型只限制有功，故把该时隙的 MW 上限折算为 sqrt(rate^2 - Q^2)，
        # 使对应的交流视在功率回到额定值以内（再乘保守系数）。
        q = 0.0
        for v in violations:
            if v["type"] == "branch" and v["branch"] - 1 == b and int(v["hour"]) == t:
                q = max(q, float(v.get("q_mva", 0.0)))
        sq = float(rate_true[b]) ** 2 - q ** 2
        new = np.sqrt(sq) * safety if sq > 0 else 0.30 * float(rate_true[b])
        new = min(new, rate[b, t])
        new_rate[b, t] = max(new, 0.30 * rate_true[b], 1.0)
        changes.append(dict(branch=b + 1, hour=t, observed_ratio=round(ratio, 5),
                            q_mva=round(q, 4), from_mva=round(float(rate[b, t]), 4),
                            to_mva=round(float(new_rate[b, t]), 4)))
    return new_rate, changes


def _ac_cut(case_base, scen, sol, ac, ac_cfg, top_k=5, min_ratio=1.05):
    """把支路越限转成对 pdc 的线性割：S0 + g·(p - p0) <= Smax。"""
    viol = [v for v in ac["violations"]
            if v["type"] == "branch" and v["ratio"] >= min_ratio]
    viol.sort(key=lambda v: -v["ratio"])
    cuts, cache = [], {}
    for v in viol:
        t = int(v["hour"])
        if t not in cache:
            cache[t] = accheck.sens_numeric(case_base, scen, sol["pg"], sol["wind_used"],
                                            sol["pv_used"], sol["pdc"], t, ac_cfg)
        sens = cache[t]
        if not sens:
            continue
        l = int(v["branch"]) - 1
        g = np.asarray(sens["dS"][l], dtype=float)
        p0 = np.asarray(sens["p0"], dtype=float)
        rhs = float(v["rate_mva"]) - float(sens["S0"][l]) + float(np.dot(g, p0))
        terms = [("pdc", d, t, float(g[d])) for d in range(len(g)) if abs(g[d]) > 1e-9]
        if not terms:
            continue
        key = tuple([round(rhs, 9)] + [round(c, 9) for _, _, _, c in terms])
        cuts.append(dict(name="cut_b%d_t%d_%d" % (l + 1, t, len(cuts)),
                         terms=terms, rhs=rhs, key=key,
                         meta=dict(branch=l + 1, hour=t, S0=float(sens["S0"][l]),
                                   Smax=float(v["rate_mva"]), ratio=float(v["ratio"]))))
        if len(cuts) >= top_k:
            break
    return cuts


def run_group(scen, strategy, cfg, caps=None, run_id="run", out_dir=None, verbose=False,
              planner="naive", tie_break=None, feedback="tighten",
              migration_cost=0.0, ees_cfg=None, solver_params=None, keep_sol=False):
    """执行一组（A/B/C）。返回结果字典并写出逐组产物。

    migration_cost / ees_cfg 为 Round 3 新增的可选透传参数，默认关闭，
    Round 1/2 的任何调用与结果保持不变。
    """
    T = int(scen["T"])
    exp = cfg["experiment"]
    max_rounds = int(exp["max_rounds"])
    safety = float(exp["rate_tighten_safety"])
    rollback = float(exp["rollback_rate_scale"])
    ac_cfg = cfg["ac_check"]
    case_base = _case_from_scen(scen)

    rate_true = np.asarray(scen["rate"], dtype=float)
    # 逐时限额数组 (nl, T)：初值等于校准后的额定值，随后只在实际越限时隙收紧。
    # planner="qaware" 时用 AC 感知的有功限额作为规划初值（对照实验）。
    if planner == "qaware" and scen.get("rate_mw_qaware"):
        rate = np.asarray(scen["rate_mw_qaware"], dtype=float)
    elif planner == "conservative":
        # 统一保守裕度对照：所有支路同比例收紧，用来区分"保真度"与"安全裕度"
        margin = float(cfg["experiment"].get("conservative_margin", 0.95))
        rate = np.tile(rate_true[:, None], (1, T)) * margin
    else:
        rate = np.tile(rate_true[:, None], (1, T))
    frozen_x = None
    rounds = []
    final = None
    status = "NOT_RUN"
    feedback_log = []
    cuts, seen_cuts, pdc_ref = [], set(), None
    use_cut = (feedback == "cut")

    n_rounds = max_rounds + 1
    for r in range(n_rounds):
        task_mode = "fixed" if strategy == "A" else "flex"
        sol = None
        fallback_infeasible = False
        for attempt in (0, 1):
            jm = model_mod.JointModel(scen, rate, task_mode=task_mode, x_fix=frozen_x,
                                      name="%s_%s_r%d" % (scen["name"], strategy, r),
                                      time_limit=cfg["runtime"]["time_limit_s"],
                                      threads=cfg["runtime"]["threads"], verbose=verbose,
                                      cuts=cuts, pdc_ref=pdc_ref,
                                      pdc_delta=(float(exp.get("cut_delta_mw", 5.0))
                                                 if pdc_ref is not None else None),
                                      migration_cost=migration_cost, ees_cfg=ees_cfg,
                                      solver_params=solver_params)
            sol = jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                         tol_emis=cfg["objective"]["tol_emissions_tco2"],
                                         caps=caps, tie_break=tie_break)
            if sol.get("solve_status") == "OPTIMAL":
                break
            if attempt == 0 and use_cut and cuts:
                # 割过强导致不可行：清空割，回退到限额收紧
                cuts = []
                seen_cuts.clear()
                pdc_ref = None
                use_cut = False
                fallback_infeasible = True
                continue
            break
        rec = dict(round=r, task_mode=task_mode, task_frozen=frozen_x is not None,
                   solve_status=sol.get("solve_status"), elapsed_s=sol.get("elapsed_s"),
                   rate=np.round(rate, 4).tolist())
        if fallback_infeasible:
            rec["cut_fallback"] = "infeasible"
        if sol.get("solve_status") != "OPTIMAL":
            rec["ac"] = None
            rounds.append(rec)
            status = "SOLVE_%s" % sol.get("solve_status")
            break

        ac = accheck.check_execution(case_base, scen, sol["pg"], sol["wind_used"],
                                     sol["pv_used"], sol["pdc"], ac_cfg,
                                     rate_true=rate_true, rate_used=rate)
        rec.update(curtail_mwh=round(sol["curtail_mwh"], 6), cost=round(sol["cost"], 4),
                   emissions_tco2=round(sol["emissions_tco2"], 6),
                   ac=ac["summary"])
        # 记录 C 的反馈明细
        if not ac["ok"]:
            fb = []
            for v in ac["violations"]:
                if v["type"] == "branch":
                    fb.append(dict(type="branch", branch=v["branch"], hour=v["hour"],
                                   flow_mva=v["flow_mva"], rate_mva=v["rate_mva"],
                                   ratio=v["ratio"]))
                elif v["type"] == "voltage":
                    fb.append(dict(type="voltage", bus=v["bus"], hour=v["hour"], vm=v["vm"]))
                elif v["type"] == "gen_p":
                    fb.append(dict(type="gen_p", gen=v["gen"], hour=v["hour"], p_mw=v["p_mw"]))
            rec["feedback"] = fb
            feedback_log.append(dict(round=r, violations=fb))

        new_final = dict(sol=sol, ac=ac, round=r, rate=rate.copy())
        rounds.append(rec)

        if ac["ok"]:
            final = new_final
            status = "AC_PASS"
            break

        branch_v = [v for v in ac["violations"] if v["type"] == "branch"]
        if not branch_v:
            # 电压/机组越限无法通过收紧线路限额消除，记录并停止
            final = new_final
            status = "AC_FAIL_NONBRANCH"
            break

        if r >= max_rounds:
            # 共同回退规则
            rate_rb, changes = _tighten(rate, branch_v, rate_true, safety)
            for ch in changes:
                ch["note"] = "rollback"
            rate_rb = np.minimum(rate_rb, rate * rollback)
            rb_jm = model_mod.JointModel(scen, rate_rb, task_mode=task_mode,
                                         x_fix=frozen_x, name="%s_%s_rb" % (scen["name"], strategy),
                                         time_limit=cfg["runtime"]["time_limit_s"],
                                         threads=cfg["runtime"]["threads"], verbose=verbose,
                                         cuts=cuts, migration_cost=migration_cost,
                                         ees_cfg=ees_cfg, solver_params=solver_params)
            sol_rb = rb_jm.solve_lexicographic(tol_curt=cfg["objective"]["tol_curtailment_mwh"],
                                               tol_emis=cfg["objective"]["tol_emissions_tco2"],
                                               caps=caps, tie_break=tie_break)
            if sol_rb.get("solve_status") == "OPTIMAL":
                ac_rb = accheck.check_execution(case_base, scen, sol_rb["pg"], sol_rb["wind_used"],
                                                sol_rb["pv_used"], sol_rb["pdc"], ac_cfg,
                                                rate_true=rate_true, rate_used=rate_rb)
                rounds.append(dict(round=r, rollback=True, solve_status=sol_rb["solve_status"],
                                   rate=np.round(rate_rb, 4).tolist(),
                                   curtail_mwh=round(sol_rb["curtail_mwh"], 6),
                                   ac=ac_rb["summary"]))
                final = dict(sol=sol_rb, ac=ac_rb, round=r, rate=rate_rb, rollback=True)
                status = "AC_PASS_AFTER_ROLLBACK" if ac_rb["ok"] else "AC_FAIL_AFTER_ROLLBACK"
            else:
                status = "ROLLBACK_SOLVE_%s" % sol_rb.get("solve_status")
            break

        if use_cut:
            fresh = [c for c in _ac_cut(case_base, scen, sol, ac, ac_cfg,
                                        top_k=int(exp.get("cut_top_k", 5)),
                                        min_ratio=float(exp.get("cut_min_ratio", 1.05)))
                     if c["key"] not in seen_cuts]
            if fresh:
                cuts.extend(fresh)
                seen_cuts.update(c["key"] for c in fresh)
                pdc_ref = np.asarray(sol["pdc"], dtype=float)
                rec["cuts_added"] = len(fresh)
                rec["n_cuts"] = len(cuts)
                continue
            use_cut = False
            pdc_ref = None
            rec["cut_fallback"] = "no fresh cut"

        if strategy == "B" and frozen_x is None:
            frozen_x = _snap_frozen(np.asarray(sol["x"], dtype=float), scen)
        rate, changes = _tighten(rate, branch_v, rate_true, safety)
        for ch in changes:
            ch["note"] = "feedback"
        rec["rate_changes"] = changes

    result = dict(
        run_id=run_id, scenario=scen["name"], strategy=strategy, status=status, planner=planner,
        tie_break=tie_break, feedback=feedback, n_cuts=len(cuts),
        cuts=cuts,
        rounds=rounds, feedback_log=feedback_log, caps=caps,
        rate_true=rate_true.tolist(), rate_final=np.round(rate, 4).tolist(),
        n_rounds=len(rounds),
        task_frozen=strategy == "B" and frozen_x is not None,
    )
    if final is not None:
        sol = final["sol"]
        result.update(
            curtail_mwh=sol["curtail_mwh"], curtail_rate=sol["curtail_rate"],
            curtail_wind_mwh=sol["curtail_wind_mwh"], curtail_pv_mwh=sol["curtail_pv_mwh"],
            avail_mwh=sol["avail_mwh"], emissions_tco2=sol["emissions_tco2"], cost=sol["cost"],
            ac=final["ac"]["summary"], ac_ok=final["ac"]["ok"],
            task_delivered_ratio=sol["task_delivered_ratio"],
            tasks_completed=sol["tasks_completed"], n_tasks=sol["n_tasks"],
            dc_energy_by_site_mwh=sol["dc_energy_by_site_mwh"],
            gen_energy_mwh=sol["gen_energy_mwh"],
            final_round=final["round"], rollback=bool(final.get("rollback")),
            # Round 3 附加字段（默认 0 / 空，不影响 Round 1/2 判读）
            migrated_gpuh=sol.get("migrated_gpuh"),
            migration_cost_usd=sol.get("migration_cost_usd"),
            ees_soc_mwh=sol.get("ees_soc_mwh"),
            ees_charge_mw=sol.get("ees_charge_mw"),
            ees_discharge_mw=sol.get("ees_discharge_mw"),
        )
        if keep_sol:
            # Round 3 独立复核用：把最终执行解一并返回（默认关闭，不影响既有产物）
            result["sol"] = sol
        if out_dir:
            _write_artifacts(out_dir, scen, strategy, sol, final, result, cfg)
    else:
        result.update(curtail_mwh=None, ac_ok=False)
    return result


def _snap_frozen(x, scen):
    """把冻结解的每行按 需求/行和 归一，消除 LP 数值容差造成的总量偏差。

    Gurobi 解满足 sum x = demand 到其可行性容差，直接回填为上下界后
    会出现 1e-6 量级的总量缺口，导致冻结模型不可行；这里做 1e-7 量级的修正。
    """
    demand = np.array([t["demand"] for t in scen["tasks"]], dtype=float)
    s = x.sum(axis=(1, 2))
    scale = np.where(s > 0, demand / np.maximum(s, 1e-12), 1.0)
    return x * scale[:, None, None]


def _case_from_scen(scen):
    """从冻结输入重建 pypower case（网架路径由 scenario.case_path 指定）。"""
    import matpower_io
    p = scen.get("case_path") or common.path("data", "raw", "matpower", "case14.m")
    if not os.path.isabs(p):
        p = common.path(p)
    mpc = matpower_io.parse_matpower_m(p)
    case = matpower_io.to_pypower_case(mpc)
    return case


def _write_artifacts(out_dir, scen, strategy, sol, final, result, cfg):
    import pandas as pd
    tag = "%s_%s" % (scen["name"], strategy)
    common.ensure_dir(out_dir)
    T = int(scen["T"])

    # 逐时记录
    import numpy as np
    rows = []
    ac_by_hour = final["ac"]["by_hour"]
    for t in range(T):
        row = dict(hour=t, wind_avail=scen["wind_avail"][t], wind_used=sol["wind_used"][t],
                   pv_avail=scen["pv_avail"][t], pv_used=sol["pv_used"][t],
                   curtail_mwh=(scen["wind_avail"][t] - sol["wind_used"][t]
                                + scen["pv_avail"][t] - sol["pv_used"][t]))
        for d in range(len(scen["dc_buses"])):
            row["pdc_site%d_mw" % d] = sol["pdc"][d][t]
        for g in range(len(scen["gen_bus"])):
            row["pg_g%d_mw" % (g + 1)] = sol["pg"][g][t]
        a = ac_by_hour[t]
        row["ac_converged"] = a["converged"]
        row["max_loading"] = a["max_loading"]
        row["max_loading_branch"] = a["max_loading_branch"]
        row["vm_min_loadbus"] = a["vmin"]
        row["vm_max_loadbus"] = a["vmax"]
        row["ac_loss_mw"] = a.get("loss_mw")
        rows.append(row)
    pd.DataFrame(rows).to_csv(os.path.join(out_dir, tag + "_timeseries.csv"), index=False, encoding="utf-8-sig")

    # 逐任务记录
    x = np.asarray(sol["x"], dtype=float)
    trows = []
    for j, tk in enumerate(scen["tasks"]):
        served = x[j].sum(axis=1)
        trows.append(dict(
            job=tk["job"], task=tk["task"], origin_site=tk["origin"],
            demand_gpuh=tk["demand"], served_gpuh=float(served.sum()),
            served_site0=float(served[0]), served_site1=float(served[1]), served_site2=float(served[2]),
            released_h=tk["release"], deadline_h=tk["deadline"],
            done_by_deadline=bool(np.all(np.abs(x[j][:, tk["deadline"] + 1:].sum()) < 1e-9)),
            later_slots_used=int(np.sum(x[j][:, tk["deadline"] + 1:] > 1e-9)),
        ))
    pd.DataFrame(trows).to_csv(os.path.join(out_dir, tag + "_tasks.csv"), index=False, encoding="utf-8-sig")

    # 逐时交流潮流记录
    ac_rows = []
    for t, bf in enumerate(final["ac"]["ac_flows"]):
        if bf is None:
            continue
        for l in range(len(bf["Sf"])):
            ac_rows.append(dict(hour=t, branch=l + 1,
                                fbus=scen["branch_from"][l], tbus=scen["branch_to"][l],
                                Sf_mva=round(float(bf["Sf"][l]), 5),
                                St_mva=round(float(bf["St"][l]), 5),
                                rate_mva=round(float(bf["rate"][l]), 5),
                                loading=round(float(max(bf["Sf"][l], bf["St"][l]) / bf["rate"][l]), 6)))
    pd.DataFrame(ac_rows).to_csv(os.path.join(out_dir, tag + "_ac_flows.csv"), index=False, encoding="utf-8-sig")

    np.savez_compressed(os.path.join(out_dir, tag + "_x.npz"), x=x,
                        demand=np.array([tk["demand"] for tk in scen["tasks"]], dtype=float),
                        origin=np.array([tk["origin"] for tk in scen["tasks"]], dtype=int))
    common.dump_json(result, os.path.join(out_dir, tag + "_result.json"))
