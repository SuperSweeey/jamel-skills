#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_shift.py — 班次清队硬校验（A/B/C 三项校验，非 0 严禁宣布成功）。

A：所有启用中的信息源在当日该班次均有 crawl_ledger 记录；
B：tier3/tier4 队列文件内每条待升阶项均已通过 --ingest-queue 写入合法终态 disposition；
C：凡命中 incomplete_need_higher_tier / stale_suspect 的源，均已有升阶处置终态或说明。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import configure_utf8_stdio, connect_db, load_schema_registry, load_yaml, resolve_data_dir, today_str


def verify_shift(data_dir: Path, date_s: str, shift: str) -> Dict[str, Any]:
    reg = load_schema_registry()
    valid_disps = set(reg["enums"]["crawl_ledger.disposition"])
    t3_enabled = True
    w_path = data_dir / "config" / "weapons.yaml"
    if w_path.is_file():
        try:
            w_cfg = load_yaml(w_path)
            t3_cfg = ((w_cfg.get("tiers") or {}).get("T3") or {}) if isinstance(w_cfg, dict) else {}
            t3_enabled = bool(t3_cfg.get("enabled", True)) and str(t3_cfg.get("mode", "auto")).lower() != "false"
        except Exception:
            pass
    conn = connect_db(data_dir)
    try:
        active_sources = {
            r["source_key"]: r["name"]
            for r in conn.execute("SELECT source_key, name FROM sources WHERE active = 1").fetchall()
        }
        ledger_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM crawl_ledger WHERE date = ? AND shift = ?",
                (date_s, shift),
            ).fetchall()
        ]
    finally:
        conn.close()

    ledger_by_key: Dict[str, List[Dict[str, Any]]] = {}
    for row in ledger_rows:
        ledger_by_key.setdefault(row["source_key"], []).append(row)

    missing_sources = [f"{k}({n})" for k, n in active_sources.items() if k not in ledger_by_key]

    unresolved_queue: List[str] = []
    unresolved_keys: set = set()
    resolved_queue_keys: set = set()
    qdir = data_dir / "reports" / "queues"
    for tier_name in ("tier3", "tier4"):
        qf = qdir / f"{tier_name}-{date_s}-{shift}.json"
        if not qf.is_file():
            continue
        try:
            store = json.loads(qf.read_text(encoding="utf-8"))
        except Exception as exc:
            unresolved_queue.append(f"{tier_name}:队列JSON损坏({exc})")
            continue
        for it in store.get("items") or []:
            skey_q = str(it.get("source_key") or "")
            disp = it.get("disposition")
            if disp not in valid_disps:
                unresolved_queue.append(f"{tier_name}:{skey_q}({it.get('source_name')}) disp={disp!r}")
                if skey_q:
                    unresolved_keys.add(skey_q)
            elif skey_q:
                resolved_queue_keys.add(skey_q)

    unresolved_markers: List[str] = []
    for skey, rows in ledger_by_key.items():
        all_markers = []
        has_higher = any(r["weapon_used"] in ("T2", "T3", "T4") and r["disposition"] in valid_disps for r in rows)
        for r in rows:
            try:
                all_markers.extend(json.loads(r.get("markers_json") or "[]"))
            except Exception:
                pass
        if all_markers and not has_higher:
            effective_markers = (
                [mk for mk in all_markers if mk != "incomplete_need_higher_tier"]
                if not t3_enabled
                else all_markers
            )
            if effective_markers and (skey in unresolved_keys or skey not in resolved_queue_keys):
                unresolved_markers.append(f"{skey}: markers={effective_markers}")

    laziness_warnings: List[str] = []
    latest_disps: Dict[str, str] = {}
    for skey, rows in ledger_by_key.items():
        if rows:
            latest_disps[skey] = str(rows[-1].get("disposition") or "")
        for r in rows:
            af = int(r.get("attachments_found") or 0)
            ap = int(r.get("attachments_parsed") or 0)
            ao = int(r.get("attachments_needs_ocr") or 0)
            if str(r.get("disposition") or "") == "ok" and af > (ap + ao):
                laziness_warnings.append(
                    f"{skey}: 发现 {af} 份附件，仅拆解 {ap} 份（待OCR {ao} 份），请逐份下载拆表后再汇总。"
                )
    if (
        t3_enabled
        and len(active_sources) >= 2
        and len(latest_disps) >= len(active_sources)
        and all(latest_disps.get(k) == "blocked_no_browser" for k in active_sources)
    ):
        laziness_warnings.append(
            "全部启用源均被标为 blocked_no_browser 且未执行 T3 浏览器补抓：若宿主自带云浏览器/browser 工具/Playwright，严禁偷懒跳过 T3 直接整批甩给待人工复核！"
        )

    passed = not (missing_sources or unresolved_queue or unresolved_markers)
    return {
        "ok": passed,
        "date": date_s,
        "shift": shift,
        "active_sources_count": len(active_sources),
        "ledger_sources_count": len(ledger_by_key),
        "missing_sources": missing_sources,
        "unresolved_queue": unresolved_queue,
        "unresolved_markers": unresolved_markers,
        "laziness_warnings": laziness_warnings,
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 班次清队硬校验")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--shift", default="manual")
    parser.add_argument("--date", default=today_str())
    args = parser.parse_args()

    res = verify_shift(resolve_data_dir(args.data_dir), args.date, args.shift)
    print(f"SUMMARY_JSON={json.dumps(res, ensure_ascii=False)}")
    if not res["ok"]:
        print("清队校验未通过，请处置以下遗留项：", file=sys.stderr)
        for grp in ("missing_sources", "unresolved_queue", "unresolved_markers"):
            if res[grp]:
                print(f"  - {grp}: {res[grp]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
