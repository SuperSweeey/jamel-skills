#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
human_relay.py — 无浏览器 / 受限环境「人机接力」与队列安全收口工具。

用途（专为不能操作浏览器/不能操控桌面的 Agent 设计）：
  1. export-tasks：把待人工补看的 T3/T4 队列与缺正文岗位生成清晰的 Markdown 接力清单；
  2. close-pending：用规范终态（如 blocked_no_browser / disabled）安全闭合未处理队列并产出接力清单，
                   让 verify_shift.py 如实通过、绝不卡死整班；
  3. ingest-text：接收用户贴回的公告正文（或 Agent 用 WebFetch/WebSearch 拿到的文本），
                  自动抽要素 + pre_screen 预筛 + 已报名门禁 + 写库 + 刷新看板；
  4. ingest-attach：接收用户上传/下载的 .xlsx/.docx/.pdf 岗位表，自动拆表预筛入库 + 刷新看板。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attach_extract
import hub_cli
import pre_screen
import probe_runner
import render_report
from common import configure_utf8_stdio, connect_db, load_yaml, now_iso, resolve_data_dir, today_str


def _collect_pending_items(data_dir: Path, date_s: str, shift: str) -> List[Dict[str, Any]]:
    qdir = data_dir / "reports" / "queues"
    items: List[Dict[str, Any]] = []
    for tier_name in ("tier3", "tier4"):
        qf = qdir / f"{tier_name}-{date_s}-{shift}.json"
        if not qf.is_file():
            continue
        try:
            store = json.loads(qf.read_text(encoding="utf-8"))
        except Exception:
            continue
        for it in store.get("items") or []:
            disp = it.get("disposition")
            if not disp or disp in ("blocked_no_browser", "blocked_login", "blocked_captcha", "device_offline", "real_error"):
                items.append({**it, "tier": tier_name.upper()})
    return items


def _safe_token(val: str, label: str) -> str:
    s = str(val or "").strip()
    if not s or not re.fullmatch(r"[A-Za-z0-9_-]+", s):
        raise ValueError(f"非法 {label} 参数: {val!r}")
    return s


def export_tasks(data_dir: Path, date_s: str, shift: str) -> Dict[str, Any]:
    date_s = _safe_token(date_s, "date")
    shift = _safe_token(shift, "shift")
    items = _collect_pending_items(data_dir, date_s, shift)
    conn = connect_db(data_dir)
    try:
        unverified_jobs = [
            dict(r)
            for r in conn.execute(
                "SELECT job_key, unit, title, source_name, source_url FROM jobs WHERE status = '待核实' AND major_requirement = '' ORDER BY first_seen_date DESC LIMIT 20"
            ).fetchall()
        ]
    finally:
        conn.close()

    lines = [
        f"# 待人工接力补看清单（{date_s} / {shift}）",
        "",
        f"> 生成时间：{now_iso()}",
        "> 说明：以下信息源因动态渲染、登录墙或当前 Agent 无浏览器权限未能自动抓全。",
        "> 接力方法（任选其一，仅需 30 秒）：",
        "> 1. 点开链接后复制公告正文，直接贴回给 Agent；",
        "> 2. 若页面里有岗位表附件（`.xlsx` / `.docx` / `.pdf`），下载后发给 Agent 或执行 `human_relay.py ingest-attach`。",
        "",
        "## 一、需补看的信息源 / 搜词",
        "",
    ]
    if items:
        for idx, it in enumerate(items, 1):
            url_or_q = it.get("entry_url") or it.get("search_query") or "-"
            lines.append(f"### {idx}. {it.get('source_name') or it.get('source_key')} (`{it['tier']}` · 状态：`{it.get('disposition') or '待接力'}`)")
            lines.append(f"- **source_key**: `{it.get('source_key')}`")
            lines.append(f"- **直达链接 / 搜词**: {url_or_q}")
            lines.append(f"- **阻塞原因**: {it.get('reason') or it.get('error') or '需浏览器渲染或登录态'}")
            lines.append("")
    else:
        lines.append("本班无阻塞信息源。")

    if unverified_jobs:
        lines.extend(["", "## 二、待补充专业要求的岗位线索", ""])
        for j in unverified_jobs:
            lines.append(f"- **{j['unit']} · {j['title']}** (`{j['job_key']}`) — {j['source_url'] or '无链接'}")

    out_path = data_dir / "reports" / f"human-relay-{date_s}-{shift}.md"
    latest_path = data_dir / "reports" / "latest-human-relay.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines) + "\n"
    out_path.write_text(text, encoding="utf-8")
    latest_path.write_text(text, encoding="utf-8")
    return {
        "ok": True,
        "relay_path": str(out_path),
        "latest_relay_path": str(latest_path),
        "pending_sources_count": len(items),
        "unverified_jobs_count": len(unverified_jobs),
    }


