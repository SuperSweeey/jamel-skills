#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
privacy_guard.py — 出站隐私巡检哨兵（L3 极密拦截）。

用途：
  1. 扫描配置目录、日志、文档或导出的文本，检出 L3 极密信息：
     18 位身份证号（GB 11643 校验码＋合法生日双校验）、11 位大陆手机号、
     个人邮箱、银行卡号（Luhn 校验）、常见 API Key/Token/Secret、私钥头、Cookie 片段、明文密码赋值。
  2. 在 Webhook 外发或向第三方输出文本前调用 check_text()，命中即拒绝发送。

用法：
  python privacy_guard.py scan [--data-dir DATA_DIR] [--json] [path ...]
  python privacy_guard.py check-stdin
退出码：0=干净；2=检出 L3 敏感信息；1=用法/IO 错误。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Iterable, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import configure_utf8_stdio, resolve_data_dir

_ID_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
_ID_CK = "10X98765432"


def _id_checksum_ok(num: str) -> bool:
    if len(num) != 18 or not num[:17].isdigit():
        return False
    s = sum(int(num[i]) * _ID_W[i] for i in range(17))
    return _ID_CK[s % 11] == num[17].upper()


def _id_birth_ok(num: str) -> bool:
    try:
        from datetime import date
        date(int(num[6:10]), int(num[10:12]), int(num[12:14]))
        return 1900 <= int(num[6:10]) <= 2030
    except ValueError:
        return False


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if alt:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0 and len(digits) >= 15


