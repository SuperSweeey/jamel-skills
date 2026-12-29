#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render_report.py — 每日巡检摘要归档 + 统一全交互 6 标签看板生成（reports/dashboard.html）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import co_manage
import hub_cli
import ui_builder
import verify_shift
from common import configure_utf8_stdio, connect_db, now_iso, resolve_data_dir, today_str


def _build_funnel_svg(daily_rows: List[Dict[str, Any]]) -> str:
    return ui_builder.build_funnel_svg(daily_rows)


def _collect_dashboard_payload(conn: sqlite3.Connection, data_dir: Path) -> Dict[str, Any]:
    sync_path = co_manage.render_user_sync_md(conn, data_dir)
    sync_doc_md = sync_path.read_text(encoding="utf-8") if sync_path.is_file() else ""
    recent_actions = co_manage.load_actions(data_dir, limit=30)

    overview = hub_cli.get_overview_metrics(conn)
    jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY first_seen_date DESC, updated_at DESC").fetchall()]
    sources = [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY priority_tier, source_key").fetchall()]
    applied = hub_cli.load_applied_units(conn)
    ledger = [dict(r) for r in conn.execute("SELECT * FROM crawl_ledger ORDER BY id DESC LIMIT 300").fetchall()]
    reports = [
        dict(r)
        for r in conn.execute(
            "SELECT id, date, shift, generated_at, verify_passed, markdown_path, summary_json FROM shift_reports ORDER BY id DESC LIMIT 60"
        ).fetchall()
    ]
    reports_root = (data_dir / "reports").resolve()
    for rep in reports[:30]:
        p = Path(rep["markdown_path"])
        try:
            rp = p.resolve()
            rep["markdown_text"] = (
                rp.read_text(encoding="utf-8")
                if (rp.is_file() and (reports_root == rp or reports_root in rp.parents))
                else ""
            )
        except Exception:
            rep["markdown_text"] = ""

    daily_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT date,
                   SUM(ann) AS announcements,
                   SUM(new_u) AS new_urls,
                   SUM(raw_p) AS raw_postings,
                   SUM(mat) AS matched,
                   SUM(ins) AS inspect,
                   SUM(elig) AS eligible
            FROM (
                SELECT date, source_key,
                       MAX(announcements_seen) AS ann,
                       SUM(new_urls_count) AS new_u,
                       MAX(raw_postings_scanned) AS raw_p,
                       MAX(matched_count) AS mat,
                       MAX(inspect_count) AS ins,
                       MAX(matched_count + inspect_count) AS elig
                FROM crawl_ledger
                GROUP BY date, source_key
            )
            GROUP BY date ORDER BY date DESC LIMIT 14
            """
        ).fetchall()
    ]
    applied_event_ids: List[str] = []
    seen_eids = set()
    for act in recent_actions:
        eid = str(act.get("event_id") or "").strip()
        if eid and eid not in seen_eids:
            seen_eids.add(eid)
            applied_event_ids.append(eid)
    inbox_p = data_dir / "co-manage" / "inbox.json"
    if inbox_p.is_file():
        try:
            ib = json.loads(inbox_p.read_text(encoding="utf-8"))
            if isinstance(ib, dict) and isinstance(ib.get("applied_event_ids"), list):
                for x in ib["applied_event_ids"]:
                    xs = str(x or "").strip()
                    if xs and xs not in seen_eids:
                        seen_eids.add(xs)
                        applied_event_ids.append(xs)
        except Exception:
            pass
    applied_event_ids = applied_event_ids[-1000:]
    relay_tasks = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.source_key, s.name, s.priority_tier, s.entry_url, s.search_query, s.last_status, s.last_error
            FROM sources s
            WHERE s.active = 1 AND s.last_status IN ('blocked_no_browser', 'blocked_login', 'blocked_captcha', 'device_offline', 'real_error')
            ORDER BY CASE s.priority_tier WHEN 'top1' THEN 1 WHEN 'top2' THEN 2 ELSE 3 END, s.source_key
            """
        ).fetchall()
    ]
    return {
        "generated_at": now_iso(),
        "overview": overview,
        "jobs": jobs,
        "sources": sources,
        "applied_units": applied,
        "ledger": ledger,
        "reports": reports,
        "daily_funnel": daily_rows,
        "relay_tasks": relay_tasks,
        "sync_doc_md": sync_doc_md,
        "recent_actions": recent_actions,
        "applied_event_ids": applied_event_ids,
    }


