#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
adapters/tier3_playwright.py — 可选 T3 无头浏览器队列消费者（供无内置浏览器的纯 CLI Agent 使用）。

依赖：可选安装包 `pip install playwright && playwright install chromium`。
未安装 playwright 或浏览器启动失败时，自动将待办队列以 `blocked_no_browser` 规范终态回填。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))
import probe_runner
from common import configure_utf8_stdio, resolve_data_dir, today_str

_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _safe_http_url(url: str) -> bool:
    p = urllib.parse.urlparse(str(url or "").strip())
    return (p.scheme or "").lower() in ("http", "https") and bool(p.hostname)


def process_queue(data_dir: Path, date_s: str, shift: str) -> Dict[str, Any]:
    if not _SAFE_TOKEN_RE.match(str(date_s or "")) or not _SAFE_TOKEN_RE.match(str(shift or "")):
        return {"ok": False, "error": "非法的 date 或 shift 参数"}
    qdir = (data_dir / "reports" / "queues").resolve()
    qpath = (qdir / f"tier3-{date_s}-{shift}.json").resolve()
    if qdir not in qpath.parents or not qpath.is_file():
        return {"ok": True, "processed": 0, "note": "无待处理 T3 队列"}

    try:
        qstore = json.loads(qpath.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"队列文件 JSON 损坏: {exc}"}

    pending = [
        it for it in (qstore.get("items") or [])
        if isinstance(it, dict) and it.get("source_key") and not it.get("disposition")
    ]
    if not pending:
        return {"ok": True, "processed": 0, "note": "T3 队列已清空"}

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
        has_pw = True
    except Exception:
        has_pw = False

    out_items: List[Dict[str, Any]] = []
    if not has_pw:
        for it in pending:
            out_items.append({
                "source_key": it["source_key"],
                "source_name": it.get("source_name"),
                "weapon_used": "T3",
                "disposition": "blocked_no_browser",
                "links": [],
                "error": "本地未安装 playwright 且未由宿主浏览器消费，已标记待人工复核",
            })
    else:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    for it in pending:
                        url = str(it.get("entry_url") or "").strip()
                        if not url:
                            out_items.append({"source_key": it["source_key"], "source_name": it.get("source_name"), "weapon_used": "T3", "disposition": "empty", "links": []})
                            continue
                        if not _safe_http_url(url):
                            out_items.append({"source_key": it["source_key"], "source_name": it.get("source_name"), "weapon_used": "T3", "disposition": "real_error", "links": [], "error": "仅允许 http/https 协议"})
                            continue
                        page = browser.new_page()
                        try:
                            page.goto(url, wait_until="networkidle", timeout=15000)
                            html_content = page.content()
                            parsed = probe_runner.parse_clean_html(html_content, url)
                            raw_links = parsed.get("links") or []
                            links = [lk for lk in raw_links if probe_runner._looks_like_recruit_link(lk)]
                            if not links and raw_links:
                                links = raw_links
                            out_items.append({
                                "source_key": it["source_key"],
                                "source_name": it.get("source_name"),
                                "weapon_used": "T3",
                                "disposition": "ok" if links else "empty",
                                "links": links[:40],
                            })
                        except Exception as exc:
                            out_items.append({
                                "source_key": it["source_key"],
                                "source_name": it.get("source_name"),
                                "weapon_used": "T3",
                                "disposition": "real_error",
                                "links": [],
                                "error": str(exc)[:200],
                            })
                        finally:
                            page.close()
                finally:
                    browser.close()
        except Exception as exc:
            for it in pending:
                if not any(o.get("source_key") == it["source_key"] for o in out_items):
                    out_items.append({
                        "source_key": it["source_key"],
                        "source_name": it.get("source_name"),
                        "weapon_used": "T3",
                        "disposition": "blocked_no_browser",
                        "links": [],
                        "error": f"Playwright 启动失败，已降级待人工复核: {str(exc)[:140]}",
                    })

    res_file = qpath.with_name(f"tier3-result-{date_s}-{shift}.json")
    res_file.write_text(json.dumps({"run_id": qstore.get("run_id"), "items": out_items}, ensure_ascii=False, indent=2), encoding="utf-8")
    return probe_runner.ingest_queue(data_dir, res_file, date_s, shift)


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="可选 Playwright T3 队列消费者")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--date", default=today_str())
    parser.add_argument("--shift", default="manual")
    args = parser.parse_args()
    res = process_queue(resolve_data_dir(args.data_dir), args.date, args.shift)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
