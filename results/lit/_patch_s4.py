import io
p="code/make_section4.py"; t=io.open(p,encoding="utf-8").read()
t=t.replace('for r in pi_s[(pi_s.planner == "naive")].itertuples())',
            'for r in pi_s[(pi_s.planner == "naive") & (pi_s.tie_break == "none")].itertuples())')
t=t.replace('float(pi_s[(pi_s.strategy == "B") & (pi_s.planner == "naive")].curtail_plan.iloc[0])',
            'float(pi_s[(pi_s.strategy == "B") & (pi_s.planner == "naive") & (pi_s.tie_break == "none")].curtail_plan.iloc[0])')
t=t.replace('float(pi_s[(pi_s.strategy == "B") & (pi_s.planner == "naive")].curtail_real.iloc[0])',
            'float(pi_s[(pi_s.strategy == "B") & (pi_s.planner == "naive") & (pi_s.tie_break == "none")].curtail_real.iloc[0])')
io.open(p,"w",encoding="utf-8").write(t)
print("patched")
