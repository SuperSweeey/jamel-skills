#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_integrity.py — 数据中枢自检套件（Schema 枚举 / 跨表逻辑不变量 / 源健康 / 隐私哨兵）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import privacy_guard
from common import configure_utf8_stdio, connect_db, load_schema_registry, resolve_data_dir, validate_job_enums


def run_integrity_checks(data_dir: Path) -> Dict[str, Any]:
    reg = load_schema_registry()
    conn = connect_db(data_dir)
    failures: List[str] = []
    warnings: List[str] = []

    try:
        # 1. SQLite 完整性
        chk = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if chk != "ok":
            failures.append(f"SQLite integrity_check={chk}")

        # 2. Schema 闭合枚举与跨表不变量
        jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs").fetchall()]
        for j in jobs:
            errs = validate_job_enums(j, reg)
            if errs:
                failures.append(f"jobs/{j['job_key']}: {'; '.join(errs)}")
            if j["verdict"] == "不符合" and j["decision"] == "未决策":
                failures.append(f"jobs/{j['job_key']}: verdict=不符合 但 decision=未决策")
            if j["apply_status"] == "已报名" and j["decision"] == "已决策·不报":
                failures.append(f"jobs/{j['job_key']}: 已报名 与 已决策·不报 矛盾")
            if j["verdict"] == "待核实" and j["status"] == "待投递":
                failures.append(f"jobs/{j['job_key']}: 待核实 禁止直接进入 待投递")

        # 3. 信息源枚举与健康检查（连续 >= 3 班失败告警）
        src_enums = reg.get("enums", {})
        all_srcs = conn.execute("SELECT * FROM sources").fetchall()
        for s in all_srcs:
            for col, ekey in (("platform", "sources.platform"), ("source_type", "sources.source_type"), ("priority_tier", "sources.priority_tier")):
                allowed = src_enums.get(ekey, [])
                if allowed and s[col] not in allowed:
                    failures.append(f"sources/{s['source_key']}: {ekey}={s[col]!r} 不在闭合枚举 {allowed} 内")
        for b in all_srcs:
            if b["active"] and (b["consecutive_failures"] or 0) >= 3:
                warnings.append(f"信息源连续失败 {b['consecutive_failures']} 次: {b['name']} ({b['source_key']}) -> {b['last_error']}")
            elif b["active"] and b["last_status"] in ("blocked_no_browser", "blocked_login", "blocked_captcha"):
                warnings.append(f"信息源处于阻塞待复核态({b['last_status']}): {b['name']} ({b['source_key']})")
    finally:
        conn.close()

    # 4. 配置目录 L3 隐私检查（同时覆盖 *.yaml 与 *.yml）
    cfg_dir = data_dir / "config"
    if cfg_dir.is_dir():
        cfg_files = sorted(list(cfg_dir.rglob("*.yaml")) + list(cfg_dir.rglob("*.yml")))
        for f in cfg_files:
            hits = privacy_guard.scan_file(f)
            if hits:
                failures.append(f"隐私哨兵命中 L3 敏感信息: {f.name} -> {hits}")

    return {
        "ok": len(failures) == 0,
        "jobs_checked": len(jobs),
        "failures": failures,
        "warnings": warnings,
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 数据中枢自动化完整性自检")
    parser.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args()

    res = run_integrity_checks(resolve_data_dir(args.data_dir))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