def close_pending(
    data_dir: Path,
    date_s: str,
    shift: str,
    tier3_reason: str = "blocked_no_browser",
    tier4_reason: str = "disabled",
) -> Dict[str, Any]:
    """用规范终态安全关闭所有未决队列并生成人工接力清单。"""
    date_s = _safe_token(date_s, "date")
    shift = _safe_token(shift, "shift")
    from common import load_schema_registry
    valid_disps = set(load_schema_registry()["enums"]["crawl_ledger.disposition"])
    qdir = data_dir / "reports" / "queues"
    closed_total = 0

    for tier_name, weapon, reason in (("tier3", "T3", tier3_reason), ("tier4", "T4", tier4_reason)):
        qf = qdir / f"{tier_name}-{date_s}-{shift}.json"
        if not qf.is_file():
            continue
        try:
            store = json.loads(qf.read_text(encoding="utf-8"))
        except Exception:
            continue
        tier_run_id = store.get("run_id") or f"{date_s}#{shift}#relay-{tier_name}"
        tier_closed: List[Dict[str, Any]] = []
        for it in store.get("items") or []:
            if it.get("disposition") in valid_disps:
                continue
            tier_closed.append({
                "source_key": it["source_key"],
                "source_name": it.get("source_name") or it["source_key"],
                "weapon_used": weapon,
                "disposition": reason if reason in valid_disps else "blocked_no_browser",
                "links": [],
                "error": it.get("reason") or f"无浏览器/未授权，已转人工接力 ({reason})",
            })
        if tier_closed:
            tmp_res = qdir / f"relay-close-{tier_name}-{date_s}-{shift}.json"
            tmp_res.write_text(json.dumps({"run_id": tier_run_id, "items": tier_closed}, ensure_ascii=False, indent=2), encoding="utf-8")
            probe_runner.ingest_queue(data_dir, tmp_res, date_s, shift)
            closed_total += len(tier_closed)

    exp = export_tasks(data_dir, date_s, shift)
    return {
        "ok": True,
        "closed_count": closed_total,
        "relay_path": exp["relay_path"],
        "pending_sources_count": exp["pending_sources_count"],
    }


def _extract_fields_from_text(text: str) -> Dict[str, str]:
    major_m = re.search(r"(?:专业要求|专业|学科)[：:]\s*([^\n。；;]{2,80})", text)
    edu_m = re.search(r"(?:学历要求|学历|学位)[：:]\s*([^\n。；;]{2,40})", text)
    cohort_m = re.search(r"(?:招聘对象|届别|面向)[：:]\s*([^\n。；;]{2,50})", text)
    dl_m = re.search(r"(?:截止时间|报名截止|截止日期|截至)[：:\s]*?(20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2})", text)
    if not dl_m:
        dl_m = re.search(r"(20\d{2}-\d{1,2}-\d{1,2})", text)
    dl_val = ""
    if dl_m:
        nums = re.findall(r"\d+", dl_m.group(1))
        if len(nums) >= 3:
            try:
                from datetime import date as _d
                dl_val = _d(int(nums[0]), int(nums[1]), int(nums[2])).isoformat()
            except ValueError:
                dl_val = ""
    return {
        "major_requirement": major_m.group(1).strip() if major_m else "",
        "education_requirement": edu_m.group(1).strip() if edu_m else "",
        "cohort_requirement": cohort_m.group(1).strip() if cohort_m else "",
        "deadline": dl_val,
    }


