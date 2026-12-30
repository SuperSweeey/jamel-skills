#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hub_cli.py — 便携式岗位数据中枢唯一读写 CLI 与共享服务层。

提供：
- brief：≤ 6 KB 实时摘要（开口先读活库原则，防撑爆 Agent 上下文）
- list / search：服务端真分页筛选与历史全文搜索
- upsert-jobs / decide / apply：带闭合枚举校验与同事务历史留痕的写入
- source probe / add / list / toggle：网址试探与信息源维护（双向同步 sources.yaml）
- export / dashboard / serve / prune
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import sqlite3
import ssl
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (
    ASSETS_DIR,
    configure_utf8_stdio,
    connect_db,
    export_db_sources_to_yaml,
    load_schema_registry,
    load_yaml,
    make_key,
    now_iso,
    resolve_data_dir,
    today_str,
    validate_job_enums,
)

TRACKING_PROGRESS_KEYWORDS = (
    "笔试", "面试", "入围", "准考证", "成绩", "递补", "体检", "考察", "公示", "录用", "延期", "资格复审",
)


# ------------------------------------------------------------------ 公共查询与已报名门禁

def load_applied_units(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM applied_units ORDER BY unit_name").fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        aliases = json.loads(r["aliases_json"] or "[]")
        out.append({
            "unit_key": r["unit_key"],
            "unit_name": r["unit_name"],
            "aliases": aliases,
            "applied_at": r["applied_at"] or "",
            "latest_progress": r["latest_progress"] or "",
            "note": r["note"] or "",
        })
    return out


def match_applied_unit(text: str, applied_units: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    hay = (text or "").strip().lower()
    if not hay:
        return None
    for au in applied_units:
        names = [au["unit_name"]] + list(au.get("aliases") or [])
        for name in names:
            n = str(name or "").strip().lower()
            if len(n) >= 2 and n in hay:
                return au
    return None


def _classify_job_bucket(j: Dict[str, Any]) -> str:
    st = str(j.get("status") or "")
    vd = str(j.get("verdict") or "")
    dec = str(j.get("decision") or "")
    app = str(j.get("apply_status") or "")
    if st == "未通过·已结束":
        return "closed"
    if st == "不报考" or (dec == "已决策·不报" and app != "已报名"):
        return "noapply"
    if st == "待我决策" and vd != "待核实":
        return "decide"
    if st == "待核实" or (st == "待我决策" and vd == "待核实"):
        return "unverified"
    if st in ("已投递·等通知", "笔试面试中", "已通过", "已报追踪") or app == "已报名":
        return "active"
    if st == "待投递" or dec == "已决策·报":
        return "want"
    return "decide"


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _csv_safe(val: Any) -> Any:
    if not isinstance(val, str):
        return val
    if val and (val[0] in ("=", "+", "-", "@", "\t", "\r", "\n") or val.lstrip()[:1] in ("=", "+", "-", "@")):
        return "'" + val
    return val


def get_overview_metrics(conn: sqlite3.Connection, date_s: Optional[str] = None) -> Dict[str, Any]:
    """首页与全部岗位分段统计的唯一真值源：
    同时返回「今日采集进度」（爬了多少 / 看了多少 / 今日新增能报）
    与「全库岗位状态分档」（全部 / 能报 / 待我决策 / 我想报·待投递 / 已报名·进行中 / 不报考 / 待核实 / 已结束）。
    """
    today = date_s or today_str()
    three_days = (date.fromisoformat(today) + timedelta(days=3)).isoformat()

    # 当日采集汇总：按 source_key 先取 MAX 再 SUM，避免一日双班重复累计同一批公告与岗位
    led_today = conn.execute(
        """
        SELECT COUNT(*) AS srcs,
               COALESCE(SUM(anns), 0) AS anns,
               COALESCE(SUM(new_urls), 0) AS new_urls,
               COALESCE(SUM(raw_posts), 0) AS raw_posts,
               COALESCE(SUM(eligible), 0) AS eligible
        FROM (
            SELECT source_key,
                   MAX(announcements_seen) AS anns,
                   SUM(new_urls_count) AS new_urls,
                   MAX(raw_postings_scanned) AS raw_posts,
                   MAX(matched_count + inspect_count) AS eligible
            FROM crawl_ledger
            WHERE date = ?
            GROUP BY source_key
        )
        """,
        (today,),
    ).fetchone()
    led_total = conn.execute(
        """
        SELECT COALESCE(SUM(announcements_seen), 0) AS anns,
               COALESCE(SUM(raw_postings_scanned), 0) AS raw_posts,
               MAX(date) AS last_date
        FROM crawl_ledger
        """
    ).fetchone()

    jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY first_seen_date DESC, updated_at DESC").fetchall()]
    by_status: Dict[str, int] = {}
    by_verdict: Dict[str, int] = {}
    eligible_total = 0
    pending_decision = 0
    want_to_apply = 0
    applied_in_progress = 0
    not_applying = 0
    unverified = 0
    closed = 0

    pending_decision_items: List[Dict[str, Any]] = []
    today_new_eligible_items: List[Dict[str, Any]] = []

    for j in jobs:
        st = str(j.get("status") or "")
        vd = str(j.get("verdict") or "")
        dec = str(j.get("decision") or "")
        app = str(j.get("apply_status") or "")
        by_status[st] = by_status.get(st, 0) + 1
        by_verdict[vd] = by_verdict.get(vd, 0) + 1

        is_eligible = vd in ("明确符合", "重点亲检", "可能符合")
        if is_eligible:
            eligible_total += 1
            if j.get("first_seen_date") == today and st not in ("不报考", "未通过·已结束"):
                today_new_eligible_items.append(j)

        bucket = _classify_job_bucket(j)
        if bucket == "closed":
            closed += 1
        elif bucket == "noapply":
            not_applying += 1
        elif bucket == "decide":
            pending_decision += 1
            pending_decision_items.append(j)
        elif bucket == "unverified":
            unverified += 1
        elif bucket == "active":
            applied_in_progress += 1
        elif bucket == "want":
            want_to_apply += 1

    tier_rank = {"top1": 1, "top2": 2, "top3": 3}
    pending_decision_items.sort(
        key=lambda x: (
            tier_rank.get(str(x.get("priority_tier") or "top3"), 9),
            0 if x.get("deadline") else 1,
            str(x.get("deadline") or "9999-99-99"),
            str(x.get("first_seen_date") or ""),
        )
    )

    urgent_deadlines = [
        j
        for j in jobs
        if j.get("deadline")
        and today <= str(j.get("deadline")) <= three_days
        and j.get("status") not in ("不报考", "未通过·已结束", "已通过")
    ]
    urgent_deadlines.sort(key=lambda x: str(x.get("deadline")))

    # 以 ledger 与岗位首见口径取更真实的今日新增能报
    today_eligible_count = max(int(led_today["eligible"] or 0), len(today_new_eligible_items))
    today_postings_reviewed = max(int(led_today["raw_posts"] or 0), sum(1 for j in jobs if j.get("first_seen_date") == today))
    active_sources = conn.execute("SELECT COUNT(*) FROM sources WHERE active = 1").fetchone()[0]
    total_sources = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]

    return {
        "date": today,
        "last_crawl_date": led_total["last_date"] or "",
        "active_sources": active_sources,
        "total_sources": total_sources,
        # 今日采集统计
        "today_crawled_sources": int(led_today["srcs"] or 0),
        "today_announcements_seen": int(led_today["anns"] or 0),
        "today_new_urls": int(led_today["new_urls"] or 0),
        "today_postings_reviewed": today_postings_reviewed,
        "today_eligible": today_eligible_count,
        "total_crawled_announcements": int(led_total["anns"] or 0),
        "total_postings_reviewed": int(led_total["raw_posts"] or 0),
        # 全库岗位状态分档
        "total_jobs": len(jobs),
        "eligible_total": eligible_total,
        "pending_decision": pending_decision,
        "want_to_apply": want_to_apply,
        "applied_in_progress": applied_in_progress,
        "not_applying": not_applying,
        "unverified": unverified,
        "closed": closed,
        "by_status": by_status,
        "by_verdict": by_verdict,
        # 首页直显清单
        "pending_decision_items": pending_decision_items[:30],
        "today_new_eligible_items": today_new_eligible_items[:20],
        "urgent_deadlines_3d": urgent_deadlines[:10],
    }


def _validate_http_url(url: str, field_name: str = "url") -> str:
    u = str(url or "").strip()
    if not u:
        return ""
    low = u.lower()
    if not (low.startswith("http://") or low.startswith("https://")):
        raise ValueError(f"非法 {field_name}: 仅允许 http:// 或 https:// 协议")
    return u


def _md_cell(val: Any) -> str:
    return str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip() or "-"


def get_brief_data(conn: sqlite3.Connection, max_bytes: int = 6000, data_dir: Optional[Path] = None) -> Dict[str, Any]:
    inbox_absorbed = 0
    co_manage_info: Dict[str, Any] = {}
    if data_dir is not None:
        import co_manage
        absorb_res = co_manage.absorb_inbox(conn, data_dir)
        inbox_absorbed = int(absorb_res.get("applied") or 0)
        unacked = co_manage.get_unacked_human_actions(data_dir, limit=10)
        recent = co_manage.load_actions(data_dir, limit=5)
        co_manage_info = {
            "sync_doc": "USER_SYNC.md",
            "inbox_absorbed_now": inbox_absorbed,
            "unacked_human_actions": len(unacked),
            "recent_human_actions": [
                {
                    "ts": a.get("ts"),
                    "action": a.get("action"),
                    "summary": a.get("summary"),
                    "note": a.get("note", ""),
                    "acked": bool(a.get("acked_by_agent")),
                }
                for a in recent
            ],
        }

    ov = get_overview_metrics(conn)
    applied = load_applied_units(conn)

    unhealthy_total = conn.execute(
        "SELECT COUNT(*) FROM sources WHERE active = 1 AND consecutive_failures >= 2"
    ).fetchone()[0]
    unhealthy_sources = [
        dict(r)
        for r in conn.execute(
            """
            SELECT source_key, name, last_status, consecutive_failures, last_error
            FROM sources
            WHERE active = 1 AND consecutive_failures >= 2
            ORDER BY consecutive_failures DESC LIMIT 5
            """
        ).fetchall()
    ]
    for us in unhealthy_sources:
        us["last_error"] = str(us.get("last_error") or "")[:90]

    latest_shift = conn.execute(
        "SELECT date, shift, generated_at, verify_passed, markdown_path FROM shift_reports ORDER BY id DESC LIMIT 1"
    ).fetchone()

    def _compact(j: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "job_key": j.get("job_key"),
            "unit": j.get("unit"),
            "title": j.get("title"),
            "verdict": j.get("verdict"),
            "inspect_tag": j.get("inspect_tag"),
            "status": j.get("status"),
            "deadline": j.get("deadline"),
            "priority_tier": j.get("priority_tier"),
            "source_url": j.get("source_url"),
        }

    def _compact_applied(u: Dict[str, Any]) -> Dict[str, Any]:
        return {"unit_name": str(u["unit_name"])[:40], "aliases": [str(a)[:20] for a in (u.get("aliases") or [])[:4]], "latest_progress": str(u.get("latest_progress") or "")[:20]}

    brief = {
        "generated_at": now_iso(),
        "total_jobs": ov["total_jobs"],
        "today_stats": {
            "crawled_sources": ov["today_crawled_sources"],
            "announcements_seen": ov["today_announcements_seen"],
            "new_urls": ov["today_new_urls"],
            "postings_reviewed": ov["today_postings_reviewed"],
            "today_eligible": ov["today_eligible"],
        },
        "job_summary": {
            "eligible_total": ov["eligible_total"],
            "pending_decision": ov["pending_decision"],
            "want_to_apply": ov["want_to_apply"],
            "applied_in_progress": ov["applied_in_progress"],
            "not_applying": ov["not_applying"],
            "unverified": ov["unverified"],
            "closed": ov["closed"],
        },
        "by_status": ov["by_status"],
        "by_verdict": ov["by_verdict"],
        "applied_units_total": len(applied),
        "applied_units": [_compact_applied(u) for u in applied[:15]],
        "urgent_deadlines_3d": [_compact(j) for j in ov["urgent_deadlines_3d"]],
        "actionable_top10": [_compact(j) for j in ov["pending_decision_items"][:10]],
        "unhealthy_sources_total": unhealthy_total,
        "unhealthy_sources": unhealthy_sources,
        "latest_shift": dict(latest_shift) if latest_shift else None,
    }
    if co_manage_info:
        brief["co_manage"] = co_manage_info

    # 多级自适应硬裁剪，确保任何数据规模下严格 <= max_bytes
    def _size() -> int:
        return len(json.dumps(brief, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    trim_steps = [
        lambda: brief.update(actionable_top10=brief["actionable_top10"][:5], urgent_deadlines_3d=brief["urgent_deadlines_3d"][:5], unhealthy_sources=brief["unhealthy_sources"][:3]),
        lambda: brief.update(applied_units=brief["applied_units"][:8], truncated=True),
        lambda: (brief["co_manage"].update(recent_human_actions=brief["co_manage"]["recent_human_actions"][:2]) if "co_manage" in brief else None),
        lambda: brief.update(actionable_top10=brief["actionable_top10"][:3], urgent_deadlines_3d=brief["urgent_deadlines_3d"][:3], applied_units=brief["applied_units"][:4], unhealthy_sources=brief["unhealthy_sources"][:2], truncated=True),
        lambda: brief.update(actionable_top10=[], urgent_deadlines_3d=[], applied_units=[], unhealthy_sources=[], truncated=True),
    ]
    for step in trim_steps:
        if _size() <= max_bytes:
            break
        step()
    return brief


def list_jobs(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    verdict: str = "",
    track: str = "",
    source_key: str = "",
    segment: str = "",
    query: str = "",
    sort: str = "status_priority",
    limit: int = 20,
    offset: int = 0,
) -> Dict[str, Any]:
    if limit <= 0:
        raise ValueError("limit 必须为正整数")
    if offset < 0:
        raise ValueError("offset 不能为负数")
    eff_limit = max(1, min(int(limit), 200))

    clauses: List[str] = []
    params: List[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if verdict:
        clauses.append("verdict = ?")
        params.append(verdict)
    if track:
        clauses.append("track = ?")
        params.append(track)
    if source_key:
        clauses.append("source_key = ?")
        params.append(source_key)
    if segment == "eligible":
        clauses.append("verdict IN ('明确符合','重点亲检','可能符合')")
    if query:
        like = f"%{_escape_like(query)}%"
        clauses.append("(unit LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\' OR major_requirement LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\' OR raw_excerpt LIKE ? ESCAPE '\\')")
        params.extend([like, like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_sql = {
        "status_priority": (
            "ORDER BY CASE status "
            "WHEN '待我决策' THEN 0 WHEN '待投递' THEN 1 "
            "WHEN '笔试面试中' THEN 2 WHEN '已投递·等通知' THEN 3 WHEN '已报追踪' THEN 4 WHEN '已通过' THEN 5 "
            "WHEN '待核实' THEN 6 WHEN '不报考' THEN 7 WHEN '未通过·已结束' THEN 8 ELSE 9 END, "
            "CASE priority_tier WHEN 'top1' THEN 1 WHEN 'top2' THEN 2 ELSE 3 END, "
            "first_seen_date DESC, updated_at DESC"
        ),
        "seen_desc": "ORDER BY first_seen_date DESC, updated_at DESC",
        "deadline_asc": "ORDER BY CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline ASC, first_seen_date DESC",
        "priority": "ORDER BY CASE priority_tier WHEN 'top1' THEN 1 WHEN 'top2' THEN 2 ELSE 3 END, first_seen_date DESC",
    }.get(sort, "ORDER BY first_seen_date DESC, updated_at DESC")

    if segment in ("decide", "want", "active", "unverified", "noapply", "closed"):
        all_rows = [dict(r) for r in conn.execute(f"SELECT * FROM jobs {where_sql} {order_sql}", params).fetchall()]
        matched_rows = [r for r in all_rows if _classify_job_bucket(r) == segment]
        return {
            "total": len(matched_rows),
            "limit": eff_limit,
            "offset": offset,
            "items": matched_rows[offset : offset + eff_limit],
        }

    total = conn.execute(f"SELECT COUNT(*) FROM jobs {where_sql}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM jobs {where_sql} {order_sql} LIMIT ? OFFSET ?",
        params + [eff_limit, offset],
    ).fetchall()
    return {
        "total": total,
        "limit": eff_limit,
        "offset": offset,
        "items": [dict(r) for r in rows],
    }


def upsert_jobs(conn: sqlite3.Connection, records: List[Dict[str, Any]], *, commit: bool = True) -> Dict[str, Any]:
    registry = load_schema_registry()
    applied = load_applied_units(conn)
    ts = now_iso()
    today = today_str()
    inserted, updated, gated = 0, 0, 0

    for rec in records:
        unit = str(rec.get("unit") or "").strip()
        title = str(rec.get("title") or "").strip()
        if not unit or not title:
            continue
        source_url = _validate_http_url(str(rec.get("source_url") or ""), "source_url")
        attachment_url = _validate_http_url(str(rec.get("attachment_url") or ""), "attachment_url")
        job_key = str(rec.get("job_key") or make_key("job", unit, title, source_url))

        # 已报名单位门禁检查（尊重已人工锁定为「不报考」的同单位岗位，不制造不变量矛盾）
        existing = conn.execute(
            "SELECT job_key, status, decision, apply_status, verdict, priority_tier, deadline, major_requirement, reasons_json, note FROM jobs WHERE job_key = ?",
            (job_key,),
        ).fetchone()

        matched_au = match_applied_unit(f"{unit} {title}", applied)
        if matched_au and not (existing and (existing["status"] == "不报考" or existing["decision"] == "已决策·不报")):
            gated += 1
            is_progress = any(k in title or k in str(rec.get("raw_excerpt") or "") for k in TRACKING_PROGRESS_KEYWORDS)
            status = "已报追踪"
            verdict = rec.get("verdict") or "待核实"
            decision = "已决策·报"
            apply_status = "已报名"
            note_extra = f"[已报名单位门禁:{matched_au['unit_name']}] {'发现笔面试/进度动态' if is_progress else '已报单位重复线索转追踪'}"
            note = f"{rec.get('note') or ''} {note_extra}".strip()
        else:
            status = str(rec.get("status") or "待我决策")
            verdict = str(rec.get("verdict") or "待核实")
            decision = str(rec.get("decision") or "未决策")
            apply_status = str(rec.get("apply_status") or "未报名")
            note = str(rec.get("note") or "")

        status, decision, apply_status, verdict = _normalize_job_invariants(status, decision, apply_status, verdict)

        row_obj = {
            "job_key": job_key,
            "unit": unit,
            "title": title,
            "source_key": str(rec.get("source_key") or "manual"),
            "source_name": str(rec.get("source_name") or "手动录入"),
            "source_url": source_url,
            "attachment_url": attachment_url,
            "first_seen_date": str(rec.get("first_seen_date") or today),
            "last_seen_date": str(rec.get("last_seen_date") or today),
            "deadline": str(rec.get("deadline") or ""),
            "status": status,
            "verdict": verdict,
            "inspect_tag": str(rec.get("inspect_tag") or ""),
            "decision": decision,
            "apply_status": apply_status,
            "track": str(rec.get("track") or "general"),
            "priority_tier": str(rec.get("priority_tier") or "top2"),
            "major_requirement": str(rec.get("major_requirement") or ""),
            "education_requirement": str(rec.get("education_requirement") or ""),
            "cohort_requirement": str(rec.get("cohort_requirement") or ""),
            "location": str(rec.get("location") or ""),
            "headcount": str(rec.get("headcount") or ""),
            "contact_phone": str(rec.get("contact_phone") or ""),
            "reasons_json": json.dumps(rec.get("reasons") or [], ensure_ascii=False)
            if not isinstance(rec.get("reasons_json"), str)
            else str(rec.get("reasons_json")),
            "raw_excerpt": str(rec.get("raw_excerpt") or ""),
            "note": note,
            "updated_at": ts,
        }

        errs = validate_job_enums(row_obj, registry)
        if errs:
            raise ValueError(f"岗位 {job_key} 枚举校验失败: {'; '.join(errs)}")

        if existing is None:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_key, unit, title, source_key, source_name, source_url, attachment_url,
                    first_seen_date, last_seen_date, deadline, status, verdict, inspect_tag,
                    decision, apply_status, track, priority_tier, major_requirement,
                    education_requirement, cohort_requirement, location, headcount, contact_phone,
                    reasons_json, raw_excerpt, note, updated_at
                ) VALUES (
                    :job_key, :unit, :title, :source_key, :source_name, :source_url, :attachment_url,
                    :first_seen_date, :last_seen_date, :deadline, :status, :verdict, :inspect_tag,
                    :decision, :apply_status, :track, :priority_tier, :major_requirement,
                    :education_requirement, :cohort_requirement, :location, :headcount, :contact_phone,
                    :reasons_json, :raw_excerpt, :note, :updated_at
                )
                """,
                row_obj,
            )
            conn.execute(
                "INSERT INTO job_status_history (job_key, from_status, to_status, decision, changed_at, note) VALUES (?, '', ?, ?, ?, ?)",
                (job_key, status, decision, ts, "首次入库"),
            )
            inserted += 1
        else:
            locked_statuses = ("待投递", "不报考", "已投递·等通知", "笔试面试中", "已通过", "未通过·已结束", "已报追踪")
            keep_decision = existing["decision"] != "未决策" or existing["apply_status"] == "已报名" or existing["status"] in locked_statuses
            next_status = existing["status"] if keep_decision else row_obj["status"]
            next_decision = existing["decision"] if keep_decision else row_obj["decision"]
            if next_decision == "已决策·不报" or next_status == "不报考":
                next_apply = existing["apply_status"]
            else:
                next_apply = existing["apply_status"] if existing["apply_status"] == "已报名" else row_obj["apply_status"]
            has_manual_flag = "人工核定" in str(existing["reasons_json"] or "")
            # 保留人工修订过的 priority_tier/deadline/major_requirement 与人工核定理由
            next_priority = existing["priority_tier"] if (keep_decision or existing["priority_tier"] != row_obj["priority_tier"]) and existing["priority_tier"] else row_obj["priority_tier"]
            next_deadline = existing["deadline"] if ((keep_decision or has_manual_flag) and existing["deadline"]) else (row_obj["deadline"] or existing["deadline"])
            next_major = existing["major_requirement"] if ((keep_decision or has_manual_flag) and existing["major_requirement"]) else (row_obj["major_requirement"] or existing["major_requirement"])
            next_verdict = existing["verdict"] if (keep_decision or has_manual_flag) else row_obj["verdict"]
            next_reasons = existing["reasons_json"] if (keep_decision or has_manual_flag) else row_obj["reasons_json"]
            merged_note = existing["note"] or row_obj["note"]
            conn.execute(
                """
                UPDATE jobs SET
                    last_seen_date = :last_seen_date,
                    deadline = :next_deadline,
                    status = :next_status,
                    verdict = :next_verdict,
                    inspect_tag = :inspect_tag,
                    decision = :next_decision,
                    apply_status = :next_apply,
                    priority_tier = :next_priority,
                    major_requirement = :next_major,
                    reasons_json = :next_reasons,
                    note = :merged_note,
                    updated_at = :updated_at
                WHERE job_key = :job_key
                """,
                {
                    "last_seen_date": row_obj["last_seen_date"],
                    "next_deadline": next_deadline,
                    "next_status": next_status,
                    "next_verdict": next_verdict,
                    "inspect_tag": row_obj["inspect_tag"],
                    "next_decision": next_decision,
                    "next_apply": next_apply,
                    "next_priority": next_priority,
                    "next_major": next_major,
                    "next_reasons": next_reasons,
                    "merged_note": merged_note,
                    "updated_at": ts,
                    "job_key": job_key,
                },
            )
            updated += 1

    if commit:
        conn.commit()
    return {"inserted": inserted, "updated": updated, "applied_unit_gated": gated}


def _normalize_job_invariants(
    status: str,
    decision: str,
    apply_status: str,
    verdict: str,
    *,
    status_changed: bool = False,
    verdict_changed: bool = False,
) -> Tuple[str, str, str, str]:
    """保持 check_integrity.py 的 4 条跨表逻辑不变量自动一致。"""
    applied_statuses = ("已投递·等通知", "笔试面试中", "已通过", "已报追踪")
    if status_changed:
        if status == "待投递":
            decision, apply_status = "已决策·报", "未报名"
            if verdict == "待核实":
                verdict = "可能符合"
        elif status == "不报考":
            decision, apply_status = "已决策·不报", "未报名"
        elif status in applied_statuses:
            decision, apply_status = "已决策·报", "已报名"
            if verdict == "待核实":
                verdict = "可能符合"
        elif status == "待我决策":
            decision, apply_status = "未决策", "未报名"
            if verdict == "不符合":
                verdict = "可能符合"
        elif status == "待核实":
            decision, apply_status = "未决策", "未报名"
            if verdict == "不符合":
                verdict = "待核实"
        elif status == "未通过·已结束":
            if decision == "未决策" and verdict == "不符合":
                decision = "已决策·不报"
            elif apply_status == "已报名":
                decision = "已决策·报"
    if verdict_changed and verdict == "不符合" and decision == "未决策" and not status_changed:
        decision, status, apply_status = "已决策·不报", "不报考", "未报名"

    # 最终兜底护栏
    if apply_status == "已报名" and decision == "已决策·不报":
        decision = "已决策·报"
    if verdict == "待核实" and status == "待投递":
        verdict = "可能符合"
    if verdict == "不符合" and decision == "未决策":
        decision = "已决策·不报"
    return status, decision, apply_status, verdict


def _ensure_applied_unit_row(conn: sqlite3.Connection, unit_name: str, latest_progress: str = "已报名·等通知", note: str = "") -> str:
    ts = now_iso()
    uname = unit_name.strip()
    ukey = make_key("unit", uname)
    conn.execute(
        """
        INSERT INTO applied_units (unit_key, unit_name, aliases_json, applied_at, latest_progress, note, updated_at)
        VALUES (?, ?, '[]', ?, ?, ?, ?)
        ON CONFLICT(unit_name) DO UPDATE SET
            latest_progress = CASE WHEN excluded.latest_progress != '' THEN excluded.latest_progress ELSE applied_units.latest_progress END,
            note = CASE WHEN excluded.note != '' THEN excluded.note ELSE applied_units.note END,
            updated_at = excluded.updated_at
        """,
        (ukey, uname, today_str(), latest_progress, note, ts),
    )
    return ukey


_STATUS_ALIASES = {
    "意向投递": "待投递",
    "暂不报考": "不报考",
    "不报": "不报考",
}


def _normalize_status_alias(status: Optional[str]) -> Optional[str]:
    if status is None:
        return None
    s = str(status).strip()
    return _STATUS_ALIASES.get(s, s)


def _sync_after_write(conn: sqlite3.Connection, data_dir: Optional[Path], **action_kwargs: Any) -> None:
    if data_dir is None:
        return
    import co_manage
    co_manage.record_action(data_dir, **action_kwargs)
    co_manage.render_user_sync_md(conn, data_dir)


def update_job(
    conn: sqlite3.Connection,
    job_key: str,
    *,
    status: Optional[str] = None,
    decision: Optional[str] = None,
    apply_status: Optional[str] = None,
    verdict: Optional[str] = None,
    priority_tier: Optional[str] = None,
    deadline: Optional[str] = None,
    major_requirement: Optional[str] = None,
    note: Optional[str] = None,
    data_dir: Optional[Path] = None,
    actor: str = "human",
    event_id: str = "",
    confirm_reset_applied: bool = False,
) -> Dict[str, Any]:
    registry = load_schema_registry()
    row = conn.execute("SELECT * FROM jobs WHERE job_key = ?", (job_key,)).fetchone()
    if row is None:
        raise KeyError(f"未找到岗位 {job_key}")

    before_snap = {
        "status": row["status"],
        "decision": row["decision"],
        "apply_status": row["apply_status"],
        "verdict": row["verdict"],
        "priority_tier": row["priority_tier"],
        "deadline": row["deadline"],
        "major_requirement": row["major_requirement"],
        "note": row["note"],
    }

    norm_status = _normalize_status_alias(status)
    next_status = norm_status if norm_status else row["status"]
    next_decision = str(decision) if decision is not None and decision != "" else row["decision"]
    next_apply = str(apply_status) if apply_status is not None and apply_status != "" else row["apply_status"]
    next_verdict = str(verdict) if verdict is not None and verdict != "" else row["verdict"]
    next_priority = str(priority_tier) if priority_tier is not None and priority_tier != "" else row["priority_tier"]
    next_deadline = row["deadline"] if deadline is None else str(deadline).strip()
    next_major = row["major_requirement"] if major_requirement is None else str(major_requirement).strip()
    next_note = row["note"] if note is None else str(note).strip()

    # 高危状态流转护栏：已报名岗位改为任何非已报状态均须显式确认
    if row["apply_status"] == "已报名" and (
        next_status in ("不报考", "待投递", "待我决策", "待核实")
        or next_decision == "已决策·不报"
    ) and not confirm_reset_applied:
        raise ValueError(
            "该岗位已标记为「已报名」，回退为非已报状态将撤销报名记录；如确认撤销请传 confirm_reset_applied=true，若流程已结束建议改为「未通过·已结束」"
        )

    status_changed = bool(norm_status) and norm_status != row["status"]
    decision_changed = decision is not None and decision != "" and decision != row["decision"]
    verdict_changed = verdict is not None and verdict != "" and verdict != row["verdict"]
    if decision_changed and not status_changed:
        if next_decision == "已决策·不报":
            next_status = "不报考"
            status_changed = (next_status != row["status"])
        elif next_decision == "未决策":
            next_status = "待核实" if next_verdict == "待核实" else "待我决策"
            status_changed = (next_status != row["status"])
        elif next_decision == "已决策·报" and row["apply_status"] != "已报名":
            next_status = "待投递"
            status_changed = (next_status != row["status"])
    next_status, next_decision, next_apply, next_verdict = _normalize_job_invariants(
        next_status, next_decision, next_apply, next_verdict,
        status_changed=status_changed, verdict_changed=verdict_changed,
    )

    # 人工核定溯源：从待核实推进或手工修订 verdict/deadline/major_requirement 均写入标记，防重抓覆盖
    manual_confirmed = (
        row["verdict"] == "待核实"
        and next_verdict != "待核实"
        and next_status in ("待投递", "已投递·等通知", "笔试面试中", "已通过", "已报追踪")
    )
    manual_edited_fields = any(x is not None for x in (verdict, deadline, major_requirement))
    next_reasons_json = row["reasons_json"] or "[]"
    if manual_confirmed or manual_edited_fields:
        try:
            rlist = json.loads(next_reasons_json)
            if not isinstance(rlist, list):
                rlist = []
        except Exception:
            rlist = []
        if manual_confirmed:
            tag = "人工核定:由待核实手动确认可投"
            if tag not in rlist:
                rlist.append(tag)
        if manual_edited_fields:
            tag_e = "人工核定:已手工修订"
            if tag_e not in rlist:
                rlist.append(tag_e)
        next_reasons_json = json.dumps(rlist, ensure_ascii=False)

    candidate = {
        "status": next_status,
        "verdict": next_verdict,
        "decision": next_decision,
        "apply_status": next_apply,
        "track": row["track"],
        "priority_tier": next_priority,
    }
    errs = validate_job_enums(candidate, registry)
    if errs:
        raise ValueError(f"枚举校验失败: {'; '.join(errs)}")

    ts = now_iso()
    conn.execute(
        """
        UPDATE jobs SET
            status = ?, decision = ?, apply_status = ?, verdict = ?,
            priority_tier = ?, deadline = ?, major_requirement = ?, reasons_json = ?, note = ?, updated_at = ?
        WHERE job_key = ?
        """,
        (next_status, next_decision, next_apply, next_verdict, next_priority, next_deadline, next_major, next_reasons_json, next_note, ts, job_key),
    )
    hist_note = next_note or f"更新岗位属性:{next_status}"
    if manual_confirmed and "[人工核定]" not in hist_note:
        hist_note = f"[人工核定] {hist_note}"
    conn.execute(
        "INSERT INTO job_status_history (job_key, from_status, to_status, decision, changed_at, note) VALUES (?, ?, ?, ?, ?, ?)",
        (job_key, row["status"], next_status, next_decision, ts, hist_note),
    )
    if next_status in ("已投递·等通知", "笔试面试中", "已通过", "已报追踪"):
        prog_map = {"已投递·等通知": "已报名·等通知", "笔试面试中": "笔面试中", "已通过": "已录用", "已报追踪": "已报名·等通知"}
        _ensure_applied_unit_row(conn, row["unit"], latest_progress=prog_map.get(next_status, "已报名·等通知"), note=next_note)
    conn.commit()

    after_snap = {
        "status": next_status,
        "decision": next_decision,
        "apply_status": next_apply,
        "verdict": next_verdict,
        "priority_tier": next_priority,
        "deadline": next_deadline,
        "major_requirement": next_major,
        "note": next_note,
    }
    changed_before = {k: before_snap[k] for k in before_snap if before_snap[k] != after_snap[k]}
    changed_after = {k: after_snap[k] for k in after_snap if before_snap[k] != after_snap[k]}
    if data_dir is not None and (changed_after or note is not None):
        _sync_after_write(
            conn, data_dir,
            actor=actor, entity="job", key=job_key,
            action="更新岗位状态" if status_changed else "编辑岗位信息",
            summary=f"{row['unit']} · {row['title']}",
            before=changed_before or {"status": row["status"]},
            after=changed_after or {"status": next_status},
            note=next_note, event_id=event_id,
        )
    return {"ok": True, "job_key": job_key, **after_snap}


def add_manual_job(
    conn: sqlite3.Connection,
    *,
    unit: str,
    title: str,
    source_url: str = "",
    major_requirement: str = "",
    deadline: str = "",
    priority_tier: str = "top1",
    status: str = "待我决策",
    verdict: str = "明确符合",
    note: str = "",
    data_dir: Optional[Path] = None,
    actor: str = "human",
    event_id: str = "",
) -> Dict[str, Any]:
    uname = unit.strip()
    tname = title.strip()
    if not uname or not tname:
        raise ValueError("单位名称和岗位名称不能为空")
    safe_url = _validate_http_url(source_url, "source_url")
    st, dec, app, vd = _normalize_job_invariants(
        _normalize_status_alias(status) or "待我决策", "未决策", "未报名", verdict, status_changed=True
    )
    jkey = make_key("job", uname, tname, safe_url)
    rec = {
        "job_key": jkey,
        "unit": uname,
        "title": tname,
        "source_key": "manual",
        "source_name": "手动登记",
        "source_url": safe_url,
        "first_seen_date": today_str(),
        "last_seen_date": today_str(),
        "deadline": deadline.strip(),
        "status": st,
        "verdict": vd,
        "decision": dec,
        "apply_status": app,
        "track": "general",
        "priority_tier": priority_tier if priority_tier in ("top1", "top2", "top3") else "top1",
        "major_requirement": major_requirement.strip(),
        "reasons": ["手动登记岗位"],
        "note": note.strip(),
    }
    upsert_jobs(conn, [rec])
    actual_row = conn.execute("SELECT status, decision, apply_status, verdict FROM jobs WHERE job_key = ?", (jkey,)).fetchone()
    actual_st = actual_row["status"] if actual_row else st
    actual_vd = actual_row["verdict"] if actual_row else vd
    if actual_st in ("已投递·等通知", "笔试面试中", "已通过", "已报追踪"):
        _ensure_applied_unit_row(conn, uname, note=note.strip())
        conn.commit()
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="job", key=jkey,
        action="手动登记岗位",
        summary=f"{uname} · {tname}",
        before=None, after={"status": actual_st, "verdict": actual_vd, "deadline": deadline.strip()},
        note=note.strip(), event_id=event_id,
    )
    return {"ok": True, "job_key": jkey, "unit": uname, "title": tname, "status": actual_st, "verdict": actual_vd}


def decide_job(
    conn: sqlite3.Connection,
    job_key: str,
    decision: str,
    status: Optional[str] = None,
    note: str = "",
    *,
    data_dir: Optional[Path] = None,
    actor: str = "human",
    event_id: str = "",
    confirm_reset_applied: bool = False,
) -> Dict[str, Any]:
    registry = load_schema_registry()
    row = conn.execute("SELECT * FROM jobs WHERE job_key = ?", (job_key,)).fetchone()
    if row is None:
        raise KeyError(f"未找到岗位 {job_key}")

    if status is None:
        if decision == "已决策·报":
            status = "待投递"
        elif decision == "已决策·不报":
            status = "不报考"
        elif decision == "未决策":
            status = "待核实" if row["verdict"] == "待核实" else "待我决策"
        else:
            status = row["status"]
    else:
        status = _normalize_status_alias(status)

    if decision not in registry["enums"]["jobs.decision"]:
        raise ValueError(f"非法 decision: {decision}")
    if status not in registry["enums"]["jobs.status"]:
        raise ValueError(f"非法 status: {status}")

    # 确保已报名单位门禁与状态不变量完全一致
    if row["apply_status"] == "已报名" and status == "待投递" and not confirm_reset_applied:
        raise ValueError(
            "该岗位已标记为「已报名」，改为「待投递」将撤销报名记录；如确认撤销请传 confirm_reset_applied=true"
        )
    if row["apply_status"] == "已报名" and (status == "不报考" or decision == "已决策·不报") and not confirm_reset_applied:
        raise ValueError(
            "该岗位已标记为「已报名」，改为「不报考」将撤销报名记录；如确认撤销请传 confirm_reset_applied=true，若流程已结束建议改为「未通过·已结束」"
        )

    next_apply = "未报名" if status in ("待投递", "不报考", "待我决策", "待核实") else ("已报名" if status in ("已投递·等通知", "笔试面试中", "已通过", "已报追踪") else row["apply_status"])
    manual_confirmed = (row["verdict"] == "待核实" and status in ("待投递", "已投递·等通知", "笔试面试中", "已通过", "已报追踪"))
    next_reasons_json = row["reasons_json"] or "[]"
    if manual_confirmed:
        try:
            rlist = json.loads(next_reasons_json)
            if not isinstance(rlist, list):
                rlist = []
        except Exception:
            rlist = []
        tag = "人工核定:由待核实手动确认可投"
        if tag not in rlist:
            rlist.append(tag)
        next_reasons_json = json.dumps(rlist, ensure_ascii=False)

    next_verdict = "可能符合" if manual_confirmed else row["verdict"]
    status, decision, next_apply, next_verdict = _normalize_job_invariants(
        status, decision, next_apply, next_verdict, status_changed=(status != row["status"])
    )
    ts = now_iso()
    new_note = note if note else row["note"]
    conn.execute(
        "UPDATE jobs SET decision = ?, status = ?, apply_status = ?, verdict = ?, reasons_json = ?, note = ?, updated_at = ? WHERE job_key = ?",
        (decision, status, next_apply, next_verdict, next_reasons_json, new_note, ts, job_key),
    )
    if status in ("已投递·等通知", "笔试面试中", "已通过", "已报追踪"):
        prog_map = {"已投递·等通知": "已报名·等通知", "笔试面试中": "笔面试中", "已通过": "已录用", "已报追踪": "已报名·等通知"}
        _ensure_applied_unit_row(conn, row["unit"], latest_progress=prog_map.get(status, "已报名·等通知"), note=new_note)
    hist_note = note or f"人工决策:{decision}"
    if manual_confirmed and "[人工核定]" not in hist_note:
        hist_note = f"[人工核定] {hist_note}"
    conn.execute(
        "INSERT INTO job_status_history (job_key, from_status, to_status, decision, changed_at, note) VALUES (?, ?, ?, ?, ?, ?)",
        (job_key, row["status"], status, decision, ts, hist_note),
    )
    conn.commit()
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="job", key=job_key,
        action="岗位决策",
        summary=f"{row['unit']} · {row['title']}",
        before={"status": row["status"], "decision": row["decision"]},
        after={"status": status, "decision": decision},
        note=new_note, event_id=event_id,
    )
    return {"ok": True, "job_key": job_key, "status": status, "decision": decision}


def apply_unit(
    conn: sqlite3.Connection,
    unit_name: str,
    *,
    job_key: Optional[str] = None,
    aliases: Optional[List[str]] = None,
    latest_progress: str = "已报名·等通知",
    note: str = "",
    data_dir: Optional[Path] = None,
    actor: str = "human",
    event_id: str = "",
    refresh_dashboard: bool = True,
) -> Dict[str, Any]:
    ts = now_iso()
    uname = unit_name.strip()
    jrow = None
    if job_key is not None and str(job_key).strip():
        jk_clean = str(job_key).strip()
        jrow = conn.execute("SELECT * FROM jobs WHERE job_key = ?", (jk_clean,)).fetchone()
        if jrow is None:
            raise KeyError(f"未找到岗位 {jk_clean}")
        if not uname:
            uname = jrow["unit"]
        next_vd = "可能符合" if jrow["verdict"] == "待核实" else jrow["verdict"]
        conn.execute(
            "UPDATE jobs SET apply_status = '已报名', decision = '已决策·报', status = '已投递·等通知', verdict = ?, updated_at = ? WHERE job_key = ?",
            (next_vd, ts, jk_clean),
        )
        conn.execute(
            "INSERT INTO job_status_history (job_key, from_status, to_status, decision, changed_at, note) VALUES (?, ?, '已投递·等通知', '已决策·报', ?, ?)",
            (jk_clean, jrow["status"], ts, note or f"标记已报名:{uname}"),
        )

    if not uname:
        raise ValueError("必须提供 unit_name 或有效的 job_key")

    ukey = make_key("unit", uname)
    alias_list = [a.strip() for a in (aliases or []) if a.strip()]
    prog = latest_progress.strip() or "已报名·等通知"
    conn.execute(
        """
        INSERT INTO applied_units (unit_key, unit_name, aliases_json, applied_at, latest_progress, note, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(unit_name) DO UPDATE SET
            aliases_json = CASE WHEN excluded.aliases_json != '[]' THEN excluded.aliases_json ELSE applied_units.aliases_json END,
            latest_progress = excluded.latest_progress,
            note = CASE WHEN excluded.note != '' THEN excluded.note ELSE applied_units.note END,
            updated_at = excluded.updated_at
        """,
        (ukey, uname, json.dumps(alias_list, ensure_ascii=False), today_str(), prog, note, ts),
    )
    todo_ref = (jrow["job_key"] if jrow is not None else ukey)
    todo_key = make_key("todo", "apply_followup", todo_ref)
    todo_due = str(jrow["deadline"] or "") if jrow is not None else ""
    todo_note = note or f"已投递追踪：{prog}"
    conn.execute(
        """
        INSERT INTO todos_deadlines (todo_key, job_key, kind, title, due_at, status, note, updated_at)
        VALUES (?, ?, '其他', ?, ?, '待处理', ?, ?)
        ON CONFLICT(todo_key) DO UPDATE SET
            due_at = CASE WHEN excluded.due_at != '' THEN excluded.due_at ELSE todos_deadlines.due_at END,
            note = CASE WHEN excluded.note != '' THEN excluded.note ELSE todos_deadlines.note END,
            updated_at = excluded.updated_at
        """,
        (todo_key, jrow["job_key"] if jrow is not None else "", f"跟进「{uname}」笔面试与进度通知", todo_due, todo_note, ts),
    )
    conn.commit()
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="applied_unit", key=ukey,
        action="标记已投递",
        summary=uname,
        before=None, after={"latest_progress": prog, "aliases": alias_list},
        note=note, event_id=event_id,
    )
    dashboard_refreshed = False
    if data_dir is not None and refresh_dashboard:
        vs_mode = "auto"
        sched_p = data_dir / "config" / "schedule.yaml"
        if sched_p.is_file():
            try:
                scfg = load_yaml(sched_p)
                if isinstance(scfg, dict):
                    vs_mode = str((scfg.get("visual_space") or {}).get("mode") or "auto").strip().lower()
            except Exception:
                pass
        if vs_mode != "agent_space":
            try:
                import render_report
                render_report.render_dashboard_only(data_dir)
                dashboard_refreshed = True
            except Exception:
                dashboard_refreshed = False
    return {
        "ok": True,
        "unit_key": ukey,
        "unit_name": uname,
        "aliases": alias_list,
        "latest_progress": prog,
        "todo_key": todo_key,
        "dashboard_refreshed": dashboard_refreshed,
    }


def update_applied_unit(
    conn: sqlite3.Connection,
    unit_key: str,
    *,
    unit_name: Optional[str] = None,
    latest_progress: Optional[str] = None,
    aliases: Optional[List[str]] = None,
    note: Optional[str] = None,
    data_dir: Optional[Path] = None,
    actor: str = "human",
    event_id: str = "",
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM applied_units WHERE unit_key = ? OR unit_name = ?", (unit_key, unit_key)).fetchone()
    if row is None:
        raise KeyError(f"未找到已投单位 {unit_key}")
    before_snap = {
        "unit_name": row["unit_name"],
        "latest_progress": row["latest_progress"],
        "aliases": json.loads(row["aliases_json"] or "[]"),
        "note": row["note"],
    }
    next_name = row["unit_name"] if unit_name is None or not unit_name.strip() else unit_name.strip()
    next_prog = row["latest_progress"] if latest_progress is None or not latest_progress.strip() else latest_progress.strip()
    next_aliases = before_snap["aliases"] if aliases is None else [a.strip() for a in aliases if a.strip()]
    next_note = row["note"] if note is None else str(note).strip()
    conn.execute(
        "UPDATE applied_units SET unit_name = ?, latest_progress = ?, aliases_json = ?, note = ?, updated_at = ? WHERE unit_key = ?",
        (next_name, next_prog, json.dumps(next_aliases, ensure_ascii=False), next_note, now_iso(), row["unit_key"]),
    )
    conn.commit()
    after_snap = {"unit_name": next_name, "latest_progress": next_prog, "aliases": next_aliases, "note": next_note}
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="applied_unit", key=row["unit_key"],
        action="更新已投进度",
        summary=next_name,
        before=before_snap, after=after_snap,
        note=next_note, event_id=event_id,
    )
    return {"ok": True, "unit_key": row["unit_key"], **after_snap}


def delete_applied_unit(
    conn: sqlite3.Connection,
    unit_key: str,
    *,
    data_dir: Optional[Path] = None,
    actor: str = "human",
    event_id: str = "",
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM applied_units WHERE unit_key = ? OR unit_name = ?", (unit_key, unit_key)).fetchone()
    if row is None:
        raise KeyError(f"未找到已投单位 {unit_key}")
    conn.execute("DELETE FROM applied_units WHERE unit_key = ?", (row["unit_key"],))
    conn.commit()
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="applied_unit", key=row["unit_key"],
        action="移除已投单位",
        summary=row["unit_name"],
        before={"latest_progress": row["latest_progress"]}, after=None,
        note="", event_id=event_id,
    )
    return {"ok": True, "unit_key": row["unit_key"], "deleted": row["unit_name"]}


# ------------------------------------------------------------------ 网址试探与信息源维护

def _decode_bytes(raw: bytes, headers_charset: Optional[str] = None) -> str:
    candidates: List[str] = []
    if headers_charset:
        candidates.append(headers_charset)
    head = raw[:4096].decode("ascii", errors="ignore")
    m = re.search(r"charset=['\"]?([a-zA-Z0-9_-]+)", head, re.I)
    if m:
        candidates.append(m.group(1))
    candidates.extend(["utf-8", "gb18030", "gbk"])
    for enc in candidates:
        try:
            return raw.decode(enc, errors="strict")
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _check_probe_ssrf_safe(url: str) -> str:
    import ipaddress
    import socket
    import urllib.parse
    safe = _validate_http_url(url, "url")
    if not safe:
        raise ValueError("probe URL 不能为空")
    parsed = urllib.parse.urlparse(safe)
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("probe URL 缺少主机名")
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local"):
        raise ValueError("安全策略禁止探测本机/回环地址")
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise ValueError(f"安全策略禁止探测内网或保留地址: {host} -> {ip}")
    except socket.gaierror:
        # 无法解析交由后续 urlopen 报错
        pass
    return safe


def probe_url(url: str, timeout: int = 8) -> Dict[str, Any]:
    import urllib.parse as _up
    url = _check_probe_ssrf_safe(url)

    class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
        def __init__(self) -> None:
            self._hops = 0

        def redirect_request(self, req, fp, code, msg, headers, newurl):
            self._hops += 1
            if self._hops > 3:
                raise urllib.error.HTTPError(newurl, code, "Too many redirects", headers, fp)
            resolved = _up.urljoin(req.full_url, newurl)
            _check_probe_ssrf_safe(resolved)
            return super().redirect_request(req, fp, code, msg, headers, resolved)

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"},
    )
    ctx = ssl.create_default_context()
    try:
        opener = urllib.request.build_opener(_SafeRedirectHandler(), urllib.request.HTTPSHandler(context=ctx))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(256 * 1024)
            ctype = resp.headers.get("Content-Type", "")
            charset = resp.headers.get_content_charset()
            status_code = resp.status
    except ssl.SSLError:
        legacy_ctx = ssl.create_default_context()
        if hasattr(ssl, "OP_LEGACY_SERVER_CONNECT"):
            legacy_ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT
        opener = urllib.request.build_opener(_SafeRedirectHandler(), urllib.request.HTTPSHandler(context=legacy_ctx))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(256 * 1024)
            ctype = resp.headers.get("Content-Type", "")
            charset = resp.headers.get_content_charset()
            status_code = resp.status
    except Exception as exc:
        return {
            "url": url,
            "reachable": False,
            "error": str(exc),
            "recommended_platform": "website",
            "recommended_weapons": ["T1", "T3"],
        }

    text = _decode_bytes(raw, charset)
    is_rss = ("<rss" in text[:1500].lower() or "<feed" in text[:1500].lower()) and ("<item" in text.lower() or "<entry" in text.lower())
    title_m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    title = html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else ""
    body_len = len(re.sub(r"<[^>]+>", "", text).strip())
    has_js_shell = body_len < 400 or any(k in text for k in ("__tst_status", "请开启JavaScript", "Please enable JavaScript", "window.__NUXT__"))
    has_pagination = any(k in text for k in ("下一页", "加载更多", "查看全部", "共"))

    rec_weapons = ["T1"] if is_rss else (["T3", "T4"] if has_js_shell else ["T1", "T3"])
    return {
        "url": url,
        "reachable": True,
        "status_code": status_code,
        "content_type": ctype,
        "page_title": title[:80],
        "is_rss": is_rss,
        "body_text_len": body_len,
        "looks_like_js_shell": has_js_shell,
        "has_pagination_signal": has_pagination,
        "recommended_platform": "rss" if is_rss else "website",
        "recommended_source_type": "rss_feed" if is_rss else "official_site",
        "recommended_weapons": rec_weapons,
    }


def add_source(
    conn: sqlite3.Connection,
    data_dir: Path,
    *,
    name: str,
    url: str = "",
    search_query: str = "",
    platform: str = "website",
    source_type: str = "official_site",
    priority_tier: str = "top1",
    preferred_weapons: Optional[List[str]] = None,
    note: str = "",
    actor: str = "human",
    event_id: str = "",
) -> Dict[str, Any]:
    clean_name = str(name or "").strip()
    clean_url = _validate_http_url(url, "url")
    clean_query = str(search_query or "").strip()
    if not clean_name:
        raise ValueError("信息源名称不能为空")
    if not clean_url and not clean_query:
        raise ValueError("必须提供有效的 url 或 search_query")
    reg_enums = load_schema_registry().get("enums") or {}
    if platform not in (reg_enums.get("sources.platform") or []):
        raise ValueError(f"非法 platform 枚举: {platform!r}")
    if source_type not in (reg_enums.get("sources.source_type") or []):
        raise ValueError(f"非法 source_type 枚举: {source_type!r}")
    if priority_tier not in (reg_enums.get("sources.priority_tier") or []):
        raise ValueError(f"非法 priority_tier 枚举: {priority_tier!r}")
    skey = make_key("src", clean_name, clean_url or clean_query)
    weapons = preferred_weapons or (["T1"] if platform == "rss" else ["T1", "T3"])
    ts = now_iso()
    conn.execute(
        """
        INSERT INTO sources (
            source_key, name, platform, source_type, priority_tier,
            entry_url, search_query, preferred_weapons_json, active, note, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT(source_key) DO UPDATE SET
            name=excluded.name, platform=excluded.platform, source_type=excluded.source_type,
            priority_tier=excluded.priority_tier, entry_url=excluded.entry_url,
            search_query=excluded.search_query, preferred_weapons_json=excluded.preferred_weapons_json,
            active=1, note=excluded.note, updated_at=excluded.updated_at
        """,
        (skey, clean_name, platform, source_type, priority_tier, clean_url, clean_query, json.dumps(weapons), note, ts),
    )
    conn.commit()
    export_db_sources_to_yaml(conn, data_dir / "config" / "sources.yaml")
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="source", key=skey,
        action="新增信息源",
        summary=clean_name,
        before=None, after={"priority_tier": priority_tier, "url": clean_url or clean_query},
        note=note, event_id=event_id,
    )
    return {"ok": True, "source_key": skey, "name": clean_name, "preferred_weapons": weapons}


def recommend_sources(tracks_or_keywords: List[str], cities: Optional[List[str]] = None) -> Dict[str, Any]:
    """根据用户报考倾向/行业关键词与目标城市，主动推荐官方招聘网址与联网发现搜索词。"""
    rec_path = ASSETS_DIR / "track_source_recommendations.yaml"
    if not rec_path.is_file():
        return {"matched_tracks": [], "recommended_sites": [], "proactive_search_queries": []}

    catalog = load_yaml(rec_path) or {}
    tracks = list(catalog.get("tracks") or [])
    tokens = [t.strip().lower() for t in (tracks_or_keywords or []) if len(str(t).strip()) >= 2]
    city_list = [c.strip() for c in (cities or []) if str(c).strip()] or ["全国"]

    matched_tracks: List[Dict[str, str]] = []
    rec_sites: List[Dict[str, Any]] = []
    rec_idx_by_key: Dict[str, int] = {}
    search_queries: List[str] = []
    seen_queries = set()
    tier_rank = {"top1": 1, "top2": 2, "top3": 3}

    for tr in tracks:
        tid = str(tr.get("track_id") or "")
        label = str(tr.get("label") or tid)
        kws = [str(k).lower() for k in (tr.get("match_keywords") or [])]
        hit = False
        for tok in tokens:
            if tok == tid.lower() or tok in label.lower() or any(tok == kw or (len(tok) >= 2 and tok in kw) or (len(kw) >= 2 and kw in tok) for kw in kws):
                hit = True
                break
        if not hit:
            continue

        matched_tracks.append({"track_id": tid, "label": label})
        for site in tr.get("verified_sites") or []:
            skey = str(site.get("source_key") or "")
            if not skey:
                continue
            if skey not in rec_idx_by_key:
                rec_idx_by_key[skey] = len(rec_sites)
                rec_sites.append(dict(site))
            else:
                cur_s = rec_sites[rec_idx_by_key[skey]]
                if tier_rank.get(str(site.get("priority_tier")), 9) < tier_rank.get(str(cur_s.get("priority_tier")), 9):
                    cur_s["priority_tier"] = site["priority_tier"]
        for tpl in tr.get("proactive_search_templates") or []:
            t_str = str(tpl)
            if "{city}" in t_str:
                for c in city_list:
                    q = t_str.replace("{city}", c).strip()
                    if q and q not in seen_queries:
                        seen_queries.add(q)
                        search_queries.append(q)
            else:
                if t_str not in seen_queries:
                    seen_queries.add(t_str)
                    search_queries.append(t_str)

    return {
        "matched_tracks": matched_tracks,
        "recommended_sites": rec_sites,
        "proactive_search_queries": search_queries,
    }


def toggle_source(
    conn: sqlite3.Connection,
    data_dir: Path,
    source_key: str,
    active: bool,
    *,
    actor: str = "human",
    event_id: str = "",
) -> Dict[str, Any]:
    row = conn.execute("SELECT name, active FROM sources WHERE source_key = ?", (source_key,)).fetchone()
    if row is None:
        raise KeyError(f"未找到信息源 {source_key}")
    conn.execute("UPDATE sources SET active = ?, updated_at = ? WHERE source_key = ?", (1 if active else 0, now_iso(), source_key))
    conn.commit()
    export_db_sources_to_yaml(conn, data_dir / "config" / "sources.yaml")
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="source", key=source_key,
        action="启停信息源",
        summary=row["name"],
        before={"active": bool(row["active"])}, after={"active": bool(active)},
        note="", event_id=event_id,
    )
    return {"ok": True, "source_key": source_key, "active": active}


def update_source_priority(
    conn: sqlite3.Connection,
    data_dir: Path,
    source_key: str,
    priority_tier: str,
    *,
    actor: str = "human",
    event_id: str = "",
) -> Dict[str, Any]:
    if priority_tier not in ("top1", "top2", "top3"):
        raise ValueError(f"非法优先级: {priority_tier}")
    row = conn.execute("SELECT name, priority_tier FROM sources WHERE source_key = ?", (source_key,)).fetchone()
    if row is None:
        raise KeyError(f"未找到信息源 {source_key}")
    conn.execute("UPDATE sources SET priority_tier = ?, updated_at = ? WHERE source_key = ?", (priority_tier, now_iso(), source_key))
    conn.commit()
    export_db_sources_to_yaml(conn, data_dir / "config" / "sources.yaml")
    _sync_after_write(
        conn, data_dir,
        actor=actor, entity="source", key=source_key,
        action="调整源优先级",
        summary=row["name"],
        before={"priority_tier": row["priority_tier"]}, after={"priority_tier": priority_tier},
        note="", event_id=event_id,
    )
    return {"ok": True, "source_key": source_key, "priority_tier": priority_tier}


def search_history(conn: sqlite3.Connection, query: str, limit: int = 20) -> Dict[str, Any]:
    jobs_res = list_jobs(conn, query=query, limit=limit, offset=0)
    like = f"%{_escape_like(query)}%"
    reports = [
        dict(r)
        for r in conn.execute(
            "SELECT date, shift, generated_at, verify_passed, markdown_path FROM shift_reports WHERE summary_json LIKE ? ESCAPE '\\' OR date LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 10",
            (like, like),
        ).fetchall()
    ]
    return {"query": query, "jobs": jobs_res, "shift_reports": reports}


def export_jobs(conn: sqlite3.Connection, fmt: str, out_path: Optional[Path] = None) -> str:
    rows = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY first_seen_date DESC, updated_at DESC").fetchall()]
    if fmt == "json":
        content = json.dumps(rows, ensure_ascii=False, indent=2)
    elif fmt == "csv":
        buf = io.StringIO()
        cols = [
            "job_key", "unit", "title", "priority_tier", "track", "verdict", "inspect_tag",
            "status", "decision", "apply_status", "deadline", "major_requirement",
            "education_requirement", "location", "contact_phone", "source_name", "source_url", "first_seen_date", "note",
        ]
        writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: _csv_safe(v) for k, v in r.items()})
        content = "\ufeff" + buf.getvalue()
    else:
        lines = [
            "| 单位 | 岗位 | 判定 | 状态 | 决策 | 截止 | 来源 | 链接 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        def _safe_md_cell(val: Any) -> str:
            s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()
            return (s + " ") if s.endswith("\\") else (s or "-")

        def _safe_md_link(url: Any) -> str:
            u = str(url or "").strip()
            if not u.lower().startswith(("http://", "https://")):
                return "-"
            safe = u.replace("\r", "").replace("\n", "").replace("|", "%7C").replace("(", "%28").replace(")", "%29").replace(" ", "%20")
            return f"[原文]({safe})"

        for r in rows:
            tag = f"{r['verdict']} {r['inspect_tag']}".strip()
            lines.append(
                f"| {_safe_md_cell(r['unit'])} | {_safe_md_cell(r['title'])} | {_safe_md_cell(tag)} | {_safe_md_cell(r['status'])} | {_safe_md_cell(r['decision'])} | {_safe_md_cell(r['deadline'] or '-')} | {_safe_md_cell(r['source_name'])} | {_safe_md_link(r['source_url'])} |"
            )
        content = "\n".join(lines) + "\n"

    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
    return content


def prune_workspace(data_dir: Path, conn: sqlite3.Connection, attachment_days: int = 7, ledger_days: int = 90) -> Dict[str, Any]:
    if attachment_days < 0 or ledger_days < 0:
        raise ValueError("保留天数不能为负数")
    att_d = min(int(attachment_days), 3650)
    led_d = min(int(ledger_days), 3650)
    base_today = date.fromisoformat(today_str())
    cutoff_att = (base_today - timedelta(days=att_d)).isoformat()
    cutoff_led = (base_today - timedelta(days=led_d)).isoformat()
    att_dir = data_dir / "data" / "attachments"
    removed_files = 0
    if att_dir.is_dir():
        for f in att_dir.rglob("*"):
            if f.is_file() and f.name != ".att_hashes.json":
                mtime_day = date.fromtimestamp(f.stat().st_mtime).isoformat()
                if mtime_day < cutoff_att:
                    f.unlink(missing_ok=True)
                    removed_files += 1
    cur = conn.execute("DELETE FROM crawl_ledger WHERE date < ?", (cutoff_led,))
    conn.commit()
    return {"attachments_removed": removed_files, "ledger_rows_pruned": cur.rowcount}


# ------------------------------------------------------------------ CLI 入口

def _check_resume_readiness(resume_data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    missing: List[str] = []
    edu = resume_data.get("education") if isinstance(resume_data.get("education"), list) else []
    has_edu = any(isinstance(e, dict) and str(e.get("major") or e.get("degree") or "").strip() for e in edu)
    if not has_edu:
        missing.append("education")
    exps = resume_data.get("experiences") if isinstance(resume_data.get("experiences"), list) else []
    has_exp = any(
        isinstance(x, dict) and (str(x.get("role") or "").strip() or bool(x.get("highlights")))
        for x in exps
    )
    if not has_exp:
        missing.append("experiences")
    if not str(resume_data.get("self_intro") or "").strip():
        missing.append("self_intro")
    return len(missing) == 0, missing


def _safe_md_cell_apply(val: Any) -> str:
    s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;").strip()
    return (s + " ") if s.endswith("\\") else (s or "-")


def _safe_md_link_apply(url: Any) -> str:
    u = str(url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return "-"
    safe = u.replace("\r", "").replace("\n", "").replace("|", "%7C").replace("(", "%28").replace(")", "%29").replace(" ", "%20")
    return f"[官方原文]({safe})"


def _clean_single_line(val: Any) -> str:
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(val if val is not None else ""))
    return re.sub(r"\s+", " ", s).strip()


def _safe_heading_text(val: Any) -> str:
    return _clean_single_line(val).replace("<", "&lt;").replace(">", "&gt;")


def _safe_shell_arg(val: str) -> str:
    import shlex
    cleaned = _clean_single_line(val)
    if any(ch in cleaned for ch in ('"', "$", "`", "\\", "&", "|", "'", ";", "(", ")")):
        return shlex.quote(cleaned)
    return f'"{cleaned}"'


def _fenced_block(content: str, lang: str = "text") -> List[str]:
    runs = [len(m.group(0)) for m in re.finditer(r"`+", content)]
    fence = "`" * max(3, (max(runs) + 1) if runs else 3)
    return [f"{fence}{lang}", content, fence]


def prepare_application(conn: sqlite3.Connection, data_dir: Path, job_key: Optional[str] = None) -> Dict[str, Any]:
    """为「待投递」队列或指定岗位生成安全投递核对稿与 Meta Muse 网申指令（严格校验 L3 隐私）。"""
    import privacy_guard

    rp_path = data_dir / "apply-kit" / "resume_profile.yaml"
    resume_data: Dict[str, Any] = {}
    if rp_path.is_file():
        raw_rp = rp_path.read_text(encoding="utf-8")
        hits = privacy_guard.check_text(raw_rp)
        compact_rp = re.sub(r"[\r\n]+", "", raw_rp)
        if not hits and compact_rp != raw_rp:
            hits = privacy_guard.check_text(compact_rp)
        if hits:
            raise ValueError(f"apply-kit/resume_profile.yaml 检测到 L3 极密隐私信息，已拒绝读取：{hits}")
        try:
            loaded = load_yaml(rp_path)
        except Exception as exc:
            raise ValueError(f"解析 apply-kit/resume_profile.yaml 失败: {exc}")
        if isinstance(loaded, dict):
            struct_hits = privacy_guard.scan_structure_for_l3(loaded)
            if struct_hits:
                raise ValueError(f"apply-kit/resume_profile.yaml 检测到 L3 极密隐私信息，已拒绝读取：{struct_hits}")
            resume_data = loaded
    resume_ready, missing_sections = _check_resume_readiness(resume_data)

    if not job_key or not str(job_key).strip():
        want_res = list_jobs(conn, segment="want", sort="deadline_asc", limit=50, offset=0)
        items = [
            {
                "job_key": j["job_key"],
                "unit": j["unit"],
                "title": j["title"],
                "deadline": j.get("deadline") or "",
                "priority_tier": j.get("priority_tier") or "top2",
                "verdict": j.get("verdict") or "",
                "source_url": j.get("source_url") or "",
            }
            for j in want_res.get("items") or []
        ]
        return {
            "ok": True,
            "mode": "queue",
            "want_count": len(items),
            "want_jobs": items,
            "resume_profile_path": str(rp_path),
            "resume_ready": resume_ready,
            "missing_resume_sections": missing_sections,
            "next_step": "请先补充 apply-kit/resume_profile.yaml 中的 L2 脱敏素材" if not resume_ready else "运行 `hub_cli.py apply-prep <job_key>` 生成单岗填表核对稿",
        }

    jk = str(job_key).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", jk):
        raise ValueError(f"非法 job_key: {job_key!r}")

    row = conn.execute("SELECT * FROM jobs WHERE job_key = ?", (jk,)).fetchone()
    if row is None:
        raise KeyError(f"未找到岗位 {jk}")
    job = dict(row)

    today_s = today_str()
    dl_s = str(job.get("deadline") or "").strip()
    expired_warning = bool(dl_s and re.fullmatch(r"\d{4}-\d{2}-\d{2}", dl_s) and dl_s < today_s)
    applied_units = load_applied_units(conn)
    unit_match = match_applied_unit(f"{job.get('unit') or ''} {job.get('title') or ''}", applied_units)
    already_applied_warning = (job.get("apply_status") == "已报名") or (unit_match is not None)

    safe_url = str(job.get("source_url") or "").strip()
    if not safe_url.lower().startswith(("http://", "https://")):
        safe_url = ""

    unit_name = str(job.get("unit") or "")
    title = str(job.get("title") or "")
    unit_inline = _clean_single_line(unit_name)
    title_inline = _clean_single_line(title)
    script_abs = str(Path(__file__).resolve())
    post_submit_cmd = (
        f"python {_safe_shell_arg(script_abs)} --data-dir {_safe_shell_arg(str(data_dir))} "
        f'apply --job-key {jk} --note "已人工终审提交"'
    )
    muse_prompt = (
        f"请帮我准备投递「{unit_inline} · {title_inline}」（job_key: {jk}）。"
        f"{('官方链接：' + safe_url + '。') if safe_url else ''}"
        "请先核对是否过期或已报过名，再结合 JD 给出 L2 简历微调建议和开放题草稿，"
        "然后用你的安全浏览器打开官方页面帮我填写已授权的基础与经历信息。"
        "遇登录、短信验证码、图形/滑块验证或身份证号/手机号等 L3 隐私栏位时，请立即停下让我接管浏览器（Take over / Take control of the browser）亲自填写；"
        "严禁自动点击最终提交按钮（Always Ask / Auto-Review 人工终审），填完请给我完整核对摘要等我终审。"
    )

    lines = [
        f"# 投递核对与填表草稿 · {_safe_heading_text(unit_name)} — {_safe_heading_text(title)}",
        "",
        f"> 生成时间：{now_iso()} ｜ job_key：`{jk}`",
        "",
    ]
    if expired_warning:
        lines.append(f"> ⚠️ **截止提醒**：记录截止日期为 `{dl_s}`，早于今日 `{today_s}`，投递前请先核实官网是否已关闭或顺延。")
    if already_applied_warning:
        lines.append("> ⚠️ **已报名提醒**：该岗位或同单位（含别名）已存在于已投追踪列表中，请确认是否允许一人多岗后再操作。")
    if not resume_ready:
        lines.append(f"> ℹ️ **简历素材待完善**：`apply-kit/resume_profile.yaml` 缺少 `{', '.join(missing_sections)}` 节，可补充后再重跑本命令。")
    lines.extend([
        "",
        "## 一、岗位核对信息",
        "",
        "| 字段 | 内容 |",
        "|---|---|",
        f"| 招聘单位 | {_safe_md_cell_apply(unit_name)} |",
        f"| 岗位名称 | {_safe_md_cell_apply(title)} |",
        f"| 截止日期 | {_safe_md_cell_apply(dl_s or '未公布')} |",
        f"| 专业要求 | {_safe_md_cell_apply(job.get('major_requirement') or '待核实')} |",
        f"| 学历 / 届别 | {_safe_md_cell_apply(job.get('education_requirement') or '-')} / {_safe_md_cell_apply(job.get('cohort_requirement') or '-')} |",
        f"| 官方原文 | {_safe_md_link_apply(safe_url)} |",
        f"| 个人备注 | {_safe_md_cell_apply(job.get('note') or '-')} |",
        "",
        "## 二、L2 脱敏简历素材（可安全交由 AI 润色与预填）",
        "",
    ])

    basics = resume_data.get("basics_l2") if isinstance(resume_data.get("basics_l2"), dict) else {}
    if basics:
        if str(basics.get("display_alias") or "").strip():
            lines.append(f"- **脱敏称呼**：{_clean_single_line(basics['display_alias'])}")
        lines.append(f"- **目标方向 / 城市**：{', '.join(str(x) for x in (basics.get('target_roles') or []) if x) or '-'} / {', '.join(str(x) for x in (basics.get('target_cities') or []) if x) or '-'}")
        lines.append(f"- **到岗时间 / 身份**：{basics.get('available_date') or '-'} / {basics.get('work_authorization') or '-'}")
        if str(basics.get("salary_expectation") or "").strip():
            lines.append(f"- **期望薪资**：{_clean_single_line(basics['salary_expectation'])}")
    for e in resume_data.get("education") or []:
        if isinstance(e, dict) and any(str(e.get(k) or "").strip() for k in ("school_tier", "degree", "major")):
            kc = str(e.get("key_courses") or "").strip()
            kc_sfx = f" ｜ 核心课程：{_clean_single_line(kc)}" if kc else ""
            lines.append(f"- **教育**：{e.get('start_ym') or ''}~{e.get('end_ym') or ''} ｜ {e.get('school_tier') or '-'} · {e.get('degree') or '-'} · {e.get('major') or '-'}（{e.get('gpa_or_rank') or '-'}）{kc_sfx}")
    for x in resume_data.get("experiences") or []:
        if isinstance(x, dict) and (str(x.get("role") or "").strip() or x.get("highlights")):
            lines.append(f"- **经历**：{x.get('start_ym') or ''}~{x.get('end_ym') or ''} ｜ {x.get('org_type') or '-'} · {x.get('role') or '-'}")
            for hl in x.get("highlights") or []:
                if str(hl).strip():
                    lines.append(f"  - {hl}")
    for pr in resume_data.get("projects") or []:
        if isinstance(pr, dict) and str(pr.get("name") or "").strip():
            lines.append(f"- **项目**：{pr.get('name')}（{pr.get('role') or '-'}，{pr.get('period') or '-'}）")
            for hl in pr.get("highlights") or []:
                if str(hl).strip():
                    lines.append(f"  - {hl}")
    skills = [str(s) for s in (resume_data.get("skills_and_certs") or []) if str(s).strip()]
    awards = [str(s) for s in (resume_data.get("awards") or []) if str(s).strip()]
    if skills:
        lines.append(f"- **技能与证书**：{'、'.join(skills)}")
    if awards:
        lines.append(f"- **获奖**：{'、'.join(awards)}")
    if str(resume_data.get("self_intro") or "").strip():
        lines.append(f"- **自我评价**：{str(resume_data['self_intro']).strip()}")

    open_q = resume_data.get("open_questions") if isinstance(resume_data.get("open_questions"), dict) else {}
    if any(str(v or "").strip() for v in open_q.values()):
        lines.extend(["", "### 常用开放题素材", ""])
        for qk, qlbl in (("career_plan", "职业规划"), ("why_this_org", "求职动机"), ("strengths_and_growth", "优势与待提升"), ("proud_project", "最有成就感的项目")):
            qv = str(open_q.get(qk) or "").strip()
            if qv:
                lines.append(f"- **{qlbl}**：{qv}")

    resume_files_out: List[Dict[str, str]] = []
    for rf in resume_data.get("resume_files") or []:
        if isinstance(rf, dict) and any(str(rf.get(k) or "").strip() for k in ("filename", "focus", "storage_hint")):
            resume_files_out.append({
                "version": _clean_single_line(rf.get("version") or "v1"),
                "filename": _clean_single_line(rf.get("filename") or ""),
                "focus": _clean_single_line(rf.get("focus") or ""),
                "storage_hint": _clean_single_line(rf.get("storage_hint") or ""),
            })
    if resume_files_out:
        lines.extend(["", "### 可选简历附件版本（resume_files）", ""])
        for rf in resume_files_out:
            lines.append(
                f"- **{rf['version']}**：{rf['filename'] or '（未填文件名）'} ｜ 适用方向：{rf['focus'] or '-'} ｜ 存放提示：{rf['storage_hint'] or '-'}"
            )

    lines.extend([
        "",
        "## 三、L3 极密字段现场填写清单（严禁写入仓库 / 公开空间 / 聊天长记忆）",
        "",
        "- [ ] 真实姓名、性别、出生日期、政治面貌（现场核对）",
        "- [ ] 证件号码、手机号码、个人常用邮箱",
        "- [ ] 家庭住址、户籍地、紧急联系人",
        "- [ ] 官网账号登录（Meta Muse 请托管于 **Secure Credentials Store**）",
        "- [ ] 短信验证码 / 图形或滑块验证（遇阻立即 **Take control of the browser** 亲自操作）",
        "- [ ] 上传对应版本的简历 PDF 与证件照（优先从私密文件区或本地隔离目录选取）",
        "",
        "## 四、提交前人工终审 5 项硬门禁（Always Ask）",
        "",
        "1. [ ] 当前页面属于招聘单位官方域名；",
        "2. [ ] 投递岗位与目标城市/届别完全匹配；",
        "3. [ ] 上传的简历版本正确、无错别字、无虚构经历；",
        "4. [ ] 全部必填栏位已补全且附件上传成功；",
        "5. [ ] 由用户本人明确确认或亲自点击「最终提交」。",
        "",
        "## 五、发给 Personal Agent（Dots / Muse / Manus / OpenClaw 等）的安全网申指令",
        "",
        *_fenced_block(muse_prompt, "text"),
        "",
        "## 六、投递完成后的闭环命令",
        "",
        *_fenced_block(post_submit_cmd, "bash"),
        "",
    ])

    draft_dir = data_dir / "apply-kit" / "drafts"
    draft_dir.mkdir(parents=True, exist_ok=True)
    draft_path = draft_dir / f"fill-{jk}.md"
    draft_path.write_text("\n".join(lines), encoding="utf-8")

    return {
        "ok": True,
        "mode": "job",
        "job_key": jk,
        "unit": unit_name,
        "title": title,
        "source_url": safe_url,
        "draft_path": str(draft_path),
        "resume_profile_path": str(rp_path),
        "resume_files": resume_files_out,
        "resume_ready": resume_ready,
        "missing_resume_sections": missing_sections,
        "expired_warning": expired_warning,
        "already_applied_warning": already_applied_warning,
        "apply_prompt": muse_prompt,
        "muse_apply_prompt": muse_prompt,
        "post_submit_cmd": post_submit_cmd,
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 便携式岗位数据中枢 CLI")
    parser.add_argument("--data-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("brief", help="输出 ≤ 6KB 实时紧凑摘要")

    p_list = sub.add_parser("list", help="真分页筛选查询")
    p_list.add_argument("--table", default="jobs", choices=["jobs", "sources", "ledger", "applied_units"])
    p_list.add_argument("--status", default="")
    p_list.add_argument("--verdict", default="")
    p_list.add_argument("--track", default="")
    p_list.add_argument("--source", default="")
    p_list.add_argument("--segment", default="", choices=["", "all", "decide", "want", "active", "unverified", "noapply", "closed", "eligible"])
    p_list.add_argument("--q", default="")
    p_list.add_argument("--sort", default="status_priority", choices=["status_priority", "seen_desc", "deadline_asc", "priority"])
    p_list.add_argument("--limit", type=int, default=20)
    p_list.add_argument("--offset", type=int, default=0)

    p_search = sub.add_parser("search", help="历史全库全文检索")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)

    p_up = sub.add_parser("upsert-jobs", help="批量导入岗位 JSON 并校验枚举与门禁")
    p_up.add_argument("--from-json", type=Path, required=True)

    p_dec = sub.add_parser("decide", help="对岗位做决策或更新状态")
    p_dec.add_argument("job_key")
    p_dec.add_argument("--decision", required=True)
    p_dec.add_argument("--status", default=None)
    p_dec.add_argument("--note", default="")

    p_upd = sub.add_parser("update-job", help="编辑岗位状态、结论、优先级、截止日期或备注")
    p_upd.add_argument("job_key")
    p_upd.add_argument("--status", default=None)
    p_upd.add_argument("--verdict", default=None)
    p_upd.add_argument("--priority", default=None)
    p_upd.add_argument("--deadline", default=None)
    p_upd.add_argument("--major", default=None)
    p_upd.add_argument("--note", default=None)

    p_sync_in = sub.add_parser("sync-in", help="吸收离线浏览器导出的 inbox.json 并刷新 USER_SYNC.md 与看板")
    p_sync_in.add_argument("--file", type=Path, default=None)

    sub.add_parser("sync-status", help="查看人机共管同步状态与最新操作记录")
    sub.add_parser("sync-ack", help="标记 Agent 已读完并对齐全部待确认人工操作")

    p_app = sub.add_parser("apply", help="标记已报名单位并写入防重复门禁")
    p_app.add_argument("unit_name", nargs="?", default="")
    p_app.add_argument("--job-key", default=None)
    p_app.add_argument("--aliases", default="")
    p_app.add_argument("--note", default="")

    p_aprep = sub.add_parser("apply-prep", help="查看待投递队列或生成单岗安全投递填表核对稿")
    p_aprep.add_argument("job_key", nargs="?", default=None)

    p_src = sub.add_parser("source", help="信息源网址试探与维护")
    src_sub = p_src.add_subparsers(dest="src_cmd", required=True)
    sp_probe = src_sub.add_parser("probe")
    sp_probe.add_argument("url")
    sp_add = src_sub.add_parser("add")
    sp_add.add_argument("--name", required=True)
    sp_add.add_argument("--url", default="")
    sp_add.add_argument("--query", default="")
    sp_add.add_argument("--platform", default="website")
    sp_add.add_argument("--type", default="official_site")
    sp_add.add_argument("--tier", default="top1")
    sp_add.add_argument("--weapons", default="")
    sp_add.add_argument("--note", default="")
    src_sub.add_parser("list")
    sp_tog = src_sub.add_parser("toggle")
    sp_tog.add_argument("source_key")
    sp_tog.add_argument("--active", required=True, choices=["true", "false"])
    sp_rec = src_sub.add_parser("recommend", help="按报考倾向与意向城市主动推荐官方网址与发现搜索词")
    sp_rec.add_argument("--tracks", required=True, help="逗号分隔的报考倾向/赛道关键词，如：银行,考公,国企")
    sp_rec.add_argument("--cities", default="", help="逗号分隔的意向城市/省份，如：北京,杭州,山东")

    p_exp = sub.add_parser("export", help="导出全量岗位档案")
    p_exp.add_argument("--format", default="csv", choices=["json", "csv", "markdown"])
    p_exp.add_argument("--out", type=Path, default=None)

    sub.add_parser("dashboard", help="立即刷新静态 dashboard.html")

    p_srv = sub.add_parser("serve", help="启动本地交互网页（127.0.0.1）")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)

    p_prune = sub.add_parser("prune", help="清理过期临时附件缓存（永久岗位与历史汇总不受影响）")
    p_prune.add_argument("--attachment-days", type=int, default=7)
    p_prune.add_argument("--ledger-days", type=int, default=90)

    args = parser.parse_args()
    # 只读静态推荐查询不应创建目录或初始化 SQLite 数据库
    if args.cmd == "source" and args.src_cmd == "recommend":
        tracks_list = [x.strip() for x in re.split(r"[,，、]", args.tracks) if x.strip()]
        cities_list = [x.strip() for x in re.split(r"[,，、]", args.cities) if x.strip()]
        print(json.dumps(recommend_sources(tracks_list, cities_list), ensure_ascii=False, indent=2))
        return 0

    data_dir = resolve_data_dir(args.data_dir)
    conn = connect_db(data_dir)

    try:
        if args.cmd == "brief":
            print(json.dumps(get_brief_data(conn, data_dir=data_dir), ensure_ascii=False, separators=(",", ":")))
            return 0
        if args.cmd == "list":
            if args.table == "jobs":
                res = list_jobs(
                    conn, status=args.status, verdict=args.verdict, track=args.track,
                    source_key=args.source, segment=args.segment, query=args.q, sort=args.sort,
                    limit=args.limit, offset=args.offset,
                )
            elif args.table == "sources":
                if args.limit <= 0 or args.offset < 0:
                    raise ValueError("limit 必须为正整数且 offset 不能为负数")
                rows = [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY priority_tier, source_key LIMIT ? OFFSET ?", (min(args.limit, 200), args.offset)).fetchall()]
                total = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
                res = {"total": total, "limit": min(args.limit, 200), "offset": args.offset, "items": rows}
            elif args.table == "applied_units":
                if args.limit <= 0 or args.offset < 0:
                    raise ValueError("limit 必须为正整数且 offset 不能为负数")
                items = load_applied_units(conn)
                res = {"total": len(items), "limit": min(args.limit, 200), "offset": args.offset, "items": items[args.offset : args.offset + min(args.limit, 200)]}
            else:
                if args.limit <= 0 or args.offset < 0:
                    raise ValueError("limit 必须为正整数且 offset 不能为负数")
                rows = [dict(r) for r in conn.execute("SELECT * FROM crawl_ledger ORDER BY id DESC LIMIT ? OFFSET ?", (min(args.limit, 200), args.offset)).fetchall()]
                total = conn.execute("SELECT COUNT(*) FROM crawl_ledger").fetchone()[0]
                res = {"total": total, "limit": min(args.limit, 200), "offset": args.offset, "items": rows}
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "search":
            print(json.dumps(search_history(conn, args.query, limit=args.limit), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "upsert-jobs":
            payload = json.loads(args.from_json.read_text(encoding="utf-8"))
            recs = payload if isinstance(payload, list) else payload.get("items") or []
            print(json.dumps(upsert_jobs(conn, recs), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "decide":
            print(json.dumps(decide_job(conn, args.job_key, args.decision, args.status, args.note, data_dir=data_dir, actor="agent"), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "update-job":
            print(json.dumps(update_job(
                conn, args.job_key,
                status=args.status, verdict=args.verdict, priority_tier=args.priority,
                deadline=args.deadline, major_requirement=args.major, note=args.note,
                data_dir=data_dir, actor="agent",
            ), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "sync-in":
            import co_manage
            import render_report
            res = co_manage.absorb_inbox(conn, data_dir, args.file)
            dash = render_report.render_dashboard_only(data_dir)
            print(json.dumps({**res, "user_sync_path": str(co_manage.user_sync_path(data_dir)), "dashboard_path": str(dash)}, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "sync-status":
            import co_manage
            unacked = co_manage.get_unacked_human_actions(data_dir, limit=20)
            print(json.dumps({
                "ok": True,
                "user_sync_path": str(co_manage.user_sync_path(data_dir)),
                "unacked_count": len(unacked),
                "recent_actions": co_manage.load_actions(data_dir, limit=10),
            }, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "sync-ack":
            import co_manage
            print(json.dumps(co_manage.ack_human_actions(conn, data_dir), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "apply":
            aliases = [x.strip() for x in re.split(r"[,，、]", args.aliases) if x.strip()]
            print(json.dumps(apply_unit(conn, args.unit_name, job_key=args.job_key, aliases=aliases, note=args.note, data_dir=data_dir, actor="agent"), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "apply-prep":
            print(json.dumps(prepare_application(conn, data_dir, args.job_key), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "source":
            if args.src_cmd == "probe":
                print(json.dumps(probe_url(args.url), ensure_ascii=False, indent=2))
                return 0
            if args.src_cmd == "add":
                weapons = [w.strip() for w in re.split(r"[,，、]", args.weapons) if w.strip()] or None
                print(json.dumps(add_source(
                    conn, data_dir, name=args.name, url=args.url, search_query=args.query,
                    platform=args.platform, source_type=args.type, priority_tier=args.tier,
                    preferred_weapons=weapons, note=args.note,
                ), ensure_ascii=False, indent=2))
                return 0
            if args.src_cmd == "list":
                rows = [dict(r) for r in conn.execute("SELECT source_key, name, platform, priority_tier, active, last_status, consecutive_failures, entry_url FROM sources ORDER BY priority_tier, source_key").fetchall()]
                print(json.dumps({"total": len(rows), "items": rows}, ensure_ascii=False, indent=2))
                return 0
            if args.src_cmd == "toggle":
                print(json.dumps(toggle_source(conn, data_dir, args.source_key, args.active == "true"), ensure_ascii=False, indent=2))
                return 0
            if args.src_cmd == "recommend":
                tracks_list = [x.strip() for x in args.tracks.split(",") if x.strip()]
                cities_list = [x.strip() for x in args.cities.split(",") if x.strip()]
                print(json.dumps(recommend_sources(tracks_list, cities_list), ensure_ascii=False, indent=2))
                return 0
        if args.cmd == "export":
            out = export_jobs(conn, args.format, args.out)
            if args.out:
                print(json.dumps({"ok": True, "path": str(args.out)}, ensure_ascii=False))
            else:
                print(out)
            return 0
        if args.cmd == "dashboard":
            import render_report
            path = render_report.render_dashboard_only(data_dir)
            print(json.dumps({"ok": True, "dashboard_path": str(path)}, ensure_ascii=False))
            return 0
        if args.cmd == "serve":
            import hub_web
            hub_web.run_server(data_dir, host=args.host, port=args.port)
            return 0
        if args.cmd == "prune":
            print(json.dumps(prune_workspace(data_dir, conn, args.attachment_days, args.ledger_days), ensure_ascii=False, indent=2))
            return 0
    except (ValueError, KeyError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
