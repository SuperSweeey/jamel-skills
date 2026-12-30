#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_runner.py — 四阶自适应求职侦测引擎（跨平台通用版）。

核心能力：
  1. 12 线程并发 Tier 1 / Tier 2(RSS/X降级) 抓取，支持老旧政企 TLS 兼容与自动编码探测；
  2. 剔除 nav/header/footer 噪音，全量提取公告链接 + 附件链接（.xlsx/.docx/.pdf）；
  3. seen_urls 表真增量差集去重（无新增绝不虚报）；
  4. 自动下载附件并调用 attach_extract + pre_screen 确定性预筛后写入 SQLite jobs 表；
  5. 两道防呆闸门：incomplete_need_higher_tier（分页/附件信号）与 stale_suspect（48h 水位滞后）；
  6. 已报名单位门禁（match_applied_unit）与社媒反广告硬过滤（ad_filter_hit）；
  7. 低阶失败入 tier3/tier4 标准队列 JSON，并支持 --ingest-queue 回填终态。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sqlite3
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attach_extract
import hub_cli
import pre_screen
import privacy_guard
from common import (
    TZ_SHANGHAI,
    configure_utf8_stdio,
    connect_db,
    load_yaml,
    make_key,
    now_iso,
    resolve_data_dir,
    sync_sources_yaml_to_db,
    today_str,
)

STALE_MARKER = "stale_suspect"
INCOMPLETE_MARKER = "incomplete_need_higher_tier"

INCOMPLETE_SIGNALS = (
    "下一页", "加载更多", "查看全部", "附件表格", "岗位明细表",
    "登录后查看全部", "登录后查看", "登录后可见",
)
PAGINATION_RES = (
    re.compile(r"第\s*\d+\s*页\s*/\s*共\s*\d+\s*页"),
    re.compile(r"共\s*\d+\s*页"),
    re.compile(r"page\s*\d+\s*/\s*\d+", re.I),
)
DECLARED_TOTAL_RES = (
    re.compile(r"共(?:招聘|招录)?\s*(\d+)\s*个?\s*岗位"),
    re.compile(r"(?:拟招聘|计划招聘|共招聘|招聘)\s*(?:共)?\s*(\d+)\s*人"),
)
RECRUIT_TITLE_HINTS = (
    "招聘", "校招", "校园", "招录", "招考", "公告", "简章", "启事", "人才", "岗位",
    "补录", "选调", "遴选", "网申", "诚聘", "公开选聘", "管培", "引才",
    "实习", "笔试", "面试", "公示", "录用", "专员", "工程师", "研究员", "岗",
)
ATTACH_EXTS = (".xlsx", ".docx", ".pdf")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


# ------------------------------------------------------------------ HTML 噪音剔除与链接抽取

class _CleanHTMLParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.skip_depth = 0
        self.in_anchor = False
        self.cur_href = ""
        self.cur_anchor_text: List[str] = []
        self.text_parts: List[str] = []
        self.links: List[Dict[str, str]] = []
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in ("nav", "header", "footer", "script", "style", "noscript"):
            self.skip_depth += 1
            return
        if t == "title":
            self.in_title = True
        if self.skip_depth > 0:
            return
        if t == "a":
            attr_map = {k.lower(): v for k, v in attrs if k}
            href = (attr_map.get("href") or "").strip()
            low_h = href.lower()
            if href and not low_h.startswith(("javascript:", "mailto:", "tel:", "data:", "#")):
                self.in_anchor = True
                self.cur_href = urllib.parse.urljoin(self.base_url, href)
                self.cur_anchor_text = []
                self.cur_anchor_fallback = (attr_map.get("title") or "").strip()
        elif t == "base":
            attr_map = {k.lower(): v for k, v in attrs if k}
            bh = (attr_map.get("href") or "").strip()
            if bh:
                self.base_url = urllib.parse.urljoin(self.base_url, bh)
        elif t == "img" and self.in_anchor:
            attr_map = {k.lower(): v for k, v in attrs if k}
            alt = (attr_map.get("alt") or "").strip()
            if alt:
                self.cur_anchor_text.append(alt)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("nav", "header", "footer", "script", "style", "noscript") and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if t in ("title", "head", "body"):
            self.in_title = False
        if t == "a" and self.in_anchor:
            txt = re.sub(r"\s+", " ", "".join(self.cur_anchor_text)).strip() or getattr(self, "cur_anchor_fallback", "")
            scheme = (urllib.parse.urlparse(self.cur_href).scheme or "").lower()
            if self.cur_href and txt and scheme in ("http", "https"):
                self.links.append({"url": self.cur_href, "title": txt[:160]})
            self.in_anchor = False
            self.cur_href = ""
            self.cur_anchor_text = []
            self.cur_anchor_fallback = ""

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
        if self.skip_depth > 0:
            return
        if self.in_anchor:
            self.cur_anchor_text.append(data)
        self.text_parts.append(data)


def parse_clean_html(raw_html: str, base_url: str) -> Dict[str, Any]:
    parser = _CleanHTMLParser(base_url)
    parser.feed(raw_html)
    parser.close()
    text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()
    seen = set()
    uniq_links: List[Dict[str, str]] = []
    for item in parser.links:
        u = item["url"]
        if u not in seen:
            seen.add(u)
            uniq_links.append(item)
    return {"title": parser.title.strip(), "text": text, "links": uniq_links}


# ------------------------------------------------------------------ HTTP 与 RSS

def http_get_bytes(url: str, timeout: int = 8, max_bytes: int = 4 * 1024 * 1024) -> Tuple[bytes, Optional[str]]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError(f"response_too_large: > {max_bytes} bytes")
            return data, resp.headers.get_content_charset()
    except ssl.SSLError:
        legacy = ssl.create_default_context()
        if hasattr(ssl, "OP_LEGACY_SERVER_CONNECT"):
            legacy.options |= ssl.OP_LEGACY_SERVER_CONNECT
        with urllib.request.urlopen(req, timeout=timeout, context=legacy) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError(f"response_too_large: > {max_bytes} bytes")
            return data, resp.headers.get_content_charset()


