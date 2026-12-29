#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hub_web.py — 零依赖本地 6 标签全交互「岗位数据中枢」空间（绑定 127.0.0.1）。

特性：
  - 与 `reports/dashboard.html` 共用 `ui_builder.py` 统一全交互前端；
  - 所有操作实时写入 `data/job_hub.db` + `co-manage/human_actions.jsonl` + `USER_SYNC.md` + 同步刷新静态看板；
  - 支持受令牌保护的本机 `file://` → `127.0.0.1` 安全 CORS，让双击打开的 `dashboard.html` 也能直连实时同步。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import co_manage
import hub_cli
import human_relay
import render_report
import ui_builder
from common import configure_utf8_stdio, connect_db, resolve_data_dir


def _query_relay_items(conn) -> List[Dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            """
            SELECT source_key, name, priority_tier, entry_url, search_query, last_status, last_error
            FROM sources
            WHERE active = 1 AND last_status IN ('blocked_no_browser', 'blocked_login', 'blocked_captcha', 'device_offline', 'real_error')
            ORDER BY CASE priority_tier WHEN 'top1' THEN 1 WHEN 'top2' THEN 2 ELSE 3 END, source_key
            """
        ).fetchall()
    ]


def _query_reports_payload(conn, data_dir: Path) -> Dict[str, Any]:
    reports = [
        dict(r)
        for r in conn.execute(
            "SELECT id, date, shift, generated_at, verify_passed, markdown_path, summary_json FROM shift_reports ORDER BY id DESC LIMIT 40"
        ).fetchall()
    ]
    for rep in reports[:20]:
        p = Path(rep["markdown_path"])
        try:
            rep_resolved = p.resolve()
            reports_root = (data_dir / "reports").resolve()
            rep["markdown_text"] = (
                rep_resolved.read_text(encoding="utf-8")
                if (rep_resolved.is_file() and (reports_root == rep_resolved or reports_root in rep_resolved.parents))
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
    ledger = [dict(r) for r in conn.execute("SELECT * FROM crawl_ledger ORDER BY id DESC LIMIT 120").fetchall()]
    return {
        "reports": reports,
        "daily_funnel": daily_rows,
        "funnel_svg": ui_builder.build_funnel_svg(daily_rows),
        "ledger": ledger,
    }


MAX_REQUEST_BODY_BYTES = 2 * 1024 * 1024
_MUTATION_LOCK = threading.Lock()


def _is_allowed_origin(origin: Optional[str], port: int = 8765) -> bool:
    if not origin:
        return False
    if origin == "null":
        return True
    parsed = urllib.parse.urlparse(origin)
    if parsed.scheme.lower() != "http":
        return False
    host = (parsed.hostname or "").lower()
    if host not in ("127.0.0.1", "localhost"):
        return False
    # 严禁任意本机端口跨站访问；仅允许实际监听端口
    return parsed.port == int(port)


def _is_allowed_host(host_header: Optional[str], bound_host: str = "127.0.0.1", port: int = 8765) -> bool:
    if not host_header:
        return True
    raw = host_header.strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        h = raw[: end + 1] if end != -1 else raw
        rest = raw[end + 1 :] if end != -1 else ""
        p_str = rest[1:] if rest.startswith(":") else ""
    elif ":" in raw:
        h, p_str = raw.rsplit(":", 1)
    else:
        h, p_str = raw, ""
    allowed_hosts = {"127.0.0.1", "localhost", bound_host.lower()}
    if ":" in bound_host and not bound_host.startswith("["):
        allowed_hosts.add(f"[{bound_host.lower()}]")
    if h not in allowed_hosts:
        return False
    if p_str and p_str != str(port):
        return False
    return True


def make_handler(data_dir: Path, port: int = 8765, bound_host: str = "127.0.0.1"):
    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _origin(self) -> str:
            return str(self.headers.get("Origin") or "").strip()

        def _effective_port(self) -> int:
            srv = getattr(self, "server", None)
            if srv is not None and getattr(srv, "server_address", None):
                return int(srv.server_address[1])
            return int(port)

        def _apply_security_headers(self) -> None:
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' http://127.0.0.1:* http://localhost:*; frame-ancestors 'none'",
            )

        def _apply_cors_headers(self) -> None:
            origin = self._origin()
            if _is_allowed_origin(origin, self._effective_port()):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-JobRadar-Token")

        def _token_ok(self) -> bool:
            expected = co_manage.get_or_create_sync_token(data_dir)
            got = str(self.headers.get("X-JobRadar-Token") or "").strip()
            return bool(got) and got == expected

        def _check_host(self) -> bool:
            return _is_allowed_host(self.headers.get("Host"), bound_host=bound_host, port=self._effective_port())

        def _check_cross_origin_auth(self, require_token_if_no_origin: bool = False) -> bool:
            if not self._check_host():
                return False
            origin = self._origin()
            if not origin:
                return True if not require_token_if_no_origin else True
            if not _is_allowed_origin(origin, self._effective_port()):
                return False
            if origin == "null":
                return self._token_ok()
            return True

        def _send_json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._apply_security_headers()
            self._apply_cors_headers()
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict[str, Any]:
            if str(self.headers.get("Transfer-Encoding") or "").lower().strip() == "chunked" and (
                self.headers.get("Content-Length") is None or str(self.headers.get("Content-Length") or "").strip() == ""
            ):
                raise ValueError("不支持无 Content-Length 的 chunked 请求体")
            raw_len = self.headers.get("Content-Length")
            if raw_len is None or str(raw_len).strip() == "":
                return {}
            try:
                length = int(str(raw_len).strip())
            except ValueError:
                raise ValueError("非法的 Content-Length")
            if length < 0:
                raise ValueError("Content-Length 不能为负数")
            if length > MAX_REQUEST_BODY_BYTES:
                raise OverflowError("请求体超过 2MB 上限")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except UnicodeDecodeError:
                raise ValueError("请求体不是合法 UTF-8")
            except json.JSONDecodeError:
                raise ValueError("请求体不是合法 JSON")
            if not isinstance(parsed, dict):
                raise ValueError("请求体 JSON 必须是对象")
            return parsed

        def _after_mutation(self) -> None:
            try:
                render_report.render_dashboard_only(data_dir)
            except Exception:
                pass

        def do_OPTIONS(self) -> None:
            origin = self._origin()
            if not self._check_host() or not _is_allowed_origin(origin, self._effective_port()):
                self.send_response(403)
                self._apply_security_headers()
                self.end_headers()
                return
            self.send_response(204)
            self._apply_security_headers()
            self._apply_cors_headers()
            self.end_headers()

        def do_GET(self) -> None:
            if not self._check_host():
                self._send_json(403, {"error": "invalid_host"})
                return
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)
            if path == "/" or path == "/index.html":
                conn = connect_db(data_dir)
                try:
                    payload = render_report._collect_dashboard_payload(conn, data_dir)
                finally:
                    conn.close()
                svg = ui_builder.build_funnel_svg(payload["daily_funnel"])
                tok = co_manage.get_or_create_sync_token(data_dir)
                html_out = ui_builder.render_hub_html(
                    mode="live",
                    initial_payload=payload,
                    funnel_svg=svg,
                    sync_token=tok,
                    default_port=self._effective_port(),
                )
                body = html_out.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._apply_security_headers()
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/ping":
                self._send_json(200, {
                    "ok": True,
                    "mode": "live",
                    "token_valid": self._token_ok() if self._origin() == "null" else True,
                    "data_dir_name": data_dir.name,
                })
                return

            if not self._check_cross_origin_auth():
                self._send_json(403, {"error": "invalid_sync_token_or_origin"})
                return

            conn = connect_db(data_dir)
            try:
                if path == "/api/overview":
                    self._send_json(200, hub_cli.get_overview_metrics(conn))
                elif path == "/api/brief":
                    self._send_json(200, hub_cli.get_brief_data(conn, data_dir=data_dir))
                elif path == "/api/sync-doc":
                    sync_p = co_manage.render_user_sync_md(conn, data_dir)
                    md = sync_p.read_text(encoding="utf-8") if sync_p.is_file() else ""
                    unacked = co_manage.get_unacked_human_actions(data_dir, limit=50)
                    self._send_json(200, {
                        "ok": True,
                        "markdown": md,
                        "actions": co_manage.load_actions(data_dir, limit=50),
                        "unacked_count": len(unacked),
                    })
                elif path == "/api/jobs":
                    try:
                        lim = int(qs.get("limit", ["20"])[0])
                        off = int(qs.get("offset", ["0"])[0])
                    except ValueError:
                        self._send_json(400, {"error": "limit 和 offset 必须是整数"})
                        return
                    try:
                        res = hub_cli.list_jobs(
                            conn,
                            status=qs.get("status", [""])[0],
                            verdict=qs.get("verdict", [""])[0],
                            track=qs.get("track", [""])[0],
                            segment=qs.get("segment", [""])[0],
                            query=qs.get("q", [""])[0],
                            sort=qs.get("sort", ["status_priority"])[0],
                            limit=lim,
                            offset=off,
                        )
                    except ValueError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(200, res)
                elif path == "/api/applied-units":
                    self._send_json(200, {"items": hub_cli.load_applied_units(conn)})
                elif path == "/api/sources":
                    rows = [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY priority_tier, source_key").fetchall()]
                    self._send_json(200, {"items": rows})
                elif path == "/api/relay":
                    self._send_json(200, {"items": _query_relay_items(conn)})
                elif path == "/api/reports":
                    self._send_json(200, _query_reports_payload(conn, data_dir))
                elif path == "/api/export":
                    fmt = qs.get("format", ["csv"])[0].lower()
                    if fmt not in ("csv", "json", "markdown"):
                        self._send_json(400, {"error": "不支持的导出格式"})
                        return
                    content = hub_cli.export_jobs(conn, fmt).encode("utf-8")
                    ctype_map = {
                        "csv": ("text/csv; charset=utf-8", "jobs_export.csv"),
                        "json": ("application/json; charset=utf-8", "jobs_export.json"),
                        "markdown": ("text/markdown; charset=utf-8", "jobs_export.md"),
                    }
                    ctype, fname = ctype_map[fmt]
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                    self.send_header("Content-Length", str(len(content)))
                    self._apply_security_headers()
                    self._apply_cors_headers()
                    self.end_headers()
                    self.wfile.write(content)
                else:
                    self._send_json(404, {"error": "not_found"})
            finally:
                conn.close()

        def do_POST(self) -> None:
            if not self._check_cross_origin_auth():
                self._send_json(403, {"error": "invalid_sync_token_or_origin"})
                return
            ctype_hdr = str(self.headers.get("Content-Type") or "").lower()
            if ctype_hdr and "application/json" not in ctype_hdr:
                self._send_json(415, {"error": "Content-Type 必须为 application/json"})
                return

            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            conn = connect_db(data_dir)
            try:
                body = self._read_json()
                mutated = False
                if path == "/api/jobs":
                    res = hub_cli.add_manual_job(
                        conn,
                        unit=str(body.get("unit") or ""),
                        title=str(body.get("title") or ""),
                        source_url=str(body.get("source_url") or ""),
                        major_requirement=str(body.get("major_requirement") or ""),
                        deadline=str(body.get("deadline") or ""),
                        priority_tier=str(body.get("priority_tier") or "top1"),
                        status=str(body.get("status") or "待我决策"),
                        verdict=str(body.get("verdict") or "明确符合"),
                        note=str(body.get("note") or ""),
                        data_dir=data_dir, actor="human",
                    )
                    mutated = True
                elif path.startswith("/api/jobs/") and path.endswith("/update"):
                    job_key = urllib.parse.unquote(path[len("/api/jobs/") : -len("/update")])
                    res = hub_cli.update_job(
                        conn, job_key,
                        status=body.get("status"),
                        decision=body.get("decision"),
                        apply_status=body.get("apply_status"),
                        verdict=body.get("verdict"),
                        priority_tier=body.get("priority_tier"),
                        deadline=body.get("deadline"),
                        major_requirement=body.get("major_requirement"),
                        note=body.get("note"),
                        data_dir=data_dir, actor="human",
                        confirm_reset_applied=bool(body.get("confirm_reset_applied", False)),
                    )
                    mutated = True
                elif path.startswith("/api/jobs/") and path.endswith("/decide"):
                    job_key = urllib.parse.unquote(path[len("/api/jobs/") : -len("/decide")])
                    res = hub_cli.decide_job(
                        conn, job_key, body["decision"], body.get("status"), body.get("note", ""),
                        data_dir=data_dir, actor="human",
                        confirm_reset_applied=bool(body.get("confirm_reset_applied", False)),
                    )
                    mutated = True
                elif path == "/api/applied-units":
                    aliases = body.get("aliases")
                    if isinstance(aliases, str):
                        aliases = [x.strip() for x in aliases.replace("，", ",").replace("、", ",").split(",") if x.strip()]
                    res = hub_cli.apply_unit(
                        conn, body.get("unit_name", ""),
                        job_key=body.get("job_key"),
                        aliases=aliases,
                        latest_progress=str(body.get("latest_progress") or "已报名·等通知"),
                        note=body.get("note", ""),
                        data_dir=data_dir, actor="human",
                    )
                    mutated = True
                elif path.startswith("/api/applied-units/") and path.endswith("/update"):
                    ukey = urllib.parse.unquote(path[len("/api/applied-units/") : -len("/update")])
                    aliases = body.get("aliases")
                    if isinstance(aliases, str):
                        aliases = [x.strip() for x in aliases.replace("，", ",").replace("、", ",").split(",") if x.strip()]
                    res = hub_cli.update_applied_unit(
                        conn, ukey,
                        unit_name=body.get("unit_name"),
                        latest_progress=body.get("latest_progress"),
                        aliases=aliases,
                        note=body.get("note"),
                        data_dir=data_dir, actor="human",
                    )
                    mutated = True
                elif path.startswith("/api/applied-units/") and path.endswith("/delete"):
                    ukey = urllib.parse.unquote(path[len("/api/applied-units/") : -len("/delete")])
                    res = hub_cli.delete_applied_unit(conn, ukey, data_dir=data_dir, actor="human")
                    mutated = True
                elif path == "/api/sources/probe":
                    res = hub_cli.probe_url(str(body.get("url") or ""))
                elif path == "/api/sources":
                    res = hub_cli.add_source(
                        conn, data_dir,
                        name=body["name"], url=body.get("url", ""),
                        search_query=body.get("search_query", ""),
                        platform=body.get("platform", "website"),
                        priority_tier=body.get("priority_tier", "top2"),
                        note=body.get("note", "用户手动添加"),
                        actor="human",
                    )
                    mutated = True
                elif path.startswith("/api/sources/") and path.endswith("/toggle"):
                    skey = urllib.parse.unquote(path[len("/api/sources/") : -len("/toggle")])
                    res = hub_cli.toggle_source(conn, data_dir, skey, bool(body.get("active")), actor="human")
                    mutated = True
                elif path.startswith("/api/sources/") and path.endswith("/priority"):
                    skey = urllib.parse.unquote(path[len("/api/sources/") : -len("/priority")])
                    res = hub_cli.update_source_priority(conn, data_dir, skey, str(body.get("priority_tier") or "top2"), actor="human")
                    mutated = True
                elif path == "/api/relay/ingest-text":
                    res = human_relay.ingest_text(
                        data_dir,
                        str(body.get("source_key") or ""),
                        str(body.get("text") or ""),
                        url=str(body.get("url") or ""),
                        unit=str(body.get("unit") or ""),
                        title=str(body.get("title") or ""),
                    )
                    co_manage.record_action(
                        data_dir,
                        actor="human", entity="relay",
                        key=str(body.get("source_key") or ""),
                        action="人工补录正文",
                        summary=f"{body.get('unit') or body.get('source_key')} · {body.get('title') or '公告补录'}",
                        note=str(body.get("url") or ""),
                    )
                    co_manage.render_user_sync_md(conn, data_dir)
                    mutated = True
                elif path == "/api/sync/absorb":
                    events = body.get("events") if "events" in body else body.get("pending_events")
                    if not isinstance(events, list):
                        raise ValueError("events 必须是数组")
                    import uuid as _uuid
                    inbox_p = co_manage.inbox_default_path(data_dir)
                    with _MUTATION_LOCK:
                        existing_wrapper: Dict[str, Any] = {}
                        if inbox_p.is_file():
                            try:
                                loaded = json.loads(inbox_p.read_text(encoding="utf-8"))
                                if isinstance(loaded, dict):
                                    existing_wrapper = loaded
                            except Exception:
                                existing_wrapper = {}
                        prev_pending = existing_wrapper.get("pending_events") if isinstance(existing_wrapper.get("pending_events"), list) else []
                        existing_wrapper["schemaVersion"] = 1
                        existing_wrapper["pending_events"] = prev_pending + events
                        tmp_p = inbox_p.with_name(f"{inbox_p.name}.{_uuid.uuid4().hex[:6]}.tmp")
                        tmp_p.write_text(json.dumps(existing_wrapper, ensure_ascii=False, indent=2), encoding="utf-8")
                        tmp_p.replace(inbox_p)
                        res = co_manage.absorb_inbox(conn, data_dir, inbox_p)
                    mutated = True
                elif path == "/api/refresh-dashboard":
                    p = render_report.render_dashboard_only(data_dir)
                    res = {"ok": True, "dashboard_path": str(p)}
                else:
                    self._send_json(404, {"error": "not_found"})
                    return
                if mutated:
                    self._after_mutation()
                self._send_json(200, res)
            except OverflowError as exc:
                self._send_json(413, {"error": str(exc)})
            except KeyError as exc:
                msg = str(exc.args[0]) if exc.args else str(exc)
                self._send_json(404, {"error": msg})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            finally:
                conn.close()

    return HubHandler


def run_server(data_dir: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(data_dir, port=port, bound_host=host))
    url = f"http://{host}:{port}/"
    print(f"Job Radar 全交互可视化空间已启动：{url} （按 Ctrl+C 停止）", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 本地 6 标签全交互可视化空间服务")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    args = parser.parse_args()
    run_server(resolve_data_dir(args.data_dir), host=args.host, port=args.port, open_browser=args.open)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
