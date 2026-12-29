#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bootstrap_tools.py — GitHub 开源武器库清单查询与安全安装引导器。

设计原则：
  - 默认只读预览（--list / --bundle --dry-run），绝不擅自往用户电脑安装任何软件；
  - 仅当用户显式传入 `--install-pip --yes` 时，才对目录中声明的纯 PyPI 工具执行 `python -m pip install`；
  - Docker / npm MCP / Git 仓库类工具统一输出清晰可复制的官方下载安装命令由用户确认执行。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS_DIR, configure_utf8_stdio

CATALOG_PATH = ASSETS_DIR / "github_tools_catalog.json"


def load_catalog() -> Dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def list_tools(category: str = "", tier: str = "") -> Dict[str, Any]:
    cat = load_catalog()
    tools = list(cat.get("tools") or [])
    if category:
        tools = [t for t in tools if t.get("category") == category]
    if tier:
        tools = [t for t in tools if tier.upper() in str(t.get("tier") or "").upper()]
    return {
        "updated": cat.get("updated"),
        "categories": cat.get("categories") or {},
        "bundles": cat.get("bundles") or {},
        "tools": tools,
        "deprecated_warnings": cat.get("deprecated_warnings") or [],
    }


def plan_bundle(target: str) -> Dict[str, Any]:
    cat = load_catalog()
    bundles = cat.get("bundles") or {}
    tools_by_id = {t["id"]: t for t in (cat.get("tools") or [])}

    selected_tools: List[Dict[str, Any]] = []
    bundle_title = target
    if target in bundles:
        b = bundles[target]
        bundle_title = b["title"]
        for tid in b.get("tool_ids") or []:
            if tid in tools_by_id:
                selected_tools.append(tools_by_id[tid])
    elif target in tools_by_id:
        selected_tools.append(tools_by_id[target])
        bundle_title = tools_by_id[target]["name"]
    else:
        raise KeyError(f"未知的套装或工具 ID: {target}（可用套装: {list(bundles.keys())}）")

    pip_pkgs: List[str] = []
    post_cmds: List[str] = []
    manual_cmds: List[Dict[str, Any]] = []
    for t in selected_tools:
        pkgs = t.get("pip_packages") or []
        if pkgs:
            pip_pkgs.extend(pkgs)
            post_cmds.extend(t.get("post_install_cmds") or [])
        else:
            manual_cmds.append({
                "id": t["id"],
                "name": t["name"],
                "url": t["url"],
                "install_type": t["install_type"],
                "install_cmds": t.get("install_cmds") or [],
            })

    return {
        "target": target,
        "title": bundle_title,
        "pip_packages": pip_pkgs,
        "pip_command": f"{sys.executable} -m pip install " + " ".join(f'"{p}"' for p in pip_pkgs) if pip_pkgs else "",
        "post_install_cmds": post_cmds,
        "manual_tools": manual_cmds,
        "tools": [{"id": t["id"], "name": t["name"], "url": t["url"], "install_cmds": t["install_cmds"]} for t in selected_tools],
    }


def install_pip_target(target: str, confirm_yes: bool) -> Dict[str, Any]:
    plan = plan_bundle(target)
    if not plan["pip_packages"]:
        return {"ok": False, "reason": "所选目标没有可直接 pip 安装的纯 Python 包，请按 manual_tools 中的官方命令安装", "plan": plan}
    if not confirm_yes:
        return {"ok": False, "dry_run": True, "message": "未传入 --yes，仅展示预览命令，未执行安装。", "plan": plan}

    cmd = [sys.executable, "-m", "pip", "install", *plan["pip_packages"]]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "installed_packages": plan["pip_packages"],
        "post_install_cmds_todo": plan["post_install_cmds"],
        "manual_tools_todo": plan["manual_tools"],
        "stdout_tail": (proc.stdout or "")[-800:],
        "stderr_tail": (proc.stderr or "")[-800:],
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar GitHub 开源工具下载与装配引导器")
    parser.add_argument("--list", action="store_true", help="列出全部已核验的 GitHub 开源工具与套装")
    parser.add_argument("--category", default="")
    parser.add_argument("--tier", default="")
    parser.add_argument("--bundle", default=None, help="预览或安装指定套装（如 lite / browser_python / browser_mcp / social_rss）或单个工具 ID")
    parser.add_argument("--dry-run", action="store_true", help="仅打印下载安装命令（默认行为）")
    parser.add_argument("--install-pip", action="store_true", help="对所选目标中的 PyPI 包执行 pip install（须同时传 --yes）")
    parser.add_argument("--yes", action="store_true", help="显式确认执行安装")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.bundle is not None:
        bundle_key = args.bundle.strip().lower()
        if not bundle_key:
            msg = {"ok": False, "error": "--bundle 不能为空字符串"}
            print(json.dumps(msg, ensure_ascii=False, indent=2) if args.json else msg["error"])
            return 2
        try:
            if args.install_pip:
                res = install_pip_target(bundle_key, confirm_yes=args.yes)
                print(json.dumps(res, ensure_ascii=False, indent=2))
                return 0 if res.get("ok") else (0 if res.get("dry_run") else 1)
            plan = plan_bundle(bundle_key)
        except KeyError as exc:
            err_msg = str(exc.args[0]) if exc.args else str(exc)
            print(json.dumps({"ok": False, "error": err_msg}, ensure_ascii=False, indent=2) if args.json else err_msg)
            return 2
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print(f"=== {plan['title']} ===")
            if plan["pip_command"]:
                print(f"[PyPI 一键命令]\n  {plan['pip_command']}")
                for pc in plan["post_install_cmds"]:
                    print(f"  {pc}")
            for mt in plan["manual_tools"]:
                print(f"\n[{mt['name']}] ({mt['url']})")
                for c in mt["install_cmds"]:
                    print(f"  {c}")
        return 0

    data = list_tools(category=args.category, tier=args.tier)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    print("=== 可用组合套装 (--bundle <id>) ===")
    for bid, b in data["bundles"].items():
        print(f"  - {bid}: {b['title']} -> {b['description']}")
    print("\n=== 已核验 GitHub 开源工具清单 ===")
    for t in data["tools"]:
        print(f"  - [{t['tier']}] {t['name']} ({t['url']})")
        print(f"    作用: {t['summary']}")
        print(f"    安装: {t['install_cmds'][0]}")
    print("\n=== 已失效/避坑项目（请勿使用） ===")
    for dw in data["deprecated_warnings"]:
        print(f"  - {dw['name']}: {dw['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
