# -*- coding: utf-8 -*-
"""环境自检：解释器、依赖包、Gurobi 许可证（最小可解模型）、代码版本指纹。

用法:
    python code/env_check.py
输出:
    results/env_report.json   环境与许可证记录
    stdout                     人读表
"""
import glob
import hashlib
import json
import os
import platform
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

try:
    from importlib.metadata import version as _dist_version
except Exception:  # noqa: BLE001
    _dist_version = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "env_report.json")

LICENSE_CANDIDATES = [
    os.environ.get("GRB_LICENSE_FILE"),
    r"C:\gurobi\gurobi.lic",
    os.path.join(os.path.expanduser("~"), "gurobi.lic"),
    r"D:\Programs\gurobi\win64\bin\gurobi.lic",
]


def find_license():
    for p in LICENSE_CANDIDATES:
        if p and os.path.exists(p):
            return p
    return None


def pkg_version(name):
    try:
        mod = __import__(name)
    except Exception as e:  # noqa: BLE001
        return {"installed": False, "error": str(e)}
    ver = getattr(mod, "__version__", None)
    if ver is None and _dist_version is not None:
        try:
            ver = _dist_version(name)
        except Exception:  # noqa: BLE001
            ver = "?"
    if callable(ver):
        ver = ".".join(str(v) for v in ver())
    return {"installed": True, "version": ver}


def code_fingerprint():
    files = sorted(glob.glob(os.path.join(ROOT, "code", "*.py"))) + \
            sorted(glob.glob(os.path.join(ROOT, "config", "*")))
    out = {}
    for f in files:
        with open(f, "rb") as fh:
            out[os.path.relpath(f, ROOT).replace("\\", "/")] = hashlib.sha256(fh.read()).hexdigest()
    return out


def gurobi_probe():
    """用一个最小可解模型确认许可证可用。"""
    lic = find_license()
    if lic and not os.environ.get("GRB_LICENSE_FILE"):
        os.environ["GRB_LICENSE_FILE"] = lic
    info = {"license_file_found": lic, "env_GRB_LICENSE_FILE": os.environ.get("GRB_LICENSE_FILE")}
    try:
        import gurobipy as gp
        from gurobipy import GRB
    except Exception as e:  # noqa: BLE001
        info.update(ok=False, error="import gurobipy failed: %s" % e)
        return info
    info["gurobipy_version"] = ".".join(str(v) for v in gp.gurobi.version())
    try:
        m = gp.Model("license_probe")
        m.setParam("OutputFlag", 0)
        x = m.addVar(lb=0, ub=2, name="x")
        y = m.addVar(lb=0, ub=2, name="y")
        m.addConstr(x + y >= 1, name="c0")
        m.setObjective(x + y, GRB.MINIMIZE)
        m.optimize()
        info.update(ok=(m.Status == GRB.OPTIMAL), status=m.Status,
                    status_text={2: "OPTIMAL"}.get(m.Status, str(m.Status)),
                    obj=m.ObjVal if m.NumVars > 0 else None)
        info["solver_version"] = ".".join(str(v) for v in gp.gurobi.version())
    except Exception as e:  # noqa: BLE001
        info.update(ok=False, error="solve failed: %s" % e)
    return info


def main():
    report = {
        "platform": platform.platform(),
        "python": sys.version,
        "python_executable": sys.executable,
        "packages": {n: pkg_version(n) for n in ["numpy", "pandas", "scipy", "gurobipy", "pypower", "yaml", "matplotlib"]},
        "gurobi": gurobi_probe(),
        "code_sha256": code_fingerprint(),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print("Python      :", report["python"].splitlines()[0])
    print("Executable  :", report["python_executable"])
    print("Platform    :", report["platform"])
    print("-" * 78)
    for n, p in report["packages"].items():
        print("%-12s: %s" % (n, p.get("version") if p.get("installed") else "MISSING (%s)" % p.get("error")))
    print("-" * 78)
    g = report["gurobi"]
    print("Gurobi OK   :", g.get("ok"))
    print("gurobipy    :", g.get("gurobipy_version"))
    print("license file:", g.get("license_file_found"))
    if g.get("error"):
        print("Gurobi error:", g["error"])
    print("-" * 78)
    print("code files  : %d 个，指纹写入 %s" % (len(report["code_sha256"]), os.path.relpath(OUT, ROOT)))
    print("[OK] 环境自检完成" if g.get("ok") else "[BLOCKED] Gurobi 许可证不可用，见上")
    return 0 if g.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
