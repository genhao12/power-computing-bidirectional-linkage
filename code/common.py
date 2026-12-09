# -*- coding: utf-8 -*-
"""公共工具：路径、JSON 读写、哈希、日志、确定性设置。"""
import hashlib
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
RAW = os.path.join(DATA, "raw")
PROC = os.path.join(DATA, "processed")
RESULTS = os.path.join(ROOT, "results")
CONFIG = os.path.join(ROOT, "config")

for _d in (DATA, PROC, RESULTS):
    os.makedirs(_d, exist_ok=True)


def path(*parts):
    return os.path.join(ROOT, *parts)


def load_json(p):
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(obj, p, indent=2):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent, sort_keys=False)
    return p


def sha256_file(p, chunk=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_obj(obj):
    """对 Python 对象的规范化 JSON 取哈希，用于冻结配置指纹。"""
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def relpath(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def ensure_dir(p):
    os.makedirs(p, exist_ok=True)
    return p


def now_stamp():
    import time
    return time.strftime("%Y%m%dT%H%M%S")