def ingest_text(
    data_dir: Path,
    source_key: str,
    text: str,
    *,
    url: str = "",
    unit: str = "",
    title: str = "",
    date_s: str = "",
    shift: str = "relay",
) -> Dict[str, Any]:
    import secrets
    date_s = _safe_token(date_s or today_str(), "date")
    shift = _safe_token(shift, "shift")
    safe_url = hub_cli._validate_http_url(url, "url")
    extracted = _extract_fields_from_text(text)
    conn = connect_db(data_dir)
    try:
        src_row = conn.execute("SELECT * FROM sources WHERE source_key = ?", (source_key,)).fetchone()
        sname = src_row["name"] if src_row else source_key
        tier = src_row["priority_tier"] if src_row else "top2"
    finally:
        conn.close()

    job_item = {
        "unit": unit or sname,
        "title": title or "人工接力补录公告",
        "source_url": safe_url,
        "major_requirement": extracted["major_requirement"],
        "education_requirement": extracted["education_requirement"],
        "cohort_requirement": extracted["cohort_requirement"],
        "deadline": extracted["deadline"],
        "text": text,
    }

    qdir = data_dir / "reports" / "queues"
    qdir.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_hex(3)
    payload_file = qdir / f"relay-text-{date_s}-{shift}-{tok}.json"
    payload_file.write_text(
        json.dumps({
            "run_id": f"{date_s}#{shift}#relay#{tok}",
            "items": [{
                "source_key": source_key,
                "source_name": sname,
                "priority_tier": tier,
                "weapon_used": "T3",
                "disposition": "ok",
                "links": [{"title": job_item["title"], "url": safe_url}] if safe_url else [],
                "jobs": [job_item],
                "evidence_samples": [f"{date_s} | {job_item['title'][:50]}"],
            }]
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    res = probe_runner.ingest_queue(data_dir, payload_file, date_s, shift)
    dash = render_report.render_dashboard_only(data_dir)
    return {"ok": True, **res, "extracted": extracted, "dashboard_path": str(dash)}


def ingest_attach(
    data_dir: Path,
    source_key: str,
    file_path: Path,
    *,
    url: str = "",
    unit: str = "",
    date_s: str = "",
    shift: str = "relay",
) -> Dict[str, Any]:
    date_s = _safe_token(date_s or today_str(), "date")
    shift = _safe_token(shift, "shift")
    try:
        ext_res = attach_extract.extract(file_path)
    except Exception as exc:
        return {"ok": False, "error": f"附件解析异常: {exc}"}
    if ext_res.get("error"):
        return {"ok": False, "error": ext_res["error"]}

    conn = connect_db(data_dir)
    try:
        src_row = conn.execute("SELECT * FROM sources WHERE source_key = ?", (source_key,)).fetchone()
        sname = src_row["name"] if src_row else source_key
    finally:
        conn.close()

    safe_url = url.strip() if url.strip().lower().startswith(("http://", "https://")) else ""
    jobs = pre_screen.jobs_from_extract(ext_res, default_unit=unit or sname, source_url=safe_url)
    for j in jobs:
        j["attachment_url"] = ""
        prev_ex = str(j.get("raw_excerpt") or "").strip()
        prov = f"人工附件:{file_path.name}"
        j["raw_excerpt"] = f"{prev_ex} | {prov}" if prev_ex else prov

    qdir = data_dir / "reports" / "queues"
    qdir.mkdir(parents=True, exist_ok=True)
    tok = uuid.uuid4().hex[:6]
    payload_file = qdir / f"relay-attach-{date_s}-{shift}-{tok}.json"
    payload_file.write_text(
        json.dumps({
            "run_id": f"{date_s}#{shift}#attach#{int(time.time())}#{tok}",
            "items": [{
                "source_key": source_key,
                "source_name": sname,
                "weapon_used": "T3",
                "disposition": "ok" if jobs else "empty",
                "links": [{"title": f"附件拆表({len(jobs)}岗)", "url": safe_url}] if safe_url else [],
                "jobs": jobs,
                "evidence_samples": [f"{date_s} | 附件拆出 {len(jobs)} 岗"],
            }]
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    res = probe_runner.ingest_queue(data_dir, payload_file, date_s, shift)
    dash = render_report.render_dashboard_only(data_dir)
    return {"ok": True, **res, "jobs_extracted": len(jobs), "needs_ocr": bool(ext_res.get("needs_ocr")), "dashboard_path": str(dash)}


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 无浏览器人机接力工具")
    parser.add_argument("--data-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export-tasks", help="生成待人工接力补看清单")
    p_exp.add_argument("--date", default=today_str())
    p_exp.add_argument("--shift", default="manual")

    p_cls = sub.add_parser("close-pending", help="以规范终态安全收口未决队列并产出接力清单")
    p_cls.add_argument("--date", default=today_str())
    p_cls.add_argument("--shift", default="manual")
    p_cls.add_argument("--tier3-reason", default="blocked_no_browser")
    p_cls.add_argument("--tier4-reason", default="disabled")

    p_txt = sub.add_parser("ingest-text", help="导入用户粘贴或 WebFetch 抓取的公告正文并预筛")
    p_txt.add_argument("--source-key", required=True)
    p_txt.add_argument("--url", default="")
    p_txt.add_argument("--unit", default="")
    p_txt.add_argument("--title", default="")
    p_txt.add_argument("--text", default="")
    p_txt.add_argument("--text-file", type=Path, default=None)
    p_txt.add_argument("--date", default=today_str())
    p_txt.add_argument("--shift", default="relay")

    p_att = sub.add_parser("ingest-attach", help="导入用户提交的附件岗位表并拆表预筛")
    p_att.add_argument("--source-key", required=True)
    p_att.add_argument("--file", type=Path, required=True)
    p_att.add_argument("--url", default="")
    p_att.add_argument("--unit", default="")
    p_att.add_argument("--date", default=today_str())
    p_att.add_argument("--shift", default="relay")

    args = parser.parse_args()
    data_dir = resolve_data_dir(args.data_dir)
    if args.cmd == "export-tasks":
        print(json.dumps(export_tasks(data_dir, args.date, args.shift), ensure_ascii=False, indent=2))
    elif args.cmd == "close-pending":
        print(json.dumps(close_pending(data_dir, args.date, args.shift, args.tier3_reason, args.tier4_reason), ensure_ascii=False, indent=2))
    elif args.cmd == "ingest-text":
        body = args.text_file.read_text(encoding="utf-8") if args.text_file else args.text
        print(json.dumps(ingest_text(data_dir, args.source_key, body, url=args.url, unit=args.unit, title=args.title, date_s=args.date, shift=args.shift), ensure_ascii=False, indent=2))
    elif args.cmd == "ingest-attach":
        print(json.dumps(ingest_attach(data_dir, args.source_key, args.file, url=args.url, unit=args.unit, date_s=args.date, shift=args.shift), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