def decode_html(raw: bytes, header_charset: Optional[str]) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    encs: List[str] = []
    head = raw[:4096].decode("ascii", errors="ignore")
    m = re.search(r"charset=['\"]?([a-zA-Z0-9_-]+)", head, re.I)
    meta_cs = m.group(1).lower() if m else ""
    hdr_cs = (header_charset or "").lower()
    # 防止错误 iso-8859-1 / latin-1 声明破坏 UTF-8 中文
    if hdr_cs in ("iso-8859-1", "latin-1", "latin1") or meta_cs in ("iso-8859-1", "latin-1", "latin1"):
        try:
            decoded_utf8 = raw.decode("utf-8", errors="strict")
            if any("\u4e00" <= ch <= "\u9fff" for ch in decoded_utf8):
                return decoded_utf8
        except Exception:
            pass
    if header_charset:
        encs.append(header_charset)
    if meta_cs:
        encs.append(meta_cs)
    encs.extend(["utf-8", "gb18030", "gbk"])
    for enc in encs:
        try:
            return raw.decode(enc, errors="strict")
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _safe_token(val: str, label: str) -> str:
    s = str(val or "").strip()
    if not s or not re.fullmatch(r"[A-Za-z0-9_-]+", s):
        raise ValueError(f"非法 {label} 参数: {val!r}")
    return s


def parse_rss_items(xml_text: str, base_url: str = "") -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    root = ET.fromstring(xml_text)

    def _resolve_link(raw_href: str) -> str:
        href = str(raw_href or "").strip()
        if not href:
            return ""
        full = urllib.parse.urljoin(base_url, href) if base_url else href
        return full if (urllib.parse.urlparse(full).scheme or "").lower() in ("http", "https") else ""

    def _el_text(el: Optional[ET.Element]) -> str:
        if el is None:
            return ""
        return "".join(el.itertext()).strip()

    # RSS 2.0
    for it in root.findall(".//item"):
        title = (it.findtext("title") or "").strip()
        link = _resolve_link(it.findtext("link") or "")
        pub = (it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
        desc = _el_text(it.find("description"))
        if link or title:
            items.append({"title": html.unescape(title), "url": link, "date": _norm_any_date(pub), "summary": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(desc))).strip()[:400]})
    # Atom（支持带命名空间与无命名空间，优先 rel="alternate"，提取 XHTML 内嵌文本）
    if not items:
        ns = {"a": "http://www.w3.org/2005/Atom"}
        entries = root.findall(".//a:entry", ns)
        if not entries:
            entries = root.findall(".//entry")
        for ent in entries:
            title = _el_text(ent.find("a:title", ns)) or _el_text(ent.find("title"))
            link_els = ent.findall("a:link", ns)
            if not link_els:
                link_els = ent.findall("link")
            link = ""
            for lel in link_els:
                rel = (lel.get("rel") or "").lower()
                href = _resolve_link(lel.get("href") or "")
                if href and rel in ("", "alternate"):
                    link = href
                    break
            if not link:
                for lel in link_els:
                    href = _resolve_link(lel.get("href") or "")
                    if href and (lel.get("rel") or "").lower() != "self":
                        link = href
                        break
            pub = (
                ent.findtext("a:published", namespaces=ns)
                or ent.findtext("published")
                or ent.findtext("a:updated", namespaces=ns)
                or ent.findtext("updated")
                or ""
            ).strip()
            summary = (
                _el_text(ent.find("a:summary", ns))
                or _el_text(ent.find("summary"))
                or _el_text(ent.find("a:content", ns))
                or _el_text(ent.find("content"))
                or ""
            ).strip()
            if link or title:
                items.append({
                    "title": html.unescape(title),
                    "url": link,
                    "date": _norm_any_date(pub),
                    "summary": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(summary))).strip()[:400],
                })
    return items


