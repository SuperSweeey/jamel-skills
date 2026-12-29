#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
doctor.py — 环境与四阶武器库可用性自检（跨平台）。

在首次引导或排查故障时运行，清晰告知用户与 Agent：
当前机器/环境已经具备哪些爬取武器、缺少哪些可选增强包、分别如何开启。
"""
from __future__ import annotations

import argparse
import importlib
import json
import platform
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS_DIR, configure_utf8_stdio, load_yaml, resolve_data_dir


def _has_module(name: str) -> bool:
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def diagnose(data_dir: Path | None = None) -> Dict[str, Any]:
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 9)

    optional_mods = {
        "yaml": _has_module("yaml"),
        "openpyxl": _has_module("openpyxl"),
        "docx": _has_module("docx"),
        "pdfplumber": _has_module("pdfplumber"),
        "pypdf": _has_module("pypdf"),
        "playwright": _has_module("playwright"),
        "rapidocr": _has_module("rapidocr") or _has_module("rapidocr_onnxruntime"),
        "crawl4ai": _has_module("crawl4ai"),
        "scrapling": _has_module("scrapling"),
        "markitdown": _has_module("markitdown"),
    }
    has_pdftotext = shutil.which("pdftotext") is not None

    weapons_cfg: Dict[str, Any] = {}
    weapons_err = ""
    if data_dir and (data_dir / "config" / "weapons.yaml").is_file():
        try:
            loaded_w = load_yaml(data_dir / "config" / "weapons.yaml")
            if isinstance(loaded_w, dict):
                weapons_cfg = loaded_w
            else:
                weapons_err = "weapons.yaml 根节点必须为对象"
        except Exception as exc:
            weapons_err = f"weapons.yaml 解析失败: {exc}"

    tiers_node = weapons_cfg.get("tiers") if isinstance(weapons_cfg.get("tiers"), dict) else {}
    t1_cfg = tiers_node.get("T1") if isinstance(tiers_node.get("T1"), dict) else {}
    t2_cfg = tiers_node.get("T2") if isinstance(tiers_node.get("T2"), dict) else {}
    t3_cfg = tiers_node.get("T3") if isinstance(tiers_node.get("T3"), dict) else {}
    t4_cfg = tiers_node.get("T4") if isinstance(tiers_node.get("T4"), dict) else {}

    t1_enabled = bool(t1_cfg.get("enabled", True))
    t2_enabled = bool(t2_cfg.get("enabled", True))
    t3_enabled = bool(t3_cfg.get("enabled", True)) and str(t3_cfg.get("mode", "auto")).lower() != "false"

    pdf_ready = optional_mods["pdfplumber"] or optional_mods["pypdf"] or has_pdftotext

    tiers_report: List[Dict[str, Any]] = [
        {
            "tier": "T1",
            "name": "纯程序直连 + RSS + 确定性附件拆表",
            "ready": py_ok and t1_enabled,
            "configured_enabled": t1_enabled,
            "mode": (
                "开箱即用（Python 标准库 12 线程并发 + xlsx/docx 零依赖拆表）"
                if t1_enabled else "已在 weapons.yaml 中停用"
            ),
            "enhancements": (
                []
                if pdf_ready
                else ["未检测到 PDF 解析器，建议可选安装 `pip install pdfplumber` 以支持招聘公告 PDF 附件自动解析"]
            ),
        },
        {
            "tier": "T2",
            "name": "开源订阅器 / 搜索引擎 / 免登录高鲜度源",
            "ready": t2_enabled,
            "configured_enabled": t2_enabled,
            "mode": (
                "可用（支持 RSS 2.0/Atom 与搜索引擎反查）"
                if t2_enabled else "已在 weapons.yaml 中停用"
            ),
            "enhancements": [
                f"we-mp-rss（公众号转 RSS）: {'已配置 ' + str(t2_cfg.get('we_mp_rss_base_url')) if t2_cfg.get('we_mp_rss_base_url') else '未配置（可在 weapons.yaml 填入本地服务地址）'}",
                f"XHS-Downloader（小红书免登录正文）: {'已配置' if t2_cfg.get('xhs_downloader_path') else '未配置（可选，无配置时按线索处理）'}",
            ],
        },
        {
            "tier": "T3",
            "name": "无头浏览器 / Agent 浏览器渲染",
            "ready": t3_enabled,
            "configured_enabled": t3_enabled,
            "mode": (
                "已在 weapons.yaml 中停用（T3.enabled=false 或 T3.mode='false'）"
                if not t3_enabled
                else (
                    "宿主 Agent 内置浏览器 / MCP 优先；本地 Playwright 已就绪（可执行 tier3_playwright.py）"
                    if optional_mods["playwright"]
                    else "依赖宿主 Agent 的内置浏览器工具或 Playwright MCP（本地 Python playwright 未安装，纯 CLI 定时若需 T3 可选装 `pip install playwright && playwright install chromium`）"
                )
            ),
            "enhancements": [],
        },
        {
            "tier": "T4",
            "name": "本机已登录浏览器（强登录墙 / 社媒站内最新搜词）",
            "ready": bool(t4_cfg.get("enabled")),
            "mode": "已授权启用（须严守不落地下载与用完关标签红线）" if t4_cfg.get("enabled") else "默认关闭（隐私安全保护；需要时可由用户授权开启）",
            "enhancements": [],
        },
    ]

    recommended_github_downloads: List[Dict[str, str]] = []
    cat_path = ASSETS_DIR / "github_tools_catalog.json"
    if cat_path.is_file():
        cat_tools = {t["id"]: t for t in json.loads(cat_path.read_text(encoding="utf-8")).get("tools") or []}
        if not pdf_ready and "pdfplumber" in cat_tools:
            recommended_github_downloads.append({"id": "pdfplumber", "name": cat_tools["pdfplumber"]["name"], "url": cat_tools["pdfplumber"]["url"], "install": cat_tools["pdfplumber"]["install_cmds"][0], "why": "补齐 PDF 招聘岗位表解析"})
        if not optional_mods["rapidocr"] and "rapidocr" in cat_tools:
            recommended_github_downloads.append({"id": "rapidocr", "name": cat_tools["rapidocr"]["name"], "url": cat_tools["rapidocr"]["url"], "install": cat_tools["rapidocr"]["install_cmds"][0], "why": "识别扫描版 PDF 与小红书/抖音招聘长图"})
        if not optional_mods["playwright"] and "playwright_python" in cat_tools:
            recommended_github_downloads.append({"id": "playwright_python", "name": cat_tools["playwright_python"]["name"], "url": cat_tools["playwright_python"]["url"], "install": cat_tools["playwright_python"]["install_cmds"][0], "why": "无内置浏览器时自动消费 T3 JS 渲染队列"})
        if not t2_cfg.get("we_mp_rss_base_url") and "we_mp_rss" in cat_tools:
            recommended_github_downloads.append({"id": "we_mp_rss", "name": cat_tools["we_mp_rss"]["name"], "url": cat_tools["we_mp_rss"]["url"], "install": cat_tools["we_mp_rss"]["install_cmds"][0], "why": "自托管微信公众号转标准 RSS 2.0"})

    return {
        "ok": py_ok,
        "python_version": py_ver,
        "os": platform.system(),
        "os_release": platform.release(),
        "data_dir": str(data_dir) if data_dir else None,
        "initialized": bool(data_dir and (data_dir / "config" / "profile.yaml").is_file()),
        "optional_modules": optional_mods,
        "pdftotext": has_pdftotext,
        "pdf_ready": pdf_ready,
        "browserless_fallbacks": [
            "T1-SPA-JSON（无需浏览器直接抢救 Next.js __NEXT_DATA__ / JSON-LD）",
            "零依赖 .xlsx / .docx 拆表与确定性 pre_screen",
            "human_relay.py（无浏览器队列安全闭合 + 贴入正文/附件一键入库 + 看板接力清单）",
        ],
        "recommended_github_downloads": recommended_github_downloads,
        "recommended_mode": "Mode A (如宿主带浏览器) / Mode B (无浏览器时自动切 T1-SPA + WebSearch + human_relay)",
        "warnings": [weapons_err] if weapons_err else [],
        "tiers": tiers_report,
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 环境与武器库能力自检")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    ddir = resolve_data_dir(args.data_dir) if args.data_dir else resolve_data_dir()
    report = diagnose(ddir)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    print("=" * 60)
    print(f"Job Radar 环境体检 | Python {report['python_version']} | OS: {report['os']}")
    print(f"数据目录: {report['data_dir']} ({'已初始化' if report['initialized'] else '未初始化'})")
    for w in report.get("warnings") or []:
        print(f"[警告] {w}")
    print("-" * 60)
    for t in report["tiers"]:
        flag = "[就绪]" if t["ready"] else "[关闭/可选]"
        print(f"{t['tier']} {flag} {t['name']}")
        print(f"   说明: {t['mode']}")
        for e in t["enhancements"]:
            print(f"   提示: {e}")
    if report["recommended_github_downloads"]:
        print("-" * 60)
        print("如缺少工具，可从 GitHub 官方仓库自行下载安装（详情见 references/github-tools-catalog.md）：")
        for g in report["recommended_github_downloads"]:
            print(f"  * {g['name']} ({g['url']})")
            print(f"    用途: {g['why']} | 安装: {g['install']}")
        print("  运行 `python scripts/bootstrap_tools.py --list` 查看全部 16 款核验工具与一键套装。")
    print("=" * 60)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
