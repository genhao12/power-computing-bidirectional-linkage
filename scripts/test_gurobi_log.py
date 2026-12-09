# -*- coding: utf-8 -*-
import os, sys
from gurobipy import Model, GRB
sys.stdout.reconfigure(encoding="utf-8")
paths = [
    r"R:\绿电消纳的电力-算力双向联动调控方法\results\v70_unified\base\logs\gurobi.log",
    r"R:\支撑绿电消纳的电-算-碳协同联动机制\results\_gurobi_test\gurobi.log",
    r"C:\Users\genhao\AppData\Local\Temp\gurobi_test.log",
]
for p in paths:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        m = Model()
        m.Params.LogFile = p
        m.addVar()
        m.optimize()
        m.dispose()
        print("OK  ", p)
    except Exception as e:
        print("FAIL", p, "->", type(e).__name__, str(e)[:120])
