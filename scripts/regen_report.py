# -*- coding: utf-8 -*-
import json, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code"))
import common, run_all
d = common.load_json(common.path("results", "run_round1c", "summary.json"))
run_all._write_report(common.path("results", "run_round1c"), d["meta"], d["groups"], d["pairs"], d["caps"])
print("regenerated")
