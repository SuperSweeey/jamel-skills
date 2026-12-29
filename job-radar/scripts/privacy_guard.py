#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
privacy_guard.py — 出站隐私巡检哨兵（L3 极密拦截）。

用途：
  1. 扫描配置目录、日志、文档或导出的文本，检出 L3 极密信息：
     18 位身份证号（GB 11643 校验码＋合法生日双校验）、11 位大陆手机号、
     银行卡号（Luhn 校验）、常见 API Key、私钥头、Cookie 片段、明文密码赋值。
  2. 在 Webhook 外发或向第三方输出文本前调用 check_text()，命中即拒绝发送。

用法：
  python privacy_guard.py scan <path> [<path> ...] [--json]
  python privacy_guard.py check-stdin
退出码：0=干净；2=检出 L3 敏感信息；1=用法/IO 错误。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import configure_utf8_stdio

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
    "０１２３４５６７８９Ｘｘ－＋．　",
    "0123456789Xx-+. ",
)
_URL_RE = re.compile(r"https?://[^\s<>'\"）】），,。；;]+")
_ID_RE = re.compile(r"(?<![0-9A-Za-z])(\d{6}[ -]?(?:19|20)\d{2}[ -]?\d{2}[ -]?\d{2}[ -]?\d{3}[\dXx])(?![0-9A-Za-z])")
_MOBILE_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:\+?86[ .-]?)?(1(?:3\d|4[5-9]|5[0-35-9]|6[2567]|7[0-8]|8\d|9[0-35-9])(?:[ .-]?\d{4}){2})(?![0-9A-Za-z])"
)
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
    r"(?i)['\"]?\b(auth_token|sessdata|sessionid|session_id|phpsessid|jsessionid|webhook_secret|api_secret|app_secret|client_secret|cookie)\b['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9_\-%.+/=; ]{8,})"
)
_PASSWORD_RE = re.compile(
    r"(?i)['\"]?(password|passwd|pwd|密码)['\"]?\s*[:=：]\s*(?:'([^'\r\n]{6,})'|\"([^\"\r\n]{6,})\"|([^\s'\",;，]{6,}))"
)
_CODE_EXPR_RE = re.compile(
    r"^(?:os\.getenv|os\.environ\.get|environ\.get|getenv|path\.cwd|[A-Za-z_][A-Za-z0-9_]*\.get|input|args\.|self\.|getpass)",
    re.I,
)
_PLACEHOLDERS = {
    "******", "********", "xxx", "xxxxxx", "******xx",
    "已设置", "未设置", "无", "none", "null", "example", "placeholder",
}

SCAN_EXTENSIONS = {".md", ".txt", ".json", ".jsonl", ".csv", ".yaml", ".yml", ".py", ".html", ".env", ".log", ".ini", ".conf"}


def _mask(s: str) -> str:
    if len(s) <= 7:
        return s[:2] + "****"
    return s[:3] + "****" + s[-4:]


def _scan_lines(lines: Iterable[str], source: str, allow: Optional[Set[str]] = None) -> List[dict]:
    allow = allow or set()
    hits: List[dict] = []

    def add(line_no: int, kind: str, raw: str) -> None:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if digest in allow:
            return
        hits.append({
            "source": source,
            "line": line_no,
            "kind": kind,
            "masked": _mask(raw),
            "level": "L3",
        })

    for i, line in enumerate(lines, 1):
        line = line.rstrip("\r\n")
        norm_line = line.translate(_FULLWIDTH_TRANS)
        for m in _ID_RE.finditer(norm_line):
            compact_id = re.sub(r"[ -]", "", m.group(1))
            if len(compact_id) == 18 and _id_checksum_ok(compact_id) and _id_birth_ok(compact_id):
                add(i, "id_card", compact_id)
        for m in _MOBILE_RE.finditer(norm_line):
            add(i, "mobile", m.group(1))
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
            if val.lower() not in _PLACEHOLDERS and "****" not in val and not val.startswith("<"):
                add(i, "cookie_fragment", m.group(0))
        for m in _PASSWORD_RE.finditer(line):
            val = (m.group(2) or m.group(3) or m.group(4) or "").strip()
            vlow = val.lower()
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


def main(argv: Optional[List[str]] = None) -> int:
    configure_utf8_stdio()
    argv = sys.argv if argv is None else argv
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd = argv[1]
    if cmd == "check-stdin":
        hits = _scan_lines(sys.stdin, "<outbound>")
        for h in hits:
            print(f"HIT {h['kind']} {h['masked']}")
        return 2 if hits else 0
    if cmd == "scan":
        as_json = "--json" in argv
        paths = [a for a in argv[2:] if not a.startswith("--")]
        if not paths:
            print("scan 需要至少一个路径", file=sys.stderr)
            return 1
        all_hits: List[dict] = []
        n_files = 0
        for f in _iter_files(paths):
            try:
                file_hits = scan_file(f)
            except Exception:
                continue
            n_files += 1
            all_hits.extend(file_hits)
        if as_json:
            print(json.dumps({"files_scanned": n_files, "hits": all_hits}, ensure_ascii=False, indent=1))
        else:
            for h in all_hits:
                print(f"HIT {h['source']}:{h['line']} {h['kind']} {h['masked']}")
            print(f"scanned={n_files} files, hits={len(all_hits)}")
        return 2 if all_hits else 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
