#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
common.py — Job Radar 公共基础设施（零外部依赖，跨 Windows/macOS/Linux）。

提供：
- UTF-8 控制台输出强制初始化（防 Windows GBK 乱码报错）
- Skill 根目录与用户数据目录（JOB_RADAR_HOME / --data-dir）路径解析
- 零依赖 YAML 读写（优先 PyYAML，缺失时自动启用完整纯 Python 兜底解析/序列化器）
- SQLite 8 表初始化、连接管理（WAL + 外键）、Schema 契约校验
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
SCHEMA_PATH = ASSETS_DIR / "schema_registry.json"
STARTER_PACKS_DIR = ASSETS_DIR / "starter-packs"
TEMPLATES_DIR = ASSETS_DIR / "templates"

TZ_SHANGHAI = timezone(timedelta(hours=8))


def configure_utf8_stdio() -> None:
    """在 Windows 等非 UTF-8 默认控制台下强制切换标准流为 UTF-8。"""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def now_iso() -> str:
    return datetime.now(TZ_SHANGHAI).replace(microsecond=0).isoformat()


def today_str() -> str:
    return datetime.now(TZ_SHANGHAI).date().isoformat()


def resolve_data_dir(explicit: Optional[str | Path] = None) -> Path:
    """解析用户数据目录：显式参数 > 环境变量 JOB_RADAR_HOME > ./job-radar-data。"""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_val = os.environ.get("JOB_RADAR_HOME", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (Path.cwd() / "job-radar-data").resolve()


def load_schema_registry() -> Dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def compute_schema_hash() -> str:
    raw = SCHEMA_PATH.read_bytes()
    return hashlib.sha256(raw).hexdigest()


def make_key(prefix: str, *parts: str, case_sensitive: bool = False) -> str:
    raw = "|".join(p.strip() if case_sensitive else p.strip().lower() for p in parts if p is not None)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


# ------------------------------------------------------------------ 零依赖 YAML 解析与序列化

def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _split_inline_items(inner: str) -> List[str]:
    items: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
def _is_closed_single_quoted(s: str) -> bool:
    """判断单引号 YAML 字符串是否在同一行完整闭合（正确处理 '' 与空串 ''）。"""
    if len(s) < 2 or not s.startswith("'"):
        return False
    i = 1
    n = len(s)
    while i < n:
        if s[i] == "'":
            if i + 1 < n and s[i + 1] == "'":
                i += 2
                continue
            return i == n - 1
        i += 1
    return False


def _split_inline_items(inner: str) -> List[str]:
    items: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif not in_single and not in_double and ch in "[{":
            depth += 1
            buf.append(ch)
        elif not in_single and not in_double and ch in "]}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and not in_single and not in_double and depth == 0:
            token = "".join(buf).strip()
            if token:
                items.append(token)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _parse_scalar(val: str) -> Any:
    s = val.strip()
    if not s:
        return ""
    if s in ("null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if s == "[]":
        return []
    if s == "{}":
        return {}
    if (s.startswith("[") and not s.endswith("]")) or (s.startswith("{") and not s.endswith("}")):
        raise ValueError(f"YAML 语法错误：未闭合的流式容器 {s!r}")
    if s.startswith("[") and s.endswith("]"):
        return [_parse_scalar(x) for x in _split_inline_items(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        out: Dict[str, Any] = {}
        for pair in _split_inline_items(s[1:-1]):
            if ":" not in pair:
                raise ValueError(f"YAML 语法错误：非法映射项 {pair!r}")
            k, v = pair.split(":", 1)
            out[str(_parse_scalar(k.strip()))] = _parse_scalar(v.strip())
        return out
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        inner = s[1:-1]
        if s.startswith('"'):
            out_chars: List[str] = []
            i = 0
            while i < len(inner):
                ch = inner[i]
                if ch == "\\" and i + 1 < len(inner):
                    nxt = inner[i + 1]
                    if nxt == "n":
                        out_chars.append("\n")
                    elif nxt == "r":
                        out_chars.append("\r")
                    elif nxt == "t":
                        out_chars.append("\t")
                    elif nxt == '"':
                        out_chars.append('"')
                    elif nxt == "\\":
                        out_chars.append("\\")
                    else:
                        out_chars.append(nxt)
                    i += 2
                    continue
                out_chars.append(ch)
                i += 1
            return "".join(out_chars)
        else:
            return inner.replace("''", "'")
    if re.fullmatch(r"-?\d+", s):
        try:
            return int(s)
        except ValueError:
            return s
    if re.fullmatch(r"-?\d+\.\d+", s):
        try:
            return float(s)
        except ValueError:
            return s
    return s


def _split_kv(text: str) -> Optional[Tuple[str, str]]:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1].isspace():
                key = text[:idx].strip()
                if (key.startswith('"') and key.endswith('"')) or (key.startswith("'") and key.endswith("'")):
                    key = str(_parse_scalar(key))
                return key, text[idx + 1 :].strip()
    return None


def _parse_yaml_block(lines: List[Tuple[int, str]], idx: int, indent: int) -> Tuple[Any, int]:
    if idx >= len(lines):
        return {}, idx
    cur_indent, cur_text = lines[idx]
    if cur_text.startswith("- ") or cur_text == "-":
        arr: List[Any] = []
        while idx < len(lines):
            li, lt = lines[idx]
            if li < indent or (li == indent and not (lt.startswith("- ") or lt == "-")):
                break
            if li > indent:
                break
            after = lt[1:].strip()
            if not after:
                idx += 1
                if idx < len(lines) and lines[idx][0] > li:
                    val, idx = _parse_yaml_block(lines, idx, lines[idx][0])
                    arr.append(val)
                else:
                    arr.append(None)
                continue
            kv = _split_kv(after)
            if kv is not None:
                k, v = kv
                item: Dict[str, Any] = {}
                child_indent = li + 2
                if v == "":
                    idx += 1
                    if idx < len(lines) and lines[idx][0] > child_indent:
                        item[k], idx = _parse_yaml_block(lines, idx, lines[idx][0])
                    elif idx < len(lines) and lines[idx][0] == child_indent and lines[idx][1].startswith("-"):
                        item[k], idx = _parse_yaml_block(lines, idx, child_indent)
                    else:
                        item[k] = {}
                else:
                    item[k] = _parse_scalar(v)
                    idx += 1
                if idx < len(lines) and lines[idx][0] >= child_indent and not (
                    lines[idx][0] == li and (lines[idx][1].startswith("- ") or lines[idx][1] == "-")
                ):
                    extra, idx = _parse_yaml_block(lines, idx, lines[idx][0])
                    if isinstance(extra, dict):
                        item.update(extra)
                arr.append(item)
            else:
                arr.append(_parse_scalar(after))
                idx += 1
        return arr, idx

    obj: Dict[str, Any] = {}
    while idx < len(lines):
        li, lt = lines[idx]
        if li < indent:
            break
        if li > indent:
            break
        if lt.startswith("- ") or lt == "-":
            break
        kv = _split_kv(lt)
        if kv is None:
            raise ValueError(f"YAML 语法错误：无法解析的行 {lt!r}")
        k, v = kv
        if not str(k).strip():
            raise ValueError(f"YAML 语法错误：映射键名不能为空（行 {lt!r}）")
        if v == "":
            idx += 1
            if idx < len(lines) and (
                lines[idx][0] > li
                or (lines[idx][0] == li and (lines[idx][1].startswith("- ") or lines[idx][1] == "-"))
            ):
                obj[k], idx = _parse_yaml_block(lines, idx, lines[idx][0])
            else:
                obj[k] = None
        else:
            if v in ("|", "|-", ">", ">-"):
                idx += 1
                block_lines: List[str] = []
                block_indent = None
                while idx < len(lines) and lines[idx][0] > li:
                    bli, blt = lines[idx]
                    if block_indent is None:
                        block_indent = bli
                    block_lines.append((" " * max(0, bli - block_indent)) + blt)
                    idx += 1
                sep = "\n" if v.startswith("|") else " "
                text_out = sep.join(block_lines)
                if not v.endswith("-") and block_lines:
                    text_out += "\n"
                obj[k] = text_out
            elif v.startswith("'") and not _is_closed_single_quoted(v):
                # 处理 PyYAML 输出的跨行单引号字符串
                parts_ml = [v]
                idx += 1
                while idx < len(lines):
                    _, nxt_t = lines[idx]
                    parts_ml.append(nxt_t)
                    idx += 1
                    candidate = " ".join(parts_ml)
                    if _is_closed_single_quoted(candidate):
                        break
                obj[k] = _parse_scalar(" ".join(parts_ml))
            else:
                obj[k] = _parse_scalar(v)
                idx += 1
    return obj, idx


def loads_yaml_fallback(text: str) -> Any:
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return json.loads(stripped)
        except Exception:
            pass
    cleaned: List[Tuple[int, str]] = []
    for raw_line in text.splitlines():
        no_comment = _strip_yaml_comment(raw_line)
        if not no_comment.strip():
            continue
        leading = no_comment[: len(no_comment) - len(no_comment.lstrip(" \t"))]
        if "\t" in leading:
            raise ValueError(f"YAML 语法错误：缩进不能使用 Tab（行 {raw_line.strip()!r}）")
        indent = len(leading)
        cleaned.append((indent, no_comment.strip()))
    if not cleaned:
        return {}
    data, _ = _parse_yaml_block(cleaned, 0, cleaned[0][0])
    return data


def _format_scalar_yaml(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    s = str(val)
    needs_quote = (
        s == ""
        or s != s.strip()
        or s.startswith("-")
        or any(ch in s for ch in (":", "#", "{", "}", "[", "]", "\n", "\r", "\t", '"', "'", ","))
        or s.lower() in ("true", "false", "null", "yes", "no", "~")
        or re.fullmatch(r"-?\d+(\.\d+)?", s) is not None
    )
    if needs_quote:
        escaped = (
            s.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\r", "\\r")
            .replace("\n", "\\n")
            .replace("\t", "\\t")
        )
        return f'"{escaped}"'
    return s


def dumps_yaml_fallback(data: Any, indent: int = 0) -> str:
    pad = " " * indent
    if isinstance(data, dict):
        if not data:
            return "{}"
        lines: List[str] = []
        for k, v in data.items():
            key_s = _format_scalar_yaml(str(k))
            if isinstance(v, dict):
                if v:
                    lines.append(f"{pad}{key_s}:")
                    lines.append(dumps_yaml_fallback(v, indent + 2))
                else:
                    lines.append(f"{pad}{key_s}: {{}}")
            elif isinstance(v, list):
                if not v:
                    lines.append(f"{pad}{key_s}: []")
                elif all(not isinstance(x, (dict, list)) for x in v) and len(v) <= 6 and sum(len(str(x)) for x in v) < 60:
                    inline = ", ".join(_format_scalar_yaml(x) for x in v)
                    lines.append(f"{pad}{key_s}: [{inline}]")
                else:
                    lines.append(f"{pad}{key_s}:")
                    lines.append(dumps_yaml_fallback(v, indent + 2))
            else:
                lines.append(f"{pad}{key_s}: {_format_scalar_yaml(v)}")
        return "\n".join(lines)
    if isinstance(data, list):
        if not data:
            return "[]"
        lines = []
        for item in data:
            if isinstance(item, dict) and item:
                first = True
                for k, v in item.items():
                    key_s = _format_scalar_yaml(str(k))
                    prefix = f"{pad}- " if first else f"{pad}  "
                    first = False
                    if isinstance(v, dict):
                        if v:
                            lines.append(f"{prefix}{key_s}:")
                            lines.append(dumps_yaml_fallback(v, indent + 4))
                        else:
                            lines.append(f"{prefix}{key_s}: {{}}")
                    elif isinstance(v, list):
                        if not v:
                            lines.append(f"{prefix}{key_s}: []")
                        elif all(not isinstance(x, (dict, list)) for x in v):
                            inline = ", ".join(_format_scalar_yaml(x) for x in v)
                            lines.append(f"{prefix}{key_s}: [{inline}]")
                        else:
                            lines.append(f"{prefix}{key_s}:")
                            lines.append(dumps_yaml_fallback(v, indent + 4))
                    else:
                        lines.append(f"{prefix}{key_s}: {_format_scalar_yaml(v)}")
            elif isinstance(item, list):
                if not item:
                    lines.append(f"{pad}- []")
                elif all(not isinstance(x, (dict, list)) for x in item):
                    inline = ", ".join(_format_scalar_yaml(x) for x in item)
                    lines.append(f"{pad}- [{inline}]")
                else:
                    lines.append(f"{pad}-")
                    lines.append(dumps_yaml_fallback(item, indent + 2))
            elif isinstance(item, dict):
                lines.append(f"{pad}- {{}}")
            else:
                lines.append(f"{pad}- {_format_scalar_yaml(item)}")
        return "\n".join(lines)
    return f"{pad}{_format_scalar_yaml(data)}"


def load_yaml(path: Path, force_fallback: bool = False) -> Any:
    text = path.read_text(encoding="utf-8")
    if not force_fallback:
        try:
            import yaml  # type: ignore
            loaded = yaml.safe_load(text)
            return {} if loaded is None else loaded
        except ImportError:
            pass
    return loads_yaml_fallback(text)


def save_yaml(path: Path, data: Any, header_comment: str = "", force_fallback: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = ""
    if not force_fallback:
        try:
            import yaml  # type: ignore
            body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False)
        except ImportError:
            body = ""
    if not body:
        body = dumps_yaml_fallback(data) + "\n"
    if header_comment:
        body = header_comment.rstrip() + "\n\n" + body
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------ SQLite 便携中枢

DDL_SQL = """
CREATE TABLE IF NOT EXISTS sources (
    source_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT NOT NULL,
    source_type TEXT NOT NULL,
    priority_tier TEXT NOT NULL DEFAULT 'top2',
    entry_url TEXT DEFAULT '',
    search_query TEXT DEFAULT '',
    preferred_weapons_json TEXT NOT NULL DEFAULT '["T1","T3"]',
    active INTEGER NOT NULL DEFAULT 1,
    last_attempt_at TEXT DEFAULT '',
    last_success_at TEXT DEFAULT '',
    last_status TEXT DEFAULT '',
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_evidence TEXT DEFAULT '',
    last_error TEXT DEFAULT '',
    note TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    job_key TEXT PRIMARY KEY,
    unit TEXT NOT NULL,
    title TEXT NOT NULL,
    source_key TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT DEFAULT '',
    attachment_url TEXT DEFAULT '',
    first_seen_date TEXT NOT NULL,
    last_seen_date TEXT NOT NULL,
    deadline TEXT DEFAULT '',
    status TEXT NOT NULL,
    verdict TEXT NOT NULL,
    inspect_tag TEXT DEFAULT '',
    decision TEXT NOT NULL,
    apply_status TEXT NOT NULL,
    track TEXT NOT NULL,
    priority_tier TEXT NOT NULL DEFAULT 'top2',
    major_requirement TEXT DEFAULT '',
    education_requirement TEXT DEFAULT '',
    cohort_requirement TEXT DEFAULT '',
    location TEXT DEFAULT '',
    headcount TEXT DEFAULT '',
    contact_phone TEXT DEFAULT '',
    reasons_json TEXT NOT NULL DEFAULT '[]',
    raw_excerpt TEXT DEFAULT '',
    note TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_key TEXT NOT NULL,
    from_status TEXT DEFAULT '',
    to_status TEXT NOT NULL,
    decision TEXT DEFAULT '',
    changed_at TEXT NOT NULL,
    note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS applied_units (
    unit_key TEXT PRIMARY KEY,
    unit_name TEXT NOT NULL UNIQUE,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    applied_at TEXT DEFAULT '',
    latest_progress TEXT DEFAULT '',
    note TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS crawl_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    date TEXT NOT NULL,
    shift TEXT NOT NULL,
    source_key TEXT NOT NULL,
    source_name TEXT NOT NULL,
    priority_tier TEXT NOT NULL,
    weapon_used TEXT NOT NULL,
    disposition TEXT NOT NULL,
    announcements_seen INTEGER NOT NULL DEFAULT 0,
    new_urls_count INTEGER NOT NULL DEFAULT 0,
    attachments_found INTEGER NOT NULL DEFAULT 0,
    attachments_parsed INTEGER NOT NULL DEFAULT 0,
    attachments_needs_ocr INTEGER NOT NULL DEFAULT 0,
    raw_postings_scanned INTEGER NOT NULL DEFAULT 0,
    matched_count INTEGER NOT NULL DEFAULT 0,
    inspect_count INTEGER NOT NULL DEFAULT 0,
    unverified_count INTEGER NOT NULL DEFAULT 0,
    markers_json TEXT NOT NULL DEFAULT '[]',
    evidence_samples_json TEXT NOT NULL DEFAULT '[]',
    elapsed_sec REAL NOT NULL DEFAULT 0.0,
    error TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(run_id, source_key)
);

CREATE TABLE IF NOT EXISTS shift_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    shift TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    verify_passed INTEGER NOT NULL DEFAULT 0,
    markdown_path TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(date, shift)
);

CREATE TABLE IF NOT EXISTS seen_urls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL,
    url TEXT NOT NULL,
    first_seen_date TEXT NOT NULL,
    title TEXT DEFAULT '',
    UNIQUE(source_key, url)
);

CREATE TABLE IF NOT EXISTS todos_deadlines (
    todo_key TEXT PRIMARY KEY,
    job_key TEXT DEFAULT '',
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    due_at TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT '待处理',
    note TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_verdict ON jobs(verdict);
CREATE INDEX IF NOT EXISTS idx_jobs_deadline ON jobs(deadline);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source_key);
CREATE INDEX IF NOT EXISTS idx_jobs_seen ON jobs(first_seen_date DESC);
CREATE INDEX IF NOT EXISTS idx_ledger_date_shift ON crawl_ledger(date, shift);
CREATE INDEX IF NOT EXISTS idx_seen_source ON seen_urls(source_key);
"""


def db_path_for(data_dir: Path) -> Path:
    return data_dir / "data" / "job_hub.db"


def connect_db(data_dir: Path) -> sqlite3.Connection:
    db_path = db_path_for(data_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(DDL_SQL)
    return conn


def sync_sources_yaml_to_db(conn: sqlite3.Connection, sources_list: List[Dict[str, Any]]) -> int:
    """将 sources.yaml 中的定义幂等合并到 SQLite sources 表（保留运行时健康字段）。"""
    ts = now_iso()
    count = 0
    for src in sources_list:
        if not isinstance(src, dict) or not src.get("name"):
            continue
        url = str(src.get("entry_url") or "")
        query = str(src.get("search_query") or "")
        skey = str(src.get("source_key") or make_key("src", str(src["name"]), url or query))
        platform = str(src.get("platform") or "website")
        stype = str(src.get("source_type") or "official_site")
        tier = str(src.get("priority_tier") or "top2")
        weapons = src.get("preferred_weapons") or ["T1", "T3"]
        active = 1 if src.get("active", True) else 0
        note = str(src.get("note") or "")
        conn.execute(
            """
            INSERT INTO sources (
                source_key, name, platform, source_type, priority_tier,
                entry_url, search_query, preferred_weapons_json, active, note, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_key) DO UPDATE SET
                name=excluded.name,
                platform=excluded.platform,
                source_type=excluded.source_type,
                priority_tier=excluded.priority_tier,
                entry_url=excluded.entry_url,
                search_query=excluded.search_query,
                preferred_weapons_json=excluded.preferred_weapons_json,
                active=excluded.active,
                note=CASE WHEN excluded.note != '' THEN excluded.note ELSE sources.note END,
                updated_at=excluded.updated_at
            """,
            (skey, str(src["name"]), platform, stype, tier, url, query,
             json.dumps(weapons, ensure_ascii=False), active, note, ts),
        )
        count += 1
    conn.commit()
    return count


def export_db_sources_to_yaml(conn: sqlite3.Connection, sources_yaml_path: Path) -> None:
    rows = conn.execute(
        "SELECT source_key, name, platform, source_type, priority_tier, entry_url, search_query, preferred_weapons_json, active, note FROM sources ORDER BY priority_tier, source_key"
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "source_key": r["source_key"],
            "name": r["name"],
            "platform": r["platform"],
            "source_type": r["source_type"],
            "priority_tier": r["priority_tier"],
            "entry_url": r["entry_url"] or "",
            "search_query": r["search_query"] or "",
            "preferred_weapons": json.loads(r["preferred_weapons_json"] or '["T1","T3"]'),
            "active": bool(r["active"]),
            "note": r["note"] or "",
        })
    save_yaml(
        sources_yaml_path,
        {"sources": out},
        header_comment="# Job Radar 信息源配置（与 data/job_hub.db 保持双向同步）",
    )


def validate_job_enums(job: Dict[str, Any], registry: Optional[Dict[str, Any]] = None) -> List[str]:
    reg = registry or load_schema_registry()
    enums = reg.get("enums", {})
    errors: List[str] = []
    for field in ("status", "verdict", "decision", "apply_status", "track", "priority_tier"):
        enum_key = f"jobs.{field}"
        allowed = enums.get(enum_key, [])
        val = job.get(field)
        if val not in allowed:
            errors.append(f"{enum_key}={val!r} 不在闭合枚举 {allowed} 内")
    return errors