def _norm_any_date(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", raw)
    if m:
        try:
            from datetime import date as _d
            return _d(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return ""
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(raw.strip()).date().isoformat()
    except Exception:
        pass
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S GMT", "%A, %d %b %Y %H:%M:%S %z"):
        try:
            return datetime.strptime(raw.strip(), fmt).date().isoformat()
        except Exception:
            pass
    return ""


# ------------------------------------------------------------------ SPA 内嵌 JSON 抢救与可选 L1 代理

_NEXT_DATA_RE = re.compile(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', re.I | re.S)
_LD_JSON_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
_INIT_STATE_START_RE = re.compile(r'window\.__INITIAL_STATE__\s*=\s*', re.I)
_MD_LINK_RE = re.compile(r'\[([^\]]{2,140})\]\((https?://[^\s)]+)\)')


def _walk_json_for_links(node: Any, base_url: str, out: List[Dict[str, str]], seen: set, depth: int = 0) -> None:
    if depth > 25:
        return
    if isinstance(node, list):
        for x in node:
            _walk_json_for_links(x, base_url, out, seen, depth + 1)
    elif isinstance(node, dict):
        title = ""
        for tk in ("title", "name", "jobName", "positionName", "headline"):
            v = node.get(tk)
            if isinstance(v, str) and v.strip():
                title = v.strip()
                break
        href = ""
        for uk in ("url", "link", "href", "detailUrl", "applyUrl"):
            v = node.get(uk)
            if isinstance(v, str) and v.strip():
                href = v.strip()
                break
        if title and href:
            low_h = href.lower()
            if not low_h.startswith(("javascript:", "data:", "mailto:", "tel:", "#")):
                full = urllib.parse.urljoin(base_url, href)
                if (urllib.parse.urlparse(full).scheme or "").lower() in ("http", "https") and full not in seen:
                    seen.add(full)
                    out.append({"url": full, "title": title[:160]})
        for v in node.values():
            if isinstance(v, (dict, list)):
                _walk_json_for_links(v, base_url, out, seen, depth + 1)


def extract_embedded_json_links(raw_html: str, base_url: str) -> List[Dict[str, str]]:
    """无需浏览器，从 Next.js __NEXT_DATA__ / JSON-LD / __INITIAL_STATE__ 抢救岗位链接。"""
    out: List[Dict[str, str]] = []
    seen: set = set()
    for rx in (_NEXT_DATA_RE, _LD_JSON_RE):
        for m in rx.finditer(raw_html):
            blob = m.group(1).strip()
            if not blob:
                continue
            try:
                data = json.loads(blob)
            except Exception:
                continue
            _walk_json_for_links(data, base_url, out, seen)
    for m_init in _INIT_STATE_START_RE.finditer(raw_html):
        start_pos = m_init.end()
        if start_pos < len(raw_html) and raw_html[start_pos] == "{":
            try:
                data, _ = json.JSONDecoder().raw_decode(raw_html, start_pos)
            except Exception:
                continue
            _walk_json_for_links(data, base_url, out, seen)
    return out


def _try_public_reader(url: str, weapons_cfg: Dict[str, Any], timeout: int = 8) -> List[Dict[str, str]]:
    """可选 L1 公开渲染代理兜底（默认关闭；仅当显式配置 public_reader_prefix 且 URL 干净时触发）。"""
    t2_cfg = (weapons_cfg.get("tiers") or {}).get("T2") or {}
    prefix = str(t2_cfg.get("public_reader_prefix") or "").strip()
    if not prefix or not url.startswith(("http://", "https://")):
        return []
    if privacy_guard.check_text(url):
        return []
    target = prefix.rstrip("/") + "/" + url
    try:
        raw, cs = http_get_bytes(target, timeout=timeout)
        txt = decode_html(raw, cs)
        out: List[Dict[str, str]] = []
        seen = set()
        for m in _MD_LINK_RE.finditer(txt):
            title, href = m.group(1).strip(), m.group(2).strip()
            if href not in seen:
                seen.add(href)
                out.append({"title": title[:160], "url": href})
        return out
    except Exception:
        return []


# ------------------------------------------------------------------ 防呆闸门与反广告过滤

def detect_incomplete(text: str, detail_count: Optional[int]) -> List[str]:
    hits: List[str] = []
    for sig in INCOMPLETE_SIGNALS:
        if sig in text:
            hits.append(f"信号词「{sig}」")
    for rx in PAGINATION_RES:
        m = rx.search(text)
        if m:
            hits.append(f"分页「{m.group(0)}」")
            break
    best_total: Optional[int] = None
    for rx in DECLARED_TOTAL_RES:
        for m in rx.finditer(text):
            val = int(m.group(1))
            if 0 < val <= 100000 and (best_total is None or val > best_total):
                best_total = val
    if best_total is not None and detail_count is not None and best_total > detail_count:
        hits.append(f"宣称总数 {best_total} > 已抽明细 {detail_count}")
    return hits


def judge_stale(latest_ev_date: Optional[str], watermark_date: Optional[str], threshold_hours: int = 48) -> bool:
    if not latest_ev_date or not watermark_date:
        return False
    try:
        d_ev = datetime.fromisoformat(latest_ev_date[:10])
        d_wm = datetime.fromisoformat(watermark_date[:10])
        return (d_wm - d_ev) > timedelta(hours=threshold_hours)
    except Exception:
        return False


def _extract_summary_fields(text: str) -> Dict[str, str]:
    src = str(text or "")
    major_m = re.search(r"(?:专业要求|要求|专业|学科)[：:\s]*([^\n。；;]{2,80})", src)
    edu_m = re.search(r"(?:学历要求|学历|学位)[：:\s]*([^\n。；;]{2,30})", src)
    cohort_m = re.search(r"(20\d{2}\s*届[^\n，,。；;]{0,10}|应届(?:毕业生|生)?)", src)
    dl_m = re.search(r"(?:截止时间|报名截止|截止日期|截止|截至)[：:\s]*?(20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2})", src)
    loc_m = re.search(r"(?:工作地(?:点)?|地点|城市)[：:\s]*([^\n，,。；;]{2,20})", src)
    dl_val = ""
    if dl_m:
        nums = re.findall(r"\d+", dl_m.group(1))
        if len(nums) >= 3:
            try:
                from datetime import date as _d
                dl_val = _d(int(nums[0]), int(nums[1]), int(nums[2])).isoformat()
            except ValueError:
                dl_val = ""
    edu_val = edu_m.group(1).strip() if edu_m else ""
    if not edu_val:
        em2 = re.search(r"(博士研究生|博士|硕士研究生|硕士|研究生|本科及以上|本科|大专)", src)
        if em2:
            edu_val = em2.group(1)
    major_val = major_m.group(1).strip() if major_m else ""
    if not major_val and re.search(r"\b\d{4,6}\b|专业|法学|计算机|经济|金融|医学|工程|不限", src):
        major_val = src[:80].strip()
    return {
        "major_requirement": major_val,
        "education_requirement": edu_val,
        "cohort_requirement": cohort_m.group(1).strip() if cohort_m else "",
        "deadline": dl_val,
        "location": loc_m.group(1).strip() if loc_m else "",
    }


def ad_filter_hit(title: str, text: str, has_official_url: bool, ad_keywords: List[str]) -> Optional[str]:
    strong_ads = ("保过班", "私信领资料", "评论区扣1", "付费内推", "内部题库", "辅导课")
    combined = f"{title} {text}"
    for kw in strong_ads:
        if kw in combined:
            return kw
    if has_official_url:
        return None
    for kw in ad_keywords or []:
        if kw and kw in combined:
            return kw
    return None


# ------------------------------------------------------------------ 单源探测核心

def _is_attachment_url(url: str) -> bool:
    path = urllib.parse.urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in ATTACH_EXTS)


def _looks_like_recruit_link(item: Dict[str, str]) -> bool:
    t = item.get("title") or ""
    u = item.get("url") or ""
    if _is_attachment_url(u):
        return True
    return any(h in t for h in RECRUIT_TITLE_HINTS)


def _probe_single_source(
    src: Dict[str, Any],
    weapons_cfg: Dict[str, Any],
    data_dir: Path,
    shift: str,
    date_s: str = "",
    known_urls: Optional[set] = None,
) -> Dict[str, Any]:
    date_s = date_s or today_str()
    known_urls = known_urls or set()
    t0 = time.monotonic()
    skey = src["source_key"]
    sname = src["name"]
    platform = src["platform"]
    tier = src["priority_tier"]
    url = src.get("entry_url") or ""
    pref = json.loads(src.get("preferred_weapons_json") or '["T1","T3"]')
    t1_cfg = (weapons_cfg.get("tiers") or {}).get("T1") or {}
    t4_cfg = (weapons_cfg.get("tiers") or {}).get("T4") or {}
    routing_cfg = weapons_cfg.get("routing") or {}
    timeout = int(t1_cfg.get("timeout_sec") or 8)
    max_att_bytes = int(t1_cfg.get("max_attachment_mb") or 20) * 1024 * 1024

    # 1. 白天班坏站降频保护（同时兼容 Python TimeoutError 'timed out' 文案）
    last_err_low = str(src.get("last_error") or "").lower()
    is_timeout_err = any(k in last_err_low for k in ("timeout", "timed out", "time out", "connection reset", "unreachable"))
    if routing_cfg.get("downfreq_bad_network_in_daytime", True) and shift not in ("night", "night00", "backfill"):
        if int(src.get("consecutive_failures") or 0) >= 3 and is_timeout_err:
            return {
                "source_key": skey,
                "source_name": sname,
                "priority_tier": tier,
                "weapon_used": "T1",
                "disposition": "skipped_downfreq",
                "announcements_seen": 0,
                "discovered_links": [],
                "attachment_jobs": [],
                "markers": [],
                "evidence_samples": [],
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "error": "连续网络失败，白天班次自动降频跳过（深夜兜底班复测）",
                "escalate_tier": None,
            }

    # 2. 如果配置连续失败 >= 阈值且优先需要浏览器，白天班直接升阶入队列（深夜/兜底班强制先复测 HTTP）
    esc_thresh = int(routing_cfg.get("consecutive_fail_escalate_threshold") or 2)
    is_retest_shift = shift in ("night", "night00", "backfill")
    if (not is_retest_shift) and int(src.get("consecutive_failures") or 0) >= esc_thresh and "T3" in pref and platform != "rss":
        orig_err = str(src.get("last_error") or "").strip()
        return {
            "source_key": skey,
            "source_name": sname,
            "priority_tier": tier,
            "weapon_used": "T1",
            "disposition": "pending_queue",
            "announcements_seen": 0,
            "discovered_links": [],
            "attachment_jobs": [],
            "markers": [],
            "evidence_samples": [],
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "error": orig_err or f"连续 {src.get('consecutive_failures')} 班低阶失败，按规则直接升阶 T3",
            "escalate_tier": "T3",
            "queue_reason": "consecutive_fail_escalate",
        }

    # 3. 社媒/无 URL 关键词源直接按配置路由
    if not url:
        target_tier = "T4" if (t4_cfg.get("enabled") and "T4" in pref) else "T2"
        return {
            "source_key": skey,
            "source_name": sname,
            "priority_tier": tier,
            "weapon_used": target_tier,
            "disposition": "pending_queue",
            "announcements_seen": 0,
            "discovered_links": [],
            "attachment_jobs": [],
            "markers": [],
            "evidence_samples": [],
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "error": "",
            "escalate_tier": "T4" if target_tier == "T4" else "T3",
            "queue_reason": "search_keyword_or_no_url",
        }

    # 4. 尝试 T1/T2 HTTP 抓取（含 RSS）
    try:
        raw_bytes, hdr_cs = http_get_bytes(url, timeout=timeout)
    except Exception as exc:
        err_s = str(exc)
        esc = "T3" if "T3" in pref else None
        return {
            "source_key": skey,
            "source_name": sname,
            "priority_tier": tier,
            "weapon_used": "T1",
            "disposition": "pending_queue" if esc else "real_error",
            "announcements_seen": 0,
            "discovered_links": [],
            "attachment_jobs": [],
            "markers": [],
            "evidence_samples": [],
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "error": err_s[:220],
            "escalate_tier": esc,
            "queue_reason": f"http_error:{err_s[:80]}",
        }

    text_body = decode_html(raw_bytes, hdr_cs)

    # 4a. RSS 2.0 / Atom（使用词边界根标签检测，避免 <feed-widget> / <feedback-btn> 误判）
    head_sniff = text_body[:1500].lower()
    is_html_doc = "<!doctype html" in head_sniff or "<html" in head_sniff
    looks_like_feed = (not is_html_doc) and bool(re.search(r"<(?:rss|feed)(?:\s|>)", head_sniff))
    if platform == "rss" or looks_like_feed:
        try:
            rss_items = parse_rss_items(text_body, base_url=url)
            ev = [f"{it['date'] or date_s} | {it['title'][:60]}" for it in rss_items[:5]]
            markers: List[str] = []
            latest_d = max((it["date"] for it in rss_items if it.get("date")), default="")
            wm_raw = (src.get("last_success_at") or "")[:10]
            wm = min(wm_raw, date_s) if wm_raw else date_s
            if judge_stale(latest_d, wm, int(routing_cfg.get("stale_watermark_hours") or 48)):
                markers.append(STALE_MARKER)
            return {
                "source_key": skey,
                "source_name": sname,
                "priority_tier": tier,
                "weapon_used": "T2" if "we-mp" in url else "T1",
                "disposition": "ok" if rss_items else "empty",
                "announcements_seen": len(rss_items),
                "discovered_links": rss_items,
                "attachment_jobs": [],
                "markers": markers,
                "evidence_samples": ev,
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "error": "",
                "escalate_tier": "T3" if markers else None,
            }
        except Exception as exc:
            return {
                "source_key": skey,
                "source_name": sname,
                "priority_tier": tier,
                "weapon_used": "T1",
                "disposition": "real_error",
                "announcements_seen": 0,
                "discovered_links": [],
                "attachment_jobs": [],
                "markers": [],
                "evidence_samples": [],
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "error": f"RSS解析失败: {exc}",
                "escalate_tier": None,
            }

    # 4b. HTML 页面解析（内嵌 SPA JSON 抢救 + 全量链接提取 + JS 壳检测 + 完整度信号检测）
    parsed = parse_clean_html(text_body, url)
    clean_text = parsed["text"]
    links = parsed["links"]
    spa_links = extract_embedded_json_links(text_body, url)
    used_weapon = "T1"
    if spa_links:
        seen_u = {lk["url"] for lk in links}
        for slk in spa_links:
            if slk["url"] not in seen_u:
                seen_u.add(slk["url"])
                links.append(slk)
        used_weapon = "T1-SPA-JSON"

    recruit_links = [lk for lk in links if _looks_like_recruit_link(lk)]
    if not recruit_links and links:
        recruit_links = links

    # 检测 JS 壳/WAF/登录墙（剔除 <noscript> 后再检测，避免正常 SSR 页面误判）
    body_no_noscript = re.sub(r"<noscript[^>]*>.*?</noscript>", "", text_body, flags=re.I | re.S)
    has_js_challenge = any(k in body_no_noscript for k in ("__tst_status", "请开启JavaScript", "Please enable JavaScript"))
    if (has_js_challenge and not spa_links) or (len(clean_text) < 120 and len(links) == 0):
        # 可选 T2 L1 公开渲染代理兜底（仅当用户显式配置了 public_reader_prefix 且 URL 无 L3 敏感串时启用）
        reader_links = _try_public_reader(url, weapons_cfg, timeout)
        if reader_links:
            recruit_links = [lk for lk in reader_links if _looks_like_recruit_link(lk)] or reader_links
            used_weapon = "T2-reader"
        else:
            return {
                "source_key": skey,
                "source_name": sname,
                "priority_tier": tier,
                "weapon_used": "T1",
                "disposition": "pending_queue",
                "announcements_seen": 0,
                "discovered_links": [],
                "attachment_jobs": [],
                "markers": [INCOMPLETE_MARKER],
                "evidence_samples": [],
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "error": "疑似 JS 渲染壳或反爬挑战页，自动升阶 T3",
                "escalate_tier": "T3",
                "queue_reason": "js_shell_or_waf",
            }

    # 附件下载与确定性拆表（使用内容哈希支持同 URL 更新重解，保留大小写敏感键防碰撞）
    import hashlib as _hl
    attach_links = [lk for lk in links if _is_attachment_url(lk["url"])]
    att_found = len(attach_links)
    att_parsed = 0
    att_needs_ocr = 0
    att_errors: List[str] = []
    failed_att_urls: set = set()
    extracted_jobs: List[Dict[str, Any]] = []
    att_dir = data_dir / "data" / "attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    hash_file = att_dir / ".att_hashes.json"
    att_hashes: Dict[str, str] = {}
    if hash_file.is_file():
        try:
            att_hashes = json.loads(hash_file.read_text(encoding="utf-8"))
        except Exception:
            att_hashes = {}
    hashes_dirty = False

    for att in attach_links[5:]:
        failed_att_urls.add(att["url"])
    for att in attach_links[:5]:
        att_url = att["url"]
        ext = Path(urllib.parse.urlparse(att_url).path).suffix.lower()
        local_name = f"{make_key('att', att_url, case_sensitive=True)}{ext}"
        local_path = att_dir / local_name
        try:
            att_bytes, _ = http_get_bytes(att_url, timeout=timeout, max_bytes=max_att_bytes)
            digest = _hl.sha256(att_bytes).hexdigest()
            if att_url in known_urls and att_hashes.get(att_url) == digest:
                # 已入库且内容未变化，跳过重复解析避免虚增漏斗
                continue
            local_path.write_bytes(att_bytes)
            ext_res = attach_extract.extract(local_path)
            if ext_res.get("needs_ocr"):
                att_needs_ocr += 1
            if ext_res.get("error"):
                att_errors.append(f"{att_url}: {ext_res['error']}")
                failed_att_urls.add(att_url)
                continue
            att_parsed += 1
            att_hashes[att_url] = digest
            hashes_dirty = True
            rows_jobs = pre_screen.jobs_from_extract(ext_res, default_unit=sname, source_url=att_url)
            for rj in rows_jobs:
                rj["attachment_url"] = att_url
                rj["source_url"] = rj.get("source_url") or url
            extracted_jobs.extend(rows_jobs)
        except Exception as exc:
            att_errors.append(f"{att_url}: {str(exc)[:100]}")
            failed_att_urls.add(att_url)
            continue
    if hashes_dirty:
        try:
            hash_file.write_text(json.dumps(att_hashes, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    markers: List[str] = []
    inc_hits = detect_incomplete(clean_text, len(extracted_jobs) if extracted_jobs else len(recruit_links))
    if inc_hits:
        markers.append(INCOMPLETE_MARKER)

    ev = [f"{date_s} | {lk['title'][:60]}" for lk in recruit_links[:5]]
    return {
        "source_key": skey,
        "source_name": sname,
        "priority_tier": tier,
        "weapon_used": used_weapon,
        "disposition": "ok" if (recruit_links or extracted_jobs) else "empty",
        "announcements_seen": len(recruit_links),
        "discovered_links": recruit_links,
        "failed_att_urls": list(failed_att_urls),
        "attachment_jobs": extracted_jobs,
        "attachments_found": att_found,
        "attachments_parsed": att_parsed,
        "attachments_needs_ocr": att_needs_ocr,
        "markers": markers,
        "evidence_samples": ev,
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "error": "; ".join(att_errors)[:220] if att_errors else "",
        "escalate_tier": "T3" if markers else None,
        "queue_reason": "; ".join(inc_hits) if inc_hits else "",
    }


# ------------------------------------------------------------------ 队列回填与入库公共处理

def _diff_seen_urls(conn: sqlite3.Connection, source_key: str, links: List[Dict[str, str]], today: str) -> List[Dict[str, str]]:
    existing = {
        r["url"]
        for r in conn.execute("SELECT url FROM seen_urls WHERE source_key = ?", (source_key,)).fetchall()
    }
    new_items: List[Dict[str, str]] = []
    for lk in links:
        u = str(lk.get("url") or "").strip()
        if not u or u in existing:
            continue
        existing.add(u)
        conn.execute(
            "INSERT OR IGNORE INTO seen_urls (source_key, url, first_seen_date, title) VALUES (?, ?, ?, ?)",
            (source_key, u, today, str(lk.get("title") or "")[:160]),
        )
        new_items.append(lk)
    return new_items


def _screen_and_store_jobs(
    conn: sqlite3.Connection,
    candidates: List[Dict[str, Any]],
    src: Dict[str, Any],
    profile: Dict[str, Any],
    weapons_cfg: Dict[str, Any],
    *,
    date_s: str = "",
) -> Tuple[int, int, int]:
    """对候选岗位执行反广告 + pre_screen + 入库。返回 (matched_count, inspect_count, unverified_count)。"""
    from datetime import date as _d
    eff_date = date_s or today_str()
    try:
        eff_today = _d.fromisoformat(eff_date[:10])
    except ValueError:
        eff_today = _d.today()

    ad_kws = weapons_cfg.get("ad_filter_keywords") or []
    to_upsert: List[Dict[str, Any]] = []
    matched, inspect_cnt, unverified_cnt = 0, 0, 0

    for cand in candidates:
        title = str(cand.get("title") or "")
        text = str(cand.get("text") or cand.get("summary") or "")
        url = str(cand.get("source_url") or cand.get("url") or "")
        official_domains = (".gov.cn", ".edu.cn", ".org.cn", "iguopin.com", "fenbi.com", "offcn.com", "huatu.com", "ncss.cn", "bankcomm.com", "ccb.com", "icbc.com.cn", "abchina.com.cn", "boc.cn", "psbc.com", "cmbchina.com")
        parsed_host = (urllib.parse.urlparse(url).hostname or "").lower()
        has_official = bool(parsed_host and any(parsed_host.endswith(d) for d in official_domains))
        if ad_filter_hit(title, text, has_official, ad_kws):
            continue

        extract_src = title if (not text or text.strip() == title.strip()) else f"{title}\n{text}"
        extracted_f = _extract_summary_fields(extract_src)
        cand_job = {
            "unit": cand.get("unit") or src["name"],
            "title": title,
            "priority_tier": src["priority_tier"],
            "source_name": src["name"],
            "source_key": src["source_key"],
            "source_url": url or src.get("entry_url") or "",
            "attachment_url": cand.get("attachment_url") or "",
            "first_seen_date": cand.get("first_seen_date") or eff_date,
            "last_seen_date": cand.get("last_seen_date") or eff_date,
            "major_requirement": cand.get("major_requirement") or extracted_f["major_requirement"],
            "education_requirement": cand.get("education_requirement") or extracted_f["education_requirement"],
            "cohort_requirement": cand.get("cohort_requirement") or extracted_f["cohort_requirement"],
            "deadline": cand.get("deadline") or extracted_f["deadline"],
            "location": cand.get("location") or extracted_f["location"],
            "headcount": cand.get("headcount") or "",
            "text": text,
        }
        scr = pre_screen.screen(cand_job, profile, today=eff_today)
        res = scr["result"]
        if res == "pass":
            matched += 1
            status = "待我决策"
        elif res == "inspect":
            inspect_cnt += 1
            status = "待我决策"
        elif res == "unverified":
            unverified_cnt += 1
            status = "待核实"
        else:
            status = "不报考"

        cand_job.update({
            "status": status,
            "verdict": scr["verdict"],
            "inspect_tag": scr["inspect_tag"],
            "decision": "已决策·不报" if res == "veto" else "未决策",
            "apply_status": "未报名",
            "track": scr["track"],
            "contact_phone": scr["contact_phone"],
            "reasons": scr["reasons"],
            "raw_excerpt": text[:280],
        })
        to_upsert.append(cand_job)

    if to_upsert:
        hub_cli.upsert_jobs(conn, to_upsert)
    return matched, inspect_cnt, unverified_cnt


_UNIT_TITLE_PREFIX_RE = re.compile(r"^(?:[【\[]\s*[^】\]]{1,20}\s*[】\]]\s*)+")
_UNIT_TITLE_YEAR_RE = re.compile(r"^(?:关于\s*)?(?:20\d{2}\s*(?:届|年|年度)?\s*)?")
_UNIT_TITLE_STOP_RE = re.compile(
    r"(?:20\d{2}\s*(?:届|年|年度)?|校园招聘|社会招聘|公开招聘|人才招聘|春季招聘|秋季招聘|招聘|招录|校招|社招|笔试|面试|体检|考察|录用|公告|简章|通知|启事)"
)
_UNIT_SUFFIX_RE = re.compile(
    r"(?:集团|有限责任公司|股份有限公司|有限公司|公司|银行|大学|学院|研究院|研究所|医院|中心|法院|检察院|委员会|办公厅|厅|局|办|政府|出版社|报社|协会|基金会|事务所|证券|保险|基金|分行|支行)$"
)


def _extract_unit_from_title(title: str, fallback_unit: str) -> str:
    """从公告标题确定性抽取招聘主体单位名；无把握时回退信息源名称。"""
    t = re.sub(r"\s+", " ", str(title or "")).strip()
    if not t:
        return fallback_unit
    t = _UNIT_TITLE_PREFIX_RE.sub("", t)
    t = _UNIT_TITLE_YEAR_RE.sub("", t)
    m_stop = _UNIT_TITLE_STOP_RE.search(t)
    if not m_stop:
        return fallback_unit
    cand = t[: m_stop.start()].strip(" -—·：:、，,（(《「")
    cand = re.sub(r"\s+", "", cand)
    if 2 <= len(cand) <= 30 and _UNIT_SUFFIX_RE.search(cand):
        return cand
    return fallback_unit


def run_probe(data_dir: Path, shift: str, date_s: str, only_source: str = "") -> Dict[str, Any]:
    date_s = _safe_token(date_s, "date")
    shift = _safe_token(shift, "shift")
    conn = connect_db(data_dir)
    try:
        # 巡检前自动吸收用户离线操作，确保手动停用的信息源、已投单位与决策状态即时生效
        try:
            import co_manage
            co_manage.absorb_inbox(conn, data_dir)
        except Exception:
            pass

        sources_yaml = data_dir / "config" / "sources.yaml"
        if sources_yaml.is_file():
            cfg_sources = load_yaml(sources_yaml).get("sources") or []
            sync_sources_yaml_to_db(conn, cfg_sources)

        profile = pre_screen.load_profile(data_dir=data_dir)
        weapons_cfg = load_yaml(data_dir / "config" / "weapons.yaml")
        t1_cfg = (weapons_cfg.get("tiers") or {}).get("T1") or {}
        t3_cfg = (weapons_cfg.get("tiers") or {}).get("T3") or {}
        max_workers = max(1, min(int(t1_cfg.get("concurrency") or 12), 20))

        sql = "SELECT * FROM sources WHERE active = 1"
        params: List[Any] = []
        if only_source:
            sql += " AND source_key = ?"
            params.append(only_source)
        active_sources = [dict(r) for r in conn.execute(sql, params).fetchall()]

        # 预读每个源的已知 seen_urls，避免重复解析历史旧附件
        known_by_source: Dict[str, set] = {}
        for row_su in conn.execute("SELECT source_key, url FROM seen_urls").fetchall():
            known_by_source.setdefault(row_su["source_key"], set()).add(row_su["url"])

        run_id = f"{date_s}#{shift}#{int(time.time())}"
        results: List[Dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = {
                pool.submit(
                    _probe_single_source, s, weapons_cfg, data_dir, shift, date_s,
                    known_by_source.get(s["source_key"], set()),
                ): s
                for s in active_sources
            }
            for fut in as_completed(futs):
                s_obj = futs[fut]
                try:
                    results.append(fut.result())
                except Exception as exc:
                    results.append({
                        "source_key": s_obj["source_key"],
                        "source_name": s_obj["name"],
                        "priority_tier": s_obj["priority_tier"],
                        "weapon_used": "T1",
                        "disposition": "real_error",
                        "announcements_seen": 0,
                        "discovered_links": [],
                        "attachment_jobs": [],
                        "markers": [],
                        "evidence_samples": [],
                        "elapsed_sec": 0.0,
                        "error": f"单源并发异常: {str(exc)[:180]}",
                        "escalate_tier": None,
                    })

        tier3_queue: List[Dict[str, Any]] = []
        tier4_queue: List[Dict[str, Any]] = []
        total_new_urls = 0
        total_matched = 0
        total_inspect = 0
        ts = now_iso()

        src_map = {s["source_key"]: s for s in active_sources}
        t3_enabled = bool(t3_cfg.get("enabled", True)) and str(t3_cfg.get("mode", "auto")).lower() != "false"
        for res in results:
            skey = res["source_key"]
            src = src_map[skey]
            failed_atts = set(res.get("failed_att_urls") or [])
            links_for_seen = [lk for lk in (res.get("discovered_links") or []) if lk.get("url") not in failed_atts]
            new_links = _diff_seen_urls(conn, skey, links_for_seen, date_s)
            total_new_urls += len(new_links)

            # 合并附件岗位 + 同页非附件新增公告线索（避免同页其他公告被静默丢弃）
            att_jobs = list(res.get("attachment_jobs") or [])
            att_urls_done = {j.get("attachment_url") for j in att_jobs if j.get("attachment_url")}
            candidates: List[Dict[str, Any]] = list(att_jobs)
            for lk in new_links:
                if lk.get("url") not in att_urls_done and not _is_attachment_url(lk.get("url") or ""):
                    lk_title = lk.get("title") or "新招聘公告"
                    candidates.append({
                        "unit": _extract_unit_from_title(lk_title, src["name"]),
                        "title": lk_title,
                        "source_url": lk.get("url") or "",
                        "text": lk.get("summary") or lk_title,
                    })

            matched, inspect_cnt, unverified_cnt = _screen_and_store_jobs(conn, candidates, src, profile, weapons_cfg, date_s=date_s)
            total_matched += matched
            total_inspect += inspect_cnt

            esc = res.get("escalate_tier")
            disposition = res["disposition"]
            if esc == "T3" and t3_enabled:
                tier3_queue.append({
                    "source_key": skey,
                    "source_name": src["name"],
                    "priority_tier": src["priority_tier"],
                    "entry_url": src.get("entry_url") or "",
                    "search_query": src.get("search_query") or "",
                    "markers": res.get("markers") or [],
                    "reason": res.get("queue_reason") or res.get("error") or "",
                    "disposition": None,
                })
                if disposition == "pending_queue":
                    disposition = "real_error"
            elif esc == "T3" and not t3_enabled:
                if disposition == "pending_queue":
                    disposition = "blocked_no_browser"
            elif esc == "T4":
                tier4_queue.append({
                    "source_key": skey,
                    "source_name": src["name"],
                    "priority_tier": src["priority_tier"],
                    "entry_url": src.get("entry_url") or "",
                    "search_query": src.get("search_query") or "",
                    "markers": res.get("markers") or [],
                    "reason": res.get("queue_reason") or "",
                    "disposition": None,
                })
                if disposition == "pending_queue":
                    disposition = "disabled" if not ((weapons_cfg.get("tiers") or {}).get("T4") or {}).get("enabled") else "real_error"

            # 兜底确保写入 crawl_ledger 的 disposition 严格合法
            valid_disps = {
                "ok", "empty", "blocked_login", "blocked_captcha", "blocked_no_browser",
                "device_offline", "disabled", "skipped_downfreq", "real_error",
            }
            if disposition not in valid_disps:
                disposition = "real_error"

            raw_scanned = len(candidates) or res.get("announcements_seen", 0)
            conn.execute(
                """
                INSERT INTO crawl_ledger (
                    run_id, date, shift, source_key, source_name, priority_tier, weapon_used,
                    disposition, announcements_seen, new_urls_count, attachments_found,
                    attachments_parsed, attachments_needs_ocr, raw_postings_scanned,
                    matched_count, inspect_count, unverified_count, markers_json,
                    evidence_samples_json, elapsed_sec, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id, date_s, shift, skey, src["name"], src["priority_tier"], res["weapon_used"],
                    disposition, res.get("announcements_seen", 0), len(new_links),
                    res.get("attachments_found", 0), res.get("attachments_parsed", 0), res.get("attachments_needs_ocr", 0),
                    raw_scanned, matched, inspect_cnt, unverified_cnt,
                    json.dumps(res.get("markers") or [], ensure_ascii=False),
                    json.dumps(res.get("evidence_samples") or [], ensure_ascii=False),
                    res.get("elapsed_sec", 0.0), res.get("error") or "", ts,
                ),
            )

            is_ok = disposition in ("ok", "empty")
            if disposition == "skipped_downfreq":
                consec = int(src.get("consecutive_failures") or 0)
                next_err = str(src.get("last_error") or "")
            else:
                consec = 0 if is_ok else int(src.get("consecutive_failures") or 0) + 1
                next_err = res.get("error") or ("" if is_ok else str(src.get("last_error") or ""))
            ev_text = " ; ".join(res.get("evidence_samples") or [])[:300]
            conn.execute(
                """
                UPDATE sources SET
                    last_attempt_at = ?,
                    last_success_at = CASE WHEN ? THEN ? ELSE last_success_at END,
                    last_status = ?,
                    consecutive_failures = ?,
                    last_evidence = CASE WHEN ? != '' THEN ? ELSE last_evidence END,
                    last_error = ?,
                    updated_at = ?
                WHERE source_key = ?
                """,
                (ts, 1 if is_ok else 0, ts, disposition, consec, ev_text, ev_text, next_err, ts, skey),
            )

        conn.commit()

        qdir = data_dir / "reports" / "queues"
        qdir.mkdir(parents=True, exist_ok=True)
        t3_path = qdir / f"tier3-{date_s}-{shift}.json"
        t4_path = qdir / f"tier4-{date_s}-{shift}.json"
        t3_path.write_text(json.dumps({"date": date_s, "shift": shift, "run_id": run_id, "items": tier3_queue}, ensure_ascii=False, indent=2), encoding="utf-8")
        t4_path.write_text(json.dumps({"date": date_s, "shift": shift, "run_id": run_id, "items": tier4_queue}, ensure_ascii=False, indent=2), encoding="utf-8")

        return {
            "ok": True,
            "run_id": run_id,
            "date": date_s,
            "shift": shift,
            "sources_probed": len(active_sources),
            "new_urls_count": total_new_urls,
            "matched_count": total_matched,
            "inspect_count": total_inspect,
            "tier3_queue_count": len(tier3_queue),
            "tier4_queue_count": len(tier4_queue),
            "tier3_queue_path": str(t3_path),
            "tier4_queue_path": str(t4_path),
        }
    finally:
        conn.close()


def ingest_queue(data_dir: Path, result_file: Path, date_s: str, shift: str) -> Dict[str, Any]:
    """回填 T3/T4 浏览器或人工补抓结果，写回队列终态、账本与岗位表。"""
    date_s = _safe_token(date_s, "date")
    shift = _safe_token(shift, "shift")
    payload = json.loads(result_file.read_text(encoding="utf-8"))
    items = payload.get("items") or []
    conn = connect_db(data_dir)
    try:
        profile = pre_screen.load_profile(data_dir=data_dir)
        weapons_cfg = load_yaml(data_dir / "config" / "weapons.yaml")
        ts = now_iso()
        run_id = payload.get("run_id") or f"{date_s}#{shift}#ingest#{int(time.time())}"

        qdir = data_dir / "reports" / "queues"
        q_files = [qdir / f"tier3-{date_s}-{shift}.json", qdir / f"tier4-{date_s}-{shift}.json"]
        q_stores: List[Tuple[Path, Dict[str, Any]]] = []
        for qf in q_files:
            if qf.is_file():
                try:
                    q_stores.append((qf, json.loads(qf.read_text(encoding="utf-8"))))
                except Exception:
                    continue

        valid_disps = {
            "ok", "empty", "blocked_login", "blocked_captcha", "blocked_no_browser",
            "device_offline", "disabled", "skipped_downfreq", "real_error",
        }
        ingested = 0
        for item in items:
            skey = item["source_key"]
            disp = item.get("disposition") or "real_error"
            if disp not in valid_disps:
                raise ValueError(f"非法 disposition 枚举: {disp!r}")
            weapon = item.get("weapon_used") or "T3"
            src_row = conn.execute("SELECT * FROM sources WHERE source_key = ?", (skey,)).fetchone()
            src = dict(src_row) if src_row else {"source_key": skey, "name": item.get("source_name") or skey, "priority_tier": "top2", "entry_url": ""}

            jobs = item.get("jobs") or []
            links = item.get("links") or []
            new_links = _diff_seen_urls(conn, skey, links, date_s)
            cands = list(jobs)
            if not cands and new_links:
                cands = [{"unit": src["name"], "title": lk.get("title") or "新招聘公告", "source_url": lk.get("url") or "", "text": lk.get("summary") or ""} for lk in new_links]

            matched, inspect_cnt, unverified_cnt = _screen_and_store_jobs(conn, cands, src, profile, weapons_cfg, date_s=date_s)
            ev = item.get("evidence_samples") or [f"{date_s} | {lk.get('title','')[:60]}" for lk in links[:3]]

            # 若本班已有 T1 成功记录且本次仅因无浏览器闭合 marker，保留 ok 健康态不误回退为阻塞
            prev_led = conn.execute(
                "SELECT disposition FROM crawl_ledger WHERE run_id = ? AND source_key = ?",
                (run_id, skey),
            ).fetchone()
            eff_disp = disp
            if prev_led and prev_led["disposition"] == "ok" and disp in ("blocked_no_browser", "disabled"):
                eff_disp = "ok"

            conn.execute(
                """
                INSERT INTO crawl_ledger (
                    run_id, date, shift, source_key, source_name, priority_tier, weapon_used,
                    disposition, announcements_seen, new_urls_count, raw_postings_scanned,
                    matched_count, inspect_count, unverified_count, markers_json,
                    evidence_samples_json, elapsed_sec, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, source_key) DO UPDATE SET
                    weapon_used=excluded.weapon_used,
                    disposition=CASE WHEN crawl_ledger.disposition='ok' AND excluded.disposition IN ('blocked_no_browser','disabled') THEN crawl_ledger.disposition ELSE excluded.disposition END,
                    announcements_seen=MAX(crawl_ledger.announcements_seen, excluded.announcements_seen),
                    new_urls_count=MAX(crawl_ledger.new_urls_count, excluded.new_urls_count),
                    raw_postings_scanned=MAX(crawl_ledger.raw_postings_scanned, excluded.raw_postings_scanned),
                    matched_count=MAX(crawl_ledger.matched_count, excluded.matched_count),
                    inspect_count=MAX(crawl_ledger.inspect_count, excluded.inspect_count),
                    unverified_count=MAX(crawl_ledger.unverified_count, excluded.unverified_count),
                    evidence_samples_json=CASE WHEN excluded.evidence_samples_json NOT IN ('', '[]') THEN excluded.evidence_samples_json ELSE crawl_ledger.evidence_samples_json END,
                    error=excluded.error
                """,
                (
                    run_id, date_s, shift, skey, src["name"], src["priority_tier"], weapon,
                    eff_disp, len(links), len(new_links), len(cands) or len(links),
                    matched, inspect_cnt, unverified_cnt, "[]",
                    json.dumps(ev, ensure_ascii=False), float(item.get("elapsed_sec") or 0.0), item.get("error") or "", ts,
                ),
            )
            if eff_disp in ("ok", "empty"):
                conn.execute("UPDATE sources SET last_success_at = ?, last_status = ?, consecutive_failures = 0, last_error = '', updated_at = ? WHERE source_key = ?", (ts, eff_disp, ts, skey))
            else:
                already_failed_this_run = bool(prev_led and prev_led["disposition"] not in ("ok", "empty"))
                prev_src_err = str((src_row["last_error"] if src_row else "") or "")
                new_err = str(item.get("error") or eff_disp)
                keep_err = prev_src_err if (already_failed_this_run and prev_src_err and any(k in prev_src_err.lower() for k in ("timed out", "timeout", "connection reset"))) else new_err
                if already_failed_this_run:
                    conn.execute("UPDATE sources SET last_status = ?, last_error = ?, updated_at = ? WHERE source_key = ?", (eff_disp, keep_err, ts, skey))
                else:
                    conn.execute("UPDATE sources SET last_status = ?, consecutive_failures = consecutive_failures + 1, last_error = ?, updated_at = ? WHERE source_key = ?", (eff_disp, keep_err, ts, skey))

            # 同步写回队列文件 disposition 以便 verify_shift 校验
            for _, store in q_stores:
                for qit in store.get("items") or []:
                    if qit.get("source_key") == skey:
                        qit["disposition"] = disp
                        qit["error"] = item.get("error") or ""
            ingested += 1

        conn.commit()
        for qf, store in q_stores:
            qf.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "ingested": ingested}
    finally:
        conn.close()


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 四阶自适应侦测引擎")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--shift", default="manual")
    parser.add_argument("--date", default=today_str())
    parser.add_argument("--source", default="")
    parser.add_argument("--ingest-queue", type=Path, default=None)
    args = parser.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    if args.ingest_queue:
        res = ingest_queue(data_dir, args.ingest_queue, args.date, args.shift)
    else:
        res = run_probe(data_dir, args.shift, args.date, only_source=args.source)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
