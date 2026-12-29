#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
adapters/notify_webhook.py — 可选 Webhook 推送适配器（飞书 / 钉钉 / 企业微信 / 通用 JSON）。
发送前强制校验 URL 协议与 enabled/only_when_new_matches，并对完整序列化载荷执行 privacy_guard.check_text()。
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import socket
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))
import hub_cli
import privacy_guard
from common import configure_utf8_stdio, connect_db, load_yaml, resolve_data_dir


def _validate_webhook_url(url: str) -> str:
    u = str(url or "").strip()
    parsed = urllib.parse.urlparse(u)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("https", "http"):
        raise ValueError(f"非法 Webhook URL 协议: {scheme or '空'}（仅允许 https:// 或 http://）")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Webhook URL 缺少主机名")
    if host in ("169.254.169.254", "localhost") or host.endswith(".internal") or host.endswith(".local"):
        raise ValueError("禁止向元数据/本地/内部地址发送 Webhook")
    ip_obj = None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_unspecified:
            raise ValueError(f"禁止向内网/回环/保留地址发送 Webhook: {host}")
    else:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        except OSError:
            infos = []
        for info in infos:
            addr_s = info[4][0]
            try:
                rip = ipaddress.ip_address(addr_s)
            except ValueError:
                continue
            if rip.is_link_local or rip.is_multicast or rip.is_reserved or rip.is_private or rip.is_loopback or rip.is_unspecified:
                raise ValueError(f"Webhook 域名解析到受限地址: {addr_s}")
    return u


def _sanitize_brief_for_outbound(brief: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(brief)
    ls = out.get("latest_shift")
    if isinstance(ls, dict):
        ls_clean = dict(ls)
        ls_clean.pop("markdown_path", None)
        out["latest_shift"] = ls_clean
    if isinstance(out.get("unhealthy_sources"), list):
        out["unhealthy_sources"] = [
            {
                "source_key": u.get("source_key"),
                "name": u.get("name"),
                "last_status": u.get("last_status"),
                "consecutive_failures": u.get("consecutive_failures"),
            }
            for u in out["unhealthy_sources"]
            if isinstance(u, dict)
        ]
    return out


def send_webhook(data_dir: Path, url_override: str = "", force: bool = False) -> Dict[str, Any]:
    sched = load_yaml(data_dir / "config" / "schedule.yaml")
    wh = sched.get("webhook") if isinstance(sched.get("webhook"), dict) else {}
    url = (url_override or str(wh.get("url") or "")).strip()
    if not url:
        return {"ok": False, "skipped": True, "reason": "未配置 webhook url"}
    if not url_override and not force and not bool(wh.get("enabled", False)):
        return {"ok": True, "skipped": True, "reason": "webhook.enabled 为 false，已跳过"}
    url = _validate_webhook_url(url)

    conn = connect_db(data_dir)
    try:
        brief = hub_cli.get_brief_data(conn)
    finally:
        conn.close()

    ts = brief.get("today_stats") or {}
    if not url_override and not force and bool(wh.get("only_when_new_matches", False)):
        if int(ts.get("today_eligible") or 0) == 0:
            return {"ok": True, "skipped": True, "reason": "当日无新增符合岗位，按策略跳过推送"}

    top_lines = [
        f"- {j['unit']} | {j['title']} ({j['verdict']} {j.get('inspect_tag', '')})"
        for j in brief.get("actionable_top10", [])[:5]
    ]
    js = brief.get("job_summary") or {}
    msg = (
        "Job Radar 每日巡检摘要\n"
        f"当日采集：{ts.get('crawled_sources', 0)} 个渠道 / 核查 {ts.get('postings_reviewed', 0)} 个岗位 / 新增符合 {ts.get('today_eligible', 0)} 个\n"
        f"状态分布：全部 {brief['total_jobs']} | 符合条件 {js.get('eligible_total', 0)} | 待决策 {js.get('pending_decision', 0)} | 意向投递 {js.get('want_to_apply', 0)} | 已投推进 {js.get('applied_in_progress', 0)} | 不报考 {js.get('not_applying', 0)}\n"
        + ("\n".join(top_lines) if top_lines else "本轮暂无新增重点岗位。")
    )

    provider = str(wh.get("provider") or "generic").strip().lower()
    if provider == "feishu":
        payload: Dict[str, Any] = {"msg_type": "text", "content": {"text": msg}}
    elif provider in ("dingtalk", "wecom"):
        payload = {"msgtype": "text", "text": {"content": msg}}
    else:
        payload = {"text": msg, "brief": _sanitize_brief_for_outbound(brief)}

    serialized = json.dumps(payload, ensure_ascii=False)
    hits = privacy_guard.check_text(serialized)
    if hits:
        raise ValueError(f"Webhook 完整外发载荷命中 L3 隐私，已拦截：{hits}")

    req = urllib.request.Request(
        url,
        data=serialized.encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        status_code = getattr(resp, "status", 200)
        raw_body = b""
        try:
            raw_body = resp.read(64 * 1024)
        except Exception:
            pass
        if provider in ("feishu", "dingtalk", "wecom") and raw_body:
            try:
                rb = json.loads(raw_body.decode("utf-8", errors="ignore"))
                if isinstance(rb, dict):
                    code = rb.get("errcode", rb.get("code", 0))
                    if code not in (0, "0", None):
                        return {"ok": False, "status": status_code, "provider_code": code, "error": rb.get("errmsg") or rb.get("msg") or "provider error"}
            except Exception:
                pass
        return {"ok": True, "status": status_code}


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 可选 Webhook 推送")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--url", default="")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        res = send_webhook(resolve_data_dir(args.data_dir), args.url, force=args.force)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") or res.get("skipped") else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
