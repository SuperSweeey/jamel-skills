#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
co_manage.py — 人机共管双向实时同步引擎（零第三方依赖）。

核心产物（位于 DATA_DIR 下）：
  - USER_SYNC.md                 人类与 Agent 共读的实时同步主文档
  - co-manage/human_actions.jsonl 结构化操作审计流水（幂等去重 + Agent 已读确认）
  - co-manage/inbox.json          离线浏览器直写 / 导入的待吸收操作队列
  - data/.local_sync_token        本机 file:// → 127.0.0.1 安全跨域同步令牌
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import now_iso


def ensure_co_manage_dirs(data_dir: Path) -> Path:
    cm_dir = data_dir / "co-manage"
    cm_dir.mkdir(parents=True, exist_ok=True)
    return cm_dir


def actions_path(data_dir: Path) -> Path:
    return ensure_co_manage_dirs(data_dir) / "human_actions.jsonl"


def inbox_default_path(data_dir: Path) -> Path:
    return ensure_co_manage_dirs(data_dir) / "inbox.json"


def user_sync_path(data_dir: Path) -> Path:
    return data_dir / "USER_SYNC.md"


def get_or_create_sync_token(data_dir: Path) -> str:
    tok_path = data_dir / "data" / ".local_sync_token"
    tok_path.parent.mkdir(parents=True, exist_ok=True)
    if tok_path.is_file():
        val = tok_path.read_text(encoding="utf-8").strip()
        if val.startswith("jrtok_") and len(val) >= 24:
            return val
    token = f"jrtok_{secrets.token_hex(12)}"
    tok_path.write_text(token, encoding="utf-8")
    return token


