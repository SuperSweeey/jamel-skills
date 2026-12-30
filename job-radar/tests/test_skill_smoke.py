#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_skill_smoke.py — Job Radar 跨平台、跨人物、全链路离线冒烟测试。

说明：若当前运行环境允许本地回环端口，则启动真实 HTTP Server 测试；
      若处于禁用网络套接字的严格沙箱（如 WinError 10013），自动切换为同逻辑的内存路由与 Handler 直调验证，
      确保在任何 Agent 沙箱内均可无障碍跑通全链路测试。
"""
from __future__ import annotations

import datetime
import http.server
import io
import json
import plistlib
import socketserver
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, Optional, Tuple
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import attach_extract
import bootstrap_tools
import check_integrity
import co_manage
import common
import doctor
import hub_cli
import hub_web
import human_relay
import init_workspace
import pre_screen
import privacy_guard
import probe_runner
import render_report
import setup_schedule
import ui_builder
import verify_shift
sys.path.insert(0, str(SCRIPTS_DIR / "adapters"))
import notify_webhook


def _mock_routes(xlsx_bytes: bytes) -> Dict[str, Tuple[bytes, Optional[str]]]:
    official_html = (
        "<html><head><meta charset='utf-8'><title>星途科技校招</title></head><body>"
        "<nav><a href='/nav-noise'>导航招聘干扰</a></nav>"
        "<main>"
        "<h2>2027 届校园招聘公告</h2>"
        "<a href='/jobs.xlsx'>下载2027研发岗位明细表.xlsx</a>"
        "<a href='/detail/1'>2027后端开发校招简章</a>"
        "</main>"
        "<footer><a href='/footer-noise'>footer招聘</a></footer>"
        "</body></html>"
    ).encode("utf-8")

    paginated_html = (
        "<html><head><meta charset='utf-8'><title>研究所汇总</title></head><body>"
        "<a href='/p1'>未来计算研究院2027校招</a>"
        "<p>共招聘 50 个岗位，点击 下一页 查看全部</p>"
        "</body></html>"
    ).encode("utf-8")

    rss_xml = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<rss version='2.0'><channel><title>高校就业RSS</title>"
        "<item><title>2027算法工程师招聘</title><link>http://mock.local/algo</link>"
        "<pubDate>Fri, 27 Nov 2026 09:00:00 +0800</pubDate>"
        "<description>要求0812计算机科学与技术硕士，2027届</description></item>"
        "<item><title>星辰科技研究所2027校招</title><link>http://mock.local/xingchen</link>"
        "<pubDate>Fri, 27 Nov 2026 09:30:00 +0800</pubDate>"
        "<description>星辰科技研究所招聘公告</description></item>"
        "</channel></rss>"
    ).encode("utf-8")

    gbk_html = (
        "<html><head><meta charset='gbk'><title>GBK测试招聘</title></head><body>"
        "<a href='/gbk-item'>2027软件测试工程师招聘简章</a>"
        "<p>欢迎计算机专业同学投递，公开透明校招岗位。</p>"
        "</body></html>"
    ).encode("gbk")

    spa_html = (
        "<html><head><meta charset='utf-8'><title>SPA壳</title></head><body>"
        "<div id='__next'></div>"
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"jobs":[{"jobName":"2027AI基础设施研发岗招聘","detailUrl":"/spa-job-1"}]}}}'
        "</script></body></html>"
    ).encode("utf-8")

    return {
        "/official": (official_html, "utf-8"),
        "/jobs.xlsx": (xlsx_bytes, None),
        "/paginated": (paginated_html, "utf-8"),
        "/feed.xml": (rss_xml, "utf-8"),
        "/gbk": (gbk_html, "gbk"),
        "/spa": (spa_html, "utf-8"),
    }


def _try_start_mock_server(routes: Dict[str, Tuple[bytes, Optional[str]]]):
    class MockHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path in routes:
                body, cs = routes[self.path]
                ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if self.path.endswith(".xlsx") else (
                    f"application/xml; charset={cs}" if self.path.endswith(".xml") else f"text/html; charset={cs}"
                )
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    try:
        srv = socketserver.TCPServer(("127.0.0.1", 0), MockHandler)
        port = srv.server_address[1]
        # 探测客户端连接在当前沙箱是否被允许
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/official", timeout=2) as r:
            _ = r.read(16)
        return srv, f"http://127.0.0.1:{port}", True
    except Exception:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
        return None, "http://mock.local", False


def _invoke_hub_handler_in_memory(
    handler_cls,
    method: str,
    path: str,
    body_obj: Optional[dict] = None,
    extra_headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, bytes, str]:
    raw_body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8") if body_obj is not None else b""
    hdr_map: Dict[str, str] = {
        "Host": "127.0.0.1",
        "Content-Type": "application/json",
        "Content-Length": str(len(raw_body)),
    }
    for hk, hv in (extra_headers or {}).items():
        # 按大小写无关覆盖默认请求头，避免重复发送 Host/Content-Type
        for ek in list(hdr_map.keys()):
            if ek.lower() == hk.lower():
                del hdr_map[ek]
        hdr_map[hk] = hv
    hdr_lines = [f"{method} {path} HTTP/1.1"] + [f"{hk}: {hv}" for hk, hv in hdr_map.items()]
    req_bytes = ("\r\n".join(hdr_lines) + "\r\n\r\n").encode("utf-8") + raw_body

    class _FakeSocket:
        def __init__(self, data: bytes):
            self._rbuf = io.BytesIO(data)
            self._wbuf = io.BytesIO()

        def makefile(self, mode: str, buffering: int = -1):
            return self._rbuf if "r" in mode else self._wbuf

        def sendall(self, data: bytes):
            self._wbuf.write(data)

        def close(self):
            pass

    sock = _FakeSocket(req_bytes)
    handler_cls(sock, ("127.0.0.1", 0), None)
    resp_raw = sock._wbuf.getvalue()
    head, _, payload = resp_raw.partition(b"\r\n\r\n")
    head_txt = head.decode("utf-8", errors="ignore")
    status_line = head_txt.splitlines()[0]
    code = int(status_line.split()[1])
    return code, payload, head_txt


def main() -> int:
    common.configure_utf8_stdio()
    results = []

    def check(name: str, cond: bool, detail: str = ""):
        results.append((name, cond, detail))
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    # 1. doctor.py
    doc_rep = doctor.diagnose(None)
    check("1. doctor 环境体检", doc_rep["ok"] and len(doc_rep["tiers"]) == 4, f"Python {doc_rep['python_version']}")

    # 2. 纯 Python YAML fallback 测试（强制不走 PyYAML）
    with tempfile.TemporaryDirectory(prefix="jr-smoke-") as td:
        tmp = Path(td)
        yaml_sample = {
            "candidate": {"nickname": "测试同学", "graduation_year": 2027},
            "major": {"codes": ["0812", "081201"], "exact_names": ["计算机科学与技术"]},
            "nested": [{"name": "源A", "active": True, "weapons": ["T1", "T3"]}],
        }
        ypath = tmp / "fb.yaml"
        common.save_yaml(ypath, yaml_sample, header_comment="# test", force_fallback=True)
        loaded = common.load_yaml(ypath, force_fallback=True)
        check("2. 纯 Python YAML 兜底读写", loaded == yaml_sample, str(loaded.get("major")))

        # 3. attach_extract & pre_screen 内置自测
        check("3a. attach_extract 自测", attach_extract.self_test() == 0)
        check("3b. pre_screen 自测", pre_screen.self_test() == 0)

        xlsx_path = tmp / "sample_jobs.xlsx"
        attach_extract.make_sample_xlsx(xlsx_path)
        routes = _mock_routes(xlsx_path.read_bytes())
        srv, base_url, socket_allowed = _try_start_mock_server(routes)
        orig_http_get = probe_runner.http_get_bytes
        if not socket_allowed:
            def _inproc_get(url: str, timeout: int = 8, max_bytes: int = 4 * 1024 * 1024):
                p = urllib.parse.urlparse(url).path
                if p not in routes:
                    raise RuntimeError(f"404 Not Found: {p}")
                return routes[p]
            probe_runner.http_get_bytes = _inproc_get

        try:
            # 4. 虚构新画像（计算机硕士 0812）初始化
            data_dir = tmp / "user-data"
            answers = {
                "starter_pack": "blank",
                "candidate": {"nickname": "林同学", "education_level": "硕士研究生", "graduation_year": 2027},
                "major": {"exact_names": ["计算机科学与技术", "软件工程"], "codes": ["0812", "081201"], "broad_categories": ["工学门类"]},
                "category_veto": {"sales": ["销售代表"], "intern": ["实习生"]},
                "veto_whitelist": [],
                "inspect_never_drop": {"enabled": True, "unit_keywords": ["研究院", "实验室"], "source_tiers": ["top1"]},
                "applied_units": [{"name": "星辰研究院", "aliases": ["星辰科技研究所"], "note": "已网申"}],
                "custom_sources": [
                    {"name": "星途科技官网", "platform": "website", "source_type": "official_site", "priority_tier": "top2", "entry_url": f"{base_url}/official"},
                    {"name": "分页研究所", "platform": "website", "source_type": "official_site", "priority_tier": "top1", "entry_url": f"{base_url}/paginated"},
                    {"name": "高校就业RSS", "platform": "rss", "source_type": "rss_feed", "priority_tier": "top2", "entry_url": f"{base_url}/feed.xml"},
                    {"name": "GBK站点", "platform": "website", "source_type": "official_site", "priority_tier": "top3", "entry_url": f"{base_url}/gbk"},
                    {"name": "SPA站点", "platform": "website", "source_type": "official_site", "priority_tier": "top2", "entry_url": f"{base_url}/spa"},
                ],
                "schedule": {"mode": "daily", "times": ["09:30", "17:00"]},
            }
            init_res = init_workspace.init_workspace(data_dir, answers)
            check(
                "4. 虚构画像初始化（含USER_SYNC与启动器）",
                init_res["ok"]
                and init_res["sources_count"] == 5
                and (data_dir / "USER_SYNC.md").is_file()
                and (data_dir / "打开岗位中枢.bat").is_file()
                and (data_dir / "open-job-radar.command").is_file(),
                str(init_res),
            )

            # 运行 probe_runner 第 1 轮
            today_s = common.today_str()
            p1 = probe_runner.run_probe(data_dir, "am", today_s)
            check("5a. 并发探测+附件拆表+SPA抢救+入队列", p1["ok"] and p1["sources_probed"] == 5 and p1["tier3_queue_count"] >= 1, str(p1))

            conn = common.connect_db(data_dir)
            seen_urls_all = [r["url"] for r in conn.execute("SELECT url FROM seen_urls").fetchall()]
            jobs_all = [dict(r) for r in conn.execute("SELECT * FROM jobs").fetchall()]
            spa_ledger = conn.execute("SELECT weapon_used FROM crawl_ledger WHERE source_name='SPA站点'").fetchone()
            conn.close()
            check("5b. 剔除 nav/footer 噪音", len(seen_urls_all) >= 5 and all("noise" not in u for u in seen_urls_all), f"seen={len(seen_urls_all)}")
            check("5c. 附件岗位自动预筛明确符合", any(j["title"] == "后端研发工程师" and j["verdict"] == "明确符合" for j in jobs_all))
            check("5d. 已报名单位别名门禁拦截", any("星辰科技研究所" in j["title"] and j["status"] == "已报追踪" for j in jobs_all))
            check("5e. 无浏览器 SPA __NEXT_DATA__ T1抢救", spa_ledger is not None and spa_ledger["weapon_used"] == "T1-SPA-JSON" and any("spa-job-1" in u for u in seen_urls_all))

            # verify_shift 在队列未回填前 FAIL
            v_fail = verify_shift.verify_shift(data_dir, today_s, "am")
            check("6a. 未清队前 verify_shift 必须拦截", not v_fail["ok"] and len(v_fail["unresolved_queue"]) >= 1)

            # 无浏览器环境：用 human_relay.close_pending 规范闭合队列并产出人工接力清单
            relay_close = human_relay.close_pending(data_dir, today_s, "am", tier3_reason="blocked_no_browser")
            check("6b. 无浏览器 human_relay 安全闭合队列", relay_close["ok"] and relay_close["closed_count"] >= 1 and Path(relay_close["relay_path"]).is_file(), str(relay_close))

            v_pass = verify_shift.verify_shift(data_dir, today_s, "am")
            check("6c. 闭合后 verify_shift 清队全绿", v_pass["ok"], str(v_pass))

            # 模拟用户看到接力清单后：1) 贴回正文；2) 上传 xlsx 附件
            paginated_skey = [it["source_key"] for it in json.loads(Path(p1["tier3_queue_path"]).read_text(encoding="utf-8"))["items"]][0]
            txt_ing = human_relay.ingest_text(
                data_dir, paginated_skey,
                "未来计算研究院2027招聘公告\n专业要求：081201 计算机科学与技术\n学历要求：硕士研究生\n招聘对象：2027届应届生\n报名截止：2026-12-25",
                url=f"{base_url}/p1", unit="未来计算研究院", title="基础大模型研发工程师", date_s=today_s, shift="am",
            )
            att_ing = human_relay.ingest_attach(data_dir, paginated_skey, xlsx_path, url=f"{base_url}/p1", unit="未来计算研究院", date_s=today_s, shift="am")
            check("6d. human_relay 贴回正文+传附件入库", txt_ing["ok"] and att_ing["ok"] and att_ing["jobs_extracted"] >= 1)

            # 测试反广告过滤
            conn = common.connect_db(data_dir)
            m, _, _ = probe_runner._screen_and_store_jobs(
                conn,
                [{"title": "保过班私信领资料内推", "text": "评论区扣1领取", "url": "https://xiaohongshu.com/explore/123"}],
                {"source_key": "social_test", "name": "社媒测试", "priority_tier": "top3", "entry_url": ""},
                pre_screen.load_profile(data_dir=data_dir),
                common.load_yaml(data_dir / "config" / "weapons.yaml"),
            )
            ad_exists = conn.execute("SELECT COUNT(*) FROM jobs WHERE title LIKE '%保过班%'").fetchone()[0]
            conn.close()
            check("6e. 社媒反广告硬过滤", ad_exists == 0 and m == 0)

            # 第 2 轮复跑验证真增量 = 0
            p2 = probe_runner.run_probe(data_dir, "pm", today_s)
            check("7. 第2轮 seen_urls 真增量验证", p2["new_urls_count"] == 0, f"new_urls={p2['new_urls_count']}")

            # 生成每日汇总与静态看板
            rep = render_report.render_shift_report(data_dir, today_s, "am")
            dash_html = Path(rep["dashboard_path"]).read_text(encoding="utf-8")
            check(
                "8. 每日巡检摘要与全交互双轴 dashboard.html",
                Path(rep["report_path"]).is_file()
                and "<svg" in dash_html
                and "符合转化" in dash_html
                and "https://cdn" not in dash_html
                and "panel-relay" in dash_html
                and "今日采集渠道" in dash_html
                and "今日核查岗位" in dash_html
                and "showDirectoryPicker" in dash_html
                and "kpis-status" in dash_html
                and "repeat(4,minmax(0,1fr))" in dash_html
                and "openEditJob" in dash_html
                and "modalSyncDoc" in dash_html
                and dash_html.find("待决策队列") < dash_html.find("近 14 日采集与筛选漏斗")
                and "星途科技官网" in dash_html,
                rep["dashboard_path"],
            )

            # hub_cli brief / overview / list / search / decide / update_job / closed 分类修复 / source add / export
            conn = common.connect_db(data_dir)
            # 注入一条 已结束+已报名 岗位，验证严格归入 closed 而非 applied_in_progress
            hub_cli.upsert_jobs(conn, [{
                "unit": "已完结测试单位",
                "title": "已完结研发岗",
                "status": "未通过·已结束",
                "verdict": "明确符合",
                "decision": "已决策·报",
                "apply_status": "已报名",
                "track": "general",
                "priority_tier": "top3",
            }])
            ov = hub_cli.get_overview_metrics(conn, date_s=today_s)
            closed_list = hub_cli.list_jobs(conn, segment="closed")
            active_list = hub_cli.list_jobs(conn, segment="active")
            ov_keys = (
                "today_crawled_sources", "today_announcements_seen", "today_postings_reviewed", "today_eligible",
                "total_jobs", "eligible_total", "pending_decision", "want_to_apply",
                "applied_in_progress", "not_applying", "unverified", "closed",
            )
            brief_bytes = len(json.dumps(hub_cli.get_brief_data(conn, data_dir=data_dir), ensure_ascii=False).encode("utf-8"))
            listed = hub_cli.list_jobs(conn, limit=2, offset=0)
            searched = hub_cli.search_history(conn, "后端研发")
            first_key = listed["items"][0]["job_key"]
            hub_cli.decide_job(conn, first_key, "已决策·报", note="重点准备", data_dir=data_dir, actor="human")
            hub_cli.update_job(conn, first_key, status="待投递", priority_tier="top1", note="已更新备注", data_dir=data_dir, actor="human")
            # 模拟离线浏览器写入 inbox.json 验证 brief 自动吸收与幂等性
            inbox_p = co_manage.inbox_default_path(data_dir)
            inbox_p.write_text(json.dumps({
                "schemaVersion": 1,
                "pending_events": [{
                    "event_id": "evt_test_offline_1",
                    "op": "job_update",
                    "actor": "human",
                    "payload": {"job_key": first_key, "note": "来自离线浏览器直写"},
                }],
            }, ensure_ascii=False), encoding="utf-8")
            brief_after_inbox = hub_cli.get_brief_data(conn, data_dir=data_dir)
            brief_idempotent = hub_cli.get_brief_data(conn, data_dir=data_dir)
            sync_md = (data_dir / "USER_SYNC.md").read_text(encoding="utf-8")
            ack_res = co_manage.ack_human_actions(conn, data_dir)
            unacked_after = co_manage.get_unacked_human_actions(data_dir)
            hub_cli.add_source(conn, data_dir, name="清华就业网测试", url=f"{base_url}/official", priority_tier="top1")
            csv_out = hub_cli.export_jobs(conn, "csv")
            conn.close()
            check(
                "9a. hub_cli 读写、closed精准分类与 brief <= 6KB",
                all(k in ov for k in ov_keys)
                and ov["closed"] == 1
                and closed_list["total"] == 1
                and all(j["status"] != "未通过·已结束" for j in active_list["items"])
                and brief_bytes <= 6000
                and len(listed["items"]) <= 2
                and searched["jobs"]["total"] >= 1
                and "job_key" in csv_out,
                f"brief={brief_bytes}B closed={ov['closed']} active={ov['applied_in_progress']}",
            )
            check(
                "9b. 人机共管 USER_SYNC.md、inbox 自动吸收幂等与 sync-ack",
                "来自离线浏览器直写" in sync_md
                and brief_after_inbox["co_manage"]["inbox_absorbed_now"] == 1
                and brief_idempotent["co_manage"]["inbox_absorbed_now"] == 0
                and ack_res["ok"] and ack_res["acked_count"] >= 1
                and len(unacked_after) == 0,
                f"absorbed={brief_after_inbox['co_manage']['inbox_absorbed_now']} acked={ack_res['acked_count']}",
            )

            # hub_web 全交互 API 与安全 CORS 令牌测试
            handler_cls = hub_web.make_handler(data_dir)
            sync_tok = co_manage.get_or_create_sync_token(data_dir)
            if socket_allowed:
                web_srv = hub_web.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
                web_port = web_srv.server_address[1]
                wt = threading.Thread(target=web_srv.serve_forever, daemon=True)
                wt.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/", timeout=5) as r0:
                        html_txt = r0.read().decode("utf-8")
                        check("10a. hub_web 全交互 6 标签首页", r0.status == 200 and "panel-relay" in html_txt and "probeSource" in html_txt and "openEditJob" in html_txt and html_txt.find("待决策队列") < html_txt.find("近 14 日采集与筛选漏斗"))
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/overview", timeout=5) as ro:
                        ov_api = json.loads(ro.read().decode("utf-8"))
                        ov_ok = ro.status == 200 and "pending_decision_items" in ov_api and "today_postings_reviewed" in ov_api
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/jobs?limit=5", timeout=5) as r1:
                        jdata = json.loads(r1.read().decode("utf-8"))
                        check("10b. hub_web /api/overview & /api/jobs 分页", ov_ok and jdata["total"] >= 1)
                    req_post = urllib.request.Request(
                        f"http://127.0.0.1:{web_port}/api/jobs/{first_key}/decide",
                        data=json.dumps({"decision": "已决策·不报"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req_post, timeout=5) as r2:
                        check("10c. hub_web POST decide", json.loads(r2.read().decode("utf-8"))["ok"])
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/applied-units", timeout=5) as r3:
                        au_ok = len(json.loads(r3.read().decode("utf-8"))["items"]) >= 1
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/relay", timeout=5) as r4:
                        rl_ok = "items" in json.loads(r4.read().decode("utf-8"))
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/reports", timeout=5) as r5:
                        rp_ok = "funnel_svg" in json.loads(r5.read().decode("utf-8"))
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/sync-doc", timeout=5) as r6:
                        sd_ok = "USER_SYNC" in json.loads(r6.read().decode("utf-8")).get("markdown", "")
                    check("10d. hub_web /api/applied-units & relay & reports & sync-doc", au_ok and rl_ok and rp_ok and sd_ok)

                    # 验证新增写接口与 Origin:null 令牌拦截
                    req_add = urllib.request.Request(
                        f"http://127.0.0.1:{web_port}/api/jobs",
                        data=json.dumps({"unit": "手动测试单位", "title": "系统架构师", "status": "待投递"}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "Origin": "null", "X-JobRadar-Token": sync_tok},
                    )
                    with urllib.request.urlopen(req_add, timeout=5) as r_add:
                        add_res = json.loads(r_add.read().decode("utf-8"))
                    bad_status = 0
                    try:
                        urllib.request.urlopen(urllib.request.Request(
                            f"http://127.0.0.1:{web_port}/api/sync-doc",
                            headers={"Origin": "null", "X-JobRadar-Token": "wrong_tok"},
                        ), timeout=5)
                    except urllib.error.HTTPError as he:
                        bad_status = he.code
                    check("10e. hub_web 新增接口与跨域令牌 403 拦截", add_res.get("ok") and bad_status == 403)
                finally:
                    web_srv.shutdown()
                    web_srv.server_close()
            else:
                c0, b0, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/")
                html_txt = b0.decode("utf-8")
                check("10a. hub_web 全交互 6 标签首页（沙箱直调）", c0 == 200 and "panel-relay" in html_txt and "probeSource" in html_txt and "openEditJob" in html_txt and html_txt.find("待决策队列") < html_txt.find("近 14 日采集与筛选漏斗"))
                co, bo, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/overview")
                ov_api = json.loads(bo.decode("utf-8"))
                c1, b1, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/jobs?limit=5")
                check("10b. hub_web /api/overview & /api/jobs 分页（沙箱直调）", co == 200 and "pending_decision_items" in ov_api and c1 == 200 and json.loads(b1.decode("utf-8"))["total"] >= 1)
                c2, b2, _ = _invoke_hub_handler_in_memory(handler_cls, "POST", f"/api/jobs/{first_key}/decide", {"decision": "已决策·不报"})
                check("10c. hub_web POST decide（沙箱直调）", c2 == 200 and json.loads(b2.decode("utf-8"))["ok"])
                c3, b3, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/applied-units")
                c4, b4, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/relay")
                c5, b5, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/reports")
                c6, b6, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/sync-doc")
                check(
                    "10d. hub_web /api/applied-units & relay & reports & sync-doc（沙箱直调）",
                    c3 == 200 and len(json.loads(b3.decode("utf-8"))["items"]) >= 1
                    and c4 == 200 and "items" in json.loads(b4.decode("utf-8"))
                    and c5 == 200 and "funnel_svg" in json.loads(b5.decode("utf-8"))
                    and c6 == 200 and "USER_SYNC" in json.loads(b6.decode("utf-8")).get("markdown", ""),
                )
                # 新增全交互接口 + 跨域令牌校验
                cp, bp, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/ping", extra_headers={"Origin": "null", "X-JobRadar-Token": sync_tok})
                cb, _, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/sync-doc", extra_headers={"Origin": "null", "X-JobRadar-Token": "wrong_tok"})
                cadd, badd, _ = _invoke_hub_handler_in_memory(
                    handler_cls, "POST", "/api/jobs",
                    {"unit": "手动测试单位", "title": "系统架构师", "status": "待投递"},
                    extra_headers={"Origin": "null", "X-JobRadar-Token": sync_tok},
                )
                cupd, bupd, _ = _invoke_hub_handler_in_memory(
                    handler_cls, "POST", f"/api/jobs/{json.loads(badd.decode('utf-8'))['job_key']}/update",
                    {"status": "笔试面试中", "note": "已进一面"},
                )
                c_au_upd, b_au_upd, _ = _invoke_hub_handler_in_memory(
                    handler_cls, "POST", f"/api/applied-units/{urllib.parse.quote('手动测试单位')}/update",
                    {"latest_progress": "一面中", "aliases": ["手测"]},
                )
                _, b_src, _ = _invoke_hub_handler_in_memory(handler_cls, "GET", "/api/sources")
                src_k = json.loads(b_src.decode("utf-8"))["items"][0]["source_key"]
                c_pri, _, _ = _invoke_hub_handler_in_memory(handler_cls, "POST", f"/api/sources/{src_k}/priority", {"priority_tier": "top1"})
                c_abs, babs, _ = _invoke_hub_handler_in_memory(
                    handler_cls, "POST", "/api/sync/absorb",
                    {"events": [{"event_id": "evt_api_abs_1", "op": "source_priority", "payload": {"source_key": src_k, "priority_tier": "top2"}}]},
                )
                c_rel, brel, _ = _invoke_hub_handler_in_memory(
                    handler_cls, "POST", "/api/relay/ingest-text",
                    {"source_key": src_k, "unit": "补录单位", "title": "2027补录研发岗", "text": "专业要求：0812 计算机科学与技术\n学历要求：硕士研究生"},
                )
                check(
                    "10e. hub_web 全交互 CRUD、补录、吸收与跨域 403 拦截（沙箱直调）",
                    cp == 200 and json.loads(bp.decode("utf-8")).get("token_valid") is True
                    and cb == 403
                    and cadd == 200 and cupd == 200 and c_au_upd == 200
                    and c_pri == 200 and c_abs == 200 and json.loads(babs.decode("utf-8")).get("applied") == 1
                    and c_rel == 200 and json.loads(brel.decode("utf-8")).get("ok") is True,
                    f"cp={cp} cb={cb} cadd={cadd} cupd={cupd} au={c_au_upd} pri={c_pri} abs={c_abs}/{babs.decode('utf-8','ignore')[:80]} rel={c_rel}",
                )

            # integrity & schedule dry-run
            integ = check_integrity.run_integrity_checks(data_dir)
            check("11a. check_integrity 全绿", integ["ok"], str(integ))

            win_plan = setup_schedule.generate_plan(data_dir, os_override="Windows")
            mac_plan = setup_schedule.generate_plan(data_dir, os_override="Darwin")
            lnx_plan = setup_schedule.generate_plan(data_dir, os_override="Linux")
            check(
                "11b. setup_schedule 跨 OS 生成",
                len(win_plan["tasks"]) == 2 and "schtasks" in win_plan["tasks"][0]["install_cmd"]
                and "LaunchAgents" in mac_plan["tasks"][0]["wrapper_path"]
                and "job-radar-auto1" in lnx_plan["tasks"][0]["cron_line"],
            )
        finally:
            probe_runner.http_get_bytes = orig_http_get
            if srv is not None:
                srv.shutdown()
                srv.server_close()

    # 12. GitHub 开源工具目录与安装引导器校验
    cat = bootstrap_tools.list_tools()
    cat_tools = cat.get("tools") or []
    valid_urls = all(str(t.get("url") or "").startswith("https://github.com/") and t.get("install_cmds") for t in cat_tools)
    b_lite = bootstrap_tools.plan_bundle("lite")
    b_mcp = bootstrap_tools.plan_bundle("browser_mcp")
    check(
        "12a. GitHub 工具目录与套装校验",
        len(cat_tools) >= 15 and valid_urls and "pdfplumber" in b_lite["pip_packages"] and len(b_mcp["manual_tools"]) == 3,
        f"tools={len(cat_tools)}",
    )
    check(
        "12b. doctor 输出 GitHub 补齐建议",
        isinstance(doc_rep.get("recommended_github_downloads"), list),
        f"recs={len(doc_rep.get('recommended_github_downloads') or [])}",
    )

    # 12c. 默认 9 个聚合平台（含粉笔/中公/华图）与按报考倾向主动推荐测试
    agg_pack = init_workspace.load_starter_pack("aggregators")
    agg_names = " ".join(str(s.get("name") or "") for s in agg_pack)
    check(
        "12c. 默认聚合包含粉笔/中公/华图共9站",
        len(agg_pack) == 9 and all(k in agg_names for k in ("粉笔", "中公", "华图")),
        f"count={len(agg_pack)}",
    )
    rec = hub_cli.recommend_sources(["银行", "考公"], ["杭州"])
    rec_urls = " ".join(str(s.get("entry_url") or "") for s in rec["recommended_sites"])
    check(
        "12d. 报考倾向主动推荐官网与城市检索词",
        "job.icbc.com.cn" in rec_urls and "scs.gov.cn" in rec_urls and any("杭州" in q for q in rec["proactive_search_queries"]),
        f"sites={len(rec['recommended_sites'])} queries={len(rec['proactive_search_queries'])}",
    )
    with tempfile.TemporaryDirectory(prefix="jr-rec-init-") as rtd:
        r_data = Path(rtd) / "data"
        r_res = init_workspace.init_workspace(r_data, {
            "starter_pack": "aggregators",
            "recommended_tracks": ["bank_finance", "civil_public"],
            "preferences": {"target_cities": ["杭州"]},
        })
        check("12e. init_workspace 去重合并推荐赛道", r_res["ok"] and r_res["sources_count"] > 9, str(r_res["sources_count"]))

    # 13. 整个 Skill 包的 L3 隐私 & 个人残留扫描
    pg_hits = []
    for f in SKILL_ROOT.rglob("*"):
        if f.is_file() and f.suffix.lower() in privacy_guard.SCAN_EXTENSIONS and "__pycache__" not in f.parts:
            pg_hits.extend(privacy_guard.scan_file(f))
    check("13a. privacy_guard L3 零命中", len(pg_hits) == 0, str(pg_hits))

    forbidden = [
        "小" + "鸡", "1203" + "01", "农经" + "管", "农业经济" + "管理",
        "shu-ju-" + "zhong-shu", "~/work" + "space", "/home/" + "hatch",
        "新华" + "报业", "乐乐" + "爸", "54" + "家", "54 " + "家",
    ]
    leak_hits = []
    for f in SKILL_ROOT.rglob("*"):
        if f.is_file() and f.suffix.lower() in privacy_guard.SCAN_EXTENSIONS and "__pycache__" not in f.parts:
            txt = f.read_text(encoding="utf-8", errors="ignore")
            for tok in forbidden:
                if tok in txt:
                    leak_hits.append(f"{f.relative_to(SKILL_ROOT)}:{tok}")
    check("13b. 个人词与 Muse 私有路径零残留", len(leak_hits) == 0, str(leak_hits))

    # 13c. 禁用夸张军事/冲突风词汇（测试文件自身与规范说明除外）
    banned_jargon = ["战" + "报", "战" + "斗", "作" + "战"]
    jargon_hits = []
    for f in SKILL_ROOT.rglob("*"):
        if f.is_file() and f.suffix.lower() in privacy_guard.SCAN_EXTENSIONS and "__pycache__" not in f.parts:
            if f.name in ("visual-space-blueprint.md", "test_skill_smoke.py"):
                continue
            txt = f.read_text(encoding="utf-8", errors="ignore")
            for tok in banned_jargon:
                if tok in txt:
                    jargon_hits.append(f"{f.relative_to(SKILL_ROOT)}:{tok}")
    check("13c. 全包禁用词零残留", len(jargon_hits) == 0, str(jargon_hits))

    # 14. QA 回归专项测试（CSRF / 非法协议 / 隐私扩展 / 反广告 / 启动器换行 / Markdown 转义）
    with tempfile.TemporaryDirectory(prefix="jr-qa-reg-") as qtd:
        qt = Path(qtd)
        # 14a. init_workspace 必须拦截 custom_sources 与 schedule.webhook 中的 L3 信息且不留空目录
        fake_mobile = "138" + "00138000"
        fake_key = "sk-proj-" + "1234567890abcdefghijklmnop"
        fake_hyphen_mobile = "138-" + "0013-" + "8000"
        bad_dir = qt / "bad-init"
        blocked_custom = False
        try:
            init_workspace.init_workspace(bad_dir, {
                "starter_pack": "blank",
                "custom_sources": [{"name": "测试源", "entry_url": "https://example.com", "note": f"联系{fake_mobile}"}],
            })
        except ValueError:
            blocked_custom = True
        blocked_hook = False
        try:
            init_workspace.init_workspace(qt / "bad-hook", {
                "starter_pack": "blank",
                "schedule": {"webhook": {"url": f"https://hooks.example.com/{fake_key}"}},
            })
        except ValueError:
            blocked_hook = True
        pg_hyphen = privacy_guard.scan_text(f"电话 {fake_hyphen_mobile} 测试")
        check("14a. L3 隐私全字段拦截+不留空目录+连字符手机号", blocked_custom and blocked_hook and not bad_dir.exists() and len(pg_hyphen) == 1)

        # 14b. 启动器换行格式与 Markdown 导出转义
        gd = qt / "good"
        init_workspace.init_workspace(gd, {"starter_pack": "blank"})
        bat_raw = (gd / "打开岗位中枢.bat").read_bytes()
        cmd_raw = (gd / "open-job-radar.command").read_bytes()
        conn_q = common.connect_db(gd)
        hub_cli.add_manual_job(conn_q, unit="A|B公司", title="第一行\n第二行", data_dir=gd)
        md_exp = hub_cli.export_jobs(conn_q, "markdown")
        # 14c. hub_web CSRF 拦截 + 非法源/URL 拦截 + KeyError 无双引号
        hc = hub_web.make_handler(gd)
        c_evil_post, _, _ = _invoke_hub_handler_in_memory(hc, "POST", "/api/jobs", {"unit": "E", "title": "T"}, extra_headers={"Origin": "https://evil.example.com"})
        c_evil_get, _, _ = _invoke_hub_handler_in_memory(hc, "GET", "/api/overview", extra_headers={"Origin": "https://evil.example.com"})
        c_empty_src, _, _ = _invoke_hub_handler_in_memory(hc, "POST", "/api/sources", {"name": "", "url": ""})
        c_js_src, _, _ = _invoke_hub_handler_in_memory(hc, "POST", "/api/sources", {"name": "JS源", "url": "javascript:alert(1)"})
        c_js_job, _, _ = _invoke_hub_handler_in_memory(hc, "POST", "/api/jobs", {"unit": "U", "title": "T", "source_url": "javascript:alert(1)"})
        c_miss_job, b_miss_job, _ = _invoke_hub_handler_in_memory(hc, "POST", "/api/jobs/job_missing/update", {"status": "待投递"})
        miss_err = json.loads(b_miss_job.decode("utf-8")).get("error", "")
        conn_q.close()
        check(
            "14b. 启动器纯净换行与 Markdown 导出转义",
            b"\r\r\n" not in bat_raw and b"\r\n" not in cmd_raw and "A\\|B公司" in md_exp and "第一行 第二行" in md_exp,
        )
        check(
            "14c. CSRF 403、非法源/javascript: URL 拦截与 404 文案",
            c_evil_post == 403 and c_evil_get == 403
            and c_empty_src == 400 and c_js_src == 400 and c_js_job == 400
            and c_miss_job == 404 and not miss_err.startswith("'"),
            f"evil={c_evil_post}/{c_evil_get} src={c_empty_src}/{c_js_src} job={c_js_job} miss={c_miss_job}:{miss_err}",
        )

        # 14d. 反广告强特征词、补录关键词与 RSS 摘要要素提取
        ad_hit = probe_runner.ad_filter_hit("保过班私信领资料", "内部题库", True, [])
        bulu_ok = probe_runner._looks_like_recruit_link({"title": "2027法务专员紧急补录", "url": "https://example.com/1"})
        ext_rss = probe_runner._extract_summary_fields("要求030101法学硕士，2027届应届，工作地成都，截止2027-01-15")
        check(
            "14d. 强广告拦截、补录识别与 RSS 摘要结构化抽取",
            ad_hit is not None and bulu_ok and "030101" in ext_rss["major_requirement"] and ext_rss["deadline"] == "2027-01-15" and ext_rss["location"] == "成都",
            str(ext_rss),
        )

        # 14e. 高危状态护栏、人工核定留痕、法务推荐细分与跨 OS 预览占位
        conn_g = common.connect_db(gd)
        app_job = hub_cli.add_manual_job(conn_g, unit="已报单位X", title="岗X", status="已投递·等通知", data_dir=gd)
        unv_job = hub_cli.add_manual_job(conn_g, unit="待核单位Y", title="岗Y", status="待核实", verdict="待核实", data_dir=gd)
        hc_g = hub_web.make_handler(gd)
        c_guard_block, _, _ = _invoke_hub_handler_in_memory(hc_g, "POST", f"/api/jobs/{app_job['job_key']}/update", {"status": "不报考"})
        c_guard_ok, _, _ = _invoke_hub_handler_in_memory(hc_g, "POST", f"/api/jobs/{app_job['job_key']}/update", {"status": "不报考", "confirm_reset_applied": True})
        c_man_ok, _, _ = _invoke_hub_handler_in_memory(hc_g, "POST", f"/api/jobs/{unv_job['job_key']}/update", {"status": "待投递"})
        unv_row = conn_g.execute("SELECT reasons_json FROM jobs WHERE job_key = ?", (unv_job["job_key"],)).fetchone()
        conn_g.close()
        rec_law = hub_cli.recommend_sources(["法务"], ["成都"])
        law_urls = " ".join(s.get("entry_url", "") for s in rec_law["recommended_sites"])
        law_qs = " ".join(rec_law["proactive_search_queries"])
        mac_cross = setup_schedule.generate_plan(gd, os_override="Darwin")
        mac_str = json.dumps(mac_cross, ensure_ascii=False)
        check(
            "14e. 已报名改不报考护栏、人工核定溯源、法务推荐细分与跨 OS 预览",
            c_guard_block == 400 and c_guard_ok == 200 and c_man_ok == 200
            and "人工核定" in (unv_row["reasons_json"] if unv_row else "")
            and "court.gov.cn" in law_urls and "spp.gov.cn" in law_urls and "会计师事务所" not in law_qs
            and "C:\\" not in mac_str and ".exe" not in mac_str,
            f"guard={c_guard_block}/{c_guard_ok} law_sites={len(rec_law['recommended_sites'])}",
        )

        # 15a. 纯 Python YAML 兜底往返（0缩进列表、反斜杠路径、\r/\t、嵌套空容器、二维列表）
        yaml_obj = {
            "sources": [{"source_key": "s1", "name": "源1"}],
            "path": "C:\\new\\test",
            "ctrl": "a\r\nb\tc",
            "empty_d": {},
            "empty_l": [],
            "matrix": [[1, 2], [3, 4]],
        }
        py_zero_indent = "sources:\n- source_key: s1\n  name: 源1\n"
        y_zero = common.loads_yaml_fallback(py_zero_indent)
        y_rt = common.loads_yaml_fallback(common.dumps_yaml_fallback(yaml_obj))
        check(
            "15a. 纯 Python YAML 兜底往返（PyYAML 列表/转义/空容器/二维列表）",
            isinstance(y_zero.get("sources"), list) and len(y_zero["sources"]) == 1
            and y_rt.get("path") == "C:\\new\\test"
            and y_rt.get("empty_d") == {}
            and y_rt.get("empty_l") == []
            and y_rt.get("matrix") == [[1, 2], [3, 4]]
            and "b\tc" in str(y_rt.get("ctrl") or ""),
            f"zero={y_zero} rt={y_rt}",
        )

        # 15b. setup_schedule: macOS plist 合法 XML、manual 空任务、非法 HH:MM 拒绝
        sd15 = qt / "sched15" / "A&B 测试"
        init_workspace.init_workspace(sd15, {"starter_pack": "blank"})
        mac_plan = setup_schedule.generate_plan(sd15, os_override="Darwin")
        plist_ok = True
        for t in mac_plan.get("tasks") or []:
            plistlib.loads(t["wrapper_content"].encode("utf-8"))
        # 切换为 manual
        cfg_s = common.load_yaml(sd15 / "config" / "schedule.yaml")
        cfg_s["mode"] = "manual"
        common.save_yaml(sd15 / "config" / "schedule.yaml", cfg_s)
        man_plan = setup_schedule.generate_plan(sd15, os_override="Darwin")
        bad_time_raised = False
        cfg_s["mode"] = "daily"
        cfg_s["times"] = ["25:99"]
        common.save_yaml(sd15 / "config" / "schedule.yaml", cfg_s)
        try:
            setup_schedule.generate_plan(sd15, os_override="Linux")
        except ValueError:
            bad_time_raised = True
        check(
            "15b. setup_schedule plistlib 合法 XML、manual 空任务与非法时间拦截",
            plist_ok and len(mac_plan.get("tasks") or []) >= 1 and man_plan.get("tasks") == [] and bad_time_raised,
            f"mac={len(mac_plan.get('tasks') or [])} man={man_plan.get('tasks')} bad_time={bad_time_raised}",
        )

        # 15c. notify_webhook: 拦 file://、遵循 enabled: false、全载荷 L3 扫描
        wh_dir = qt / "wh15"
        init_workspace.init_workspace(wh_dir, {"starter_pack": "blank"})
        wh_file_blk = False
        try:
            notify_webhook.send_webhook(wh_dir, url_override="file:///etc/passwd")
        except ValueError:
            wh_file_blk = True
        wh_disabled_res = notify_webhook.send_webhook(wh_dir)
        wh_cfg = common.load_yaml(wh_dir / "config" / "schedule.yaml")
        wh_cfg["webhook"] = {"enabled": True, "provider": "generic", "url": "https://hooks.example.com/test", "only_when_new_matches": False}
        common.save_yaml(wh_dir / "config" / "schedule.yaml", wh_cfg)
        conn_wh = common.connect_db(wh_dir)
        hub_cli.apply_unit(conn_wh, f"秘密单位{'138' + '12345678'}", data_dir=wh_dir)
        conn_wh.close()
        wh_l3_blk = False
        try:
            with mock.patch("urllib.request.urlopen") as m_open:
                notify_webhook.send_webhook(wh_dir, force=True)
                if m_open.called:
                    wh_l3_blk = False
        except ValueError:
            wh_l3_blk = True
        check(
            "15c. notify_webhook 拦 file://、尊重 enabled:false 与全载荷 L3 拦截",
            wh_file_blk and (wh_disabled_res.get("skipped") or not wh_disabled_res.get("sent", True)) and wh_l3_blk,
            f"file={wh_file_blk} dis={wh_disabled_res} l3={wh_l3_blk}",
        )

        # 15d. pre_screen 否定/博士优先/strict缺届别/inspect否决/日期区间 + attach_extract 稀疏xlsx/坏PDF
        prof15 = pre_screen.load_profile(data_dir=gd)
        prof15["inspect_never_drop"] = {"enabled": True, "unit_keywords": ["重点院"], "source_tiers": ["top1"]}
        r_coh_neg = pre_screen.check_cohort({"cohort_requirement": "社会在职人员（不含应届）"}, prof15)
        r_phd_pref = pre_screen.check_education({"education_requirement": "硕士及以上（有博士学位者优先）"}, prof15)
        r_phd_only = pre_screen.check_education({"education_requirement": "仅限博士"}, prof15)
        r_strict_miss = pre_screen.screen({
            "unit": "某事业单位", "title": "管理岗", "track": "strict",
            "major_requirement": "不限专业", "education_requirement": "硕士",
            "cohort_requirement": "", "deadline": "2027-12-31",
        }, prof15, today=datetime.date(2026, 12, 1))
        r_insp_veto = pre_screen.screen({
            "unit": "重点院", "title": "销售代表",
            "major_requirement": "不限专业", "education_requirement": "本科及以上",
            "cohort_requirement": "2027届", "deadline": "2027-12-31",
        }, prof15, today=datetime.date(2026, 12, 1))
        r_dl_range = pre_screen.check_deadline({"deadline": "2026-11-01至2026-12-31"}, today=datetime.date(2026, 12, 1))
        # 构造稀疏 xlsx（跳过 B 列）与损坏 PDF
        sp_xlsx = qt / "sparse.xlsx"
        with zipfile.ZipFile(sp_xlsx, "w") as zf:
            zf.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S1" sheetId="1" r:id="rId1"/></sheets></workbook>')
            zf.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
            zf.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>岗A</t></is></c><c r="C1" t="inlineStr"><is><t>硕士</t></is></c></row></sheetData></worksheet>')
        sp_res = attach_extract._xlsx_via_stdlib(sp_xlsx, 100)
        sp_row = sp_res["sheets"][0]["rows"][0] if sp_res.get("sheets") else []
        bad_pdf = qt / "corrupt.pdf"
        bad_pdf.write_bytes(b"%PDF-1.4\nnot a real pdf binary")
        bad_pdf_res = attach_extract.extract(bad_pdf)
        check(
            "15d. pre_screen 否定/博士优先/strict缺届别/区间截止 + attach_extract 稀疏列/坏PDF",
            r_coh_neg["status"] == "fail"
            and r_phd_pref["status"] == "pass"
            and r_phd_only["status"] == "fail"
            and r_strict_miss["result"] == "unverified"
            and "初判可报" not in r_insp_veto["inspect_tag"]
            and r_dl_range["status"] == "pass"
            and sp_row == ["岗A", "", "硕士"]
            and bool(bad_pdf_res.get("error")),
            f"coh={r_coh_neg} phd={r_phd_pref}/{r_phd_only} st={r_strict_miss['result']} insp={r_insp_veto['inspect_tag']} sp={sp_row} pdf={bad_pdf_res.get('error')}",
        )

        # 15e. probe_runner 解析防护 + co_manage 失败保留/events清空/bool校验 + hub_cli LIKE转义/6KB上限/recommend无副作用
        atom_ns = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>Atom招聘</title><link rel="self" href="https://ex.com/self"/>'
            '<link rel="alternate" href="https://ex.com/job1"/>'
            '<published>2026-12-20T00:00:00Z</published><summary>摘要</summary></entry></feed>'
        )
        atom_items = probe_runner.parse_rss_items(atom_ns)
        feed_widget_html = "<html><body><feed-widget data-id='1'></feed-widget><a href='/j1'>2027校园招聘岗位</a></body></html>"
        with mock.patch.object(probe_runner, "http_get_bytes", return_value=(feed_widget_html.encode("utf-8"), "utf-8")):
            sr_fw = probe_runner._probe_single_source(
                {"source_key": "fw", "name": "FW", "platform": "website", "priority_tier": "top2", "entry_url": "https://ex.com/list"},
                {"tiers": {"T1": {"enabled": True, "timeout_sec": 5}, "T2": {"enabled": False}, "T3": {"enabled": True, "mode": "false"}}},
                gd, "am", "2026-12-29", set(),
            )
        noscript_html = "<html><body><noscript>请开启JavaScript</noscript><a href='/j2'>2027校园招聘工程师</a><p>正常SSR招聘正文足够长确保内容丰富。</p></body></html>"
        with mock.patch.object(probe_runner, "http_get_bytes", return_value=(noscript_html.encode("utf-8"), "utf-8")):
            sr_ns = probe_runner._probe_single_source(
                {"source_key": "ns", "name": "NS", "platform": "website", "priority_tier": "top2", "entry_url": "https://ex.com/ssr"},
                {"tiers": {"T1": {"enabled": True, "timeout_sec": 5}, "T2": {"enabled": False}, "T3": {"enabled": True, "mode": "false"}}},
                gd, "am", "2026-12-29", set(),
            )
        cm_dir = qt / "cm15"
        init_workspace.init_workspace(cm_dir, {"starter_pack": "blank"})
        ib_p = co_manage.inbox_default_path(cm_dir)
        ib_p.write_text(json.dumps({
            "schemaVersion": 1,
            "events": [
                {"event_id": "e_bad_op", "op": "unknown_xyz", "payload": {}},
                {"event_id": "e_bad_tog", "op": "source_toggle", "payload": {"source_key": "src_none"}},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        conn_cm = common.connect_db(cm_dir)
        cm_res = co_manage.absorb_inbox(conn_cm, cm_dir)
        ib_after = json.loads(ib_p.read_text(encoding="utf-8"))
        # hub_cli LIKE 转义 + 6KB 硬上限（40+ applied_units）
        hub_cli.add_manual_job(conn_cm, unit="百分号_100%单位", title="特例岗", data_dir=cm_dir)
        for idx in range(42):
            hub_cli.apply_unit(conn_cm, f"已投长名称测试单位第{idx:02d}研究所股份有限公司", aliases=[f"别名{idx}"], data_dir=cm_dir)
        like_pct = hub_cli.list_jobs(conn_cm, query="%")
        brief_cap = len(json.dumps(hub_cli.get_brief_data(conn_cm, max_bytes=6000, data_dir=cm_dir), ensure_ascii=False).encode("utf-8"))
        conn_cm.close()
        rec_no_db_dir = qt / "no-db-rec"
        # recommend_sources 纯函数不建库；并通过 CLI 验证无 --data-dir 建库副作用
        import subprocess
        sub_rec = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "hub_cli.py"), "--data-dir", str(rec_no_db_dir), "source", "recommend", "--tracks", "银行，考公", "--cities", "北京，上海"],
            capture_output=True, text=True, encoding="utf-8",
        )
        check(
            "15e. Atom/feed-widget/noscript 防护 + co_manage 死信保留 + LIKE/6KB/recommend无建库",
            len(atom_items) == 1 and atom_items[0]["url"] == "https://ex.com/job1" and atom_items[0]["date"] == "2026-12-20"
            and sr_fw["disposition"] == "ok"
            and sr_ns["disposition"] == "ok"
            and (not cm_res["ok"]) and len(ib_after.get("failed_events") or []) == 2 and (ib_after.get("events") in (None, []))
            and like_pct["total"] == 1
            and brief_cap <= 6000
            and sub_rec.returncode == 0 and not (rec_no_db_dir / "data" / "job_hub.db").exists(),
            f"atom={atom_items} fw={sr_fw['disposition']} ns={sr_ns['disposition']} cm_fail={len(ib_after.get('failed_events') or [])} like={like_pct['total']} brief={brief_cap} rec_rc={sub_rec.returncode}",
        )

        # 15f. ui_builder XSS/单遍替换/SVG防护 + hub_web Host/Origin/absorb合并
        svg_xss = ui_builder.build_funnel_svg([
            {"date": "2026-<script>x", "announcements": -5, "raw_postings": 0, "matched": 0, "inspect": 0},
        ])
        safe_j = ui_builder._safe_json_for_script({"a": "<!-- <script></script> &"})
        rendered_single = ui_builder.render_hub_html(
            mode="static",
            initial_payload={"hello": "world"},
            funnel_svg="<div>__CONFIG_JSON__</div>",
            sync_token="SUPER_SECRET_TOK_12345",
        )
        # 确保 SVG 中的字面量 __CONFIG_JSON__ 未被二遍替换泄露 token
        svg_token_safe = ("<div>__CONFIG_JSON__</div>" in rendered_single) and (rendered_single.count("SUPER_SECRET_TOK_12345") == 1)
        hc_15 = hub_web.make_handler(cm_dir)
        c_bad_host, _, _ = _invoke_hub_handler_in_memory(hc_15, "GET", "/", extra_headers={"Host": "evil.attacker.com:8765"})
        c_bad_port_orig, _, _ = _invoke_hub_handler_in_memory(hc_15, "GET", "/api/overview", extra_headers={"Origin": "http://127.0.0.1:9999"})
        # 测试 /api/sync/absorb 合并保留已有 applied_event_ids & pending_events
        ib_p.write_text(json.dumps({
            "schemaVersion": 1,
            "applied_event_ids": ["old_evt_1"],
            "pending_events": [{"event_id": "off_1", "op": "source_add", "payload": {"name": "离线合并源", "url": "https://example.com/off"}}],
        }, ensure_ascii=False), encoding="utf-8")
        c_abs, _, _ = _invoke_hub_handler_in_memory(hc_15, "POST", "/api/sync/absorb", {"events": [{"event_id": "web_1", "op": "source_add", "payload": {"name": "网页源", "url": "https://example.com/web"}}]})
        ib_merged = json.loads(ib_p.read_text(encoding="utf-8"))
        check(
            "15f. ui_builder XSS/单遍替换/负值钳制 + hub_web Host/端口Origin/absorb合并",
            "<script>" not in svg_xss and "height=\"-" not in svg_xss and "&lt;script&gt;" in svg_xss
            and "<" not in safe_j and ">" not in safe_j and "&" not in safe_j
            and svg_token_safe
            and c_bad_host == 403 and c_bad_port_orig == 403
            and c_abs == 200 and "old_evt_1" in (ib_merged.get("applied_event_ids") or []),
            f"tok_safe={svg_token_safe} host={c_bad_host} orig={c_bad_port_orig} abs={c_abs} ids={ib_merged.get('applied_event_ids')}",
        )

        # 16a. Round 2 P0 回归：空单引号 YAML 兜底、博士研究生学历等级、专业排除与届别不符
        y_empty_sq = common.loads_yaml_fallback("candidate:\n  notes: ''\nnext_section:\n  flag: true\nblock: |\n  line1\n  line2\n")
        phd_rank = pre_screen._cand_edu_rank("博士研究生")
        phd_prof = {"candidate": {"education_level": "博士研究生", "graduation_year": 2027}, "education": {"fail_patterns": ["仅限博士"], "pass_patterns": ["硕士", "博士"]}}
        phd_ok = pre_screen.check_education({"education_requirement": "仅限博士"}, phd_prof)
        fin_prof = {
            "candidate": {"education_level": "硕士研究生", "graduation_year": 2027},
            "major": {"exact_names": ["金融学", "法学"], "codes": ["0202"], "broad_categories": ["经济学门类"]},
            "cohort": {"pass_patterns": ["2027", "应届"], "fail_patterns": ["仅限往届"]},
        }
        m_excl_cat = pre_screen.match_major("经济学门类（不含金融学）", fin_prof)[0]
        m_law_both = pre_screen.match_major("法学、非法学", fin_prof)[0]
        c_2026 = pre_screen.check_cohort({"cohort_requirement": "2026届毕业生"}, fin_prof)
        check(
            "16a. Round 2 P0: 空单引号 YAML/博士等级/大类排除/法学并列/届别不符",
            y_empty_sq.get("candidate", {}).get("notes") == ""
            and y_empty_sq.get("next_section", {}).get("flag") is True
            and "line1\nline2" in str(y_empty_sq.get("block") or "")
            and phd_rank == 4 and phd_ok["status"] == "pass"
            and m_excl_cat == "miss" and m_law_both == "hit" and c_2026["status"] == "fail",
            f"y={y_empty_sq} rank={phd_rank} phd={phd_ok} excl={m_excl_cat} law={m_law_both} coh={c_2026}",
        )

        # 16b. Round 2 安全回归：notify_webhook SSRF、路径穿越拦截、全角手机/URL卡号、CSV前导空格
        wh_blocked = 0
        for bad_wh in ("http://169.254.169.253/hook", "http://[fe80::1]/hook", "http://127.0.0.1:8080/hook"):
            try:
                notify_webhook._validate_webhook_url(bad_wh)
            except ValueError:
                wh_blocked += 1
        pt_blk = 0
        for fn in (
            lambda: human_relay.export_tasks(cm_dir, "../../evil", "am"),
            lambda: render_report.render_shift_report(cm_dir, "2026-12-29", "a/../../evil"),
        ):
            try:
                fn()
            except ValueError:
                pt_blk += 1
        fw_mob = "１３８" + "００１３" + "８０００"
        url_card = "https://example.com/pay?card=" + "62220212" + "34567894" + "&ok=1"
        pg_fw_hit = len(privacy_guard.check_text(fw_mob)) >= 1
        pg_url_card_hit = len(privacy_guard.check_text(url_card)) >= 1
        pg_code_ok = len(privacy_guard.check_text('password = os.environ.get("DB_PASS")')) == 0
        csv_sp = hub_cli._csv_safe(" =1+1")
        check(
            "16b. Round 2 安全: Webhook SSRF/路径穿越/全角手机与URL卡号/代码免误报/CSV空格",
            wh_blocked == 3 and pt_blk == 2 and pg_fw_hit and pg_url_card_hit and pg_code_ok and csv_sp.startswith("'"),
            f"wh={wh_blocked} pt={pt_blk} fw={pg_fw_hit} card={pg_url_card_hit} code={pg_code_ok} csv={csv_sp!r}",
        )

        # 16c. Round 2 管道与共管：Atom相对路径+XHTML、T3关闭不死锁、清旧failed_events、job_apply回查、中文逗号与人工修订保护
        atom_rel = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>相对链接岗</title><link rel="alternate" href="/rel/job1"/>'
            '<updated>2026-12-29T00:00:00Z</updated>'
            '<content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>XHTML摘要</p></div></content></entry></feed>'
        )
        atom_rel_items = probe_runner.parse_rss_items(atom_rel, base_url="https://bank.example.com/feed/atom.xml")
        t3off_dir = qt / "t3off"
        init_workspace.init_workspace(t3off_dir, {"starter_pack": "blank", "weapons": {"T3": {"enabled": False}}, "custom_sources": [{"name": "JS页", "entry_url": "https://ex.com/js"}]})
        with mock.patch.object(probe_runner, "http_get_bytes", return_value=("<html><body><a href='/p1'>招聘公告</a><p>点击 下一页 查看全部</p></body></html>".encode("utf-8"), "utf-8")):
            p_t3off = probe_runner.run_probe(t3off_dir, "am", "2026-12-29")
        v_t3off = verify_shift.verify_shift(t3off_dir, "2026-12-29", "am")
        # 清旧 failed_events + job_apply 自然键 + 人工修订保护
        ib_clean = co_manage.inbox_default_path(cm_dir)
        ib_clean.write_text(json.dumps({
            "schemaVersion": 1,
            "failed_events": [{"event_id": "stale_fail"}],
            "last_errors": ["old err"],
            "pending_events": [
                {"event_id": "e_add_off", "op": "job_add", "payload": {"unit": "离线银行", "title": "开发岗", "deadline": "2027-01-10"}},
                {"event_id": "e_app_off", "op": "job_apply", "payload": {"job_key": "job_rand_999", "unit": "离线银行", "title": "开发岗", "unit_name": "离线银行"}},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        conn_16 = common.connect_db(cm_dir)
        cm16 = co_manage.absorb_inbox(conn_16, cm_dir)
        ib16_after = json.loads(ib_clean.read_text(encoding="utf-8"))
        off_job_row = conn_16.execute("SELECT status, apply_status FROM jobs WHERE unit='离线银行' AND title='开发岗'").fetchone()
        # 人工修订未决策岗位不被 upsert_jobs 覆盖
        man_j = hub_cli.add_manual_job(conn_16, unit="人工保护单位", title="研究岗", deadline="2027-02-01", major_requirement="自动专业", data_dir=cm_dir)
        hub_cli.update_job(conn_16, man_j["job_key"], verdict="明确符合", deadline="2027-01-05", major_requirement="0202 金融学", data_dir=cm_dir)
        hub_cli.upsert_jobs(conn_16, [{"unit": "人工保护单位", "title": "研究岗", "verdict": "待核实", "deadline": "2027-03-01", "major_requirement": "覆盖专业"}])
        man_row = conn_16.execute("SELECT verdict, deadline, major_requirement FROM jobs WHERE job_key = ?", (man_j["job_key"],)).fetchone()
        conn_16.close()
        sub_apply_cn = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "hub_cli.py"), "--data-dir", str(cm_dir), "apply", "中文逗号银行", "--aliases", "中逗行，ZDX、ZDB"],
            capture_output=True, text=True, encoding="utf-8",
        )
        apply_cn_aliases = json.loads(sub_apply_cn.stdout).get("aliases") if sub_apply_cn.returncode == 0 else []
        check(
            "16c. Round 2 管道: Atom相对URL/XHTML、T3关不死锁、清旧dead-letter、自然键与人工修订",
            atom_rel_items[0]["url"] == "https://bank.example.com/rel/job1" and "XHTML摘要" in atom_rel_items[0]["summary"]
            and p_t3off["tier3_queue_count"] == 0 and v_t3off["ok"]
            and cm16["ok"] and cm16["failed_count"] == 0 and "failed_events" not in ib16_after
            and off_job_row is not None and off_job_row["apply_status"] == "已报名"
            and man_row["verdict"] == "明确符合" and man_row["deadline"] == "2027-01-05" and man_row["major_requirement"] == "0202 金融学"
            and apply_cn_aliases == ["中逗行", "ZDX", "ZDB"],
            f"atom={atom_rel_items} t3off={v_t3off['ok']} cm={cm16} off={dict(off_job_row) if off_job_row else None} man={dict(man_row)} cn={apply_cn_aliases}",
        )

        # 16d. Round 2 UI/调度：SVG 右轴满刻度=48.0、interval_days=0 拦截、Windows .bat %转义、--bundle=语法
        svg_axis = ui_builder.build_funnel_svg([
            {"date": "2026-12-29", "announcements": 10, "raw_postings": 20, "eligible": 10000},
        ])
        bat_pct_dir = qt / "pct%TMP%dir"
        init_workspace.init_workspace(bat_pct_dir, {"starter_pack": "blank"})
        win_pct = setup_schedule.generate_plan(bat_pct_dir, os_override="Windows")
        bat_text = win_pct["tasks"][0]["wrapper_content"] if win_pct.get("tasks") else ""
        cfg_iv0 = common.load_yaml(bat_pct_dir / "config" / "schedule.yaml")
        cfg_iv0["mode"] = "every_n_days"
        cfg_iv0["interval_days"] = 0
        common.save_yaml(bat_pct_dir / "config" / "schedule.yaml", cfg_iv0)
        iv0_raised = False
        try:
            setup_schedule.generate_plan(bat_pct_dir, os_override="Linux")
        except ValueError:
            iv0_raised = True
        sub_b_eq = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "bootstrap_tools.py"), "--bundle=nonexistent", "--json"],
            capture_output=True, text=True, encoding="utf-8",
        )
        check(
            "16d. Round 2 UI/调度: SVG 右轴满刻度对齐(48.0)、interval_days=0、.bat %%转义与 --bundle=",
            'cy="48.0"' in svg_axis and "%%TMP%%" in bat_text and iv0_raised and sub_b_eq.returncode == 2,
            f"axis48={'cy=\"48.0\"' in svg_axis} pct={'%%TMP%%' in bat_text} iv0={iv0_raised} beq_rc={sub_b_eq.returncode}",
        )

        # 17a. v1.3.0: init_workspace 创建 apply-kit/resume_profile.yaml 与 .gitignore，且拦 resume_profile 内 L3
        ap_dir = qt / "apply17"
        ap_init = init_workspace.init_workspace(ap_dir, {
            "starter_pack": "blank",
            "resume_profile": {
                "education": [{"school_tier": "双一流高校", "degree": "硕士研究生", "major": "计算机科学与技术", "start_ym": "2024-09", "end_ym": "2027-06", "gpa_or_rank": "前15%"}],
                "experiences": [{"org_type": "某科技企业", "role": "后端实习生", "start_ym": "2026-06", "end_ym": "2026-09", "highlights": ["将接口延迟降低 30%"]}],
                "self_intro": "扎实工程基础与良好协作能力。",
            },
        })
        l3_resume_blk = False
        try:
            init_workspace.init_workspace(qt / "apply17-bad", {
                "starter_pack": "blank",
                "resume_profile": {"self_intro": "联系" + "138" + "00138000"},
            })
        except ValueError:
            l3_resume_blk = True
        check(
            "17a. v1.3.0: init_workspace 初始化简历素材库/.gitignore 并拦截 L3",
            Path(ap_init["resume_profile_path"]).is_file()
            and (ap_dir / "apply-kit" / "drafts").is_dir()
            and (ap_dir / ".gitignore").is_file()
            and "private-local/" in (ap_dir / ".gitignore").read_text(encoding="utf-8")
            and l3_resume_blk,
            f"rp={ap_init.get('resume_profile_path')} l3_blk={l3_resume_blk}",
        )

        # 17b. v1.3.0: hub_cli prepare_application / apply-prep（队列 + 单岗 + 过期/已报提醒 + 隐私零命中）
        conn_ap = common.connect_db(ap_dir)
        j_want = hub_cli.add_manual_job(conn_ap, unit="示例银行", title="金融科技研发岗", status="待投递", deadline="2027-06-30", source_url="https://career.example.com/1", data_dir=ap_dir)
        j_exp = hub_cli.add_manual_job(conn_ap, unit="过期单位", title="算法岗", status="待投递", deadline="2025-01-01", data_dir=ap_dir)
        hub_cli.apply_unit(conn_ap, "示例银行", aliases=["示行"], data_dir=ap_dir)
        q_prep = hub_cli.prepare_application(conn_ap, ap_dir)
        single_prep = hub_cli.prepare_application(conn_ap, ap_dir, j_want["job_key"])
        exp_prep = hub_cli.prepare_application(conn_ap, ap_dir, j_exp["job_key"])
        conn_ap.close()
        draft_txt = Path(single_prep["draft_path"]).read_text(encoding="utf-8")
        draft_pg = privacy_guard.check_text(draft_txt)
        sub_aprep = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "hub_cli.py"), "--data-dir", str(ap_dir), "apply-prep", j_want["job_key"]],
            capture_output=True, text=True, encoding="utf-8",
        )
        check(
            "17b. v1.3.0: apply-prep 队列/单岗填表稿/过期与已报提醒/隐私零命中",
            q_prep["ok"] and q_prep["want_count"] == 2 and q_prep["resume_ready"]
            and single_prep["ok"] and single_prep["already_applied_warning"] and not single_prep["expired_warning"]
            and exp_prep["expired_warning"] and not exp_prep["already_applied_warning"]
            and "Take control of the browser" in draft_txt and "Always Ask" in draft_txt
            and len(draft_pg) == 0 and sub_aprep.returncode == 0,
            f"want={q_prep['want_count']} ready={q_prep['resume_ready']} warn={single_prep['already_applied_warning']}/{exp_prep['expired_warning']} pg={len(draft_pg)} rc={sub_aprep.returncode}",
        )

        # 17c. v1.3.0: Meta Muse 原生空间与投简历文档资产完整性 + UI copyApplyPrompt
        req_files = [
            SKILL_ROOT / "references" / "muse-native-integration.md",
            SKILL_ROOT / "assets" / "templates" / "muse-space-prompt.template.md",
            SKILL_ROOT / "MUSE_QUICKSTART.md",
            SKILL_ROOT / "references" / "resume-and-apply-guide.md",
            SKILL_ROOT / "assets" / "templates" / "resume-profile.template.yaml",
        ]
        all_exist = all(p.is_file() for p in req_files)
        merged_docs = "\n".join(p.read_text(encoding="utf-8") for p in req_files if p.is_file()) + "\n" + (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        key_tokens = ("Mode M", "job-radar-hub", "Always Ask", "Take control", "Secure Credentials Store", "apply-prep")
        missing_toks = [t for t in key_tokens if t not in merged_docs]
        ui_src = (SCRIPTS_DIR / "ui_builder.py").read_text(encoding="utf-8")
        check(
            "17c. v1.3.0: Muse 原生空间/投简历 5 份新文件齐备且含核心协议 + UI copyApplyPrompt",
            all_exist and not missing_toks and "copyApplyPrompt" in ui_src,
            f"exist={all_exist} miss={missing_toks} ui={'copyApplyPrompt' in ui_src}",
        )

        # 18a. Round 3: privacy_guard 增强（邮箱/通用token/secret/%2B86/3-3-5/短密码/--help/--data-dir）
        sample_email = "cand_2027" + "@" + "example.com"
        sample_tok = "tok" + "en: " + "live_" + "abc123456789"
        sample_acc_tok = "access_" + "tok" + "en: " + "plain_tok_123456"
        sample_sec = "sec" + "ret: " + "app_sec_123456"
        sample_sec_key = "sec" + "ret_key: " + "sk_val_123456"
        sample_api_key = "api_" + "key: " + "custom_key_123456"
        sample_enc_mob = "https://example.com/f?mobile=%2B" + "86" + "138" + "00138000"
        sample_split_mob = "tel: " + "138" + " 001 " + "38000"
        sample_short_pwd = "pass" + "word: " + "12345"
        pg_cases_ok = all(
            len(privacy_guard.check_text(s)) >= 1
            for s in (
                sample_email,
                sample_tok,
                sample_acc_tok,
                sample_sec,
                sample_sec_key,
                sample_api_key,
                sample_enc_mob,
                sample_split_mob,
                sample_short_pwd,
            )
        )
        pg_help = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "privacy_guard.py"), "--help"],
            capture_output=True, text=True, encoding="utf-8",
        )
        pg_dd = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "privacy_guard.py"), "scan", "--data-dir", str(ap_dir), "--json"],
            capture_output=True, text=True, encoding="utf-8",
        )
        check(
            "18a. Round 3: privacy_guard 拦邮箱/token/secret/%2B86/3-3-5/短密码 + --help/--data-dir",
            pg_cases_ok and pg_help.returncode == 0 and pg_dd.returncode == 0,
            f"cases={pg_cases_ok} help_rc={pg_help.returncode} dd_rc={pg_dd.returncode}",
        )

        # 18b. Round 3: init_workspace 递归隐私检查、.gitignore 补全、agent_space 跳过桌面产物
        pwd_json_bypass_blk = False
        try:
            init_workspace.init_workspace(qt / "r3-pwd-blk", {
                "starter_pack": "blank",
                "resume_profile": {"self_intro": "pass" + 'word: "' + "MyPass12345" + '"'},
            })
        except ValueError:
            pwd_json_bypass_blk = True
        id_nl_blk = False
        try:
            # 用有效校验码身份证拆行（动态计算校验码避免硬编码）
            p17 = "11010519990101001"
            ck_val = privacy_guard._ID_CK[sum(int(p17[i]) * privacy_guard._ID_W[i] for i in range(17)) % 11]
            init_workspace.init_workspace(qt / "r3-id-blk", {
                "starter_pack": "blank",
                "resume_profile": {"self_intro": p17[:10] + "\n" + p17[10:] + ck_val},
            })
        except ValueError:
            id_nl_blk = True
        as_dir = qt / "r3-agent-space"
        as_init = init_workspace.init_workspace(as_dir, {
            "starter_pack": "blank",
            "visual_space": {"mode": "agent_space"},
        })
        as_gi = (as_dir / ".gitignore").read_text(encoding="utf-8")
        check(
            "18b. Round 3: init_workspace 阻断转义绕过、补全 .gitignore 与 agent_space 模式精简输出",
            pwd_json_bypass_blk and id_nl_blk
            and "apply-kit/" in as_gi and "config/profile.yaml" in as_gi
            and as_init["launcher_path"] == "" and as_init["dashboard_path"] == ""
            and not (as_dir / "打开岗位中枢.bat").exists()
            and not (as_dir / "reports" / "dashboard.html").exists(),
            f"pwd_blk={pwd_json_bypass_blk} id_blk={id_nl_blk} gi_ok={'apply-kit/' in as_gi} lp={as_init['launcher_path']!r}",
        )

        # 18c. Round 3: apply-prep 安全转义/绝对路径/围栏防逃逸/resume_files/key_courses + CLI 无 Traceback
        ap18_dir = qt / "r3-ap18"
        init_workspace.init_workspace(ap18_dir, {
            "starter_pack": "blank",
            "resume_profile": {
                "basics_l2": {"display_alias": "候选人M", "salary_expectation": "面议", "target_roles": ["法务"], "target_cities": ["成都"]},
                "education": [{"school_tier": "双一流高校", "degree": "硕士研究生", "major": "法学", "start_ym": "2024-09", "end_ym": "2027-06", "key_courses": "民法、商法、知识产权"}],
                "experiences": [{"org_type": "某律所", "role": "法务实习生", "highlights": ["审阅合同 80+ 份"]}],
                "self_intro": "扎实法学基础。",
                "resume_files": [{"version": "v2", "filename": "简历-法务版.pdf", "focus": "法务合规", "storage_hint": "private-local"}],
            },
        })
        conn_18 = common.connect_db(ap18_dir)
        adv_u = '银行" && echo PWNED #\n## 假标题'
        adv_t = '法务岗\n<svg onload=alert(1)>\n```bash\necho BAD\n```'
        j18 = hub_cli.add_manual_job(conn_18, unit=adv_u, title=adv_t, status="待投递", data_dir=ap18_dir)
        p18 = hub_cli.prepare_application(conn_18, ap18_dir, j18["job_key"])
        conn_18.close()
        md18 = Path(p18["draft_path"]).read_text(encoding="utf-8")
        cmd18 = p18["post_submit_cmd"]
        # 损坏 YAML 测试 CLI 无 Traceback
        bad_rp_dir = qt / "r3-bad-rp"
        init_workspace.init_workspace(bad_rp_dir, {"starter_pack": "blank"})
        (bad_rp_dir / "apply-kit" / "resume_profile.yaml").write_text("education:\n  - [unclosed\n", encoding="utf-8")
        sub_bad_yaml = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "hub_cli.py"), "--data-dir", str(bad_rp_dir), "apply-prep"],
            capture_output=True, text=True, encoding="utf-8",
        )
        bad_yaml_json_ok = False
        try:
            bad_yaml_json_ok = (json.loads(sub_bad_yaml.stdout).get("ok") is False)
        except Exception:
            bad_yaml_json_ok = False
        md18_before_fences = md18.split("## 五、")[0]
        check(
            "18c. Round 3: apply-prep 绝对路径防注入、围栏/HTML 消毒、resume_files/key_courses 与 CLI JSON 错误",
            "PWNED" not in cmd18
            and str((SCRIPTS_DIR / "hub_cli.py").resolve()) in cmd18
            and "<svg" not in md18_before_fences and "&lt;svg" in md18_before_fences
            and "简历-法务版.pdf" in md18 and "民法、商法、知识产权" in md18
            and "候选人M" in md18 and "面议" in md18
            and "\n```bash\necho BAD" not in md18
            and "````text" in md18
            and sub_bad_yaml.returncode == 2 and bad_yaml_json_ok and "Traceback" not in sub_bad_yaml.stderr,
            f"cmd_safe={'PWNED' not in cmd18} rf={'简历-法务版.pdf' in md18} kc={'民法、商法、知识产权' in md18} bad_rc={sub_bad_yaml.returncode} bad_json={bad_yaml_json_ok} fence4={'````text' in md18}",
        )

        # 18d. Round 3: apply_unit 拒未知 job_key、写 todos_deadlines、自动刷新 dashboard + 意向投递别名
        ap18d_dir = qt / "r3-ap18d"
        init_workspace.init_workspace(ap18d_dir, {"starter_pack": "blank"})
        conn_18d = common.connect_db(ap18d_dir)
        j18d = hub_cli.add_manual_job(conn_18d, unit="天府测试集团", title="法务专员", status="待我决策", deadline="2027-05-01", data_dir=ap18d_dir)
        upd_alias = hub_cli.update_job(conn_18d, j18d["job_key"], status="意向投递", data_dir=ap18d_dir)
        missing_jk_raised = False
        try:
            hub_cli.apply_unit(conn_18d, "虚构单位", job_key="job_nonexistent", data_dir=ap18d_dir)
        except KeyError:
            missing_jk_raised = True
        app_res = hub_cli.apply_unit(conn_18d, "", job_key=j18d["job_key"], aliases=["天府集团"], data_dir=ap18d_dir)
        todo_cnt = conn_18d.execute("SELECT COUNT(*) FROM todos_deadlines WHERE job_key = ?", (j18d["job_key"],)).fetchone()[0]
        conn_18d.close()
        dash_after_apply = (ap18d_dir / "reports" / "dashboard.html").read_text(encoding="utf-8")
        check(
            "18d. Round 3: apply_unit 拒未知 job_key、记 todos_deadlines、刷新看板与「意向投递」别名映射",
            upd_alias["status"] == "待投递"
            and missing_jk_raised
            and app_res["dashboard_refreshed"] is True
            and bool(app_res.get("todo_key"))
            and todo_cnt == 1
            and "天府测试集团" in dash_after_apply,
            f"alias={upd_alias['status']} miss={missing_jk_raised} todo={todo_cnt} ref={app_res.get('dashboard_refreshed')}",
        )

        # 18e. Round 3: ui_builder copyEditJobApplyPrompt() 作用域修复 + Node 校验
        import re as _re
        import shutil as _shutil
        ui_html_18 = (ap18d_dir / "reports" / "dashboard.html").read_text(encoding="utf-8")
        has_new_btn = 'onclick="copyEditJobApplyPrompt()"' in ui_html_18 and 'onclick="copyApplyPrompt(editJobKey)"' not in ui_html_18
        node_ok = True
        node_bin = _shutil.which("node")
        if node_bin:
            scripts_18 = _re.findall(r"<script([^>]*)>(.*?)</script>", ui_html_18, _re.S | _re.I)
            cfg_j, hub_j, app_j = scripts_18[0][1], scripts_18[1][1], scripts_18[2][1]
            node_sim = (
                "const vm=require('vm');const els=new Map();"
                "const mk=id=>({id,value:'',textContent:'',innerHTML:'',style:{},classList:{add(){},remove(){},toggle(){}},addEventListener(){},setAttribute(){},dataset:{}});"
                "const doc={getElementById:id=>id==='jr-config'?{textContent:" + json.dumps(cfg_j) + "}:id==='hub-data'?{textContent:" + json.dumps(hub_j) + "}:(els.has(id)?els.get(id):(els.set(id,mk(id)),els.get(id))),querySelectorAll:()=>[],addEventListener(){},createElement:()=>mk('d')};"
                "let copied='';const ctx=vm.createContext({window:null,document:doc,navigator:{clipboard:{writeText:async t=>{copied=t;}}},localStorage:{getItem:()=>null,setItem(){}},fetch:async()=>({ok:false}),AbortController:class{abort(){}},setTimeout,clearTimeout,confirm:()=>true,prompt:(_,t)=>{copied=t;},URL:{createObjectURL:()=>'',revokeObjectURL(){}},Blob:class{},console,Date,JSON,Math,Set,Array,Object,String,Number,Error,encodeURIComponent});ctx.window=ctx;"
                "vm.runInContext(" + json.dumps(app_j) + ",ctx);"
                "ctx.openEditJob(" + json.dumps(j18d["job_key"]) + ");"
                "ctx.copyEditJobApplyPrompt().then(()=>{if(!copied.includes(" + json.dumps(j18d["job_key"]) + ")) process.exit(2);});"
            )
            sim_js_path = qt / "sim18e.js"
            sim_js_path.write_text(node_sim, encoding="utf-8")
            np = subprocess.run([node_bin, str(sim_js_path)], capture_output=True, text=True, encoding="utf-8")
            node_ok = (np.returncode == 0)
        check(
            "18e. Round 3: ui_builder 编辑弹窗 copyEditJobApplyPrompt() 无 ReferenceError",
            has_new_btn and node_ok,
            f"btn={has_new_btn} node={bool(node_bin)} node_ok={node_ok}",
        )

        # 18f. Round 3: loads_yaml_fallback 拒绝非法 YAML + probe_runner 标题单位抽取
        fb_errs = 0
        for bad_y in ("a:\n\tb: 1\n", "items: [1, 2\n", ": : :\n"):
            try:
                common.loads_yaml_fallback(bad_y)
            except ValueError:
                fb_errs += 1
        u_hit = probe_runner._extract_unit_from_title("成都轨道交通集团2027法务管理岗招聘公告", "默认源")
        u_fb = probe_runner._extract_unit_from_title("2027年校园招聘汇总", "默认源")
        check(
            "18f. Round 3: YAML 兜底解析拒绝 Tab/未闭合/空键 + 公告标题主体抽取",
            fb_errs == 3 and u_hit == "成都轨道交通集团" and u_fb == "默认源",
            f"fb_errs={fb_errs} u_hit={u_hit!r} u_fb={u_fb!r}",
        )

        # 18g. Round 3: 文档契约对齐（Mode M / schema 表 / shift-prompt / README 兜底 / SKILL.md check_integrity）
        t_muse = (SKILL_ROOT / "assets" / "templates" / "muse-space-prompt.template.md").read_text(encoding="utf-8")
        t_fb = (SKILL_ROOT / "references" / "agent-capability-fallback.md").read_text(encoding="utf-8")
        t_shift = (SKILL_ROOT / "assets" / "templates" / "shift-prompt.template.md").read_text(encoding="utf-8")
        t_readme = (SKILL_ROOT / "README.md").read_text(encoding="utf-8")
        t_skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        mode_a_line = next((ln for ln in t_fb.splitlines() if "Mode A" in ln and "桌面全能型" in ln), "")
        check(
            "18g. Round 3: Mode M 文档与模板 1:1 对齐（schema/fallback/shift/README/SKILL）",
            ("shift_reports" in t_muse and "seen_urls" in t_muse and "application_drafts" in t_muse)
            and ("Mode M" in t_fb and "Meta Muse" not in mode_a_line)
            and ("Mode M（Meta Muse" in t_shift)
            and ("MUSE_QUICKSTART.md" in t_readme and "方式 B" in t_readme)
            and ("check_integrity.py" in t_skill and "privacy_guard.py" in t_skill),
            f"muse={'shift_reports' in t_muse and 'seen_urls' in t_muse} fb={'Meta Muse' not in mode_a_line} shift={'Mode M（Meta Muse' in t_shift} readme={'方式 B' in t_readme} skill={'check_integrity.py' in t_skill}",
        )

        # 19a. v1.4.0: doctor 宿主 PA 探测与适配器建议（dots / openclaw / muse / env JOB_RADAR_HOST）
        d_dots = doctor.diagnose(ap_dir, host="dots")
        d_oc = doctor.diagnose(ap_dir, host="openclaw")
        d_muse = doctor.diagnose(ap_dir, host="muse")
        import os as _os
        with mock.patch.dict(_os.environ, {"JOB_RADAR_HOST": "dots"}):
            d_env = doctor.diagnose(ap_dir, host="auto")
        check(
            "19a. v1.4.0: doctor PA 自动探测与原语提示（dots/openclaw/muse/env）",
            d_dots["detected_host"] == "dots"
            and d_dots["recommended_visual_space_mode"] == "agent_space"
            and "Take over" in d_dots["pa_adapter_hints"].get("browser_handoff", "")
            and "HEARTBEAT_OK" in d_oc["pa_adapter_hints"].get("quiet_token", "")
            and "Always Ask" in d_muse["pa_adapter_hints"].get("browser_handoff", "")
            and d_env["detected_host"] == "dots",
            f"dots={d_dots['detected_host']} oc_qt={d_oc['pa_adapter_hints'].get('quiet_token')!r} env={d_env['detected_host']}",
        )

        # 19b. v1.4.0: init_workspace 根据 host_agent 自动切 agent_space/agent_native 并保留 desktop 兼容
        dots_ws = qt / "v14-dots"
        dots_res = init_workspace.init_workspace(dots_ws, {"starter_pack": "blank", "host_agent": "dots"})
        dots_sched = common.load_yaml(dots_ws / "config" / "schedule.yaml")
        manus_ws = qt / "v14-manus"
        manus_res = init_workspace.init_workspace(manus_ws, {"starter_pack": "blank", "host_agent": "manus"})
        desk_ws = qt / "v14-desktop"
        desk_res = init_workspace.init_workspace(desk_ws, {"starter_pack": "blank", "host_agent": "desktop"})
        check(
            "19b. v1.4.0: init_workspace 原生 PA 宿主自动跳过桌面启动器且 desktop 保留",
            dots_sched["visual_space"]["mode"] == "agent_space"
            and dots_sched["visual_space"]["host_agent"] == "dots"
            and dots_sched["runner_type"] == "agent_native"
            and dots_res["launcher_path"] == "" and dots_res["dashboard_path"] == ""
            and manus_res["launcher_path"] == ""
            and bool(desk_res["launcher_path"]) and Path(desk_res["dashboard_path"]).is_file(),
            f"dots_mode={dots_sched['visual_space']['mode']} rt={dots_sched['runner_type']} desk_lp={bool(desk_res['launcher_path'])}",
        )

        # 19c. v1.4.0: setup_schedule --print-agent-prompt --host 平台专属指令
        pr_dots = setup_schedule.render_agent_prompt(dots_ws, "am", host="dots")
        pr_oc = setup_schedule.render_agent_prompt(dots_ws, "am", host="openclaw")
        pr_manus = setup_schedule.render_agent_prompt(dots_ws, "am", host="manus")
        pr_qwen = setup_schedule.render_agent_prompt(dots_ws, "am", host="qwenpaw")
        pr_muse = setup_schedule.render_agent_prompt(dots_ws, "am", host="muse")
        sub_pr = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "setup_schedule.py"), "--data-dir", str(dots_ws), "--print-agent-prompt", "--host", "openclaw"],
            capture_output=True, text=True, encoding="utf-8",
        )
        check(
            "19c. v1.4.0: setup_schedule --host 输出 Dots/OpenClaw/Manus/QwenPaw/Muse 专属指令",
            ("ChatGPT Space" in pr_dots and "Take over" in pr_dots)
            and ("HEARTBEAT_OK" in pr_oc and "NO_REPLY" in pr_oc and "canvas" in pr_oc)
            and ("Scheduled Tasks 2.0" in pr_manus)
            and ("qwenpaw cron" in pr_qwen)
            and ("job-radar-hub" in pr_muse and "Always Ask" in pr_muse)
            and sub_pr.returncode == 0 and "HEARTBEAT_OK" in sub_pr.stdout,
            f"dots={'ChatGPT Space' in pr_dots} oc={'HEARTBEAT_OK' in pr_oc} manus={'Scheduled Tasks 2.0' in pr_manus} qwen={'qwenpaw cron' in pr_qwen} cli_rc={sub_pr.returncode}",
        )

        # 19d. v1.4.0: 全平台 PA 新资产、agentskills.io Frontmatter 与 apply_prompt 兼容性
        pa_files = [
            SKILL_ROOT / "references" / "personal-agents-adapters.md",
            SKILL_ROOT / "PERSONAL_AGENT_QUICKSTART.md",
            SKILL_ROOT / "assets" / "templates" / "personal-agent-space-prompt.template.md",
        ]
        pa_ok = all(p.is_file() for p in pa_files)
        pa_merged = "\n".join(p.read_text(encoding="utf-8") for p in pa_files if p.is_file())
        must_pa = ("OpenAI Dots", "Meta Muse", "OpenClaw", "Manus", "Claude Cowork", "QwenPaw", "Coze Space", "shift_reports", "seen_urls")
        miss_pa = [t for t in must_pa if t not in pa_merged]
        fm_match = _re.match(r"^---\s*\n(.*?)\n---", t_skill, _re.S)
        fm_data = common.load_yaml(SKILL_ROOT / "assets" / "templates" / "schedule.template.yaml", force_fallback=True)
        fm_ok = False
        if fm_match:
            fm_txt = fm_match.group(1)
            fm_parsed = common.loads_yaml_fallback(fm_txt)
            fm_ok = (
                fm_parsed.get("name") == "job-radar"
                and len(str(fm_parsed.get("description") or "")) <= 1024
                and len(str(fm_parsed.get("compatibility") or "")) <= 500
                and str((fm_parsed.get("metadata") or {}).get("version")) == "1.5.0"
            )
        conn_19 = common.connect_db(ap18_dir)
        p19 = hub_cli.prepare_application(conn_19, ap18_dir, j18["job_key"])
        conn_19.close()
        check(
            "19d. v1.4.0: PA 新资产齐备、agentskills.io Frontmatter 合规与 apply_prompt 通用化",
            pa_ok and not miss_pa and fm_ok
            and fm_data.get("visual_space", {}).get("host_agent") == "auto"
            and p19.get("apply_prompt") == p19.get("muse_apply_prompt")
            and "Take over / Take control" in p19.get("apply_prompt", ""),
            f"pa_ok={pa_ok} miss={miss_pa} fm_ok={fm_ok} ap_eq={p19.get('apply_prompt') == p19.get('muse_apply_prompt')}",
        )

        # 19e. v1.4.1: Apple HIG 1:1 视觉契约、双提示词强制复刻与一键无损换肤口令
        ui_spec_p = SKILL_ROOT / "assets" / "templates" / "space-ui-design-spec.md"
        ui_spec_txt = ui_spec_p.read_text(encoding="utf-8") if ui_spec_p.is_file() else ""
        t_pa_prompt = (SKILL_ROOT / "assets" / "templates" / "personal-agent-space-prompt.template.md").read_text(encoding="utf-8")
        t_mq = (SKILL_ROOT / "MUSE_QUICKSTART.md").read_text(encoding="utf-8")
        t_pq = (SKILL_ROOT / "PERSONAL_AGENT_QUICKSTART.md").read_text(encoding="utf-8")
        spec_tokens = ("#f5f5f7", "#0071e3", "#eef5ff", "repeat(2,", "repeat(4,", "5fr", "7fr", "999px", "build_funnel_svg")
        spec_miss = [tk for tk in spec_tokens if tk not in ui_spec_txt]
        check(
            "19e. v1.4.1: space-ui-design-spec 像素契约、双端词条 STRICT DO NOT 与无损换肤口令",
            ui_spec_p.is_file() and not spec_miss
            and "space-ui-design-spec.md" in t_muse and "ui_builder.py" in t_muse and "STRICT DO NOT" in t_muse
            and "space-ui-design-spec.md" in t_pa_prompt and "ui_builder.py" in t_pa_prompt and "STRICT DO NOT" in t_pa_prompt
            and "不要清空" in t_mq and "不要清空" in t_pq
            and "space-ui-design-spec.md" in t_skill,
            f"spec_ok={ui_spec_p.is_file()} miss={spec_miss}",
        )

        # 20a. v1.5.0: ui_builder 直接复用导出 export-space & export-css CLI 与 Python API
        exp_html_p = qt / "exported-space.html"
        exp_css_p = qt / "exported-space.css"
        sub_eh = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "ui_builder.py"), "export-space", "--data-dir", str(ap_dir), "--mode", "live", "--out", str(exp_html_p)],
            capture_output=True, text=True, encoding="utf-8",
        )
        sub_ec = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS_DIR / "ui_builder.py"), "export-css", "--out", str(exp_css_p)],
            capture_output=True, text=True, encoding="utf-8",
        )
        eh_txt = exp_html_p.read_text(encoding="utf-8") if exp_html_p.is_file() else ""
        ec_txt = exp_css_p.read_text(encoding="utf-8") if exp_css_p.is_file() else ""
        node_20_ok = True
        if node_bin and eh_txt:
            sc20 = _re.findall(r"<script([^>]*)>(.*?)</script>", eh_txt, _re.S | _re.I)
            js20 = qt / "chk20.js"
            js20.write_text(sc20[2][1], encoding="utf-8")
            np20 = subprocess.run([node_bin, "--check", str(js20)], capture_output=True, text=True, encoding="utf-8")
            node_20_ok = (np20.returncode == 0)
        check(
            "20a. v1.5.0: ui_builder export-space / export-css 直接复用导出与 JS 校验",
            sub_eh.returncode == 0 and sub_ec.returncode == 0
            and "#f5f5f7" in eh_txt and "待决策队列" in eh_txt and "近 14 日采集与筛选漏斗" in eh_txt
            and "--bg:#f5f5f7" in ec_txt and "<style>" not in ec_txt and node_20_ok,
            f"eh_rc={sub_eh.returncode} ec_rc={sub_ec.returncode} node_ok={node_20_ok}",
        )

        # 20b. v1.5.0: verify_shift 反偷懒告警 laziness_warnings（兼容 ok=True）
        lz_dir = qt / "v15-lazy"
        init_workspace.init_workspace(lz_dir, {"starter_pack": "blank"})
        conn_lz = common.connect_db(lz_dir)
        hub_cli.add_source(conn_lz, lz_dir, name="测试站A", url="https://a.example.com/jobs")
        hub_cli.add_source(conn_lz, lz_dir, name="测试站B", url="https://b.example.com/jobs")
        conn_lz.executemany(
            "INSERT INTO crawl_ledger (run_id, date, shift, source_key, source_name, priority_tier, weapon_used, disposition, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("r#1", "2026-12-30", "am", r["source_key"], r["name"], "top2", "T1", "blocked_no_browser", common.now_iso())
                for r in conn_lz.execute("SELECT source_key, name FROM sources WHERE active = 1").fetchall()
            ],
        )
        conn_lz.commit()
        conn_lz.close()
        vs_lz = verify_shift.verify_shift(lz_dir, "2026-12-30", "am")
        check(
            "20b. v1.5.0: verify_shift 全部源跳过浏览器时输出 laziness_warnings（保留 ok=True）",
            vs_lz["ok"] is True and any("blocked_no_browser" in w for w in (vs_lz.get("laziness_warnings") or [])),
            f"ok={vs_lz['ok']} warn={vs_lz.get('laziness_warnings')}",
        )

        # 20c. v1.5.0: SKILL.md 内联直接复用/像素级视觉约束/反偷懒 7 条红线
        inline_tokens = (
            "export-space", "export-css", "#f5f5f7", "#0071e3", "#eef5ff",
            "repeat(2, minmax(0, 1fr))", "5:7", "#1e293b",
            "严禁偷懒", "逐条点击进入详情页", "不可逾越的 7 条红线", "blocked_no_browser",
        )
        miss_inline = [tk for tk in inline_tokens if tk not in t_skill]
        check(
            "20c. v1.5.0: SKILL.md 内联代码复用、视觉规格与反偷懒 7 条红线 + 模板同步",
            not miss_inline
            and "Anti-Laziness Hard Gate" in t_muse
            and "Anti-Laziness Hard Gate" in t_pa_prompt
            and "严禁偷懒跳过浏览器" in t_shift,
            f"miss={miss_inline}",
        )

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\nSmoke Summary: {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