_FULLWIDTH_TRANS = str.maketrans(
    "０１２３４５６７８９Ｘｘ－＋．（）　",
    "0123456789Xx-+.() ",
)
_URL_RE = re.compile(r"https?://[^\s<>'\"）】），,。；;]+")
_ID_RE = re.compile(r"(?<![0-9A-Za-z])(\d{6}[ -]?(?:19|20)\d{2}[ -]?\d{2}[ -]?\d{2}[ -]?\d{3}[\dXx])(?![0-9A-Za-z])")
_MOBILE_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:\(?\+?86\)?[ .-]?)?(1(?:3\d|4[5-9]|5[0-35-9]|6[2567]|7[0-8]|8\d|9[0-35-9])(?:(?:[ .-]?\d{4}){2}|[ .-]\d{3}[ .-]\d{5}))(?![0-9A-Za-z])"
)
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?![A-Za-z0-9._%+-])"
)
_EMAIL_PLACEHOLDERS = {"user@domain.com", "your@email.com", "name@domain.com", "xxx@xxx.com"}
_CARD_RE = re.compile(r"(?<![0-9A-Za-z])(\d{15,19})(?![0-9A-Za-z])")
_CARD_GROUPED_RE = re.compile(r"(?<![0-9A-Za-z])(\d{4}(?:[ -]\d{4,6}){2,3}(?:[ -]\d{1,5})?)(?![0-9A-Za-z])")
_KEY_RES = [
    ("api_key_openai", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{16,}")),
    ("api_key_github", re.compile(r"(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}")),
    ("api_key_gitlab", re.compile(r"glpat-[A-Za-z0-9_-]{20,}")),
    ("api_key_google", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
    ("api_key_slack", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("api_key_aws", re.compile(r"(?<![0-9A-Z])(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])")),
    ("api_key_aliyun", re.compile(r"(?<![0-9A-Za-z])LTAI[0-9A-Za-z]{12,24}(?![0-9A-Za-z])")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("bearer_token", re.compile(r"(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9._\-+/=]{16,}")),
    ("webhook_url", re.compile(r"https?://(?:open\.(?:feishu\.cn|larksuite\.com)/open-apis/bot/v2/hook|oapi\.dingtalk\.com/robot/send|qyapi\.weixin\.qq\.com/cgi-bin/webhook/send|hooks\.slack\.com/services|discord(?:app)?\.com/api/webhooks)/[^\s'\"<>]+")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |ENCRYPTED |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----")),
]
_COOKIE_RE = re.compile(
    r"(?i)['\"]?(?<![A-Za-z0-9_-])(auth_token|access_token|refresh_token|id_token|token|sessdata|sessionid|session_id|phpsessid|jsessionid|webhook_secret|api_secret|app_secret|client_secret|secret_key|secret|api_key|apikey|cookie)(?![A-Za-z0-9_-])['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9_\-%.+/=; ]{8,})"
)
_PASSWORD_RE = re.compile(
    r"(?i)['\"]?(password|passwd|pwd|密码)['\"]?\s*[:=：]\s*(?:'([^'\r\n]{4,})'|\"([^\"\r\n]{4,})\"|([^\s'\",;，]{4,}))"
)
_CODE_EXPR_RE = re.compile(
    r"^(?:os\.getenv|os\.environ\.get|environ\.get|getenv|path\.cwd|[A-Za-z_][A-Za-z0-9_]*\.get|input|args\.|self\.|getpass)",
    re.I,
)
_PLACEHOLDERS = {
    "******", "********", "xxx", "xxxx", "xxxxxx", "******xx",
    "已设置", "未设置", "无", "none", "null", "true", "false",
    "test", "demo", "pass", "example", "placeholder",
}

SCAN_EXTENSIONS = {".md", ".txt", ".json", ".jsonl", ".csv", ".yaml", ".yml", ".py", ".html", ".env", ".log", ".ini", ".conf"}


def _mask(s: str) -> str:
    if len(s) <= 7:
        return s[:2] + "****"
    return s[:3] + "****" + s[-4:]


def _scan_lines(lines: Iterable[str], source: str, allow: Optional[Set[str]] = None) -> List[dict]:
    allow = allow or set()
    hits: List[dict] = []
    seen_hits: Set[tuple] = set()

    def add(line_no: int, kind: str, raw: str) -> None:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if digest in allow:
            return
        masked = _mask(raw)
        dedup_key = (line_no, kind, masked)
        if dedup_key in seen_hits:
            return
        seen_hits.add(dedup_key)
        hits.append({
            "source": source,
            "line": line_no,
            "kind": kind,
            "masked": masked,
            "level": "L3",
        })

    for i, line in enumerate(lines, 1):
        line = line.rstrip("\r\n")
        norm_line = line.translate(_FULLWIDTH_TRANS)
        candidate_lines = [norm_line]
        if "%" in norm_line:
            try:
                unquoted = urllib.parse.unquote(norm_line)
                if unquoted != norm_line:
                    candidate_lines.append(unquoted.translate(_FULLWIDTH_TRANS))
            except Exception:
                pass
        for m in _ID_RE.finditer(norm_line):
            compact_id = re.sub(r"[ -]", "", m.group(1))
            if len(compact_id) == 18 and _id_checksum_ok(compact_id) and _id_birth_ok(compact_id):
                add(i, "id_card", compact_id)
        for cand in candidate_lines:
            for m in _MOBILE_RE.finditer(cand):
                add(i, "mobile", m.group(1))
            for m in _EMAIL_RE.finditer(cand):
                em = m.group(1)
                if "****" not in em and em.lower() not in _EMAIL_PLACEHOLDERS:
                    add(i, "email", em)
        for m in _CARD_GROUPED_RE.finditer(norm_line):
            digits = re.sub(r"[ -]", "", m.group(1))
            if _luhn_ok(digits):
                add(i, "bank_card", m.group(1))
        # 同时检查普通文本与 URL 查询串中的银行卡号，避免 ?card=... 绕过
        for m in _CARD_RE.finditer(norm_line):
            if _luhn_ok(m.group(1)):
                add(i, "bank_card", m.group(1))
        for kind, rx in _KEY_RES:
            for m in rx.finditer(line):
                add(i, kind, m.group(0))
        for m in _COOKIE_RE.finditer(line):
            val = m.group(2).strip()
            vlow = val.lower()
            if (
                val
                and vlow not in _PLACEHOLDERS
                and "****" not in val
                and not val.startswith("<")
                and not _CODE_EXPR_RE.match(val)
                and not vlow.endswith("()")
            ):
                add(i, "cookie_fragment", m.group(0))
        for m in _PASSWORD_RE.finditer(line):
            val = (m.group(2) or m.group(3) or m.group(4) or "").strip()
            vlow = val.lower()
            if len(val) < 6 and not val.isascii():
                continue
            if (
                val
                and vlow not in _PLACEHOLDERS
                and "****" not in val
                and not val.startswith("<")
                and not _CODE_EXPR_RE.match(val)
                and not vlow.endswith("()")
            ):
                add(i, "password_assignment", m.group(0))
    return hits


def scan_text(text: str, source: str = "<text>") -> List[dict]:
    return _scan_lines(text.splitlines(), source)


def scan_file(path: Path | str, source: Optional[str] = None) -> List[dict]:
    p = Path(path)
    with p.open(encoding="utf-8", errors="ignore") as fh:
        return _scan_lines(fh, source or str(p))


def check_text(text: str) -> List[dict]:
    """外发断言入口：返回非空列表表示存在 L3 风险，应拒绝发送。"""
    return scan_text(text, source="<outbound>")


def _iter_files(paths: Iterable[str]) -> Iterable[Path]:
    for p in paths:
        path = Path(p).expanduser()
        if path.is_dir():
            for f in sorted(path.rglob("*")):
                if f.is_file() and f.suffix.lower() in SCAN_EXTENSIONS:
                    if "__pycache__" in f.parts or ".git" in f.parts:
                        continue
                    yield f
        elif path.is_file():
            yield path


def scan_structure_for_l3(obj: object, prefix: str = "") -> List[dict]:
    """递归扫描任意 dict/list 原始叶子字符串（避免 json.dumps 转义绕过）。"""
    hits: List[dict] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            if isinstance(v, str):
                hits.extend(check_text(v))
                compact = re.sub(r"[\r\n]+", "", v)
                if compact != v:
                    hits.extend(check_text(compact))
                hits.extend(check_text(f"{ks}: {v}"))
            else:
                hits.extend(scan_structure_for_l3(v, prefix=ks))
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, str):
                hits.extend(check_text(item))
                compact = re.sub(r"[\r\n]+", "", item)
                if compact != item:
                    hits.extend(check_text(compact))
                if prefix:
                    hits.extend(check_text(f"{prefix}: {item}"))
            else:
                hits.extend(scan_structure_for_l3(item, prefix=prefix))
    elif isinstance(obj, str):
        hits.extend(check_text(obj))
    # 去重
    uniq: List[dict] = []
    seen: Set[tuple] = set()
    for h in hits:
        dk = (h.get("kind"), h.get("masked"))
        if dk not in seen:
            seen.add(dk)
            uniq.append(h)
    return uniq


def main(argv: Optional[List[str]] = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Job Radar 出站隐私巡检哨兵（L3 极密拦截）",
        epilog="退出码：0=干净；2=检出 L3 敏感信息；1=用法/IO 错误。",
    )
    parser.add_argument("--data-dir", type=Path, default=None, help="默认待扫描工作区目录")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="扫描指定文件或目录中的 L3 敏感信息")
    p_scan.add_argument("paths", nargs="*", help="待扫描文件或目录路径（留空则使用 --data-dir）")
    p_scan.add_argument("--data-dir", type=Path, default=None, dest="scan_data_dir", help="待扫描工作区目录")
    p_scan.add_argument("--json", action="store_true", help="输出 JSON 格式结果")

    sub.add_parser("check-stdin", help="从标准输入读取文本并执行 L3 断言")

    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else argv[1:])
    except SystemExit as exc:
        code = int(exc.code) if isinstance(exc.code, int) else 1
        return code

    if args.cmd == "check-stdin":
        hits = _scan_lines(sys.stdin, "<outbound>")
        for h in hits:
            print(f"HIT {h['kind']} {h['masked']}")
        return 2 if hits else 0

    if args.cmd == "scan":
        scan_paths = list(args.paths or [])
        dd = args.scan_data_dir or args.data_dir
        if dd is not None:
            scan_paths.append(str(resolve_data_dir(dd)))
        if not scan_paths:
            print("scan 需要至少一个路径或 --data-dir", file=sys.stderr)
            return 1
        all_hits: List[dict] = []
        n_files = 0
        for f in _iter_files(scan_paths):
            try:
                file_hits = scan_file(f)
            except Exception:
                continue
            n_files += 1
            all_hits.extend(file_hits)
        if args.json:
            print(json.dumps({"files_scanned": n_files, "hits": all_hits}, ensure_ascii=False, indent=1))
        else:
            for h in all_hits:
                print(f"HIT {h['source']}:{h['line']} {h['kind']} {h['masked']}")
            print(f"scanned={n_files} files, hits={len(all_hits)}")
        return 2 if all_hits else 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