def _read_all_actions_chronological(data_dir: Path) -> List[Dict[str, Any]]:
    p = actions_path(data_dir)
    if not p.is_file():
        return []
    out: List[Dict[str, Any]] = []
    with p.open("r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    out.append(obj)
            except Exception:
                continue
    return out


def _write_all_actions(data_dir: Path, rows: List[Dict[str, Any]]) -> None:
    p = actions_path(data_dir)
    tmp = p.with_suffix(".jsonl.tmp")
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    if text:
        text += "\n"
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def load_actions(data_dir: Path, limit: int = 200) -> List[Dict[str, Any]]:
    rows = _read_all_actions_chronological(data_dir)
    rows.reverse()
    return rows[: max(0, limit)]


def record_action(
    data_dir: Path,
    *,
    actor: str,
    entity: str,
    key: str,
    action: str,
    summary: str,
    before: Any = None,
    after: Any = None,
    note: str = "",
    event_id: str = "",
) -> Dict[str, Any]:
    rows = _read_all_actions_chronological(data_dir)
    eid = (event_id or "").strip()
    if eid:
        for existing in rows:
            if existing.get("event_id") == eid:
                return existing
    else:
        ts_compact = now_iso().replace(":", "").replace("-", "").replace("+", "p")
        eid = f"evt_{ts_compact}_{secrets.token_hex(4)}"

    actor_norm = "agent" if actor == "agent" else "human"
    rec: Dict[str, Any] = {
        "event_id": eid,
        "ts": now_iso(),
        "actor": actor_norm,
        "entity": str(entity),
        "key": str(key),
        "action": str(action),
        "summary": str(summary),
        "before": before,
        "after": after,
        "note": str(note or ""),
        "acked_by_agent": True if actor_norm == "agent" else False,
    }
    p = actions_path(data_dir)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def get_unacked_human_actions(data_dir: Path, limit: int = 20) -> List[Dict[str, Any]]:
    rows = _read_all_actions_chronological(data_dir)
    unacked = [r for r in rows if r.get("actor") == "human" and not r.get("acked_by_agent")]
    unacked.reverse()
    return unacked[: max(0, limit)]


def ack_human_actions(conn: sqlite3.Connection, data_dir: Path) -> Dict[str, Any]:
    rows = _read_all_actions_chronological(data_dir)
    acked = 0
    for r in rows:
        if r.get("actor") == "human" and not r.get("acked_by_agent"):
            r["acked_by_agent"] = True
            acked += 1
    if acked > 0:
        _write_all_actions(data_dir, rows)
    sync_p = render_user_sync_md(conn, data_dir)
    return {
        "ok": True,
        "acked_count": acked,
        "user_sync_path": str(sync_p),
    }


def _md_cell(val: Any) -> str:
    s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()
    if s.endswith("\\"):
        s = s + " "
    return s or "-"


def _md_link(url: Any, label: str = "查看原文") -> str:
    u = str(url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return "-"
    safe = u.replace("\r", "").replace("\n", "").replace("|", "%7C").replace("(", "%28").replace(")", "%29").replace(" ", "%20")
    return f"[{label}]({safe})"


def _fmt_diff(before: Any, after: Any) -> str:
    if before is None and after is None:
        return "-"
    if isinstance(before, dict) or isinstance(after, dict):
        b = before if isinstance(before, dict) else {}
        a = after if isinstance(after, dict) else {}
        keys = list(dict.fromkeys(list(b.keys()) + list(a.keys())))
        parts = []
        for k in keys:
            bv = b.get(k)
            av = a.get(k)
            if bv != av:
                b_txt = "空" if bv in (None, "") else str(bv)
                a_txt = "空" if av in (None, "") else str(av)
                parts.append(f"{k}: {b_txt} → {a_txt}")
        return "；".join(parts) if parts else _md_cell(json.dumps(a or b, ensure_ascii=False))
    return f"{'空' if before in (None, '') else before} → {'空' if after in (None, '') else after}"


def render_user_sync_md(conn: sqlite3.Connection, data_dir: Path) -> Path:
    all_rows = _read_all_actions_chronological(data_dir)
    human_total = sum(1 for r in all_rows if r.get("actor") == "human")
    unacked_total = sum(1 for r in all_rows if r.get("actor") == "human" and not r.get("acked_by_agent"))
    recent = list(reversed(all_rows[-30:]))

    want_jobs = [
        dict(r)
        for r in conn.execute(
            """
            SELECT unit, title, deadline, note, source_url
            FROM jobs
            WHERE status = '待投递'
               OR (decision = '已决策·报' AND apply_status != '已报名'
                   AND status NOT IN ('不报考', '未通过·已结束', '已通过', '已投递·等通知', '笔试面试中', '已报追踪'))
            ORDER BY CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline ASC, updated_at DESC
            """
        ).fetchall()
    ]
    applied_units = [
        dict(r)
        for r in conn.execute(
            "SELECT unit_name, aliases_json, applied_at, latest_progress, note FROM applied_units ORDER BY updated_at DESC, unit_name"
        ).fetchall()
    ]
    no_apply_jobs = [
        dict(r)
        for r in conn.execute(
            """
            SELECT unit, title, note
            FROM jobs
            WHERE status = '不报考'
               OR (decision = '已决策·不报' AND status != '未通过·已结束' AND apply_status != '已报名')
            ORDER BY updated_at DESC LIMIT 80
            """
        ).fetchall()
    ]
    custom_or_disabled_sources = [
        dict(r)
        for r in conn.execute(
            """
            SELECT name, priority_tier, active, entry_url, search_query, note, last_status
            FROM sources
            WHERE active = 0 OR note LIKE '%自定义%' OR note LIKE '%手动%' OR source_type = 'search_keyword'
            ORDER BY active ASC, priority_tier, name
            """
        ).fetchall()
    ]

    lines: List[str] = [
        "# Job Radar · 人机共管实时同步文档（USER_SYNC）",
        "",
        f"> 更新时间：{now_iso()} ｜ 累计人工操作：{human_total} 条 ｜ 待 Agent 确认改动：{unacked_total} 条",
        "> 同步说明：用户在可视化空间点击按钮或修改状态/备注/信息源时自动实时刷新本文件；Agent 每次对话与巡检前优先对齐本文件与 `co-manage/human_actions.jsonl`。",
        "",
        "## 一、最近用户实时操作记录（Agent 请优先对齐）",
        "",
    ]
    if recent:
        lines.extend([
            "| 时间 | 来源 | 操作 | 对象 | 状态变更 | 备注 | 同步状态 |",
            "|---|---|---|---|---|---|---|",
        ])
        for r in recent:
            actor_lbl = "用户" if r.get("actor") == "human" else "Agent"
            sync_lbl = "已同步" if r.get("acked_by_agent") else "待Agent读取"
            lines.append(
                f"| {_md_cell(r.get('ts'))} | {actor_lbl} | {_md_cell(r.get('action'))} "
                f"| {_md_cell(r.get('summary') or r.get('key'))} "
                f"| {_md_cell(_fmt_diff(r.get('before'), r.get('after')))} "
                f"| {_md_cell(r.get('note'))} | {sync_lbl} |"
            )
    else:
        lines.append("暂无操作记录。在可视化空间中点击任意按钮后，变更将实时记录在此处。")

    lines.extend(["", "## 二、意向投递与已投追踪（人工锁定·最高优先级）", "", "### 2.1 意向投递（待网申）", ""])
    if want_jobs:
        lines.extend([
            "| 单位 | 岗位 | 截止日期 | 备注 | 原文链接 |",
            "|---|---|---|---|---|",
        ])
        for j in want_jobs:
            link = _md_link(j.get("source_url"))
            lines.append(
                f"| {_md_cell(j['unit'])} | {_md_cell(j['title'])} | {_md_cell(j['deadline'])} | {_md_cell(j['note'])} | {link} |"
            )
    else:
        lines.append("当前暂无「意向投递」岗位。")

    lines.extend(["", "### 2.2 已投递单位追踪", ""])
    if applied_units:
        lines.extend([
            "| 单位名称 | 识别别名 | 投递日期 | 当前进度 | 备注 |",
            "|---|---|---|---|---|",
        ])
        for u in applied_units:
            try:
                parsed_al = json.loads(u.get("aliases_json") or "[]")
                aliases = "、".join(str(x) for x in parsed_al) if isinstance(parsed_al, list) else "-"
                if not aliases:
                    aliases = "-"
            except Exception:
                aliases = "-"
            lines.append(
                f"| {_md_cell(u['unit_name'])} | {_md_cell(aliases)} | {_md_cell(u['applied_at'])} | {_md_cell(u['latest_progress'])} | {_md_cell(u['note'])} |"
            )
    else:
        lines.append("当前暂未登记已投递单位。")

    lines.extend(["", "## 三、用户标记「不报考」清单（禁止重复推荐）", ""])
    if no_apply_jobs:
        lines.extend(["| 单位 | 岗位 | 备注 |", "|---|---|---|"])
        for j in no_apply_jobs:
            lines.append(f"| {_md_cell(j['unit'])} | {_md_cell(j['title'])} | {_md_cell(j['note'])} |")
    else:
        lines.append("暂无标记为「不报考」的岗位。")

    lines.extend(["", "## 四、用户维护的信息源状态（自定义 / 已停用）", ""])
    if custom_or_disabled_sources:
        lines.extend(["| 名称 | 优先级 | 启停状态 | 链接 / 关键词 | 备注 |", "|---|---|---|---|---|"])
        for s in custom_or_disabled_sources:
            st = "启用" if s.get("active") else "已停用"
            target = s.get("entry_url") or s.get("search_query") or "-"
            lines.append(
                f"| {_md_cell(s['name'])} | {_md_cell(s['priority_tier'])} | {st} | {_md_cell(target)} | {_md_cell(s['note'])} |"
            )
    else:
        lines.append("当前无手动停用或自定义信息源（默认启用清单见 `config/sources.yaml`）。")

    lines.extend([
        "",
        "## 五、人机共管协作约定",
        "",
        "1. **开口与巡检前必读**：Agent 在回答岗位问题或执行每日巡检前，必须先运行 `hub_cli.py brief`（会自动吸收 `co-manage/inbox.json` 并展示待确认操作）。",
        "2. **人工锁定项严禁覆盖**：凡用户已决策（`意向投递` / `不报考` / `已投递·等通知` / `笔试面试中` / `已通过` / `未通过·已结束`）或手动修订过的备注与优先级，自动巡检绝对不得静默回退。",
        "3. **对齐后确认归档**：Agent 在完成对用户最新改动的阅读与对齐后，运行 `hub_cli.py sync-ack` 将状态更新为「已同步」。",
        "",
    ])

    out_path = user_sync_path(data_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f"{out_path.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    tmp.replace(out_path)
    return out_path


def absorb_inbox(
    conn: sqlite3.Connection,
    data_dir: Path,
    inbox_path: Optional[Path] = None,
) -> Dict[str, Any]:
    target = Path(inbox_path) if inbox_path else inbox_default_path(data_dir)
    if not target.is_file():
        return {"ok": True, "applied": 0, "skipped": 0, "errors": []}

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "applied": 0, "skipped": 0, "errors": [f"inbox JSON 解析失败: {exc}"]}

    if isinstance(raw, list):
        pending = raw
        prev_applied_ids: List[str] = []
        wrapper: Dict[str, Any] = {}
    elif isinstance(raw, dict):
        raw_pending = raw.get("pending_events") if "pending_events" in raw else raw.get("events")
        if raw_pending is None:
            raw_pending = []
        if not isinstance(raw_pending, list):
            return {"ok": False, "applied": 0, "skipped": 0, "errors": ["pending_events/events 必须是数组"]}
        pending = raw_pending
        prev_applied_ids = list(raw.get("applied_event_ids") or [])
        wrapper = dict(raw)
    else:
        return {"ok": False, "applied": 0, "skipped": 0, "errors": ["inbox 格式必须为对象或数组"]}

    if not pending:
        return {"ok": True, "applied": 0, "skipped": 0, "errors": []}

    import hub_cli
    import human_relay

    seen_ids = {str(r.get("event_id") or "") for r in _read_all_actions_chronological(data_dir) if r.get("event_id")}
    seen_ids.update(str(x) for x in prev_applied_ids if x)

    applied = 0
    skipped = 0
    errors: List[str] = []
    failed_events: List[Any] = list(wrapper.get("failed_events") or []) if isinstance(wrapper.get("failed_events"), list) else []
    newly_applied_ids: List[str] = list(prev_applied_ids)

    for ev in pending:
        if not isinstance(ev, dict):
            failed_events.append(ev)
            errors.append(f"忽略并保留非对象事件: {str(ev)[:80]}")
            continue
        eid = str(ev.get("event_id") or "").strip()
        if eid and eid in seen_ids:
            skipped += 1
            continue
        op = str(ev.get("op") or "").strip()
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else ev
        raw_actor = str(ev.get("actor") or "human").strip().lower()
        actor = raw_actor if raw_actor in ("human", "agent") else "human"
        try:
            if op in ("job_update", "job_decide"):
                job_key = str(payload.get("job_key") or "")
                if job_key and not conn.execute("SELECT 1 FROM jobs WHERE job_key = ?", (job_key,)).fetchone():
                    if payload.get("unit") and payload.get("title"):
                        alt = conn.execute(
                            "SELECT job_key FROM jobs WHERE unit = ? AND title = ? LIMIT 1",
                            (str(payload["unit"]).strip(), str(payload["title"]).strip()),
                        ).fetchone()
                        if alt:
                            job_key = alt["job_key"]
                confirm_reset = bool(payload.get("confirm_reset_applied", False))
                if op == "job_decide" and "decision" in payload and payload.get("status") is None:
                    hub_cli.decide_job(
                        conn, job_key, str(payload["decision"]),
                        status=None, note=str(payload.get("note") or ""),
                        data_dir=data_dir, actor=actor, event_id=eid,
                        confirm_reset_applied=confirm_reset,
                    )
                else:
                    hub_cli.update_job(
                        conn, job_key,
                        status=payload.get("status"),
                        decision=payload.get("decision"),
                        apply_status=payload.get("apply_status"),
                        verdict=payload.get("verdict"),
                        priority_tier=payload.get("priority_tier"),
                        deadline=payload.get("deadline"),
                        major_requirement=payload.get("major_requirement"),
                        note=payload.get("note"),
                        data_dir=data_dir, actor=actor, event_id=eid,
                        confirm_reset_applied=confirm_reset,
                    )
            elif op == "job_add":
                hub_cli.add_manual_job(
                    conn,
                    unit=str(payload.get("unit") or ""),
                    title=str(payload.get("title") or ""),
                    source_url=str(payload.get("source_url") or ""),
                    major_requirement=str(payload.get("major_requirement") or ""),
                    deadline=str(payload.get("deadline") or ""),
                    priority_tier=str(payload.get("priority_tier") or "top1"),
                    status=str(payload.get("status") or "待我决策"),
                    verdict=str(payload.get("verdict") or "明确符合"),
                    note=str(payload.get("note") or ""),
                    data_dir=data_dir, actor=actor, event_id=eid,
                )
            elif op in ("job_apply", "applied_add"):
                aliases = payload.get("aliases")
                if isinstance(aliases, str):
                    aliases = [x.strip() for x in aliases.replace("，", ",").replace("、", ",").split(",") if x.strip()]
                jk_apply = payload.get("job_key") or None
                if jk_apply and not conn.execute("SELECT 1 FROM jobs WHERE job_key = ?", (jk_apply,)).fetchone():
                    if payload.get("unit") and payload.get("title"):
                        alt_j = conn.execute(
                            "SELECT job_key FROM jobs WHERE unit = ? AND title = ? LIMIT 1",
                            (str(payload["unit"]).strip(), str(payload["title"]).strip()),
                        ).fetchone()
                        jk_apply = alt_j["job_key"] if alt_j else None
                hub_cli.apply_unit(
                    conn,
                    str(payload.get("unit_name") or payload.get("unit") or ""),
                    job_key=jk_apply,
                    aliases=aliases,
                    latest_progress=str(payload.get("latest_progress") or "已报名·等通知"),
                    note=str(payload.get("note") or ""),
                    data_dir=data_dir, actor=actor, event_id=eid,
                )
            elif op == "applied_update":
                aliases = payload.get("aliases")
                if isinstance(aliases, str):
                    aliases = [x.strip() for x in aliases.replace("，", ",").replace("、", ",").split(",") if x.strip()]
                target_u = str(payload.get("unit_key") or payload.get("old_unit_name") or payload.get("unit_name") or "")
                if target_u and not conn.execute(
                    "SELECT 1 FROM applied_units WHERE unit_key = ? OR unit_name = ?",
                    (target_u, target_u),
                ).fetchone():
                    for cand_u in (payload.get("old_unit_name"), payload.get("unit_name")):
                        cu = str(cand_u or "").strip()
                        if cu and conn.execute("SELECT 1 FROM applied_units WHERE unit_name = ?", (cu,)).fetchone():
                            target_u = cu
                            break
                hub_cli.update_applied_unit(
                    conn,
                    target_u,
                    unit_name=payload.get("unit_name"),
                    latest_progress=payload.get("latest_progress"),
                    aliases=aliases,
                    note=payload.get("note"),
                    data_dir=data_dir, actor=actor, event_id=eid,
                )
            elif op == "applied_delete":
                target_d = str(payload.get("unit_key") or payload.get("unit_name") or "")
                if target_d and payload.get("unit_name") and not conn.execute(
                    "SELECT 1 FROM applied_units WHERE unit_key = ? OR unit_name = ?",
                    (target_d, target_d),
                ).fetchone():
                    target_d = str(payload["unit_name"]).strip()
                hub_cli.delete_applied_unit(
                    conn,
                    target_d,
                    data_dir=data_dir, actor=actor, event_id=eid,
                )
            elif op == "source_add":
                hub_cli.add_source(
                    conn, data_dir,
                    name=str(payload.get("name") or ""),
                    url=str(payload.get("url") or payload.get("entry_url") or ""),
                    search_query=str(payload.get("search_query") or ""),
                    platform=str(payload.get("platform") or "website"),
                    priority_tier=str(payload.get("priority_tier") or "top2"),
                    note=str(payload.get("note") or "用户手动添加"),
                    actor=actor, event_id=eid,
                )
            elif op == "source_toggle":
                if "active" not in payload or not isinstance(payload.get("active"), bool):
                    raise ValueError("source_toggle 必须提供布尔值 active")
                skey_t = str(payload.get("source_key") or "")
                if skey_t and not conn.execute("SELECT 1 FROM sources WHERE source_key = ?", (skey_t,)).fetchone() and payload.get("name"):
                    alt_s = conn.execute("SELECT source_key FROM sources WHERE name = ? LIMIT 1", (str(payload["name"]).strip(),)).fetchone()
                    if alt_s:
                        skey_t = alt_s["source_key"]
                hub_cli.toggle_source(
                    conn, data_dir, skey_t, payload["active"],
                    actor=actor, event_id=eid,
                )
            elif op == "source_priority":
                skey_p = str(payload.get("source_key") or "")
                if skey_p and not conn.execute("SELECT 1 FROM sources WHERE source_key = ?", (skey_p,)).fetchone() and payload.get("name"):
                    alt_s = conn.execute("SELECT source_key FROM sources WHERE name = ? LIMIT 1", (str(payload["name"]).strip(),)).fetchone()
                    if alt_s:
                        skey_p = alt_s["source_key"]
                hub_cli.update_source_priority(
                    conn, data_dir, skey_p,
                    str(payload.get("priority_tier") or "top2"),
                    actor=actor, event_id=eid,
                )
            elif op == "relay_ingest_text":
                ev_date = str(payload.get("date") or ev.get("ts") or "")[:10]
                if not ev_date or len(ev_date) != 10:
                    ev_date = ""
                human_relay.ingest_text(
                    data_dir,
                    str(payload.get("source_key") or ""),
                    str(payload.get("text") or ""),
                    url=str(payload.get("url") or ""),
                    unit=str(payload.get("unit") or ""),
                    title=str(payload.get("title") or ""),
                    date_s=ev_date,
                )
                record_action(
                    data_dir,
                    actor=actor, entity="relay",
                    key=str(payload.get("source_key") or ""),
                    action="人工补录正文",
                    summary=f"{payload.get('unit') or payload.get('source_key')} · {payload.get('title') or '公告补录'}",
                    note=str(payload.get("url") or ""),
                    event_id=eid,
                )
            else:
                failed_events.append(ev)
                errors.append(f"未知操作类型 op={op!r} (event_id={eid})")
                continue

            if eid:
                seen_ids.add(eid)
                newly_applied_ids.append(eid)
            applied += 1
        except Exception as exc:
            failed_events.append(ev)
            errors.append(f"事件 {eid or op} 执行失败: {exc}")

    wrapper["schemaVersion"] = 1
    wrapper["updated_at"] = now_iso()
    wrapper["applied_at"] = now_iso()
    wrapper["applied_event_ids"] = newly_applied_ids[-500:]
    wrapper["pending_events"] = []
    if "events" in wrapper:
        wrapper["events"] = []
    if failed_events and errors:
        wrapper["failed_events"] = failed_events[-50:]
    elif not errors:
        wrapper.pop("failed_events", None)
    if errors:
        wrapper["last_errors"] = errors[-20:]
    else:
        wrapper.pop("last_errors", None)
    tmp = target.with_name(f"{target.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(wrapper, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)

    if applied > 0:
        render_user_sync_md(conn, data_dir)
    return {"ok": len(errors) == 0, "applied": applied, "skipped": skipped, "errors": errors, "failed_count": 0 if not errors else len(failed_events)}