def render_dashboard_only(data_dir: Path) -> Path:
    conn = connect_db(data_dir)
    try:
        payload = _collect_dashboard_payload(conn, data_dir)
    finally:
        conn.close()
    svg = _build_funnel_svg(payload["daily_funnel"])
    tok = co_manage.get_or_create_sync_token(data_dir)
    html_out = ui_builder.render_hub_html(
        mode="static",
        initial_payload=payload,
        funnel_svg=svg,
        sync_token=tok,
        default_port=8765,
    )
    out_path = data_dir / "reports" / "dashboard.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")
    return out_path


def _safe_report_token(val: str, label: str) -> str:
    import re as _re
    s = str(val or "").strip()
    if not s or not _re.fullmatch(r"[A-Za-z0-9_-]+", s):
        raise ValueError(f"非法 {label} 参数: {val!r}")
    return s


def render_shift_report(data_dir: Path, date_s: str, shift: str) -> Dict[str, Any]:
    date_s = _safe_report_token(date_s, "date")
    shift = _safe_report_token(shift, "shift")
    v_res = verify_shift.verify_shift(data_dir, date_s, shift)
    conn = connect_db(data_dir)
    try:
        ov = hub_cli.get_overview_metrics(conn, date_s=date_s)
        ledger_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM crawl_ledger WHERE date = ? AND shift = ? ORDER BY id ASC",
                (date_s, shift),
            ).fetchall()
        ]
        new_jobs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM jobs WHERE first_seen_date = ? ORDER BY CASE priority_tier WHEN 'top1' THEN 1 WHEN 'top2' THEN 2 ELSE 3 END, updated_at DESC",
                (date_s,),
            ).fetchall()
        ]

        ann_sum = sum(r["announcements_seen"] for r in ledger_rows)
        new_urls_sum = sum(r["new_urls_count"] for r in ledger_rows)
        raw_sum = sum(r["raw_postings_scanned"] for r in ledger_rows)
        matched_sum = sum(r["matched_count"] for r in ledger_rows)
        inspect_sum = sum(r["inspect_count"] for r in ledger_rows)
        def _md_line(val: Any) -> str:
            return str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;").strip()

        blockers = [
            f"- **{_md_line(r['source_name'])}** (`{_md_line(r['weapon_used'])}` → `{_md_line(r['disposition'])}`): {_md_line(r['error'] or r['markers_json'])}"
            for r in ledger_rows
            if r["disposition"] not in ("ok", "empty")
        ]

        md_lines = [
            f"# Job Radar 每日巡检摘要（{date_s} / {shift}）",
            "",
            f"> 生成时间：{now_iso()} ｜ 队列核验：{'PASS' if v_res['ok'] else '存在未结案项'}",
            "",
            "## 一、数据概览",
            "",
            "| 统计指标 | 数值 |",
            "|---|---|",
            f"| 今日采集渠道（公告 / 新增链接） | {ov['today_crawled_sources']} 个（{ov['today_announcements_seen']} 篇 / {ov['today_new_urls']} 条） |",
            f"| 今日核查岗位 | {ov['today_postings_reviewed']} 个 |",
            f"| 今日新增符合（明确符合 + 重点亲检） | {ov['today_eligible']} 个 |",
            f"| 全部岗位 / 符合条件总量 | {ov['total_jobs']} / {ov['eligible_total']} |",
            f"| 待决策 / 意向投递 | {ov['pending_decision']} / {ov['want_to_apply']} |",
            f"| 已投递或推进中 / 不报考 / 待核实 / 已完结 | {ov['applied_in_progress']} / {ov['not_applying']} / {ov['unverified']} / {ov['closed']} |",
            "",
            "## 二、当日重点岗位",
            "",
        ]
        focus_jobs = [j for j in new_jobs if j["verdict"] in ("明确符合", "重点亲检", "可能符合")]
        def _md_cell(val: Any) -> str:
            s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()
            return (s + " ") if s.endswith("\\") else (s or "-")

        def _md_link(url: Any) -> str:
            u = str(url or "").strip()
            if not u.lower().startswith(("http://", "https://")):
                return "-"
            safe = u.replace("\r", "").replace("\n", "").replace("|", "%7C").replace("(", "%28").replace(")", "%29").replace(" ", "%20")
            return f"[原文]({safe})"

        if focus_jobs:
            md_lines.append("| 单位 | 岗位 | 初筛结论 | 状态 | 专业要求 | 截止日期 | 来源渠道 |")
            md_lines.append("|---|---|---|---|---|---|---|")
            for j in focus_jobs[:30]:
                tag = f"{j['verdict']} {j['inspect_tag']}".strip()
                link = _md_link(j.get("source_url"))
                md_lines.append(
                    f"| {_md_cell(j['unit'])} | {_md_cell(j['title'])} | {_md_cell(tag)} | {_md_cell(j['status'])} | {_md_cell(j['major_requirement'])} | {_md_cell(j['deadline'])} | {_md_cell(j['source_name'])} ({link}) |"
                )
        else:
            md_lines.append("本轮暂无新增符合条件或重点亲检岗位。")

        md_lines.extend(["", "## 三、异常与阻塞渠道", ""])
        md_lines.extend(blockers if blockers else ["无异常阻塞，全部启用渠道均已正常完成。"])

        relay_rows = [
            r for r in ledger_rows
            if r["disposition"] in ("blocked_no_browser", "blocked_login", "blocked_captcha", "device_offline", "real_error")
        ]
        if relay_rows:
            md_lines.extend(["", "## 四、待人工复核渠道", ""])
            relay_file = data_dir / "reports" / f"human-relay-{date_s}-{shift}.md"
            if relay_file.is_file():
                md_lines.append(f"共 {len(relay_rows)} 个渠道待人工补录，详情见：`reports/human-relay-{date_s}-{shift}.md`。")
            else:
                md_lines.append(f"共 {len(relay_rows)} 个渠道待人工补录（可运行 `python scripts/human_relay.py export-tasks --date {date_s} --shift {shift}` 生成接力清单）。")
            for rr in relay_rows[:15]:
                md_lines.append(f"- **{_md_line(rr['source_name'])}** (`{_md_line(rr['source_key'])}` · `{_md_line(rr['disposition'])}`)：{_md_line(rr['error'])}")

        shifts_dir = data_dir / "reports" / "shifts"
        shifts_dir.mkdir(parents=True, exist_ok=True)
        md_path = shifts_dir / f"{date_s}-{shift}.md"
        latest_path = data_dir / "reports" / "latest-report.md"
        md_text = "\n".join(md_lines) + "\n"
        md_path.write_text(md_text, encoding="utf-8")
        latest_path.write_text(md_text, encoding="utf-8")

        summary = {
            "sources": len(ledger_rows),
            "announcements_seen": ann_sum,
            "new_urls": new_urls_sum,
            "raw_postings": raw_sum,
            "matched": matched_sum,
            "inspect": inspect_sum,
            "verify": v_res,
        }
        conn.execute(
            """
            INSERT INTO shift_reports (date, shift, generated_at, verify_passed, markdown_path, summary_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(date, shift) DO UPDATE SET
                generated_at=excluded.generated_at,
                verify_passed=excluded.verify_passed,
                markdown_path=excluded.markdown_path,
                summary_json=excluded.summary_json
            """,
            (date_s, shift, now_iso(), 1 if v_res["ok"] else 0, str(md_path), json.dumps(summary, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()

    dash_path = render_dashboard_only(data_dir)
    return {
        "ok": True,
        "report_path": str(md_path),
        "latest_report_path": str(latest_path),
        "dashboard_path": str(dash_path),
        "user_sync_path": str(co_manage.user_sync_path(data_dir)),
        "verify_passed": v_res["ok"],
        "summary": summary,
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="生成每日巡检摘要与全交互静态看板")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--shift", default="manual")
    parser.add_argument("--date", default=today_str())
    parser.add_argument("--dashboard-only", action="store_true")
    args = parser.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    if args.dashboard_only:
        p = render_dashboard_only(data_dir)
        print(json.dumps({"ok": True, "dashboard_path": str(p)}, ensure_ascii=False))
        return 0
    res = render_shift_report(data_dir, args.date, args.shift)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
